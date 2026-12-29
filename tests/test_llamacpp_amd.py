"""The AMD gfx1151 llama.cpp (ROCm/HIP) engine image: llama.cpp b13793 (newer than the Spark
image's b11221 commit, because the AMD recipes' GGUFs need qwen4, gemma-embedding2, muse-glimmer
and nemochonk support), built for gfx1151 from the ROCm development image by scripts/build-engine
llamacpp-amd-gfx1151."""
import json
import pathlib
import time
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
DOCKERFILE = ROOT / "engines/llamacpp/Dockerfile.amd-gfx1151"
SPARK = ROOT / "engines/llamacpp/Dockerfile"
COMMIT = "e7cf044795a45a80a7882f2399a462ab7135e521"          # b13793 (2026-12-29)
SPARK_COMMIT = "136887b665180c13c6209a4ce0673637b6cd3afd"     # b11221, the Spark image's pin
TARBALL_SHA256 = "4b110228d0ac3dd957d0de6efeab1fa13ab5ace555e4269ded8005e1a4ee5d21"
ROCM_DIGEST = "21801c0ba1bc4aba31f81ab11fe576c43daa7f2c7f42bac7baaa4d2f75273f86"
# the same forbidden ENV list the AMD helper enforces on every image (core/platform.py)
FORBIDDEN_ENV = ("NVIDIA_", "CUDA_VISIBLE_DEVICES", "CUDA_DEVICE_ORDER", "HIP_VISIBLE_DEVICES",
                 "ROCR_VISIBLE_DEVICES", "AMD_VISIBLE_DEVICES", "GPU_DEVICE_ORDINAL",
                 "HSA_OVERRIDE_GFX_VERSION", "GGML_HIP_ARCH_OVERRIDE")


def live_lines(text):
    """Non-comment Dockerfile instructions, with backslash continuations joined."""
    out, cur = [], ""
    for line in text.splitlines():
        if not cur and line.lstrip().startswith("#"):
            continue
        if line.rstrip().endswith("\\"):
            cur += line.rstrip()[:-1] + " "
            continue
        out.append(cur + line)
        cur = ""
    if cur:
        out.append(cur)
    return out


