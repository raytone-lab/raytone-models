#!/usr/bin/python3 -I
"""llama-server-guard: run llama-server behind a loopback proxy that enforces a hard generation cap.

The AMD gfx1151 image starts this guard instead of llama-server directly (core/engines.py).  The
helper passes the GPU permit's generation cap as `--n-predict N`; llama-server itself treats that
only as a default every request may override, so the guard reads N from its own argument vector,
starts the real server on an internal loopback port and proxies the public port to it:

- generation routes (an explicit whitelist) have max_tokens, max_completion_tokens, n_predict and
  max_output_tokens clamped to N whatever the request says (-1, larger values, non-integers);
  the JSON body is parsed and a malformed one is rejected with 400;
- other known write routes (embeddings, rerank, tokenize, ...) are forwarded unchanged;
- any other write route is refused with 403;
- GET/HEAD requests (health, metrics, slots, models, props) pass through;
- responses, including SSE streams, are relayed as they arrive; the backend is only reachable on
  127.0.0.1 and SIGTERM/SIGINT are forwarded to the server.

Missing or non-positive N is refused at startup.  Standard library only.
"""
import http.client
import http.server
import json
import os
import re
import signal
import socket
import socketserver
import subprocess
import sys
import threading
import urllib.parse

REAL_SERVER = "/usr/local/bin/llama-server"
MAX_BODY = 64 << 20
# generation routes, checked against the normalised path (exact match)
GENERATION_ROUTES = frozenset({"/completion", "/v1/completions", "/v1/chat/completions", "/v1/responses",
                               "/v1/messages", "/infill"})
# other POST routes llama-server serves that generate no tokens
PASSTHROUGH_WRITE_ROUTES = frozenset({"/v1/embeddings", "/embeddings", "/embedding", "/rerank", "/v1/rerank",
                                      "/score", "/v1/score", "/tokenize", "/detokenize", "/apply-template",
                                      "/v1/messages/count_tokens"})
CAP_KEYS = ("max_tokens", "max_completion_tokens", "n_predict", "max_output_tokens")


def parse_options(argv):
    """(--n-predict value, --port value) from a llama-server style argument vector, or (None, None)."""
    cap = port = None
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in ("--n-predict", "--predict", "-n") and i + 1 < len(argv):
            cap = argv[i + 1]
            i += 2
            continue
        if a.startswith("--n-predict="):
            cap = a.split("=", 1)[1]
        elif a in ("--port",) and i + 1 < len(argv):
            port = argv[i + 1]
            i += 2
            continue
        elif a.startswith("--port="):
            port = a.split("=", 1)[1]
        i += 1
    return cap, port


def parse_cap(argv):
    """The generation cap N > 0 from the argument vector, or None."""
    raw, _ = parse_options(argv)
    try:
        n = int(raw)
    except (TypeError, ValueError):
        return None
    return n if n > 0 else None


def parse_port(argv):
    _, raw = parse_options(argv)
    try:
        p = int(raw)
    except (TypeError, ValueError):
        return 8000
    return p if 0 < p < 65536 else 8000


def build_child_argv(argv, internal_port):
    """The real server's argument vector: the same arguments with --host 127.0.0.1 and
    --port INTERNAL_PORT (the public port belongs to the guard)."""
    out = []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--port" and i + 1 < len(argv):
            out += ["--port", str(internal_port)]
            i += 2
            continue
        if a.startswith("--port="):
            out.append(f"--port={internal_port}")
        elif a == "--host" and i + 1 < len(argv):
            out += ["--host", "127.0.0.1"]
            i += 2
            continue
        elif a.startswith("--host="):
            out.append("--host=127.0.0.1")
        else:
            out.append(a)
        i += 1
    if "--port" not in out and not any(x.startswith("--port=") for x in out):
        out += ["--port", str(internal_port)]
    if "--host" not in out and not any(x.startswith("--host=") for x in out):
        out += ["--host", "127.0.0.1"]
    return out


def normalise_path(raw_path):
    """The route path: no query string, single slashes, no trailing slash, no dot segments.
    Returns None for a path that tries to climb (..) or is not absolute."""
    # no urlsplit here: "//v1//..." would be read as a network-path reference (netloc "v1")
    path = raw_path.split("#", 1)[0].split("?", 1)[0]
    if not path.startswith("/"):
        return None
    path = re.sub(r"/+", "/", path)
    if path != "/":
        path = path.rstrip("/")
    if any(seg in (".", "..") for seg in path.split("/")):
        return None
    return path


def clamp_payload(raw, cap):
    """(body, error) for a generation request: every generation-length field present is clamped
    to cap (anything that is not an int in [0, cap] becomes cap); a request without any of them
    keeps the server's own --n-predict default.  A body that is not a JSON object is rejected."""
    try:
        data = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None, "llama-server-guard: the request body is not valid JSON"
    if not isinstance(data, dict):
        return None, "llama-server-guard: the request body must be a JSON object"
    changed = False
    for key in CAP_KEYS:
        if key in data:
            v = data[key]
            if not (isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= cap):
                data[key] = cap
                changed = True
    return (json.dumps(data).encode("utf-8") if changed else raw), None


def pick_internal_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]
    finally:
        s.close()


