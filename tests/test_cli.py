"""The user-facing CLI the panel calls: every command can answer in JSON; starting and stopping go
through the privileged helper with the spec on stdin."""
import io
import json
import os
import pathlib
import tempfile
import unittest
from unittest.mock import patch
from contextlib import redirect_stderr, redirect_stdout

from core import cli
from core import ollama as ollama_mod
from core import platform as platform_mod
from tests.test_store import SHA, put

# The legacy CLI tests describe the Spark/Thor delivery; pin the platform so they do not
# depend on the host they run on (77.165 itself is an AMD gfx1151 host).
NVIDIA = platform_mod.Platform(platform_mod.PROFILE_NVIDIA, "aarch64", vendor="nvidia")

DIGEST = "sha256:" + "c" * 64


class CliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = pathlib.Path(self.tmp.name)
        self.hf, self.reg = t / "hf", t / "reg"
        self.reg.mkdir()
        root = put(self.hf / "hub", "RadixArk/Qwen3.8-27B-NVFP4-BF16-LMHead", SHA, {"config.json": b"{}", "m.safetensors": b"w"})
        (root / "trees").mkdir()
        (root / "trees" / f"{SHA}.json").write_text(json.dumps({"files": {"config.json": {"size": 2}, "m.safetensors": {"size": 1}}}))
        self.helper_calls = []
        self.current = t / "current"
        self.env = cli.Env(hf_home=self.hf, registry=self.reg, state=t / "state", home=t / "home", current=self.current,
                           recipe_dirs=[t / "recipes"],  # never load the host's provisioned catalog
                           platform=NVIDIA, inspect_image=lambda ref: platform_mod.ImageInfo(
                               "sha256:" + "a" * 64, "linux", "arm64"),
                           engines={"vllm": {"image": f"vllm/vllm-openai@{DIGEST}"}},
                           helper=lambda args, stdin=None: self.helper_calls.append((args, stdin)) or {"ok": True},
                           probe=lambda url: url.endswith(":18000/v1/models"),
                           ollama=ollama_mod.Ollama("http://127.0.0.1:1"))

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, *argv):
        out = io.StringIO()
        with redirect_stdout(out):
            rc = cli.main(list(argv), env=self.env)
        return rc, out.getvalue()

    def test_update_verify_is_separate_from_install(self):
        with patch.object(cli.updates, "verify", return_value={"verified": True}) as verify, \
             patch.object(cli.updates, "apply") as install:
            rc, out = self.run_cli("update", "verify", "--json")
        self.assertEqual(rc, 0)
        self.assertTrue(json.loads(out)["verified"])
        verify.assert_called_once_with()
        install.assert_not_called()

    def test_models_json(self):
        rc, out = self.run_cli("models", "--json")
        self.assertEqual(rc, 0)
        [m] = json.loads(out)
        self.assertEqual(m["repo"], "RadixArk/Qwen3.8-27B-NVFP4-BF16-LMHead")

    def test_start_sends_a_full_spec_to_the_helper(self):
        rc, out = self.run_cli("start", "RadixArk/Qwen3.8-27B-NVFP4-BF16-LMHead", "--engine", "vllm",
                               "--name", "qwen3.8-27b", "--arg", "gpu-memory-utilization=0.6",
                               "--arg", "max-model-len=131072", "--arg", "enable-prefix-caching", "--json")
        self.assertEqual(rc, 0, out)
        [(args, stdin)] = self.helper_calls
        self.assertEqual(args, ["start"])
        s = json.loads(stdin)
        self.assertEqual(s["model"], f"models--RadixArk--Qwen3.8-27B-NVFP4-BF16-LMHead/snapshots/{SHA}")
        self.assertEqual(s["image"], f"vllm/vllm-openai@{DIGEST}")
        self.assertEqual(s["args"], {"gpu-memory-utilization": 0.6, "max-model-len": 131072, "enable-prefix-caching": True})
        self.assertEqual((s["id"], s["port"]), ("qwen3-8-27b", 18000))

    def test_the_model_started_last_is_the_current_one(self):
        # agents ask for "local": the router sends it to the current model
        self.run_cli("start", "RadixArk/Qwen3.8-27B-NVFP4-BF16-LMHead", "--engine", "vllm", "--name", "qwen3.8-27b")
        self.assertEqual(self.current.read_text().strip(), "qwen3.8-27b")

    def test_a_refused_start_leaves_the_current_model(self):
        self.current.write_text("muse\n")
        self.run_cli("start", "RadixArk/Qwen3.8-27B-NVFP4-BF16-LMHead", "--engine", "vllm", "--name", "q", "--arg", "load-format=pt")
        self.assertEqual(self.current.read_text(), "muse\n")

    def test_use_chooses_the_current_model_among_those_running(self):
        for n, (iid, name) in enumerate((("qwen", "qwen3.8-27b"), ("muse", "muse"))):
            (self.reg / f"{iid}.json").write_text(json.dumps({"id": iid, "served_name": name, "port": 18000 + n, "engine": "vllm"}))
        (self.reg / "h3.json").write_text(json.dumps({"id": "h3", "served_name": "minimax-h3", "port": 18002, "engine": "comfyui"}))
        self.env.probe = lambda url: True
        rc, out = self.run_cli("use", "qwen3.8-27b", "--json")
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.current.read_text().strip(), "qwen3.8-27b")
        rows = {i["served_name"]: i["current"] for i in json.loads(self.run_cli("instances", "--json")[1])}
        self.assertEqual(rows, {"qwen3.8-27b": True, "muse": False, "minimax-h3": False})
        # not running, or not a chat model: refused, the choice stays
        for name in ("gpt-5", "minimax-h3", "local"):
            with self.subTest(name=name):
                rc, _ = self.run_cli("use", name)
                self.assertNotEqual(rc, 0)
                self.assertEqual(self.current.read_text().strip(), "qwen3.8-27b")

    def test_without_a_choice_the_newest_instance_is_current(self):
        for n, (iid, name) in enumerate((("qwen", "qwen3.8-27b"), ("muse", "muse"))):
            f = self.reg / f"{iid}.json"
            f.write_text(json.dumps({"id": iid, "served_name": name, "port": 18000 + n, "engine": "vllm"}))
            os.utime(f, (1000 + n, 1000 + n))
        rows = {i["served_name"]: i["current"] for i in json.loads(self.run_cli("instances", "--json")[1])}
        self.assertEqual(rows, {"qwen3.8-27b": False, "muse": True})

    def test_start_picks_a_free_port(self):
        (self.reg / "a.json").write_text(json.dumps({"id": "a", "served_name": "a", "port": 18000}))
        self.run_cli("start", "RadixArk/Qwen3.8-27B-NVFP4-BF16-LMHead", "--engine", "vllm", "--name", "q")
        self.assertEqual(json.loads(self.helper_calls[0][1])["port"], 18001)

    def test_start_refuses_what_the_helper_would_refuse(self):
        rc, _ = self.run_cli("start", "RadixArk/Qwen3.8-27B-NVFP4-BF16-LMHead", "--engine", "vllm",
                             "--name", "q", "--arg", "load-format=pt")
        self.assertNotEqual(rc, 0)
        self.assertEqual(self.helper_calls, [])

    def test_start_with_another_pinned_image(self):
        other = "vllm/vllm-openai@sha256:" + "e" * 64
        rc, _ = self.run_cli("start", "RadixArk/Qwen3.8-27B-NVFP4-BF16-LMHead", "--engine", "vllm", "--name", "q", "--image", other)
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(self.helper_calls[0][1])["image"], other)
        self.helper_calls.clear()
        rc, _ = self.run_cli("start", "RadixArk/Qwen3.8-27B-NVFP4-BF16-LMHead", "--engine", "vllm", "--name", "q",
                             "--image", "vllm/vllm-openai:latest")
        self.assertNotEqual(rc, 0)            # a tag is not a pin: the spec refuses it
        self.assertEqual(self.helper_calls, [])

    def test_start_with_a_memory_limit(self):
        rc, _ = self.run_cli("start", "RadixArk/Qwen3.8-27B-NVFP4-BF16-LMHead", "--engine", "vllm", "--name", "q", "--memory-gib", "99")
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(self.helper_calls[0][1])["memory_gib"], 99)

    def test_start_says_what_the_instance_is_for(self):
        """`start` had no way to say it, so every instance it created carried an empty role -- and on
        comfyui an empty role has to keep meaning video, which quietly made every hand-started stills
        model a video instance. Not a window during an upgrade either: a hand-start could recreate it
        any day, which is what this field is here to stop."""
        rc, _ = self.run_cli("start", "RadixArk/Qwen3.8-27B-NVFP4-BF16-LMHead", "--engine", "vllm",
                             "--name", "q", "--role", "chat")
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(self.helper_calls[0][1])["role"], "chat")
        # and left out, the field is present and empty rather than absent
        self.helper_calls.clear()
        rc, _ = self.run_cli("start", "RadixArk/Qwen3.8-27B-NVFP4-BF16-LMHead", "--engine", "vllm", "--name", "q2")
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(self.helper_calls[0][1])["role"], "")

    def test_a_role_outside_the_vocabulary_is_refused_by_start(self):
        """argparse refuses it from the choices, before a spec is built -- so the vocabulary is
        stated in one place, recipes.ROLES, instead of being checked again here. spec.load only
        checks the shape, because recipes imports spec and so cannot be read back from it."""
        with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
            self.run_cli("start", "RadixArk/Qwen3.8-27B-NVFP4-BF16-LMHead", "--engine", "vllm",
                         "--name", "q", "--role", "hacker")
        self.assertEqual(self.helper_calls, [])

    def test_every_instance_row_carries_the_role_the_cli_resolved(self):
        """The Video page filters on this key, so every row has to have it: one that left it out
        would reach QML as undefined, which is exactly how the Agents page came to show the buttons
        it meant to hide. The CLI resolves it once so the app does not keep a second default."""
        (self.reg / "h3.json").write_text(json.dumps({"id": "h3", "served_name": "minimax-h3",
                                                      "port": 18002, "engine": "comfyui"}))
        (self.reg / "z.json").write_text(json.dumps({"id": "z", "served_name": "z-image-turbo",
                                                     "port": 18003, "engine": "comfyui", "role": "image"}))
        (self.reg / "q.json").write_text(json.dumps({"id": "q", "served_name": "qwen3.8-27b",
                                                    "port": 18000, "engine": "vllm"}))
        rows = json.loads(self.run_cli("instances", "--json")[1])
        self.assertEqual([r.get("id") for r in rows if "role" not in r], [])
        resolved = {r["id"]: r["role"] for r in rows}
        self.assertEqual(resolved["h3"], "video")    # no role on comfyui: the only thing it meant
        self.assertEqual(resolved["z"], "image")
        self.assertEqual(resolved["q"], "")          # not comfyui, so there is nothing to infer

    def test_a_model_not_in_the_store_is_refused(self):
        rc, _ = self.run_cli("start", "nobody/nothing", "--engine", "vllm", "--name", "q")
        self.assertNotEqual(rc, 0)
        self.assertEqual(self.helper_calls, [])

    def test_instances_report_readiness(self):
        (self.reg / "qwen.json").write_text(json.dumps(
            {"id": "qwen", "served_name": "qwen3.8-27b", "port": 18000, "engine": "vllm", "args": {"max-model-len": 131072}}))
        (self.reg / "muse.json").write_text(json.dumps({"id": "muse", "served_name": "muse", "port": 18001, "engine": "vllm"}))
        rc, out = self.run_cli("instances", "--json")
        got = {i["served_name"]: i["ready"] for i in json.loads(out)}
        self.assertEqual(got, {"qwen3.8-27b": True, "muse": False})

    def test_a_video_engine_is_ready_by_its_own_health_check(self):
        (self.reg / "h3.json").write_text(json.dumps({"id": "h3", "served_name": "minimax-h3", "port": 18002, "engine": "comfyui"}))
        self.env.probe = lambda url: url == "http://127.0.0.1:18002/system_stats"
        rc, out = self.run_cli("instances", "--json")
        [i] = json.loads(out)
        self.assertEqual((i["served_name"], i["engine"], i["ready"]), ("minimax-h3", "comfyui", True))

    def test_locally_built_engine_images_come_from_etc(self):
        # scripts/build-engine records the image ID it built in /etc/raytone-models/engines.json
        t = pathlib.Path(self.tmp.name)
        shipped, local = t / "shipped.json", t / "local.json"
        shipped.write_text(json.dumps({"vllm": {"image": "v@x"}, "comfyui": {"note": "built locally"}}))
        local.write_text(json.dumps({"comfyui": {"image": "raytone/comfyui@sha256:" + "c" * 64, "tag": "v0.37.0"}}))
        got = cli._engines((shipped, local, t / "missing.json"))
        self.assertEqual(got["vllm"]["image"], "v@x")
        self.assertEqual(got["comfyui"], {"note": "built locally", "image": "raytone/comfyui@sha256:" + "c" * 64, "tag": "v0.37.0"})

    def test_video_runs_on_the_comfyui_instance(self):
        from tests.test_video import FakeComfy
        fake = FakeComfy()
        self.addCleanup(fake.server_close)
        self.addCleanup(fake.shutdown)
        (self.reg / "h3.json").write_text(json.dumps({"id": "minimax-h3", "served_name": "minimax-h3",
                                                     "port": fake.server_address[1], "engine": "comfyui"}))
        self.env.videos_dir = pathlib.Path(self.tmp.name) / "Videos"
        self.env.video_poll = 0.01
        rc, out = self.run_cli("video", "--prompt", "a red fox in snow", "--seconds", "3", "--size", "480p", "--seed", "5")
        self.assertEqual(rc, 0, out)
        lines = [json.loads(l) for l in out.splitlines()]
        self.assertTrue(pathlib.Path(lines[-1]["done"]).exists())
        wf = fake.prompts[0]["prompt"]
        h3 = next(n for n in wf.values() if n["class_type"] == "MiniMaxH3ImageToVideo")
        self.assertEqual((h3["inputs"]["length"], h3["inputs"]["width"]), (73, 864))

    def test_pi_video_auto_and_explicit_mode_use_available_weights(self):
        from tests.test_video import FakeComfy, nodes
        from core import video
        fake = FakeComfy()
        self.addCleanup(fake.server_close)
        self.addCleanup(fake.shutdown)
        fake.loras = [video.FILES["lora4"], video.FILES["lora2"]]
        (self.reg / "pi.json").write_text(json.dumps({"id": "pi", "served_name": "my-video",
                                                     "port": fake.server_address[1], "engine": "comfyui"}))
        self.env.probe = lambda url: True
        self.env.videos_dir = pathlib.Path(self.tmp.name)
        self.env.video_poll = 0.01
        [instance] = json.loads(self.run_cli("instances", "--json")[1])
        self.assertEqual(instance["accelerated_steps"], [2, 4])
        args = ["video", "--model", "my-video", "--prompt", "a red fox"]
        for extra, steps in [([], 2), (["--steps", "4"], 4)]:
            rc, out = self.run_cli(*args, *extra)
            self.assertEqual(rc, 0, out)
            wf = fake.prompts[-1]["prompt"]
            self.assertEqual(nodes(wf, "LoraLoaderModelOnly")[0]["inputs"]["lora_name"], video.FILES[f"lora{steps}"])
            self.assertEqual(nodes(wf, "ManualSigmas")[0]["inputs"]["sigmas"], video.PI_SIGMAS[steps])
        fake.loras.remove(video.FILES["lora4"])
        rc, out = self.run_cli(*args, "--steps", "4")
        self.assertNotEqual(rc, 0)
        self.assertIn("no longer available", out)
        self.assertEqual(len(fake.prompts), 2)

    def test_768p_only_where_the_fan_allows_it(self):
        from tests.test_video import FakeComfy
        fake = FakeComfy()
        self.addCleanup(fake.server_close)
        self.addCleanup(fake.shutdown)
        (self.reg / "h3.json").write_text(json.dumps({"id": "minimax-h3", "served_name": "minimax-h3",
                                                     "port": fake.server_address[1], "engine": "comfyui"}))
        self.env.video_sizes = lambda: ["480p"]
        rc, out = self.run_cli("video", "--prompt", "a fox", "--size", "768p")
        self.assertNotEqual(rc, 0)
        self.assertIn("fan", json.loads(out.splitlines()[-1])["error"])
        self.assertEqual(fake.prompts, [])

    def test_video_does_not_hand_a_prompt_to_a_text_to_image_model(self):
        """Z-Image Turbo runs on ComfyUI too, so the engine stopped being enough to say what an
        instance is for. Without the role, `video` would send a prompt to a stills model -- and with
        both running it would refuse as "several video models are running" when only one of them is
        one, which naming it with --model could not fix."""
        (self.reg / "z.json").write_text(json.dumps({"id": "z-image", "served_name": "z-image-turbo",
                                                     "port": 18003, "engine": "comfyui", "role": "image"}))
        rc, out = self.run_cli("video", "--prompt", "a fox")
        self.assertNotEqual(rc, 0)
        self.assertIn("no video model", json.loads(out.splitlines()[-1])["error"])
        # naming it does not make it one either
        rc, out = self.run_cli("video", "--prompt", "a fox", "--model", "z-image-turbo")
        self.assertNotEqual(rc, 0)
        self.assertIn("no video model", json.loads(out.splitlines()[-1])["error"])

    def test_an_instance_with_no_role_still_counts_as_a_video_one(self):
        """Started by `start` rather than a recipe, or written before the field existed: its engine
        is the only signal there is, so it must keep working as it did."""
        (self.reg / "h3.json").write_text(json.dumps({"id": "h3", "served_name": "minimax-h3",
                                                      "port": 18002, "engine": "comfyui"}))
        (self.reg / "e.json").write_text(json.dumps({"id": "h4", "served_name": "other-h3",
                                                     "port": 18004, "engine": "comfyui", "role": ""}))
        rc, out = self.run_cli("video", "--prompt", "a fox")
        # both count, so this is the "name one" refusal and not "none is running"
        self.assertNotEqual(rc, 0)
        self.assertIn("several video models", json.loads(out.splitlines()[-1])["error"])

    def test_video_without_a_video_engine_running(self):
        rc, out = self.run_cli("video", "--prompt", "a fox")
        self.assertNotEqual(rc, 0)
        self.assertIn("error", json.loads(out.splitlines()[-1]))

    def test_a_video_engine_is_not_a_chat_model(self):
        # From Codex's review of PR #5: a ready ComfyUI is not a chat model
        (self.reg / "h3.json").write_text(json.dumps({"id": "h3", "served_name": "minimax-h3", "port": 18000, "engine": "comfyui"}))
        self.env.probe = lambda url: True
        [i] = json.loads(self.run_cli("instances", "--json")[1])
        self.assertEqual((i["ready"], i["chat"]), (True, False))

    def test_context_length_from_every_engine(self):
        for engine, args in (("vllm", {"max-model-len": 131072}), ("sglang", {"context-length": 262144}),
                             ("llamacpp", {"ctx-size": 32768, "model-file": "a.gguf"})):
            (self.reg / "x.json").write_text(json.dumps({"id": "x", "served_name": "x", "port": 18000, "engine": engine, "args": args}))
            [i] = json.loads(self.run_cli("instances", "--json")[1])
            self.assertEqual(i["context"], list(v for k, v in args.items() if k != "model-file")[0], engine)

    def ollama(self):
        from tests.test_ollama import FakeOllama
        from core import ollama
        fake = FakeOllama()
        self.addCleanup(fake.server_close)
        self.addCleanup(fake.shutdown)
        self.env.ollama = ollama.Ollama(f"http://127.0.0.1:{fake.server_address[1]}")
        return fake

    def test_running_an_ollama_model_makes_it_current(self):
        self.ollama()
        rc, out = self.run_cli("ollama", "run", "qwen3:1.7b", "--json")
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.current.read_text().strip(), "qwen3:1.7b")

    def test_an_ollama_name_without_a_tag_is_its_latest(self):
        # From Codex's review: Ollama serves "qwen3" as "qwen3:latest"; the router matches exactly
        self.ollama()
        self.run_cli("ollama", "run", "qwen3", "--json")
        self.assertEqual(self.current.read_text().strip(), "qwen3:latest")

    def test_concurrent_choices_each_write_whole(self):
        # From Codex's review: one shared temporary file let one writer commit another's choice
        # another writer's temporary file in the way: ours must be our own
        taken = self.current.with_name(".current.tmp")
        taken.mkdir(parents=True)
        cli._set_current(self.env, "a")
        self.assertEqual(self.current.read_text(), "a\n")
        self.assertEqual(sorted(f.name for f in self.current.parent.iterdir() if f.name.startswith(".current")),
                         [".current.tmp"])

    def test_loaded_ollama_models_are_instances(self):
        self.ollama()
        rc, out = self.run_cli("instances", "--json")
        [i] = json.loads(out)
        self.assertEqual((i["id"], i["served_name"], i["engine"], i["port"], i["ready"], i["chat"], i["context"]),
                         ("ollama:qwen3:1.7b", "qwen3:1.7b", "ollama", 11434, True, True, 4096))

    def test_ollama_run_stop_and_library(self):
        fake = self.ollama()
        rc, out = self.run_cli("ollama", "models", "--json")
        self.assertEqual([m["name"] for m in json.loads(out)], ["qwen3:1.7b"])
        self.assertEqual(self.run_cli("ollama", "run", "qwen3:1.7b")[0], 0)
        self.assertEqual(self.run_cli("stop", "ollama:qwen3:1.7b")[0], 0)
        self.assertEqual(fake.posts, [("/api/generate", {"model": "qwen3:1.7b", "keep_alive": -1}),
                                      ("/api/generate", {"model": "qwen3:1.7b", "keep_alive": 0})])
        self.assertEqual(self.helper_calls, [])       # Ollama is its own service: no helper
        rc, out = self.run_cli("ollama", "pull", "qwen3:4b")
        self.assertEqual(json.loads(out.splitlines()[-1]), {"done": True})
        self.assertNotEqual(self.run_cli("ollama", "run", "../x")[0], 0)

    def test_stopping_an_ollama_model_when_ollama_is_down(self):
        rc, out = self.run_cli("stop", "ollama:qwen3:1.7b", "--json")
        self.assertEqual(rc, 1)
        self.assertIn("error", json.loads(out))

    def test_ollama_in_engines(self):
        self.ollama()
        rows = {e["engine"]: e for e in json.loads(self.run_cli("engines", "--json")[1])}
        self.assertEqual((rows["ollama"]["configured"], rows["ollama"]["tag"]), (True, "0.34.4"))

    def test_agent_options_still_parse(self):
        # an agent's own arguments must not swallow ours
        a = cli.parse(["agent", "connect", "opencode", "--json"])
        self.assertEqual((a.action, a.json), ("connect", True))
        a = cli.parse(["agent-exec", "copilot", "-p", "hi", "--json"])
        self.assertEqual(a.rest, ["-p", "hi", "--json"])

    def test_agent_exec_starts_an_env_agent_with_its_variables(self):
        (self.reg / "qwen.json").write_text(json.dumps(
            {"id": "qwen", "served_name": "qwen3.8-27b", "port": 18000, "engine": "vllm", "args": {"max-model-len": 131072}}))
        ran = []
        self.env.execvpe = lambda file, argv, env: ran.append((file, argv, env))
        rc, _ = self.run_cli("agent-exec", "copilot", "-p", "hi")
        self.assertNotEqual(rc, 0)                     # not connected yet
        self.run_cli("agent", "connect", "copilot")
        self.run_cli("agent-exec", "copilot", "-p", "hi")
        [(file, argv, env)] = ran
        self.assertEqual((file, argv), ("copilot", ["copilot", "-p", "hi"]))
        self.assertEqual((env["COPILOT_MODEL"], env["COPILOT_OFFLINE"]), ("local", "true"))
        self.assertIn("PATH", env)                    # the rest of the environment stays

    def web(self, agent, answering):
        ran, execs, probes = [], [], []
        self.env.run = lambda cmd, env: ran.append(cmd) or 0
        self.env.execvpe = lambda file, argv, env: execs.append(argv)
        # a page that answers is Hermes's unless the test says otherwise
        self.env.page = lambda url: (probes.append(url) or self.page_text) if answering(len(ran)) else None
        self.page_text = "<title>Hermes Agent - Dashboard</title>"
        self.env.web_poll = 0
        rc, out = self.run_cli("agent-web", agent)
        return rc, out, ran, execs

    def test_hermes_web_starts_its_dashboard_once_and_opens_it(self):
        rc, _, ran, execs = self.web("hermes", lambda started: started > 0)
        self.assertEqual(rc, 0)
        [cmd] = ran
        self.assertEqual(cmd[:4], ["systemd-run", "--user", "--collect", "--unit=raytone-hermes-dashboard"])
        self.assertEqual(cmd[-7:], ["dashboard", "--no-open", "--skip-build", "--host", "127.0.0.1", "--port", "9119"])
        self.assertEqual(execs, [["omarchy-launch-webapp", "http://127.0.0.1:9119/"]])
        # already answering: nothing more is started
        rc, _, ran, execs = self.web("hermes", lambda started: True)
        self.assertEqual((rc, ran), (0, []))
        self.assertEqual(execs, [["omarchy-launch-webapp", "http://127.0.0.1:9119/"]])

    def test_hermes_web_that_never_answers_says_so(self):
        rc, _, ran, execs = self.web("hermes", lambda started: False)
        self.assertNotEqual(rc, 0)
        self.assertEqual(execs, [])

    def test_hermes_web_never_opens_another_service_on_its_port(self):
        # From Codex's review: something else answering on 9119 is not Hermes's dashboard
        ran, execs = [], []
        self.env.run = lambda cmd, env: ran.append(cmd) or 0
        self.env.execvpe = lambda file, argv, env: execs.append(argv)
        self.env.page = lambda url: "<title>Grafana</title>"
        rc, _ = self.run_cli("agent-web", "hermes")
        self.assertNotEqual(rc, 0)
        self.assertEqual((ran, execs), ([], []))

    def test_openclaw_web_is_omarchys_launcher(self):
        # it starts the gateway if needed and opens the Control UI with a one-time sign-in
        rc, _, ran, execs = self.web("openclaw", lambda started: False)
        self.assertEqual((ran, execs), ([], [["omarchy-launch-openclaw"]]))

    @patch("core.workspace.NODE_UNIT", pathlib.Path("/nonexistent/raytone-test-node"))
    def test_externally_managed_codesphere_opens_without_starting_k3s(self):
        # it is already serving on this machine: nothing is started, the URL is just opened
        rc, _, ran, execs = self.web("codesphere", lambda started: True)
        self.assertEqual(rc, 0)
        self.assertEqual(ran, [])
        self.assertEqual(execs, [["omarchy-launch-webapp", "https://raytone.lan"]])

    @patch("core.workspace.NODE_UNIT", pathlib.Path("/nonexistent/raytone-test-node"))
    def test_codesphere_web_that_does_not_answer_says_so_and_opens_it_anyway(self):
        """The probe says what it can and does not decide. It asks anonymously over Python's trust
        store and counts only a 200, so a private CA the browser accepts, a login, or a 204 all look
        like silence -- refusing on that would keep a working workspace shut. The clock is named
        because it falls back to 1970 here on a cold power loss and the browser's certificate error
        does not say so."""
        err, ran, execs = io.StringIO(), [], []
        self.env.run = lambda cmd, env: ran.append(cmd) or 0
        self.env.execvpe = lambda file, argv, env: execs.append(argv)
        self.env.page = lambda url: None
        with redirect_stderr(err):
            rc, _ = self.run_cli("agent-web", "codesphere")
        self.assertEqual(rc, 0)
        self.assertEqual(ran, [])                     # still starts no service of ours
        self.assertEqual(execs, [["omarchy-launch-webapp", "https://raytone.lan"]])
        self.assertIn("raytone.lan", err.getvalue())
        self.assertIn("clock", err.getvalue())
        self.assertIn("timedatectl", err.getvalue())

    def test_an_agent_without_a_web_ui(self):
        rc, _, ran, execs = self.web("crush", lambda started: False)
        self.assertNotEqual(rc, 0)
        self.assertEqual((ran, execs), ([], []))

    def test_stop_goes_through_the_helper(self):
        self.run_cli("stop", "qwen")
        self.assertEqual(self.helper_calls, [(["stop", "qwen"], None)])

    def test_agent_connect_points_at_local_whatever_runs(self):
        # no model running: the agent is still connected to the fixed name
        rc, out = self.run_cli("agent", "connect", "opencode", "--json")
        self.assertEqual(rc, 0, out)
        cfg = json.loads((self.env.home / ".config/opencode/opencode.json").read_text())
        self.assertEqual(cfg["model"], "raytone/local")
        rc, _ = self.run_cli("agent", "revert", "opencode")
        self.assertFalse((self.env.home / ".config/opencode/opencode.json").exists())

    def test_elevation_is_pkexec_unless_told_otherwise(self):
        self.assertEqual(cli.elevate_argv({}), ["pkexec", cli.HELPER])
        self.assertEqual(cli.elevate_argv({"RAYTONE_MODELS_ELEVATE": "sudo"}), ["sudo", "-n", cli.HELPER])
        with self.assertRaises(SystemExit):
            cli.elevate_argv({"RAYTONE_MODELS_ELEVATE": "sh -c"})

    def signed_recipe(self, **component):
        import shutil, subprocess
        from tests.test_recipes import recipe
        if not shutil.which("ssh-keygen"):
            self.skipTest("no ssh-keygen")
        t = pathlib.Path(self.tmp.name)
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(t / "k")], check=True)
        pub = (t / "k.pub").read_text().split()
        (t / "allowed").write_text(f"recipes@raytone.ai {pub[0]} {pub[1]}\n")
        d = t / "recipes"
        d.mkdir()
        c = recipe()["components"][0]
        data = recipe(components=[{**c, "image": f"vllm/vllm-openai@{DIGEST}", **component}])
        (d / "qwen38-27b-coder.json").write_text(json.dumps(data))
        subprocess.run(["ssh-keygen", "-q", "-Y", "sign", "-f", str(t / "k"), "-n", "raytone-recipe",
                        str(d / "qwen38-27b-coder.json")], check=True, capture_output=True)
        (d / "tampered.json").write_text(json.dumps({**data, "id": "tampered"}))
        self.env.recipe_dirs = [d]
        self.env.allowed_signers = t / "allowed"

    def test_a_model_downloaded_in_part_for_a_recipe_is_ready(self):
        # seen on the Thor: MiniMax H3 holds about 500 GB of variants and the recipe takes 88 GB of
        # them, so against the whole manifest it read "incomplete 19%" while the recipe was ready
        root = self.hf / "hub" / "models--RadixArk--Qwen3.8-27B-NVFP4-BF16-LMHead"
        (root / "trees" / f"{SHA}.json").write_text(json.dumps({"files": {
            "config.json": {"size": 2}, "m.safetensors": {"size": 1}, "other-variant.safetensors": {"size": 10**9}}}))
        self.signed_recipe(model={"repo": "RadixArk/Qwen3.8-27B-NVFP4-BF16-LMHead", "revision": SHA,
                                  "include": ["config.json", "m.safetensors"]})
        [m] = json.loads(self.run_cli("models", "--json")[1])
        self.assertFalse(m["complete"])
        self.assertEqual(m["download"], {"state": "done", "include": ["config.json", "m.safetensors"],
                                         "recipe": "qwen38-27b-coder"})

    def test_a_failed_download_does_not_hide_a_recipes_files(self):
        # From Codex's review: an old failed or cancelled download of the whole repo must not win
        root = self.hf / "hub" / "models--RadixArk--Qwen3.8-27B-NVFP4-BF16-LMHead"
        (root / "trees" / f"{SHA}.json").write_text(json.dumps({"files": {
            "config.json": {"size": 2}, "m.safetensors": {"size": 1}, "other-variant.safetensors": {"size": 10**9}}}))
        self.signed_recipe(model={"repo": "RadixArk/Qwen3.8-27B-NVFP4-BF16-LMHead", "revision": SHA,
                                  "include": ["config.json", "m.safetensors"]})
        self.env.downloads_dir = pathlib.Path(self.tmp.name) / "downloads"
        self.env.downloads_dir.mkdir()
        (self.env.downloads_dir / "x.json").write_text(json.dumps({
            "id": "x", "repo": "RadixArk/Qwen3.8-27B-NVFP4-BF16-LMHead", "revision": SHA, "include": [],
            "files": [{"path": "other-variant.safetensors", "size": 10**9}], "expected": 10**9, "pid": 1,
            "state": "cancelled"}))
        [m] = json.loads(self.run_cli("models", "--json")[1])
        self.assertEqual(m["download"].get("recipe"), "qwen38-27b-coder")

    def test_recipes_json_lists_signed_recipes_with_their_state(self):
        self.signed_recipe()
        rc, out = self.run_cli("recipes", "--json")
        self.assertEqual(rc, 0, out)
        got = json.loads(out)
        [r] = got["recipes"]
        self.assertEqual((r["id"], r["state"], r["running"]), ("qwen38-27b-coder", "ready", False))
        self.assertEqual([b["file"].rsplit("/", 1)[-1] for b in got["refused"]], ["tampered.json"])

    def test_recipe_apply_starts_each_component_through_the_helper(self):
        self.signed_recipe()
        rc, out = self.run_cli("recipe", "apply", "qwen38-27b-coder", "--json")
        self.assertEqual(rc, 0, out)
        [(args, stdin)] = self.helper_calls
        self.assertEqual(args, ["start"])
        s = json.loads(stdin)
        self.assertEqual((s["id"], s["served_name"], s["port"]), ("qwen3-8-27b", "qwen3.8-27b", 18000))
        self.assertEqual(s["args"]["max-model-len"], 262144)
        self.assertEqual(self.current.read_text().strip(), "qwen3.8-27b")

    def register(self, served_name, **over):
        from tests.test_recipes import recipe
        c = recipe()["components"][0]
        d = {"id": "qwen3-8-27b", "served_name": served_name, "engine": "vllm", "port": 18000,
             "image": f"vllm/vllm-openai@{DIGEST}", "model": f"models--RadixArk--Qwen3.8-27B-NVFP4-BF16-LMHead/snapshots/{SHA}",
             "args": c["args"], "env": {}}
        d.update(over)
        (self.reg / f"{d['id']}.json").write_text(json.dumps(d))

    def test_a_recipe_runs_only_when_its_exact_spec_runs(self):
        # From Codex's review: the name alone said "running" for any instance serving it
        self.signed_recipe()
        self.register("qwen3.8-27b")
        [r] = json.loads(self.run_cli("recipes", "--json")[1])["recipes"]
        self.assertTrue(r["running"])
        self.register("qwen3.8-27b", args={"gpu-memory-utilization": 0.3})
        [r] = json.loads(self.run_cli("recipes", "--json")[1])["recipes"]
        self.assertFalse(r["running"])
        self.assertEqual(r["conflicts"], ["qwen3.8-27b"])

    def test_apply_refuses_to_replace_an_unrelated_instance(self):
        # "qwen3-8-27b" is the instance id of served name "qwen3.8-27b" and of "qwen3-8-27b" (Codex)
        self.signed_recipe()
        self.register("qwen3-8-27b", id="qwen3-8-27b")
        rc, _ = self.run_cli("recipe", "apply", "qwen38-27b-coder")
        self.assertNotEqual(rc, 0)
        self.assertEqual(self.helper_calls, [])

    def test_apply_may_restart_its_own_component(self):
        self.signed_recipe()
        self.register("qwen3.8-27b", args={"gpu-memory-utilization": 0.3})
        rc, _ = self.run_cli("recipe", "apply", "qwen38-27b-coder")
        self.assertEqual(rc, 0)
        self.assertEqual(self.helper_calls[0][0], ["start"])

    def test_recipe_stop_leaves_other_instances_alone(self):
        self.signed_recipe()
        self.register("qwen3.8-27b", id="someone-else", args={"gpu-memory-utilization": 0.3})
        self.run_cli("recipe", "stop", "qwen38-27b-coder")
        self.assertEqual(self.helper_calls, [])

    def test_recipe_stop_stops_its_instances(self):
        self.signed_recipe()
        self.register("qwen3.8-27b")
        self.run_cli("recipe", "stop", "qwen38-27b-coder")
        self.assertEqual(self.helper_calls, [(["stop", "qwen3-8-27b"], None)])

    def test_an_unknown_or_unsigned_recipe_is_refused(self):
        self.signed_recipe()
        for rid in ("nothing", "tampered"):
            rc, _ = self.run_cli("recipe", "apply", rid)
            self.assertNotEqual(rc, 0)
        self.assertEqual(self.helper_calls, [])

    def test_recipe_fetch_downloads_into_the_store(self):
        self.signed_recipe()
        ran = []
        self.env.run = lambda argv, env: ran.append((argv, env["HF_HOME"], env["HF_ENDPOINT"])) or 0
        rc, _ = self.run_cli("recipe", "fetch", "qwen38-27b-coder")
        self.assertEqual(rc, 0)
        [(argv, hf_home, endpoint)] = ran
        self.assertEqual(endpoint, self.env.hf_endpoint)
        self.assertEqual(argv[:3], ["hf", "download", "RadixArk/Qwen3.8-27B-NVFP4-BF16-LMHead"])
        self.assertEqual(hf_home, str(self.hf))

    def hub(self):
        from tests.test_hf import FakeHub
        self.fake = FakeHub()
        self.addCleanup(self.fake.server_close)
        self.addCleanup(self.fake.shutdown)
        self.env.hf_endpoint = f"http://127.0.0.1:{self.fake.server_address[1]}"
        self.spawned = []

        class P:
            pid = 777
        self.env.spawn = lambda argv, env, log: self.spawned.append((argv, env)) or P()
        self.env.downloads_dir = pathlib.Path(self.tmp.name) / "downloads"
        self.env.config_dir = pathlib.Path(self.tmp.name) / "config"

    def test_hub_search_and_files(self):
        self.hub()
        rc, out = self.run_cli("hub", "search", "qwen3.8", "--json")
        self.assertEqual([r["id"] for r in json.loads(out)], ["unsloth/Qwen3.8-27B-GGUF", "meta/secret"])
        rc, out = self.run_cli("hub", "files", "unsloth/Qwen3.8-27B-GGUF", "--json")
        d = json.loads(out)
        self.assertEqual(d["revision"], "a" * 40)
        self.assertEqual([v["name"] for v in d["variants"]], ["Q4_K_M", "Q8_0"])

    def test_download_uses_the_source_that_resolved_the_commit(self):
        from tests.test_hf import FakeHub
        self.hub()
        self.fake.failure = ("/api/models", 429)
        other = FakeHub()
        self.addCleanup(other.server_close)
        self.addCleanup(other.shutdown)
        official = f"http://127.0.0.1:{other.server_address[1]}"
        with patch.multiple(cli.hf, DEFAULT_ENDPOINT=self.env.hf_endpoint, OFFICIAL_ENDPOINT=official):
            rc, out = self.run_cli("download", "big/GGUF", "--json")
        self.assertEqual(rc, 0, out)
        [(argv, env)] = self.spawned
        self.assertEqual(env["HF_ENDPOINT"], official)
        self.assertEqual(argv[argv.index("--revision") + 1], "a" * 40)
        self.assertEqual(len(self.fake.seen), 1)

    def test_download_a_variant_pins_the_commit(self):
        self.hub()
        rc, out = self.run_cli("download", "unsloth/Qwen3.8-27B-GGUF", "--variant", "Q4_K_M", "--json")
        self.assertEqual(rc, 0, out)
        [(argv, env)] = self.spawned
        self.assertEqual(env["HF_ENDPOINT"], self.env.hf_endpoint)
        self.assertEqual(argv, ["hf", "download", "unsloth/Qwen3.8-27B-GGUF", "--revision", "a" * 40,
                                "--include", "Qwen3.8-27B-Q4_K_M.gguf", "--include", "mmproj-F16.gguf"])
        rc, out = self.run_cli("downloads", "--json")
        [row] = json.loads(out)
        self.assertEqual((row["repo"], row["expected"]), ("unsloth/Qwen3.8-27B-GGUF", 16_900))

    def test_a_finished_variant_download_makes_the_model_ready(self):
        # a partial download is incomplete against the revision's full manifest, but complete for
        # what was asked (the Q4_K_M variant): models --json says so (seen on the Thor)
        self.hub()
        self.run_cli("download", "unsloth/Qwen3.8-27B-GGUF", "--variant", "Q4_K_M")
        root = put(self.hf / "hub", "unsloth/Qwen3.8-27B-GGUF", "a" * 40,
                   {"Qwen3.8-27B-Q4_K_M.gguf": b"q" * 16_000, "mmproj-F16.gguf": b"p" * 900})
        (root / "trees").mkdir()
        (root / "trees" / f"{'a' * 40}.json").write_text(json.dumps({"files": {
            "Qwen3.8-27B-Q4_K_M.gguf": {"size": 16_000}, "mmproj-F16.gguf": {"size": 900}, "big-Q8_0.gguf": {"size": 10**9}}}))
        self.env.spawn = None
        m = [x for x in json.loads(self.run_cli("models", "--json")[1]) if x["repo"] == "unsloth/Qwen3.8-27B-GGUF"][0]
        self.assertEqual(m["download"]["state"], "done")
        self.assertEqual(m["download"]["include"], ["Qwen3.8-27B-Q4_K_M.gguf", "mmproj-F16.gguf"])

    def test_an_unknown_variant_is_refused(self):
        self.hub()
        rc, _ = self.run_cli("download", "unsloth/Qwen3.8-27B-GGUF", "--variant", "Q2_K")
        self.assertNotEqual(rc, 0)
        self.assertEqual(self.spawned, [])

    def test_the_token_is_read_from_stdin_and_kept_private(self):
        self.hub()
        import sys, io, stat as st
        old = sys.stdin
        sys.stdin = io.StringIO("hf_secret\n")
        try:
            rc, out = self.run_cli("hf-token", "set")
        finally:
            sys.stdin = old
        tok = self.env.config_dir / "hf-token"
        self.assertEqual(tok.read_text().strip(), "hf_secret")
        self.assertEqual(st.S_IMODE(tok.stat().st_mode), 0o600)
        self.assertNotIn("hf_secret", out)
        self.run_cli("download", "unsloth/Qwen3.8-27B-GGUF", "--variant", "Q4_K_M")
        self.assertEqual(self.spawned[-1][1]["HF_TOKEN"], "hf_secret")
        self.assertIn("Bearer hf_secret", [a for _, a in self.fake.seen if a])
        self.run_cli("hf-token", "clear")
        self.assertFalse(tok.exists())

    def test_delete_refuses_a_model_in_use(self):
        self.hub()
        (self.reg / "q.json").write_text(json.dumps({"id": "q", "served_name": "q", "port": 18000,
            "model": f"models--RadixArk--Qwen3.8-27B-NVFP4-BF16-LMHead/snapshots/{SHA}"}))
        ran = []
        self.env.run = lambda argv, env: ran.append(argv) or 0
        rc, _ = self.run_cli("delete", "RadixArk/Qwen3.8-27B-NVFP4-BF16-LMHead")
        self.assertNotEqual(rc, 0)
        (self.reg / "q.json").unlink()
        rc, _ = self.run_cli("delete", "RadixArk/Qwen3.8-27B-NVFP4-BF16-LMHead")
        self.assertEqual(rc, 0)
        self.assertEqual(ran, [["hf", "cache", "rm", "model/RadixArk/Qwen3.8-27B-NVFP4-BF16-LMHead", "-y"]])

    def test_delete_one_revision(self):
        # From Codex's review: the app confirms one revision, so only that revision goes
        self.hub()
        other = "c" * 40
        (self.reg / "q.json").write_text(json.dumps({"id": "q", "served_name": "q", "port": 18000,
            "model": f"models--RadixArk--Qwen3.8-27B-NVFP4-BF16-LMHead/snapshots/{other}"}))
        ran = []
        self.env.run = lambda argv, env: ran.append(argv) or 0
        rc, _ = self.run_cli("delete", f"RadixArk/Qwen3.8-27B-NVFP4-BF16-LMHead@{SHA}")
        self.assertEqual(rc, 0)           # another revision is in use, not this one
        self.assertEqual(ran, [["hf", "cache", "rm", SHA, "-y"]])
        rc, _ = self.run_cli("delete", f"RadixArk/Qwen3.8-27B-NVFP4-BF16-LMHead@{other}")
        self.assertNotEqual(rc, 0)
        rc, _ = self.run_cli("delete", "RadixArk/Qwen3.8-27B-NVFP4-BF16-LMHead@main")
        self.assertNotEqual(rc, 0)        # a revision is a full commit

    def test_delete_by_revision_stays_in_its_repo(self):
        # From Codex's re-review: hf cache rm SHA finds the SHA anywhere in the cache, so
        # `delete A@<B's commit>` must not get past the in-use check on A and delete B
        self.hub()
        b = "d" * 40
        (self.reg / "b.json").write_text(json.dumps({"id": "b", "served_name": "b", "port": 18000,
            "model": f"models--nvidia--B/snapshots/{b}"}))
        ran = []
        self.env.run = lambda argv, env: ran.append(argv) or 0
        rc, _ = self.run_cli("delete", f"RadixArk/Qwen3.8-27B-NVFP4-BF16-LMHead@{b}")
        self.assertNotEqual(rc, 0)
        self.assertEqual(ran, [])

    @patch.object(cli.media, "music_status", return_value={"ready": True})
    @patch.object(cli.media, "video_queue", return_value={"running": 1, "waiting": 2})
    def test_stats_media_is_opt_in(self, video, music):
        for i, engine in enumerate(("comfyui", "acestep")):
            (self.reg / f"{i}.json").write_text(json.dumps({"id": str(i), "port": 18001 + i,
                                                           "engine": engine, "served_name": engine}))
        self.env.meminfo = lambda: {}
        self.env.counters = lambda url: self.fail("queried tokens for media")
        self.run_cli("stats", "--json")
        video.assert_not_called()
        music.assert_not_called()
        rows = json.loads(self.run_cli("stats", "--media", "--json")[1])["instances"]
        self.assertEqual([r["media"] for r in rows], [video.return_value, music.return_value])
        video.assert_called_once_with(18001)
        music.assert_called_once_with(18002, "acestep")

    @patch.object(cli.media, "music")
    def test_music_button_targets_selected_instance_and_discards_audio(self, music):
        (self.reg / "ace.json").write_text(json.dumps({"port": 18002, "engine": "acestep", "served_name": "ace"}))
        with patch.object(cli.activity, "acquire", return_value=io.BytesIO()):
            self.assertEqual(self.run_cli("music", "--model", "ace", "--test"), (0, ""))
        port, name, request, sink = music.call_args.args
        self.assertEqual((port, name, request["duration"], sink.name), (18002, "ace", 2, os.devnull))

    def test_stats_gpu_is_opt_in(self):
        (self.reg / "video.json").write_text(json.dumps({"engine": "comfyui", "port": 18001}))
        self.env.meminfo = lambda: {"total": 100, "available": 40}
        self.env.counters = lambda url: self.fail("queried a video engine")
        self.env.gpu = lambda: self.fail("queried GPU in background")
        self.assertNotIn("gpu", json.loads(self.run_cli("stats", "--json")[1]))
        self.env.gpu = lambda: {"busy": 96, "watts": 31}
        d = json.loads(self.run_cli("stats", "--json", "--gpu")[1])
        self.assertEqual(d["gpu"], {"busy": 96, "watts": 31})
        self.assertIsNone(d["instances"][0]["counters"])

    def test_stats_json(self):
        (self.reg / "q.json").write_text(json.dumps({"id": "q", "served_name": "qwen3.8-27b", "port": 18000}))
        self.env.counters = lambda url: {"generation_tokens": 10.0} if ":18000/" in url else None
        self.env.meminfo = lambda: {"total": 100, "available": 40}
        rc, out = self.run_cli("stats", "--json")
        d = json.loads(out)
        self.assertEqual(d["memory"], {"total": 100, "available": 40})
        self.assertEqual(d["instances"], [{"id": "q", "served_name": "qwen3.8-27b", "counters": {"generation_tokens": 10.0}}])
        self.assertIn("time", d)

    def test_engines_json(self):
        rc, out = self.run_cli("engines", "--json")
        e = {x["engine"]: x for x in json.loads(out)}
        self.assertEqual(e["vllm"]["image"], f"vllm/vllm-openai@{DIGEST}")
        self.assertTrue(e["vllm"]["configured"])

    def test_agents_json_lists_the_catalog(self):
        rc, out = self.run_cli("agents", "--json")
        ids = [a["id"] for a in json.loads(out)]
        self.assertIn("opencode", ids)
        self.assertIn("gemini", ids)

    def test_agents_json_says_which_are_connected(self):
        (self.reg / "qwen.json").write_text(json.dumps(
            {"id": "qwen", "served_name": "qwen3.8-27b", "port": 18000, "engine": "vllm", "args": {"max-model-len": 131072}}))
        self.run_cli("agent", "connect", "crush")
        rows = json.loads(self.run_cli("agents", "--json")[1])
        got = {a["id"]: a.get("connected") for a in rows}
        # gemini has no adapter, so there is nothing to ask -- but it still answers False rather
        # than going missing. Only the first grid on the Agents page reads this key, but the rows
        # it reads are chosen by a filter, so which rows those are is not fixed: the contract is
        # that every row carries a bool (see cmd for what a missing one did).
        self.assertEqual((got["crush"], got["opencode"], got["gemini"]), (True, False, False))
        self.assertEqual([a["id"] for a in rows if "connected" not in a], [])
        # isinstance, not truthiness: an int would pass a truthiness check and reach QML as a number
        self.assertEqual([a["id"] for a in rows if not isinstance(a["connected"], bool)], [])
        # and nothing without an adapter may claim to be connected -- the assertions above only
        # pin the shape, so a row wrongly set True would still satisfy them
        self.assertEqual([a["id"] for a in rows if not a["connectable"] and a["connected"]], [])


if __name__ == "__main__":
    unittest.main()