class AmdLlamaCppDockerfileTests(unittest.TestCase):
    def setUp(self):
        self.text = DOCKERFILE.read_text(encoding="utf-8")
        self.instructions = live_lines(self.text)

    def instruction(self, prefix):
        found = [i for i in self.instructions if prefix in i]
        self.assertEqual(len(found), 1, f"expected one {prefix!r} instruction, got {len(found)}")
        return found[0]

    def test_pins_llama_cpp_b13793_which_loads_the_amd_ggufs_and_its_tarball_digest(self):
        self.assertIn(f"ARG LLAMA_CPP_COMMIT={COMMIT}", self.instructions)
        # the Spark image keeps its own pin; the AMD image moved past it for Qwen4
        self.assertIn(f"ARG LLAMA_CPP_COMMIT={SPARK_COMMIT}", SPARK.read_text(encoding="utf-8"))
        self.assertNotEqual(COMMIT, SPARK_COMMIT)
        # the comment records the upstream model commit that added Qwen4's pre-tokenizer
        self.assertIn("74e7f44650", self.text)
        # the architectures b13793 adds beyond Spark's b11221 (and v1.2.0's missing nemochonk);
        # the Dockerfile comment records the read-only check of a built image's strings
        for arch, reason in (("gemma-embedding2", "EmbeddingGemma-2"), ("muse-glimmer", "Muse-Glimmer 1.5"),
                             ("nemochonk", "NemoChonk"), ("#35028", "llama.cpp PR")):
            self.assertIn(arch, self.text, reason)
        self.assertIn(f"ARG LLAMA_CPP_TARBALL_SHA256={TARBALL_SHA256}", self.instructions)
        fetch = self.instruction("curl -fsSL \"https://codeload.github.com")
        # fetched as the commit's GitHub tarball, digest checked, then unpacked into /src in that order
        curl = fetch.index('https://codeload.github.com/ggml-org/llama.cpp/tar.gz/$LLAMA_CPP_COMMIT')
        check = fetch.index('echo "$LLAMA_CPP_TARBALL_SHA256  /tmp/llama.cpp.tar.gz" | sha256sum -c -')
        untar = fetch.index("tar xzf /tmp/llama.cpp.tar.gz -C /src --strip-components=1")
        self.assertLess(curl, check)
        self.assertLess(check, untar)
        self.assertNotIn("git clone", "\n".join(self.instructions))
        self.assertNotIn("git -C /src checkout", "\n".join(self.instructions))

    def test_builds_hip_for_gfx1151_from_the_rocm_dev_image(self):
        self.assertIn(f"ARG ROCM_BASE=rocm/dev-ubuntu-24.04@sha256:{ROCM_DIGEST}", self.instructions)
        self.assertEqual(sum(1 for i in self.instructions if i.startswith("FROM ${ROCM_BASE}")), 2)
        build = self.instruction("HIPCXX=")
        self.assertEqual(build.count('HIPCXX="$(hipconfig -l)/clang" HIP_PATH="$(hipconfig -R)"'), 1)
        for flag in ("-DGGML_HIP=ON", "-DGPU_TARGETS=gfx1151", "-DCMAKE_BUILD_TYPE=Release",
                     "-DGGML_NATIVE=OFF", "-DLLAMA_CURL=OFF", "-DBUILD_SHARED_LIBS=OFF",
                     "-DLLAMA_BUILD_TESTS=OFF", "-DLLAMA_USE_PREBUILT_UI=OFF", "--target llama-server"):
            self.assertIn(flag, build)
        # the tarball has no git metadata: report the pinned commit and build number
        self.assertIn('-DLLAMA_BUILD_COMMIT="$LLAMA_CPP_COMMIT"', build)
        self.assertIn("-DLLAMA_BUILD_NUMBER=13793", build)
        self.assertLess(build.index("cmake -S /src"), build.index("cmake --build /src/build"))
        self.assertLess(self.instructions.index(self.instruction("curl -fsSL \"https://codeload.github.com")), self.instructions.index(build))
        joined = "\n".join(self.instructions)
        self.assertNotIn("GGML_CUDA", joined)
        self.assertNotIn("nvidia/cuda", joined)

    def test_no_forbidden_environment_is_set(self):
        # only base-image ENV (PATH, ROCM_PATH): no ENV instruction, no forbidden names anywhere live
        self.assertFalse([i for i in self.instructions if i.startswith("ENV ")])
        for name in FORBIDDEN_ENV:
            self.assertNotIn(name, "\n".join(self.instructions))
        self.assertNotIn("HSA_OVERRIDE_GFX_VERSION", self.text)

    def test_runtime_carries_the_binary_and_checks_its_libraries(self):
        joined = "\n".join(self.instructions)
        self.assertIn("COPY --from=build /src/build/bin/llama-server /usr/local/bin/llama-server", joined)
        # ldd itself must succeed, and then its output must not list a missing library
        ldd = self.instruction("ldd /usr/local/bin/llama-server")
        self.assertEqual(ldd.strip(), 'RUN ldd /usr/local/bin/llama-server > /tmp/ldd.txt && ! grep -q "not found" /tmp/ldd.txt && rm -f /tmp/ldd.txt')
        self.assertLess(joined.index("COPY --from=build"), joined.index("RUN ldd /usr/local/bin/llama-server"))
        self.assertIn("org.raytone.models.engine=llamacpp", joined)
        self.assertIn("org.raytone.models.platform=amd-gfx1151", joined)
        self.assertIn("ENTRYPOINT []", joined)

    def test_runtime_carries_the_generation_guard(self):
        joined = "\n".join(self.instructions)
        self.assertIn("COPY server_guard.py /usr/local/bin/llama-server-guard", joined)
        chmod = self.instruction("chmod 0755 /usr/local/bin/llama-server-guard")
        self.assertIn("python3 -I -c", chmod)
        self.assertLess(joined.index("COPY --from=build"), joined.index("COPY server_guard.py"))
        self.assertLess(joined.index("COPY server_guard.py"), joined.index("RUN ldd /usr/local/bin/llama-server"))

    def test_apt_mirror_override_is_checked_and_runs_before_apt(self):
        self.assertIn("ARG APT_MIRROR=", self.instructions)
        apt = self.instruction("apt-get install -y --no-install-recommends curl")
        sed = apt.index("sed -i")
        check = apt.index('grep -qF "$APT_MIRROR" "$f" && ! grep -q "archive.ubuntu.com\\|security.ubuntu.com" "$f"')
        self.assertIn("f=/etc/apt/sources.list.d/ubuntu.sources", apt)
        self.assertIn('|| { echo "APT_MIRROR did not replace the base image\'s Ubuntu sources" >&2; exit 1; }', apt)
        self.assertLess(sed, check)
        self.assertLess(check, apt.index("apt-get update"))
        self.assertLess(apt.index("apt-get update"), apt.index("apt-get install"))
        # no unconditional official Ubuntu URLs are pulled in outside the base image's own sources
        plain = "\n".join(i for i in self.instructions if "sed -i" not in i and "grep" not in i and "echo" not in i)
        self.assertNotIn("archive.ubuntu.com", plain)
        self.assertNotIn("security.ubuntu.com", plain)