def make_handler(backend_host, backend_port, cap):
    class Handler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):    # the server's own log stays in the journal; keep this quiet
            pass

        def _reply(self, code, message, ctype="application/json"):
            body = (json.dumps({"error": {"message": message, "code": code}}) + "\n").encode("utf-8")
            self.send_response_only(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Connection", "close")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)
                self.wfile.flush()
            self.close_connection = True

        def _read_body(self):
            te = (self.headers.get("Transfer-Encoding") or "").lower()
            if "chunked" in te:
                chunks, total = [], 0
                while True:
                    line = self.rfile.readline(4096)
                    if not line or not line.endswith(b"\n"):
                        raise ValueError("truncated chunked body")
                    size_s = line.strip().split(b";", 1)[0]
                    if not re.fullmatch(rb"[0-9a-fA-F]+", size_s):
                        raise ValueError("bad chunk size")
                    size = int(size_s, 16)
                    if size == 0:
                        for _ in range(64):
                            trailer = self.rfile.readline(4096)
                            if trailer in (b"\r\n", b"\n"):
                                break
                            if not trailer.endswith(b"\n"):
                                raise ValueError("truncated chunked trailer")
                        else:
                            raise ValueError("too many trailers")
                        break
                    if size > MAX_BODY - total:        # checked before reading: no oversized allocation
                        raise ValueError("request body too large")
                    data = self.rfile.read(size)
                    if data is None or len(data) != size:
                        raise ValueError("truncated chunk")
                    if self.rfile.read(2) != b"\r\n":
                        raise ValueError("bad chunk terminator")
                    chunks.append(data)
                    total += size
                return b"".join(chunks)
            length = self.headers.get("Content-Length")
            if length is None:
                return b""
            length = length.strip()
            if not re.fullmatch(r"[0-9]+", length):
                raise ValueError("bad Content-Length")
            n = int(length)
            if n > MAX_BODY:
                raise ValueError("request body too large")
            data = self.rfile.read(n) if n else b""
            if len(data) != n:
                raise ValueError("truncated body")
            return data

        def _proxy(self):
            method = self.command
            write = method not in ("GET", "HEAD", "OPTIONS")
            try:
                body = self._read_body() if write else b""
            except ValueError as e:
                self._reply(400, f"llama-server-guard: {e}")
                return
            path = normalise_path(self.path)
            if path is None:
                self._reply(400, "llama-server-guard: bad request path")
                return
            # forward the normalised route (llama-server matches /v1/chat/completions, not its
            # trailing-slash or double-slash spellings); the query string is kept
            target = path
            raw_query = self.path.split("#", 1)[0].partition("?")[2]
            if raw_query:
                target = f"{path}?{raw_query}"
            if write:
                if path in GENERATION_ROUTES:
                    body, error = clamp_payload(body, cap)
                    if error:
                        self._reply(400, error)
                        return
                elif path not in PASSTHROUGH_WRITE_ROUTES:
                    self._reply(403, f"llama-server-guard: route {path} is not allowed")
                    return
            headers = {}
            for k, v in self.headers.items():
                if k.lower() in ("host", "connection", "content-length", "transfer-encoding", "keep-alive",
                                 "proxy-connection", "expect", "te", "upgrade"):
                    continue
                headers[k] = v
            if write:
                headers["Content-Length"] = str(len(body))
            conn = http.client.HTTPConnection(backend_host, backend_port, timeout=None)
            try:
                conn.request(method, target, body=body if write else None, headers=headers)
                resp = conn.getresponse()
            except Exception as e:                    # the server is not listening yet (still loading)
                conn.close()
                self._reply(502, f"llama-server-guard: backend unavailable: {e}")
                return
            try:
                self.send_response_only(resp.status, resp.reason)
                length = resp.getheader("Content-Length")
                for k, v in resp.getheaders():
                    if k.lower() in ("connection", "transfer-encoding", "keep-alive", "proxy-connection",
                                     "content-length"):
                        continue
                    self.send_header(k, v)
                self.send_header("Connection", "close")
                self.close_connection = True
                if length is not None or method == "HEAD":
                    if length is not None:
                        self.send_header("Content-Length", length)
                    self.end_headers()
                    if method != "HEAD":
                        while True:
                            chunk = resp.read(65536)
                            if not chunk:
                                break
                            self.wfile.write(chunk)
                            self.wfile.flush()
                else:
                    self.send_header("Transfer-Encoding", "chunked")
                    self.end_headers()
                    reader = getattr(resp, "read1", resp.read)
                    while True:
                        chunk = reader(65536)
                        if not chunk:
                            break
                        self.wfile.write(b"%x\r\n%s\r\n" % (len(chunk), chunk))
                        self.wfile.flush()
                    self.wfile.write(b"0\r\n\r\n")
                    self.wfile.flush()
            finally:
                conn.close()

        do_GET = do_HEAD = do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = _proxy

    return Handler


class GuardServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def make_server(listen_host, listen_port, backend_host, backend_port, cap):
    return GuardServer((listen_host, listen_port), make_handler(backend_host, backend_port, cap))


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    cap = parse_cap(argv)
    if cap is None:
        print("llama-server-guard: --n-predict N with N > 0 is required", file=sys.stderr, flush=True)
        return 2
    listen = parse_port(argv)
    internal = pick_internal_port()
    try:
        srv = make_server("0.0.0.0", listen, "127.0.0.1", internal, cap)
    except OSError as e:
        print(f"llama-server-guard: cannot listen on port {listen}: {e}", file=sys.stderr, flush=True)
        return 2
    child = subprocess.Popen([REAL_SERVER, *build_child_argv(argv, internal)])

    def on_term(signum, frame):
        if child.poll() is None:
            child.terminate()
    signal.signal(signal.SIGTERM, on_term)
    signal.signal(signal.SIGINT, on_term)
    threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.2}, daemon=True).start()
    try:
        return child.wait()
    finally:
        srv.shutdown()
        srv.server_close()


if __name__ == "__main__":
    sys.exit(main())
