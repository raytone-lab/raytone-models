"""The AMD gfx1151 ComfyUI task admission (engines/comfyui/raytone-comfyui --single-task).

A GPU permit for comfyui binds one workflow digest and a submission count; the adapter puts
ComfyUI on loopback behind an admission proxy on the published port. The proxy forwards the
read-only routes the CLI, instances list and health probe use, admits POST /prompt only for the
approved workflow, at most max_tasks times, and refuses every other route and method -- so the
workflow's size, frames, steps, seed and prompt cannot be changed by a direct /prompt call."""
import http.client
import http.server
import importlib.machinery
import importlib.util
import json
import pathlib
import socket
import threading
import time
import unittest

from core import video

ROOT = pathlib.Path(__file__).resolve().parents[1]
ADAPTER = ROOT / "engines/comfyui/raytone-comfyui"
PROMPT = "A small red ball bounces on a wooden table in a sunlit room."


def load_adapter():
    loader = importlib.machinery.SourceFileLoader("raytone_comfyui_adapter", str(ADAPTER))
    spec = importlib.util.spec_from_loader("raytone_comfyui_adapter", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


mod = load_adapter()


class FakeComfy(http.server.ThreadingHTTPServer):
    """Records what reaches ComfyUI; answers every route with 200 JSON."""
    def __init__(self):
        super().__init__(("127.0.0.1", 0), _UpstreamHandler)
        self.seen = []
        self.thread = threading.Thread(target=self.serve_forever, daemon=True)
        self.thread.start()

    def close(self):
        self.shutdown()
        self.server_close()


class _UpstreamHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _answer(self, method, body=b""):
        self.server.seen.append((method, self.path, body, self.headers.get("Content-Type")))
        data = json.dumps({"ok": True, "prompt_id": "p1", "path": self.path}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self._answer("GET")

    def do_POST(self):
        n = int(self.headers.get("Content-Length", "0"))
        self._answer("POST", self.rfile.read(n))


def closed_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class ComfyGuardTests(unittest.TestCase):
    def setUp(self):
        self.wf = video.workflow(PROMPT, size="480p", seconds=2, seed=7, steps=2)
        self.digest = video.workflow_sha256(self.wf)
        self.upstream = FakeComfy()
        self.admission = mod.Admission(self.digest, 1)
        self.server = mod.make_server(0, ("127.0.0.1", self.upstream.server_address[1]), self.admission)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.upstream.close()

    def call(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            h = dict(headers or {})
            data = None
            if body is not None:
                data = json.dumps(body).encode() if not isinstance(body, bytes) else body
                h.setdefault("Content-Type", "application/json")
            conn.request(method, path, body=data, headers=h)
            r = conn.getresponse()
            raw = r.read()
        finally:
            conn.close()
        try:
            parsed = json.loads(raw)
        except ValueError:
            parsed = raw
        return r.status, parsed

    def test_the_approved_workflow_is_admitted_once_and_forwarded(self):
        # same workflow with its keys in another order still has the approved digest
        reordered = json.loads(json.dumps(self.wf, sort_keys=True), object_pairs_hook=lambda pairs: dict(reversed(pairs)))
        status, _ = self.call("POST", "/prompt", {"prompt": reordered, "client_id": "raytone-models"})
        self.assertEqual(status, 200)
        self.assertEqual(len(self.upstream.seen), 1)
        method, path, body, ctype = self.upstream.seen[0]
        self.assertEqual((method, path), ("POST", "/prompt"))
        self.assertEqual(json.loads(body)["prompt"], reordered)
        self.assertEqual(ctype, mod.PROMPT_CONTENT_TYPE)
        self.assertEqual(self.admission.count, 1)
        # a second submission of the same approved workflow is refused (max_tasks 1)
        status, answer = self.call("POST", "/prompt", {"prompt": self.wf, "client_id": "raytone-models"})
        self.assertEqual(status, 403)
        self.assertIn("already submitted", answer["error"])
        self.assertEqual(len(self.upstream.seen), 1)

    def test_any_change_to_the_workflow_is_refused(self):
        def changed(node, key, value):
            wf = json.loads(json.dumps(self.wf))
            wf[node]["inputs"][key] = value
            return wf

        variants = {
            "size": changed("7", "width", 1344),
            "frames": changed("7", "length", 124),
            "prompt": changed("7", "prompt", "a different prompt"),
            "seed": changed("11", "noise_seed", 8),
            "sigmas": changed("9", "sigmas", video.PI_SIGMAS[4]),
            "lora": changed("3", "lora_name", video.FILES["lora4"]),
            "extra node": {**self.wf, "17": {"class_type": "SaveImage", "inputs": {"filename_prefix": "x"}}},
            "empty": {},
        }
        for name, wf in variants.items():
            with self.subTest(name):
                self.assertNotEqual(video.workflow_sha256(wf), self.digest)
                status, answer = self.call("POST", "/prompt", {"prompt": wf, "client_id": "raytone-models"})
                self.assertEqual(status, 403)
                self.assertIn("no workflow" if name == "empty" else "not the task", answer["error"])
        self.assertEqual(self.admission.count, 0)
        self.assertEqual(self.upstream.seen, [])

    def test_only_the_approved_submission_body_is_accepted(self):
        for name, body in (
                ("extra_data", {"prompt": self.wf, "client_id": "x", "extra_data": {"a": 1}}),
                ("front", {"prompt": self.wf, "front": True}),
                ("no prompt", {"client_id": "x"}),
                ("prompt not a dict", {"prompt": [self.wf]}),
                ("not json", b"not json"),
                ("a list", [self.wf])):
            with self.subTest(name):
                status, _ = self.call("POST", "/prompt", body)
                self.assertEqual(status, 403)
        self.assertEqual(self.admission.count, 0)
        self.assertEqual(self.upstream.seen, [])
        # a submission without client_id is still the approved task
        status, _ = self.call("POST", "/prompt", {"prompt": self.wf})
        self.assertEqual(status, 200)
        self.assertEqual(self.admission.count, 1)

    def test_every_other_submission_route_is_refused(self):
        for method, path, body in (
                ("POST", "/api/prompt", {"prompt": self.wf}),
                ("POST", "/prompt/", {"prompt": self.wf}),
                ("POST", "/prompt?x=1", {"prompt": self.wf}),
                ("POST", "/queue", {"delete": ["p1"]}),
                ("POST", "/interrupt", {"prompt_id": "p1"}),
                ("POST", "/interrupt", {}),
                ("POST", "/free", {"unload_models": True}),
                ("POST", "/upload/image", b"x"),
                ("POST", "/history", {"delete": ["p1"]}),
                ("POST", "/settings", {"x": 1}),
                ("POST", "/", {"prompt": self.wf}),
                ("PUT", "/prompt", {"prompt": self.wf}),
                ("DELETE", "/queue", None),
                ("PATCH", "/prompt", {"prompt": self.wf}),
                ("GET", "/", None),
                ("GET", "/prompt", None),
                ("GET", "/api/object_info", None),
                ("GET", "/api/system_stats", None),
                ("GET", "/ws", None),
                ("GET", "/ws?clientId=x", None),
                ("GET", "/embeddings", None),
                ("GET", "/extensions", None),
                ("GET", "/favicon.ico", None),
                ("GET", "/history/", None),
                ("GET", "/history/../prompt", None),
                ("GET", "/history/a/b", None),
                ("GET", "/history/p1/extra", None),
                ("GET", "/object_info/", None),
                ("GET", "/object_info/../../etc/passwd", None),
                ("GET", "/object_info/LoraLoaderModelOnly/extra", None),
                ("GET", "/view", None),
                ("GET", "/view?filename=a.mp4&type=temp", None),
                ("GET", "/view?filename=a.mp4&type=input", None),
                ("GET", "/view?filename=a.mp4&subfolder=..&type=output", None),
                ("GET", "/view?filename=a.mp4&subfolder=..&type=output&extra=1", None),
                ("GET", "/view?filename=a.mp4&subfolder=video&type=output&extra=1", None),
                ("GET", "/view?subfolder=video&type=output", None),
                # ComfyUI's directory annotation on a filename overrides the type parameter
                ("GET", "/view?filename=x.png%20%5Binput%5D&type=output", None),
                ("GET", "/view?filename=x.png%20%5Btemp%5D&type=output", None),
                ("GET", "/view?filename=x.png%20%5Boutput%5D&type=output", None),
                ("GET", "/view?filename=x.png%20[input]&type=output", None),
                ("GET", "/view?filename=x.png%20%5BInput%5D&type=output", None),
                ("GET", "/view?filename=..%2Fetc%2Fpasswd&type=output", None),
                ("GET", "/view?filename=a%2Fb.mp4&type=output", None),
                ("GET", "/view?filename=a%5Cb.mp4&type=output", None),
                ("GET", "/view?filename=.hidden&type=output", None),
                ("GET", "/view?filename=..&type=output", None),
                ("GET", "/view?filename=noext&type=output", None),
                ("GET", "/view?filename=a.mp4&subfolder=%5Btemp%5D&type=output", None),
                ("GET", "/view?filename=a.mp4&subfolder=..%2Fx&type=output", None),
                ("GET", "/view?filename=a.mp4&subfolder=a%2F..%2Fb&type=output", None),
                ("GET", "/view?filename=a.mp4&subfolder=%2Fabs&type=output", None),
                ("GET", "/view?filename=a.mp4&subfolder=.x&type=output", None),
                ("GET", "/view?filename=a.mp4&filename=b.mp4&type=output", None),
                ("GET", "/view?filename=a.mp4&type=output&type=temp", None)):
            with self.subTest(f"{method} {path}"):
                status, _ = self.call(method, path, body)
                self.assertEqual(status, 403)
        self.assertEqual(self.admission.count, 0)
        self.assertEqual(self.upstream.seen, [])

    def test_read_only_routes_used_by_the_cli_are_forwarded(self):
        for path in ("/system_stats", "/object_info", "/object_info/LoraLoaderModelOnly",
                     "/object_info/MiniMaxH3SigmaShift", "/queue", "/history", "/history/p1",
                     "/history/abc-123_def", "/view?filename=pi-H3_00001.mp4&subfolder=video&type=output",
                     "/view?filename=a.mp4", "/view?filename=a-b_c.1.mp4&subfolder=a/b&type=output"):
            with self.subTest(path):
                status, answer = self.call("GET", path)
                self.assertEqual(status, 200)
                self.assertEqual(answer["path"], path)
        self.assertEqual([m for m, _, _, _ in self.upstream.seen], ["GET"] * 11)

    def test_the_submission_comfyui_receives_is_the_checked_object_reencoded_as_utf8(self):
        # a non-ASCII prompt: ComfyUI gets the checked object re-encoded as UTF-8 JSON with a
        # fixed Content-Type, whatever charset the client claimed; the client's bytes are never
        # forwarded
        def post(wf, raw_body, header):
            admission = mod.Admission(video.workflow_sha256(wf), 1)
            server = mod.make_server(0, ("127.0.0.1", self.upstream.server_address[1]), admission)
            port = server.server_address[1]
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
                conn.request("POST", "/prompt", body=raw_body, headers={"Content-Type": header})
                r = conn.getresponse(); r.read(); conn.close()
                return r.status, admission
            finally:
                server.shutdown()
                server.server_close()

        prompt = "小红球在木桌上弹跳。"
        wf = video.workflow(prompt, size="480p", seconds=2, seed=7, steps=2)
        digest = video.workflow_sha256(wf)
        self.assertNotEqual(digest, self.digest)
        raw = json.dumps({"prompt": wf}, ensure_ascii=False).encode("utf-8")
        for header in ("application/json; charset=iso-8859-1", "application/json; charset=latin-1",
                       "application/json"):
            status, admission = post(wf, raw, header)
            self.assertEqual((status, admission.count), (200, 1))
        seen = [x for x in self.upstream.seen if x[0] == "POST"]
        self.assertEqual(len(seen), 3)
        for method, path, body, ctype in seen:
            self.assertEqual((method, path), ("POST", "/prompt"))
            self.assertEqual(ctype, mod.PROMPT_CONTENT_TYPE)   # the client's charset never forwarded
            got = json.loads(body.decode("utf-8"))             # strict UTF-8, whatever was declared
            self.assertEqual(got, {"prompt": wf})
            self.assertEqual(mod.canonical_sha256(got["prompt"]), digest)
            self.assertEqual(video.workflow_sha256(got["prompt"]), digest)
            self.assertEqual(got["prompt"]["7"]["inputs"]["prompt"], prompt)
        # a body that is not UTF-8 JSON is refused before admission, even when its Latin-1
        # meaning would be the approved workflow
        wf2 = video.workflow("café à côté", size="480p", seconds=2, seed=7, steps=2)
        status, admission = post(wf2, json.dumps({"prompt": wf2}, ensure_ascii=False).encode("latin-1"),
                                 "application/json; charset=iso-8859-1")
        self.assertEqual((status, admission.count), (403, 0))
        self.assertEqual(len([x for x in self.upstream.seen if x[0] == "POST"]), 3)
        # the same workflow as UTF-8 JSON is admitted
        status, admission = post(wf2, json.dumps({"prompt": wf2}, ensure_ascii=False).encode("utf-8"),
                                 "application/json")
        self.assertEqual((status, admission.count), (200, 1))

    def test_metadata_that_is_not_unicode_text_is_refused_without_counting(self):
        # "\ud800" is valid JSON but a lone surrogate: not Unicode text, not encodable as UTF-8
        for name, body in (
                ("client_id", json.dumps({"prompt": self.wf, "client_id": "\ud800"}).encode("ascii")),
                ("workflow prompt", json.dumps({"prompt": video.workflow("\ud800", size="480p", seconds=2, seed=7, steps=2),
                                                "client_id": "x"}).encode("ascii"))):
            with self.subTest(name):
                self.assertIn(b"\\ud800", body)
                status, answer = self.call("POST", "/prompt", body)
                self.assertEqual(status, 403)
                self.assertIn("not valid Unicode text", answer["error"])
        self.assertEqual(self.admission.count, 0)
        self.assertEqual([x for x in self.upstream.seen if x[0] == "POST"], [])
        # the connection stays usable: the approved task is still admitted afterwards
        status, _ = self.call("POST", "/prompt", {"prompt": self.wf, "client_id": "raytone-models"})
        self.assertEqual((status, self.admission.count), (200, 1))

    def test_a_refused_request_without_its_body_does_not_hold_the_thread(self):
        # a client that announces a body and never sends it: the 403 must come within the drain
        # deadline, not wait for the body
        for name, headers in (
                ("no body", b"POST /queue HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Length: 10\r\n\r\n"),
                ("expect continue", b"POST /queue HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Length: 20\r\n"
                                    b"Expect: 100-continue\r\n\r\n")):
            with self.subTest(name):
                t0 = time.monotonic()
                s = socket.create_connection(("127.0.0.1", self.port), timeout=10)
                try:
                    s.sendall(headers)
                    s.settimeout(8)
                    data = b""
                    while True:
                        chunk = s.recv(4096)
                        if not chunk:
                            break
                        data += chunk
                    elapsed = time.monotonic() - t0
                finally:
                    s.close()
                self.assertIn(b"403", data)
                self.assertLess(elapsed, 5.0)
                self.assertGreaterEqual(elapsed, 1.0)      # it did wait, briefly, for the body
                self.assertLess(elapsed, 4.0)              # ... but not for DRAIN_TIMEOUT + slack
        self.assertEqual(self.admission.count, 0)
        self.assertEqual(self.upstream.seen, [])
        # the server still answers normally afterwards
        status, _ = self.call("GET", "/system_stats")
        self.assertEqual(status, 200)

    def test_a_trickling_refused_body_cannot_hold_the_thread_past_the_drain_deadline(self):
        # one byte every 0.4 s: each recv is under the socket timeout, but the whole body is not
        # arriving in time -- the deadline is total, so the 403 still comes within ~DRAIN_TIMEOUT
        s = socket.create_connection(("127.0.0.1", self.port), timeout=10)
        stop = threading.Event()

        def trickle():
            try:
                for _ in range(20):
                    if stop.is_set():
                        break
                    s.sendall(b"x")
                    time.sleep(0.4)
            except OSError:
                pass

        t0 = time.monotonic()
        s.sendall(b"POST /queue HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Length: 40\r\n\r\n")
        t = threading.Thread(target=trickle, daemon=True)
        t.start()
        try:
            s.settimeout(9)
            data = b""
            while b"403" not in data:
                chunk = s.recv(4096)
                if not chunk:
                    break
                data += chunk
            elapsed = time.monotonic() - t0
        finally:
            stop.set()
            s.close()
            t.join(timeout=2)
        self.assertIn(b"403", data)
        self.assertLess(elapsed, 4.5)          # ~2 s deadline + slack, not 8 s of trickle
        self.assertEqual(self.upstream.seen, [])

    def test_an_admitted_submission_counts_even_when_comfyui_is_down(self):
        server = mod.make_server(0, ("127.0.0.1", closed_port()), mod.Admission(self.digest, 1), upstream_timeout=1)
        port = server.server_address[1]
        t = threading.Thread(target=server.serve_forever, daemon=True)
        t.start()
        try:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
            conn.request("POST", "/prompt", json.dumps({"prompt": self.wf}).encode(),
                         {"Content-Type": "application/json"})
            r = conn.getresponse()
            r.read()
            self.assertEqual(r.status, 503)
            conn.close()
            self.assertEqual(server.admission.count, 1)
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
            conn.request("POST", "/prompt", json.dumps({"prompt": self.wf}).encode(),
                         {"Content-Type": "application/json"})
            r = conn.getresponse()
            r.read()
            self.assertEqual(r.status, 403)
            conn.close()
        finally:
            server.shutdown()
            server.server_close()

    def test_the_adapter_uses_one_canonical_digest_with_core_video(self):
        for prompt in (PROMPT, "小红球在木桌上弹跳。", "quote \" and \\ backslash"):
            for steps in (2, 4):
                wf = video.workflow(prompt, size="480p", seconds=2, seed=7, steps=steps)
                self.assertEqual(mod.canonical_sha256(wf), video.workflow_sha256(wf))
        turbo = video.workflow(PROMPT, size="768p", seconds=5, seed=1, turbo=True)
        self.assertEqual(mod.canonical_sha256(turbo), video.workflow_sha256(turbo))
        self.assertRegex(self.digest, r"^[0-9a-f]{64}$")


class AdapterArgsTests(unittest.TestCase):
    SNAP = "/hf/hub/models--Comfy-Org--MiniMax-H3/snapshots/" + "bf92c4091e333e69b8ca1998e0a669f15cb0832b"
    SHA = "ab" * 32

    def test_guard_arguments_are_consumed_and_the_rest_reaches_comfyui(self):
        a, rest = mod.parse_args(["--models", self.SNAP, "--port", "8000", "--single-task", self.SHA,
                                  "--max-tasks", "1", "--lowvram"])
        self.assertEqual((a.port, a.single_task, a.max_tasks, rest), ("8000", self.SHA, 1, ["--lowvram"]))
        a, rest = mod.parse_args(["--models", self.SNAP])
        self.assertEqual((a.single_task, a.max_tasks, rest), (None, 1, []))

    def test_bad_guard_arguments_exit(self):
        for argv in (["--models", self.SNAP, "--single-task", self.SHA.upper()],
                     ["--models", self.SNAP, "--single-task", "ab" * 31],
                     ["--models", self.SNAP, "--single-task", self.SHA + "\n"],
                     ["--models", self.SNAP, "--single-task", "x" + self.SHA],
                     ["--models", self.SNAP, "--single-task", self.SHA, "--max-tasks", "0"],
                     ["--models", self.SNAP, "--max-tasks", "1"],
                     ["--models", "/etc", "--single-task", self.SHA]):
            with self.subTest(argv):
                with self.assertRaises(SystemExit):
                    mod.parse_args(argv)
        for digest, tasks in ((self.SHA.upper(), 1), ("ab" * 31, 1), (self.SHA, 0), (self.SHA, True),
                              (self.SHA, "1"), (self.SHA + "\n", 1), (" " + self.SHA, 1)):
            with self.subTest((digest, tasks)):
                with self.assertRaises(ValueError):
                    mod.Admission(digest, tasks)

    def test_the_guard_listens_on_loopback_upstream_only(self):
        # the guarded ComfyUI command binds 127.0.0.1 on the internal port; the published port is
        # the proxy. The unguarded command keeps the original 0.0.0.0 behaviour.
        dirs = {k: "/cache/comfyui/" + k for k in ("output", "temp", "input", "user")}
        guarded = mod.comfy_command(dirs, "/cache/comfyui/extra_model_paths.yaml", "127.0.0.1", 8188, [])
        self.assertEqual(guarded[guarded.index("--listen") + 1], "127.0.0.1")
        self.assertEqual(guarded[guarded.index("--port") + 1], "8188")
        self.assertIn("main.py", guarded)
        self.assertIn("--extra-model-paths-config", guarded)
        self.assertEqual(guarded[0], os_python())
        src = ADAPTER.read_text(encoding="utf-8")
        self.assertIn('comfy_command(dirs, paths, "0.0.0.0", a.port, rest)', src)
        self.assertIn('comfy_command(dirs, paths, "127.0.0.1", INTERNAL_PORT, rest)', src)


def os_python():
    import sys
    return sys.executable


if __name__ == "__main__":
    unittest.main()