def _guard():
    import importlib.util
    spec = importlib.util.spec_from_file_location("llama_server_guard", ROOT / "engines/llamacpp/server_guard.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


GUARD = _guard()


class GuardArgvAndClampTests(unittest.TestCase):
    def test_cap_and_port_come_from_the_server_arguments(self):
        self.assertEqual(GUARD.parse_cap(["llama-server", "-m", "x", "--n-predict", "32"]), 32)
        self.assertEqual(GUARD.parse_cap(["--predict", "7", "--n-predict=9"]), 9)
        self.assertEqual(GUARD.parse_cap(["-n", "16"]), 16)
        for bad in ([], ["--n-predict"], ["--n-predict", "0"], ["--n-predict", "-1"], ["-n", "x"]):
            self.assertIsNone(GUARD.parse_cap(bad), bad)
        self.assertEqual(GUARD.parse_port(["--port", "8000"]), 8000)
        self.assertEqual(GUARD.parse_port(["--port=9000"]), 9000)
        self.assertEqual(GUARD.parse_port([]), 8000)
        self.assertEqual(GUARD.parse_port(["--port", "notaport"]), 8000)

    def test_child_argv_moves_the_server_to_loopback_and_an_internal_port(self):
        argv = ["-m", "/hf/m.gguf", "--host", "0.0.0.0", "--port", "8000", "--n-predict", "32", "--jinja"]
        self.assertEqual(GUARD.build_child_argv(argv, 12345),
                         ["-m", "/hf/m.gguf", "--host", "127.0.0.1", "--port", "12345", "--n-predict", "32", "--jinja"])
        self.assertEqual(GUARD.build_child_argv(["--host=0.0.0.0", "--port=8000"], 7),
                         ["--host=127.0.0.1", "--port=7"])
        self.assertEqual(GUARD.build_child_argv(["-m", "x"], 9), ["-m", "x", "--port", "9", "--host", "127.0.0.1"])

    def test_every_generation_length_field_is_clamped(self):
        for key in ("max_tokens", "max_completion_tokens", "n_predict", "max_output_tokens"):
            for value in (64, -1, 10 ** 9, "64", 3.5, True, None, [1]):
                body, err = GUARD.clamp_payload(json.dumps({"model": "m", key: value}).encode(), 32)
                self.assertIsNone(err)
                self.assertEqual(json.loads(body)[key], 32, (key, value))
            for value in (0, 1, 32):
                body, err = GUARD.clamp_payload(json.dumps({key: value}).encode(), 32)
                self.assertEqual(json.loads(body)[key], value)
        # no generation field: left absent, the server's own --n-predict remains the default
        raw = json.dumps({"model": "m", "messages": []}).encode()
        self.assertEqual(GUARD.clamp_payload(raw, 32), (raw, None))
        # malformed or non-object bodies on a generation route are rejected, never forwarded
        for bad in (b"{", b"", b"\xff\xfe", b"[1,2]", b'"x"'):
            body, err = GUARD.clamp_payload(bad, 32)
            self.assertIsNone(body)
            self.assertTrue(err and err.startswith("llama-server-guard:"), (bad, err))

    def test_routes_are_normalised_against_aliases_and_traversal(self):
        self.assertEqual(GUARD.normalise_path("/v1/chat/completions/?x=1"), "/v1/chat/completions")
        self.assertEqual(GUARD.normalise_path("//v1//chat//completions//"), "/v1/chat/completions")
        self.assertEqual(GUARD.normalise_path("/v1/completions#frag"), "/v1/completions")
        self.assertIsNone(GUARD.normalise_path("/v1/../etc/passwd"))
        self.assertIsNone(GUARD.normalise_path("v1/chat/completions"))
        self.assertNotIn("/v1/chat/completions/x", GUARD.GENERATION_ROUTES)
        self.assertNotIn("/slots/0", GUARD.GENERATION_ROUTES | GUARD.PASSTHROUGH_WRITE_ROUTES)


class GuardProxyTests(unittest.TestCase):
    """A fake llama-server on loopback behind the guard's real proxy server."""

    def setUp(self):
        import http.server
        import socketserver
        import threading
        self.seen = []
        seen = self.seen

        class Backend(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def _read(self):
                n = int(self.headers.get("Content-Length") or 0)
                return self.rfile.read(n) if n else b""

            def _echo(self):
                body = self._read()
                seen.append((self.command, self.path, self.headers.get("Content-Type"), body))
                out = json.dumps({"got": json.loads(body) if body else None}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)

            do_POST = _echo

            def do_GET(self):
                seen.append(("GET", self.path, None, b""))
                if self.path == "/stream":
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                    self.send_header("Transfer-Encoding", "chunked")
                    self.end_headers()
                    first = b'data: {"a": 1}\n\n'
                    self.wfile.write(b"%x\r\n%s\r\n" % (len(first), first))
                    self.wfile.flush()
                    self.server.release.wait(10)      # hold the rest until the client saw the first piece
                    for piece in (b'data: {"a": 2}\n\n', b"data: [DONE]\n\n"):
                        self.wfile.write(b"%x\r\n%s\r\n" % (len(piece), piece))
                        self.wfile.flush()
                        time.sleep(0.02)
                    self.wfile.write(b"0\r\n\r\n")
                    self.wfile.flush()
                    return
                out = b'{"status":"ok"}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)

        class S(socketserver.ThreadingMixIn, http.server.HTTPServer):
            daemon_threads = True
        self.backend = S(("127.0.0.1", 0), Backend)
        self.backend.release = threading.Event()
        threading.Thread(target=self.backend.serve_forever, daemon=True).start()
        self.guard = GUARD.make_server("127.0.0.1", 0, "127.0.0.1", self.backend.server_address[1], 32)
        threading.Thread(target=self.guard.serve_forever, daemon=True).start()
        self.port = self.guard.server_address[1]
        self.addCleanup(self.guard.server_close)
        self.addCleanup(self.guard.shutdown)
        self.addCleanup(self.backend.server_close)
        self.addCleanup(self.backend.shutdown)

    def request(self, method, path, body=None, headers=None):
        import http.client
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = dict(headers or {})
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
            h.setdefault("Content-Type", "application/json")
        c.request(method, path, body=body, headers=h)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, r.getheader("Content-Type") or "", data

    def test_generation_requests_are_clamped_before_the_backend_sees_them(self):
        for path in ("/v1/chat/completions", "/v1/chat/completions/", "//v1//completions", "/v1/responses",
                     "/v1/messages", "/completion", "/infill"):
            status, _, data = self.request("POST", path, {"model": "m", "max_tokens": 64, "n_predict": 999,
                                                          "max_completion_tokens": -1, "max_output_tokens": "x"})
            self.assertEqual(status, 200, path)
            got = json.loads(data)["got"]
            self.assertEqual((got["max_tokens"], got["n_predict"], got["max_completion_tokens"],
                              got["max_output_tokens"]), (32, 32, 32, 32), path)
        # the backend receives the single normalised route (no trailing or doubled slashes)
        self.assertEqual([s[1] for s in self.seen],
                         ["/v1/chat/completions", "/v1/chat/completions", "/v1/completions", "/v1/responses",
                          "/v1/messages", "/completion", "/infill"])

    def test_chunked_generation_body_is_read_and_clamped(self):
        import http.client
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        body = json.dumps({"prompt": "hi", "max_tokens": 500}).encode()
        c.request("POST", "/v1/chat/completions", body=iter([body[:5], body[5:]]), headers={"Content-Type": "application/json"},
                  encode_chunked=True)
        r = c.getresponse()
        got = json.loads(r.read())["got"]
        c.close()
        self.assertEqual(r.status, 200)
        self.assertEqual(got["max_tokens"], 32)

    def test_unknown_write_routes_and_malformed_generation_bodies_are_refused(self):
        status, _, data = self.request("POST", "/admin/save", {"x": 1})
        self.assertEqual(status, 403)
        self.assertIn(b"not allowed", data)
        status, _, _ = self.request("DELETE", "/v1/models/foo")
        self.assertEqual(status, 403)
        status, _, _ = self.request("POST", "/v1/chat/completions", b"{not json", {"Content-Type": "application/json"})
        self.assertEqual(status, 400)
        status, _, _ = self.request("POST", "/v1/completions", b"[1,2]", {"Content-Type": "application/json"})
        self.assertEqual(status, 400)
        status, _, _ = self.request("POST", "/v1/chat/completions", b"", {"Content-Type": "application/json"})
        self.assertEqual(status, 400)                      # empty body is not JSON
        # none of the refused requests reached the backend
        self.assertEqual([s for s in self.seen if s[0] in ("POST", "DELETE")], [])

    def test_passthrough_write_and_read_routes(self):
        status, _, data = self.request("POST", "/v1/embeddings", {"input": "hello", "max_tokens": 999})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(data)["got"], {"input": "hello", "max_tokens": 999})   # untouched
        status, _, data = self.request("GET", "/health")
        self.assertEqual((status, data), (200, b'{"status":"ok"}'))
        self.assertEqual(self.seen[-1][:2], ("GET", "/health"))

    def test_streaming_responses_are_relayed_as_they_arrive(self):
        import http.client
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        c.request("GET", "/stream")
        r = c.getresponse()
        self.assertEqual(r.status, 200)
        self.assertEqual(r.getheader("Content-Type"), "text/event-stream")
        # the backend holds piece 2 until release: piece 1 must reach the client before that,
        # which only happens if the guard relays the stream instead of buffering the response
        t0 = time.time()
        first = r.read1(65536)
        self.assertEqual(first, b'data: {"a": 1}\n\n')
        self.assertLess(time.time() - t0, 3.0)
        self.backend.release.set()
        seen = [first]
        while True:
            chunk = r.read1(65536)
            if not chunk:
                break
            seen.append(chunk)
        c.close()
        whole = b"".join(seen)
        self.assertEqual(whole, b'data: {"a": 1}\n\ndata: {"a": 2}\n\ndata: [DONE]\n\n')
        self.assertGreaterEqual(len(seen), 2)              # arrived in pieces, not buffered into one
        self.assertIn(b"data: [DONE]", whole)

    def raw(self, payload, timeout=5):
        import socket
        s = socket.create_connection(("127.0.0.1", self.port), timeout=timeout)
        s.sendall(payload)
        s.shutdown(socket.SHUT_WR)
        data = b""
        try:
            while True:
                chunk = s.recv(4096)
                if not chunk:
                    break
                data += chunk
        except socket.timeout:
            pass
        s.close()
        return data

    def test_malformed_chunked_and_length_bodies_are_refused(self):
        head = (b"POST /v1/chat/completions HTTP/1.1\r\nHost: x\r\nContent-Type: application/json\r\n"
                b"Transfer-Encoding: chunked\r\n\r\n")
        cases = {
            "negative chunk size": head + b"-1\r\nx\r\n0\r\n\r\n",
            "non-hex chunk size": head + b"zz\r\nx\r\n0\r\n\r\n",
            "oversized chunk (rejected before reading)": head + b"7fffffff\r\n",
            "bad chunk terminator": head + b"2\r\n{}\n\n0\r\n\r\n",
            "truncated chunk": head + b"2\r\n{",
        }
        for name, payload in cases.items():
            with self.subTest(name):
                line = self.raw(payload).split(b"\r\n", 1)[0]
                self.assertIn(b" 400 ", line, name)
        for cl in (b"-5", b"abc", b"999999999999"):
            payload = (b"POST /v1/chat/completions HTTP/1.1\r\nHost: x\r\nContent-Type: application/json\r\n"
                       b"Content-Length: " + cl + b"\r\n\r\n{}")
            self.assertIn(b" 400 ", self.raw(payload).split(b"\r\n", 1)[0], cl)
        # none of the malformed bodies ever reached the backend
        self.assertEqual([s for s in self.seen if s[0] == "POST"], [])


if __name__ == "__main__":
    unittest.main()
