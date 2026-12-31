"""AMD gfx1151 delivery gates: platform-bound argv, helper double gate, handoff window,
telemetry identity, catalog isolation and CLI selection. No Docker, GPU or model execution."""
import dataclasses
import fcntl
import io
import json
import os
import pathlib
import re
import shutil
import stat
import subprocess
import tempfile
import types
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

from core import cli, delivery, engines, helper, live, platform as platform_mod, recipes, spec
from core import ollama as ollama_mod
from tests.test_recipes import recipe as recipe_data
from tests.test_spec import DIGEST, GGUF, H3, SNAPSHOT, good, llamacpp
from tests.test_store import SHA, put

AMD_IMG = f"raytone/llamacpp-amd-gfx1151@{DIGEST}"
CPU_IMG = f"raytone/scene-cpu-amd64@{DIGEST}"
COMFY_IMG = f"raytone/comfyui-amd-gfx1151@{DIGEST}"
ACESTEP_IMG = f"raytone/acestep-amd-gfx1151@{DIGEST}"
ACESTEP = "models--AceStep--Ace-Step1.5/snapshots/" + "4" * 40
TASK_SHA = "0123456789abcdef" * 4     # the one admitted workflow digest a comfyui permit names


def amd_platform(render_node="/dev/dri/renderD128", **over):
    return platform_mod.Platform(platform_mod.PROFILE_AMD, "x86_64", vendor="amd", arch_id="gfx1151",
                                 pci_bdf="0000:66:00.0", render_node=str(render_node), driver="amdgpu", **over)


def amd_gpu_spec(**over):
    d = {"image": AMD_IMG, "memory_gib": 64}
    d.update(over)
    return llamacpp(**d)


def amd_cpu_spec(**over):
    return good(id="kokoro-82m", engine="kokoro", image=CPU_IMG, served_name="kokoro-82m", args={}, env={},
                model=SNAPSHOT, port=18010, **over)


def amd_comfy_spec(**over):
    d = {"id": "pi-h3", "engine": "comfyui", "image": COMFY_IMG, "model": H3, "served_name": "pi-h3",
         "port": 18010, "args": {}, "env": {}, "memory_gib": 50}
    d.update(over)
    return good(**d)


def amd_acestep_spec(**over):
    d = {"id": "ace-step1-5", "engine": "acestep", "image": ACESTEP_IMG, "model": ACESTEP,
         "served_name": "ace-step1.5", "port": 18012, "args": {}, "env": {}, "memory_gib": 16}
    d.update(over)
    return good(**d)


def root_lstat(is_dir=False, mode=0o644, uid=0, link=False):
    kind = stat.S_IFLNK if link else (stat.S_IFDIR if is_dir else stat.S_IFREG)
    return lambda p: os.stat_result((kind | mode, 0, 0, 0, uid, 0, 0, 0, 0, 0))


def root_fstat(mode=0o644, uid=0, kind=stat.S_IFREG):
    return lambda fd: os.stat_result((kind | mode, 0, 0, 0, uid, 0, 0, 0, 0, 0))


NVIDIA_VLLM_ARGV = [
    'docker', 'run', '--rm', '--name', 'raytone-qwen38-27b', '--user=961:961', '--group-add=983', '--group-add=987',
    '--pull=never', '--cap-drop=ALL', '--security-opt=no-new-privileges', '--device=nvidia.com/gpu=all', '--shm-size=16g',
    '--publish=127.0.0.1:18001:8000', '--volume=/srv/hf:/hf:ro',
    '--volume=/var/cache/raytone-models/qwen38-27b:/cache', '--env=HF_HOME=/hf',
    '--env=HF_MODULES_CACHE=/cache/huggingface/modules', '--env=HF_HUB_OFFLINE=1', '--env=HOME=/cache',
    '--env=USER=raytone-engine', '--env=LOGNAME=raytone-engine', '--env=XDG_CACHE_HOME=/cache',
    '--env=VLLM_CACHE_ROOT=/cache/vllm', '--env=TRITON_CACHE_DIR=/cache/triton',
    '--env=TORCHINDUCTOR_CACHE_DIR=/cache/inductor', '--label=org.raytone.models.id=qwen38-27b',
    f'vllm/vllm-openai@{DIGEST}', '/hf/hub/' + SNAPSHOT, '--served-model-name', 'qwen3.8-27b', '--host', '0.0.0.0',
    '--port', '8000', '--enable-auto-tool-choice', '--enable-prefix-caching', '--gpu-memory-utilization', '0.6',
    '--max-model-len', '131072', '--reasoning-parser', 'qwen3', '--tool-call-parser', 'qwen3_coder']
AMD_LLAMA_ARGV = [
    'docker', 'run', '--rm', '--name', 'raytone-qwen38-27b', '--user=961:961', '--group-add=987', '--pull=never',
    '--cap-drop=ALL', '--security-opt=no-new-privileges', '--device=/dev/kfd', '--device=/dev/dri/renderD128',
    '--shm-size=16g', '--publish=127.0.0.1:18001:8000', '--volume=/srv/hf:/hf:ro',
    '--volume=/var/cache/raytone-models/q:/cache', '--env=HF_HOME=/hf',
    '--env=HF_MODULES_CACHE=/cache/huggingface/modules', '--env=HF_HUB_OFFLINE=1', '--env=HOME=/cache',
    '--env=USER=raytone-engine', '--env=LOGNAME=raytone-engine', '--env=XDG_CACHE_HOME=/cache',
    '--env=VLLM_CACHE_ROOT=/cache/vllm', '--env=TRITON_CACHE_DIR=/cache/triton',
    '--env=TORCHINDUCTOR_CACHE_DIR=/cache/inductor', '--label=org.raytone.models.id=qwen38-27b',
    DIGEST, 'llama-server-guard', '-m', '/hf/hub/' + GGUF + '/Qwen3-0.6B-Q4_K_M.gguf', '--alias', 'qwen3-0.6b',
    '--host', '0.0.0.0', '--port', '8000', '--metrics', '--ctx-size', '32768', '--flash-attn', 'on', '--jinja',
    '--n-gpu-layers', '999']


class AmdArgvTests(unittest.TestCase):
    def test_full_argv_snapshots(self):
        # Omitting the platform and passing an NVIDIA platform both produce the historical argv,
        # byte for byte; the AMD platform changes only the device line.
        nv = platform_mod.Platform(platform_mod.PROFILE_NVIDIA, "aarch64", vendor="nvidia")
        s = spec.load(good())
        for plat in (None, nv):
            self.assertEqual(engines.docker_argv(s, store="/srv/hf", cache="/var/cache/raytone-models/qwen38-27b",
                                                 user=(961, 961), groups=(983, 987), platform=plat), NVIDIA_VLLM_ARGV)
        self.assertEqual(engines.docker_argv(spec.load(llamacpp(image=AMD_IMG)), store="/srv/hf",
                                             cache="/var/cache/raytone-models/q", user=(961, 961), groups=(987,),
                                             platform=amd_platform()), AMD_LLAMA_ARGV)
    def argv(self, s, plat=amd_platform(), groups=()):
        return engines.docker_argv(spec.load(s), store="/srv/hf", cache="/var/cache/raytone-models/x",
                                   user=(961, 961), groups=groups, platform=plat)

    def test_amd_gpu_gets_only_kfd_and_the_certified_render_node(self):
        a = self.argv(amd_gpu_spec())
        self.assertIn("--device=/dev/kfd", a)
        self.assertIn("--device=/dev/dri/renderD128", a)
        self.assertNotIn("--device=nvidia.com/gpu=all", a)
        self.assertNotIn("--device=/dev/dri", a)
        for bad in ("--privileged", "--network=host", "--ipc=host", "--pid=host"):
            self.assertNotIn(bad, a)
        for keep in ("--pull=never", "--cap-drop=ALL", "--security-opt=no-new-privileges", "--user=961:961",
                     "--publish=127.0.0.1:18001:8000", "--volume=/srv/hf:/hf:ro", "--env=HF_HUB_OFFLINE=1"):
            self.assertIn(keep, a)
        self.assertFalse(any("nvidia" in x.lower() or "cuda" in x.lower() for x in a))
        self.assertFalse(any("/opt/rocm" in x for x in a))

    def test_unsigned_render_node_comes_from_the_platform_not_a_guess(self):
        a = self.argv(amd_gpu_spec(), plat=amd_platform("/dev/dri/renderD129"))
        self.assertIn("--device=/dev/dri/renderD129", a)
        self.assertNotIn("--device=/dev/dri/renderD128", a)

    def test_omitting_the_platform_keeps_the_old_nvidia_argv(self):
        a = self.argv(amd_gpu_spec(), plat=None)
        self.assertIn("--device=nvidia.com/gpu=all", a)
        self.assertFalse(any(x.startswith("--device=/dev/kfd") for x in a))

    def test_cpu_engine_never_gets_a_device_on_amd(self):
        a = self.argv(amd_cpu_spec())
        self.assertIn("--cpus=4", a)
        self.assertFalse(any(x.startswith("--device") for x in a))

    def test_engine_without_amd_profile_is_refused_not_nvidia_defaulted(self):
        with self.assertRaises(ValueError):
            self.argv(good(image=f"vllm/vllm-openai@{DIGEST}"))

    def test_comfyui_amd_image_gets_the_amd_devices_and_its_own_entry(self):
        s = good(engine="comfyui", image="raytone/comfyui-amd-gfx1151@" + DIGEST, model=SNAPSHOT,
                 served_name="minimax-h3", args={}, env={})
        a = self.argv(s)
        self.assertIn("--device=/dev/kfd", a)
        self.assertIn("--device=/dev/dri/renderD128", a)
        self.assertNotIn("--device=nvidia.com/gpu=all", a)
        self.assertFalse(any("nvidia" in x.lower() or "cuda" in x.lower() for x in a))
        self.assertIn(DIGEST, a)
        self.assertNotIn(f"raytone/comfyui-amd-gfx1151@{DIGEST}", a)
        rest = a[a.index(DIGEST) + 1:]
        self.assertEqual(rest[:5], ["raytone-comfyui", "--models", "/hf/hub/" + SNAPSHOT, "--port", "8000"])
        # HSA_USE_SVM=0 travels in the image (Dockerfile ENV), not as a per-instance env
        self.assertFalse(any(x.startswith("--env=HSA_") for x in a))

    def test_acestep_amd_image_gets_the_amd_devices_and_its_own_entry(self):
        s = good(engine="acestep", image="raytone/acestep-amd-gfx1151@" + DIGEST, model=ACESTEP,
                 served_name="ace-step1.5", args={}, env={}, memory_gib=16)
        a = self.argv(s)
        self.assertIn("--device=/dev/kfd", a)
        self.assertIn("--device=/dev/dri/renderD128", a)
        self.assertNotIn("--device=nvidia.com/gpu=all", a)
        self.assertIn(DIGEST, a)
        self.assertNotIn(f"raytone/acestep-amd-gfx1151@{DIGEST}", a)
        # ace_server reads ACE_* env (no CLI args); the ROCm/HIP switch HSA_USE_SVM=0 is in the image
        for env in ("--env=ACE_PORT=8000", "--env=ACE_MODEL_ROOT=/hf/hub/" + ACESTEP, "--env=ACE_DEVICE=cuda:0"):
            self.assertIn(env, a)
        self.assertFalse(any(x.startswith("--env=HSA_") for x in a))
        rest = a[a.index(DIGEST) + 1:]
        self.assertEqual(rest, ["python3", "/app/ace_server.py"])

    def test_llamacpp_embedding_arguments_reach_the_server(self):
        """EmbeddingGemma-2 runs on the AMD llama.cpp image with --embedding (the embeddings
        endpoint only); pooling and normalisation are optional overrides of the model's own
        GGUF pooling_type=1 (mean) and llama-server's L2 default --embd-normalize 2."""
        a = self.argv(amd_gpu_spec(args={"model-file": "embeddinggemma-2-BF16.gguf", "ctx-size": 8192,
                                         "n-gpu-layers": 99, "embedding": True, "pooling": "mean",
                                         "embd-normalize": 2}))
        self.assertEqual(a[a.index("--metrics") + 1:],
                         ["--ctx-size", "8192", "--embd-normalize", "2", "--embedding", "--n-gpu-layers", "99",
                          "--pooling", "mean"])
        base = {"model-file": "embeddinggemma-2-BF16.gguf"}
        for norm in (-1, 0, 1, 2):
            self.assertEqual(spec.load(amd_gpu_spec(args={**base, "embd-normalize": norm})).args["embd-normalize"], norm)
        for why, bad in (("embedding off", {"embedding": False}), ("embedding text", {"embedding": "on"}),
                         ("unknown pooling", {"pooling": "avg"}), ("normalise too large", {"embd-normalize": 3}),
                         ("normalise flag", {"embd-normalize": True}), ("normalise negative", {"embd-normalize": -2})):
            with self.assertRaises(spec.SpecError, msg=why):
                spec.load(amd_gpu_spec(args={**base, **bad}))


class AmdPlatformExtraTests(unittest.TestCase):
    def test_inspect_image_reports_linux_amd64_or_refuses(self):
        class R:
            def __init__(self, rc, out="", err=""):
                self.returncode, self.stdout, self.stderr = rc, out, err
        calls = []
        out = "sha256:" + "a" * 64 + "\nlinux\namd64\n" + json.dumps(["PATH=/usr/bin", "NVIDIA_VISIBLE_DEVICES=all"])
        info = platform_mod.inspect_image("sha256:" + "a" * 64,
                                          runner=lambda argv, **kw: calls.append(argv) or R(0, out))
        self.assertEqual(info.image_id, "sha256:" + "a" * 64)
        self.assertEqual((info.os, info.architecture), ("linux", "amd64"))
        self.assertEqual(info.env, ("PATH=/usr/bin", "NVIDIA_VISIBLE_DEVICES=all"))
        self.assertEqual(platform_mod.forbidden_image_env(info.env), ["NVIDIA_VISIBLE_DEVICES"])
        self.assertEqual(platform_mod.forbidden_image_env(("HSA_OVERRIDE_GFX_VERSION=11.0.0", "HIP_VISIBLE_DEVICES=0")),
                         ["HIP_VISIBLE_DEVICES", "HSA_OVERRIDE_GFX_VERSION"])
        self.assertEqual(platform_mod.forbidden_image_env(("PATH=/usr/bin", "HSA_ENABLE_SDMA=0")), [])
        self.assertIn("image", calls[0]); self.assertIn("inspect", calls[0])
        null_env = platform_mod.inspect_image("x", runner=lambda a, **k: R(0, "sha256:" + "a" * 64 + "\nlinux\namd64\nnull\n"))
        self.assertEqual(null_env.env, ())
        with self.assertRaisesRegex(platform_mod.PlatformError, "No such image"):
            platform_mod.inspect_image("x", runner=lambda a, **k: R(1, "", "Error: No such image: x"))
        with self.assertRaises(platform_mod.PlatformError):
            platform_mod.inspect_image("x", runner=lambda a, **k: R(0, "garbage"))
        with self.assertRaisesRegex(platform_mod.PlatformError, "env output"):
            platform_mod.inspect_image("x", runner=lambda a, **k: R(0, "sha256:" + "a" * 64 + "\nlinux\namd64\n{bad\n"))
        def boom(a, **k):
            raise FileNotFoundError("docker")
        with self.assertRaisesRegex(platform_mod.PlatformError, "cannot inspect"):
            platform_mod.inspect_image("x", runner=boom)

    def test_image_compatible_compares_linux_and_host_arch(self):
        amd = amd_platform()
        self.assertTrue(platform_mod.image_compatible(amd, platform_mod.ImageInfo("i", "linux", "amd64")))
        self.assertFalse(platform_mod.image_compatible(amd, platform_mod.ImageInfo("i", "linux", "arm64")))
        self.assertFalse(platform_mod.image_compatible(amd, platform_mod.ImageInfo("i", "windows", "amd64")))

    def test_amd_disabled_refuses_even_cpu_engines(self):
        cpu = types.SimpleNamespace(engine="kokoro")
        img = platform_mod.ImageInfo("sha256:" + "a" * 64, "linux", "amd64")
        with self.assertRaisesRegex(platform_mod.PlatformError, "disabled"):
            platform_mod.authorize(cpu, platform=amd_platform(), policy=platform_mod.Policy(False), image_info=img)
        platform_mod.authorize(cpu, platform=amd_platform(), policy=platform_mod.Policy(True), image_info=img)

    def test_cpu_engine_on_amd_wrong_arch_refused(self):
        cpu = types.SimpleNamespace(engine="kokoro")
        with self.assertRaisesRegex(platform_mod.PlatformError, "linux/amd64"):
            platform_mod.authorize(cpu, platform=amd_platform(), policy=platform_mod.Policy(True),
                                   image_info=platform_mod.ImageInfo("sha256:" + "a" * 64, "linux", "arm64"))


class AmdHelperTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = pathlib.Path(self.tmp.name)
        self.store, self.run, self.cache = t / "hf", t / "run", t / "cache"
        (self.store / "hub" / GGUF).mkdir(parents=True)
        (self.store / "hub" / SNAPSHOT).mkdir(parents=True)
        (self.store / "hub" / H3).mkdir(parents=True)
        (self.store / "hub" / ACESTEP).mkdir(parents=True)
        self.kfd = t / "kfd"; self.kfd.write_text(""); os.chmod(self.kfd, 0o666)
        self.render = t / "renderD128"; self.render.write_text(""); os.chmod(self.render, 0o666)
        self.plat = amd_platform(self.render)
        self.images = {"raytone/llamacpp-amd-gfx1151": AMD_IMG, "raytone/scene-cpu-amd64": CPU_IMG,
                       "raytone/comfyui-amd-gfx1151": COMFY_IMG, "raytone/acestep-amd-gfx1151": ACESTEP_IMG}
        self.entries = {
            "raytone/llamacpp-amd-gfx1151": {"image": AMD_IMG, "platform": "amd-gfx1151", "cpu_arch": "x86_64"},
            "raytone/scene-cpu-amd64": {"image": CPU_IMG, "platform": "amd-gfx1151", "cpu_arch": "amd64"},
            "raytone/comfyui-amd-gfx1151": {"image": COMFY_IMG, "platform": "amd-gfx1151", "cpu_arch": "x86_64"},
            "raytone/acestep-amd-gfx1151": {"image": ACESTEP_IMG, "platform": "amd-gfx1151", "cpu_arch": "x86_64"},
        }
        self.calls = []
        self.chowned = []
        self.user_platforms = []
        self.watchers = []
        self.retries = []
        self.instance_used = 0
        self.gtt_total = 125 * (1 << 30)
        self.gtt_used = 36 * (1 << 30)
        self.mem_avail = 80 * (1 << 30)
        self.handoff = t / "gpu-handoff.json"
        self.proc = t / "proc"; self.proc.mkdir()
        self.containers = t / "containers"; self.containers.mkdir()
        # the supported Docker layout and daemon API, faked: containers registered by tests,
        # scopes under system.slice
        self.docker_layout = lambda: ("sock", "/system.slice/docker-")
        self.docker_config = t / "daemon.json"          # absent: an unconfigured daemon
        self.docker_containers = {}                     # cid -> {"name": instance id, "running": bool, "parent": str}
        self.lock = t / "gpu.lock"
        self.run_lock = t / "gpu-run.lock"
        self.inspect_result = platform_mod.ImageInfo(DIGEST, "linux", "amd64")
        self.inspect_calls = []
        # kfd and render are character devices with the given owner/mode (root-owned 0666 here)
        self.modes = {str(self.kfd): [stat.S_IFCHR | 0o666, 0, 0],
                      str(self.render): [stat.S_IFCHR | 0o666, 0, 0]}
        real_stat = os.stat

        def fake_stat(path, *a, **kw):
            entry = self.modes.get(str(path))
            if entry is not None:
                mode, uid, gid = entry
                return os.stat_result((mode, 0, 0, 0, uid, gid, 0, 0, 0, 0))
            return real_stat(path, *a, **kw)
        patcher = patch.object(platform_mod.os, "stat", side_effect=fake_stat)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.paths = dict(store=self.store, run_dir=self.run, cache=self.cache, systemctl=self.calls.append,
                          engine_user=self.engine_user, local_images=lambda: self.images,
                          local_entries=lambda: self.entries,
                          chown=lambda p, uid, gid: self.chowned.append((pathlib.Path(p).name, uid, gid)),
                          platform_probe=lambda: self.plat, policy_loader=self.policy,
                          inspect=self.inspect, handoff_path=self.handoff, lock_path=self.lock,
                          run_lock_path=self.run_lock, handoff_fstat=root_fstat(),
                          hostname="raytone-gmktec-evox3", now=1000,
                          proc_root=self.proc, kfd_node=self.kfd, run_wait=0,
                          usage=lambda plat: (self.gtt_total, self.gtt_used, self.mem_avail),
                          watcher_start=lambda iid, token: self.watchers.append((iid, token)),
                          stop_retry=lambda iid, token: self.retries.append((iid, token)),
                          docker_layout=self.docker_layout)

    def tearDown(self):
        while helper._RUN_LOCK_FDS:
            helper._RUN_LOCK_FDS.pop().close()
        self.tmp.cleanup()

    def engine_user(self, platform=None):
        self.user_platforms.append(platform)
        return (961, 961), ()

    def policy(self, enabled=True):
        return platform_mod.Policy(amd_enabled=enabled)

    def inspect(self, ref):
        self.inspect_calls.append(ref)
        if isinstance(self.inspect_result, Exception):
            raise self.inspect_result
        return self.inspect_result

    # the arguments of amd_gpu_spec() without model-file, as bounds a permit may name
    PERMIT_ARGS = {"ctx-size": 32768, "n-gpu-layers": 999, "flash-attn": "on", "jinja": True}
    # the S1 probe budgets of decision 3 (the fixture sizes above are not these)
    BUDGET = {"gpu_budget_gib": 2, "gtt_free_floor_gib": 32, "mem_free_floor_gib": 32, "deadline_s": 300}

    def write_handoff(self, **over):
        permit = {"schema": 2, "mode": "exclusive",
                  "host": "raytone-gmktec-evox3", "pci_bdf": "0000:66:00.0", "confirmed_by": "levin",
                  "decision_ref": "C:/TEMP/reviews/rm_amd_decision3.txt", "expires": 2000,
                  "profile_id": "qwen3-probe",
                  "profile": {"image": AMD_IMG, "snapshot": GGUF, "model_file": "Qwen3-0.6B-Q4_K_M.gguf",
                              "args": dict(self.PERMIT_ARGS), "memory_gib": 64, "max_tokens": 64,
                              **self.BUDGET},
                  "external_identities": []}
        for k, v in over.items():
            if k == "profile":
                permit["profile"] = {**permit["profile"], **v}
            else:
                permit[k] = v
        self.handoff.write_text(json.dumps(permit))

    def write_handoff3(self, **over):
        """A schema 3 permit: it names the engine, and the comfyui shape is the default here."""
        permit = {"schema": 3, "mode": "exclusive",
                  "host": "raytone-gmktec-evox3", "pci_bdf": "0000:66:00.0", "confirmed_by": "levin",
                  "decision_ref": "C:/TEMP/reviews/rm_amd_decision4.txt", "expires": 2000,
                  "profile_id": "pi-h3",
                  "profile": {"engine": "comfyui", "image": COMFY_IMG, "snapshot": H3, "model_file": None,
                              "args": {}, "memory_gib": 50, "max_tokens": None,
                              "task": {"workflow_sha256": TASK_SHA, "max_tasks": 1},
                              **self.BUDGET},
                  "external_identities": []}
        for k, v in over.items():
            if k == "profile":
                base = dict(permit["profile"])
                if v.get("engine", base["engine"]) != "comfyui":
                    base.pop("task", None)      # only a comfyui profile names a task
                permit["profile"] = {**base, **v}
            else:
                permit[k] = v
        self.handoff.write_text(json.dumps(permit))

    def schema4_profiles(self):
        """The two profiles of the schema 4 test catalog: a llamacpp probe and the comfyui pi-h3."""
        probe = {"engine": "llamacpp", "image": AMD_IMG, "snapshot": GGUF, "model_file": "Qwen3-0.6B-Q4_K_M.gguf",
                 "args": dict(self.PERMIT_ARGS), "memory_gib": 64, "max_tokens": 64, **self.BUDGET}
        comfy = {"engine": "comfyui", "image": COMFY_IMG, "snapshot": H3, "model_file": None, "args": {},
                 "memory_gib": 50, "max_tokens": None,
                 "task": {"workflow_sha256": TASK_SHA, "max_tasks": 1}, **self.BUDGET}
        return probe, comfy

    def write_handoff4(self, profiles=None, **over):
        """A schema 4 catalog permit, mode workstation by default; profiles: [(profile_id, profile)]."""
        if profiles is None:
            profiles = list(zip(("qwen3-probe", "pi-h3"), self.schema4_profiles()))
        permit = {"schema": 4, "mode": "workstation",
                  "host": "raytone-gmktec-evox3", "pci_bdf": "0000:66:00.0", "confirmed_by": "levin",
                  "decision_ref": "C:/TEMP/reviews/rm_amd_decision6.txt", "expires": 2000,
                  "profiles": [{"profile_id": pid, **prof} for pid, prof in profiles],
                  "external_identities": []}
        for k, v in over.items():
            permit[k] = v
        self.handoff.write_text(json.dumps(permit))

    def far_comfy(self, comfy):
        return {**comfy, "snapshot": SNAPSHOT}

    def shared_permit(self, identities):
        """identities: [(pid, exe)] of fake Strata processes created with uid=1000, starttime=1234."""
        self.write_handoff(mode="shared-probe", external_identities=[
            {"kind": "strata", "pid": pid, "starttime": 1234, "uid": 1000, "exe": exe} for pid, exe in identities])

    def docker_get(self, path, socket_path=None):
        """A fake Docker daemon API for the tests: container listings and inspect records from
        self.docker_containers (cid -> name, running, cgroup parent)."""
        if path == "/containers/json?all=1":
            return [{"Id": cid, "Names": [f"/raytone-{c['name']}"], "State": "running" if c["running"] else "exited"}
                    for cid, c in sorted(self.docker_containers.items())]
        m = re.fullmatch(r"/containers/([^/]+)/json", path)
        if m and m.group(1) in self.docker_containers:
            c = self.docker_containers[m.group(1)]
            return {"Id": m.group(1), "Name": f"/raytone-{c['name']}",
                    "State": {"Running": c["running"]},
                    "HostConfig": {"CgroupParent": c.get("parent", "")}}
        raise AssertionError(f"unexpected Docker API call {path!r}")

    def fake_container(self, instance_id, cid, running=True, parent=""):
        """Register an engine container raytone-<instance_id> in the fake Docker daemon; returns
        the host cgroup path Docker's systemd driver gives its processes."""
        self.docker_containers[cid] = {"name": instance_id, "running": running, "parent": parent}
        return f"/system.slice/docker-{cid}.scope"

    def fake_proc(self, pid, comm, argv, fds=(), uid=0, starttime=1234, exe=None, fdinfo=None, cgroup=None):
        d = self.proc / str(pid)
        shutil.rmtree(d, ignore_errors=True)
        (d / "fd").mkdir(parents=True, exist_ok=True)
        (d / "comm").write_text(comm + "\n")
        text = cgroup if cgroup is not None else "0::/user.slice/user-1000.slice/session-1.scope"
        (d / "cgroup").write_text((text + "\n") if text else "")
        (d / "cmdline").write_bytes(b"\0".join(a.encode() for a in argv) + b"\0")
        (d / "status").write_text(f"Name:\t{comm}\nUid:\t{uid}\t{uid}\t{uid}\t{uid}\n")
        # /proc/<pid>/stat: fields after the comm; starttime is field 22 (index 19 after ")")
        (d / "stat").write_text(f"{pid} ({comm}) " + " ".join(["S"] + ["0"] * 18 + [str(starttime)]) + "\n")
        (d / "exe").symlink_to(exe if exe is not None else argv[0])
        for i, target in enumerate(fds):
            (d / "fd" / str(3 + i)).symlink_to(target)
        for name, text in (fdinfo or {}).items():
            (d / "fdinfo").mkdir(exist_ok=True)
            (d / "fdinfo" / name).write_text(text)

    def start(self, data, **over):
        return helper.start(json.dumps(data), **{**self.paths, **over})

    def test_policy_off_refuses_gpu_before_any_side_effect(self):
        with self.assertRaisesRegex(helper.HelperError, "disabled"):
            self.start(amd_gpu_spec(), policy_loader=lambda: platform_mod.Policy(False))
        self.assertEqual(self.calls, [])
        self.assertFalse((self.run / "instances").exists())

    def test_cpu_engine_needs_policy_and_amd64_image_but_no_handoff(self):
        with self.assertRaisesRegex(helper.HelperError, "disabled"):
            self.start(amd_cpu_spec(), policy_loader=lambda: platform_mod.Policy(False))
        self.start(amd_cpu_spec())          # no handoff file, Strata running: CPU is unaffected
        self.assertEqual(self.calls[-1], ["start", "raytone-engine@kokoro-82m.service"])
        self.assertIs(self.user_platforms[-1], self.plat)

    def test_cpu_engine_with_arm64_image_is_refused(self):
        self.inspect_result = platform_mod.ImageInfo(DIGEST, "linux", "arm64")
        with self.assertRaisesRegex(helper.HelperError, "not linux/amd64"):
            self.start(amd_cpu_spec())

    def test_image_must_be_recorded_exact_id_linux_amd64_and_clean_env(self):
        with self.assertRaisesRegex(helper.HelperError, "built on this machine"):
            self.start(llamacpp(image=f"raytone/llamacpp-amd-gfx1151@sha256:" + "e" * 64))
        # the record must name this platform and an amd64 build
        self.entries["raytone/scene-cpu-amd64"] = {"image": CPU_IMG, "platform": "spark-n1x", "cpu_arch": "arm64"}
        with self.assertRaisesRegex(helper.HelperError, "build record is for"):
            self.start(amd_cpu_spec())
        self.entries["raytone/scene-cpu-amd64"] = {"image": CPU_IMG, "platform": "amd-gfx1151", "cpu_arch": "arm64"}
        with self.assertRaisesRegex(helper.HelperError, "not amd64"):
            self.start(amd_cpu_spec())
        self.entries["raytone/scene-cpu-amd64"] = {"image": CPU_IMG}
        with self.assertRaisesRegex(helper.HelperError, "build record is for"):
            self.start(amd_cpu_spec())
        self.entries["raytone/scene-cpu-amd64"] = {"image": CPU_IMG, "platform": "amd-gfx1151", "cpu_arch": "amd64"}
        self.inspect_result = platform_mod.ImageInfo(DIGEST, "linux", "arm64")
        with self.assertRaisesRegex(helper.HelperError, "not linux/amd64"):
            self.start(amd_cpu_spec())
        self.inspect_result = platform_mod.ImageInfo("sha256:" + "f" * 64, "linux", "amd64")
        with self.assertRaisesRegex(helper.HelperError, "docker reports"):
            self.start(amd_cpu_spec())
        self.inspect_result = platform_mod.PlatformError("cannot inspect image x: permission denied")
        with self.assertRaisesRegex(helper.HelperError, "permission denied"):
            self.start(amd_cpu_spec())
        self.inspect_result = platform_mod.ImageInfo(DIGEST, "linux", "amd64", env=("PATH=/usr/bin", "HIP_VISIBLE_DEVICES=0"))
        with self.assertRaisesRegex(helper.HelperError, "forbidden environment: HIP_VISIBLE_DEVICES"):
            self.start(amd_cpu_spec())
        # both gates share the validation: ExecStart refuses the same image too
        self.start(amd_cpu_spec(), inspect=lambda ref: platform_mod.ImageInfo(DIGEST, "linux", "amd64"))
        with self.assertRaisesRegex(helper.HelperError, "forbidden environment"):
            helper.run_argv("kokoro-82m", **self.paths)

    def test_gpu_start_requires_a_valid_permit(self):
        with self.assertRaisesRegex(helper.HelperError, "no valid GPU permit record"):
            self.start(amd_gpu_spec())
        self.write_handoff(expires=999)
        with self.assertRaisesRegex(helper.HelperError, "expired"):
            self.start(amd_gpu_spec())
        self.write_handoff(host="other-host")
        with self.assertRaisesRegex(helper.HelperError, "other-host"):
            self.start(amd_gpu_spec())
        self.write_handoff(pci_bdf="0000:67:00.0")
        with self.assertRaisesRegex(helper.HelperError, "0000:67:00.0"):
            self.start(amd_gpu_spec())
        # the old GW-style record (gw_drain / strata_stopped booleans) is not a permit
        self.handoff.write_text(json.dumps({"host": "raytone-gmktec-evox3", "pci_bdf": "0000:66:00.0",
                                            "confirmed_by": "levin", "expires": 2000, "gw_drain": True,
                                            "strata_stopped": True}))
        with self.assertRaisesRegex(helper.HelperError, "no valid GPU permit record"):
            self.start(amd_gpu_spec())
        # unknown mode, missing decision reference, shared-probe without identities, exclusive with
        # identities, malformed identity, schema 3: none of them is a permit
        for bad in (dict(mode="open"), dict(decision_ref=" "), dict(schema=3), dict(schema=True),
                    dict(mode="shared-probe", external_identities=[]),
                    dict(mode="exclusive", external_identities=[{"kind": "strata", "pid": 5, "starttime": 7,
                                                                 "uid": 1000, "exe": "/x/strata"}]),
                    dict(mode="shared-probe", external_identities=[{"kind": "gpuworks-agent", "pid": 5,
                                                                    "starttime": 7, "uid": 1000, "exe": "/x/a"}]),
                    dict(mode="shared-probe", external_identities=[{"kind": "strata", "pid": 5, "starttime": 7,
                                                                    "uid": 1000, "exe": "relative"}]),
                    dict(mode="shared-probe", external_identities=[{"kind": "strata", "pid": 0, "starttime": 7,
                                                                    "uid": 1000, "exe": "/x/strata"}]),
                    dict(mode="shared-probe", external_identities=[{"kind": "strata", "pid": 5, "starttime": 7,
                                                                    "uid": 1000, "exe": "/x/s"}] * 2),
                    dict(profile={"memory_gib": 0}), dict(profile={"max_tokens": True}),
                    dict(profile={"gpu_budget_gib": 0}), dict(profile={"deadline_s": 0}),
                    dict(profile={"gtt_free_floor_gib": -1}), dict(profile={"mem_free_floor_gib": True}),
                    dict(profile={"gpu_budget_gib": None}), dict(profile={"deadline_s": "300"}),
                    dict(profile={"model_file": "a/b.gguf"}),
                    dict(profile={"args": {"ctx-size": 1.5}}),
                    dict(profile={"image": ""})):
            with self.subTest(bad):
                self.write_handoff(**bad)
                with self.assertRaisesRegex(helper.HelperError, "no valid GPU permit record"):
                    self.start(amd_gpu_spec())
        self.assertEqual(self.calls, [])

    def test_the_permit_binds_image_snapshot_args_and_memory(self):
        self.write_handoff(profile={"args": {"ctx-size": 4096, "n-gpu-layers": 99, "flash-attn": "off",
                                             "jinja": True}})
        exact = {"model-file": "Qwen3-0.6B-Q4_K_M.gguf", "ctx-size": 4096, "n-gpu-layers": 99,
                 "flash-attn": "off", "jinja": True}
        self.start(amd_gpu_spec(args=exact))               # equal to the permit: admitted
        self.assertEqual(self.calls[-1], ["start", "raytone-engine@qwen38-27b.service"])
        self.calls.clear()
        # numeric bounds may be tightened (smaller context, fewer GPU layers, smaller memory cap)
        self.start(amd_gpu_spec(args={**exact, "ctx-size": 512, "n-gpu-layers": 40}, memory_gib=8))
        self.calls.clear()
        alt = "models--other--repo/snapshots/" + "1" * 40
        (self.store / "hub" / alt).mkdir(parents=True)
        cases = [
            ("snapshot", dict(model=alt), "for snapshot"),
            ("model file", dict(args={**exact, "model-file": "other.gguf"}), "model file"),
            ("looser ctx", dict(args={**exact, "ctx-size": 8192}), r"ctx-size=8192"),
            ("looser layers", dict(args={**exact, "n-gpu-layers": 100}), r"n-gpu-layers=100"),
            ("other choice", dict(args={**exact, "flash-attn": "on"}), "flash-attn"),
            ("flag removed", dict(args={k: v for k, v in exact.items() if k != "jinja"}), "missing: jinja"),
            ("arg added", dict(args={**exact, "parallel": 1}), "outside the GPU permit"),
            ("bigger memory", dict(memory_gib=65), "memory_gib 65"),
            ("no memory cap", dict(memory_gib=None), "memory_gib None"),
        ]
        for name, over, regex in cases:
            with self.subTest(name):
                d = amd_gpu_spec(args=dict(exact), memory_gib=64)
                d.update(over)
                with self.assertRaisesRegex(helper.HelperError, regex):
                    self.start(d)
        self.assertEqual(self.calls, [])
        # another recorded, inspected image passes the image gate but not the permit's binding
        # (instance env needs no case here: the llamacpp spec refuses every env name already)
        alt_id = "sha256:" + "b" * 64
        alt_img = f"raytone/llamacpp-amd-gfx1151@{alt_id}"
        self.images["raytone/llamacpp-amd-gfx1151"] = alt_img
        self.entries["raytone/llamacpp-amd-gfx1151"]["image"] = alt_img
        self.inspect_result = platform_mod.ImageInfo(alt_id, "linux", "amd64")
        try:
            with self.assertRaisesRegex(helper.HelperError, "for image"):
                self.start(amd_gpu_spec(args=exact, image=alt_img))
        finally:
            self.images["raytone/llamacpp-amd-gfx1151"] = AMD_IMG
            self.entries["raytone/llamacpp-amd-gfx1151"]["image"] = AMD_IMG
            self.inspect_result = platform_mod.ImageInfo(DIGEST, "linux", "amd64")
        self.assertEqual(self.calls, [])
        # the ExecStart gate applies the same binding: the admitted exact spec passes, a
        # registration loosened after the fact is refused when the unit starts
        self.start(amd_gpu_spec(args=exact))
        helper.run_argv("qwen38-27b", **self.paths)
        entry = self.run / "instances" / "qwen38-27b.json"
        data = json.loads(entry.read_text())
        data["args"]["ctx-size"] = 8192
        entry.write_text(json.dumps(data))
        with self.assertRaisesRegex(helper.HelperError, r"ctx-size=8192"):
            helper.run_argv("qwen38-27b", **self.paths)

    def test_external_gpu_work_refuses_even_with_a_valid_permit(self):
        self.write_handoff()                   # exclusive
        self.start(amd_gpu_spec())              # clean /proc: starts
        self.assertEqual(self.calls[-1], ["start", "raytone-engine@qwen38-27b.service"])
        self.calls.clear()
        self.fake_proc(23352, "strata-host", ["/opt/strata/bin/strata", "--serve", "--pack", "/x"])
        with self.assertRaisesRegex(helper.HelperError, "strata pid 23352"):
            self.start(amd_gpu_spec())
        shutil.rmtree(self.proc / "23352")
        self.fake_proc(400, "gpuworks-agent", ["/usr/local/bin/gpuworks-agent", "run"])
        with self.assertRaisesRegex(helper.HelperError, "gpuworks-agent pid 400"):
            self.start(amd_gpu_spec())
        shutil.rmtree(self.proc / "400")
        # a process holding the selected device node is refused too
        self.fake_proc(500, "docker-proxy", ["docker-proxy", "-container-ip", "172.17.0.2"], fds=[str(self.kfd)])
        with self.assertRaisesRegex(helper.HelperError, r"device is held by: docker-proxy pid 500"):
            self.start(amd_gpu_spec())
        self.assertEqual(self.calls, [])

    def test_shared_probe_admits_only_the_recorded_strata_identity(self):
        self.fake_proc(23352, "strata-host", ["/opt/strata/bin/strata", "--serve", "--pack", "/x"], uid=1000,
                       fds=[str(self.kfd)])
        self.fake_proc(23327, "python3", ["/home/raytone/.local/share/strata/terminal/python3", "-m", "serve.server"],
                       uid=1000, fds=[str(self.render)])
        self.shared_permit([(23352, "/opt/strata/bin/strata"),
                            (23327, "/home/raytone/.local/share/strata/terminal/python3")])
        self.start(amd_gpu_spec())              # both recorded Strata processes hold the devices: admitted
        self.assertEqual(self.calls[-1], ["start", "raytone-engine@qwen38-27b.service"])
        self.calls.clear()
        # an unrecorded Strata process (not named by the permit) is refused
        self.fake_proc(23337, "strata-vision-hip", ["/opt/strata/strata-vision-hip", "--mmproj", "/x"], uid=1000)
        with self.assertRaisesRegex(helper.HelperError, "strata pid 23337"):
            self.start(amd_gpu_spec())
        shutil.rmtree(self.proc / "23337")
        # same pid, different start time (pid reuse), uid or executable: refused
        for name, over in (("starttime", {"starttime": 9999}), ("uid", {"uid": 0}),
                           ("exe", {"exe": "/usr/bin/python3"}),
                           ("argv0", {"argv": ["/usr/bin/other", "--serve"]})):
            with self.subTest(name):
                kw = {"comm": "strata-host", "argv": ["/opt/strata/bin/strata", "--serve", "--pack", "/x"],
                      "uid": 1000, "starttime": 1234, "fds": [str(self.kfd)]}
                kw.update(over)
                self.fake_proc(23352, **kw)
                with self.assertRaisesRegex(helper.HelperError, "does not match the identity"):
                    self.start(amd_gpu_spec())
        self.fake_proc(23352, "strata-host", ["/opt/strata/bin/strata", "--serve", "--pack", "/x"], uid=1000,
                       fds=[str(self.kfd)])
        # a gpuworks agent or an unknown device holder is refused in shared mode as well
        self.fake_proc(400, "gpuworks-agent", ["/usr/local/bin/gpuworks-agent", "run"])
        with self.assertRaisesRegex(helper.HelperError, "gpuworks-agent pid 400"):
            self.start(amd_gpu_spec())
        shutil.rmtree(self.proc / "400")
        self.fake_proc(500, "docker-proxy", ["docker-proxy"], fds=[str(self.render)])
        with self.assertRaisesRegex(helper.HelperError, r"device is held by: docker-proxy pid 500"):
            self.start(amd_gpu_spec())
        shutil.rmtree(self.proc / "500")
        # the identity files of a recorded process must be readable
        self.fake_proc(23327, "python3", ["/home/raytone/.local/share/strata/terminal/python3", "-m", "serve.server"],
                       uid=1000, fds=[str(self.render)])
        (self.proc / "23327" / "status").unlink()
        with self.assertRaisesRegex(helper.HelperError, "cannot read .* to verify an external GPU identity"):
            self.start(amd_gpu_spec())
        self.assertEqual(self.calls, [])

    def test_desktop_identities_are_bound_and_exempt_only_the_render_node(self):
        # a Hyprland-like display client holding renderD128, bound by (pid, starttime, uid, exe)
        self.fake_proc(1899, "Hyprland", ["/usr/bin/Hyprland"], uid=1000, starttime=555, fds=[str(self.render)])
        self.fake_proc(23352, "strata-host", ["/opt/strata/bin/strata"], uid=1000, fds=[str(self.kfd)])
        desktop = {"kind": "desktop", "pid": 1899, "starttime": 555, "uid": 1000, "exe": "/usr/bin/Hyprland"}
        strata = {"kind": "strata", "pid": 23352, "starttime": 1234, "uid": 1000, "exe": "/opt/strata/bin/strata"}
        self.write_handoff(mode="shared-probe", external_identities=[strata, desktop])
        self.start(amd_gpu_spec())
        self.assertEqual(self.calls[-1], ["start", "raytone-engine@qwen38-27b.service"])
        self.calls.clear()
        # the desktop binding does not authorise the compute device
        self.fake_proc(1899, "Hyprland", ["/usr/bin/Hyprland"], uid=1000, starttime=555,
                       fds=[str(self.render), str(self.kfd)])
        with self.assertRaisesRegex(helper.HelperError, r"device is held by: Hyprland pid 1899"):
            self.start(amd_gpu_spec())
        # a desktop pid whose identity changed (pid reused / exec'd) is refused
        self.fake_proc(1899, "Hyprland", ["/usr/bin/Hyprland"], uid=1000, starttime=999, fds=[str(self.render)])
        with self.assertRaisesRegex(helper.HelperError, "does not match the identity"):
            self.start(amd_gpu_spec())
        self.fake_proc(1899, "other", ["/usr/bin/other"], uid=1000, starttime=555, fds=[str(self.render)])
        with self.assertRaisesRegex(helper.HelperError, "does not match the identity"):
            self.start(amd_gpu_spec())
        # an unbound render holder is refused next to bound desktop clients
        self.fake_proc(1899, "Hyprland", ["/usr/bin/Hyprland"], uid=1000, starttime=555, fds=[str(self.render)])
        self.fake_proc(500, "quickshell", ["/usr/bin/quickshell"], uid=1000, fds=[str(self.render)])
        with self.assertRaisesRegex(helper.HelperError, r"device is held by: quickshell pid 500"):
            self.start(amd_gpu_spec())
        # a desktop-bound pid that is running Strata work is not admitted as Strata
        shutil.rmtree(self.proc / "500")
        self.fake_proc(1899, "strata-host", ["/opt/strata/bin/strata"], uid=1000, starttime=555,
                       fds=[str(self.render)])
        with self.assertRaisesRegex(helper.HelperError, "strata pid 1899"):
            self.start(amd_gpu_spec())
        self.assertEqual(self.calls, [])

    def test_start_runs_the_supervisor_with_a_generation_token_and_refuses_without_it(self):
        self.write_handoff()
        self.start(amd_gpu_spec())
        self.assertEqual(len(self.watchers), 1)
        iid, token = self.watchers[0]
        self.assertEqual(iid, "qwen38-27b")
        self.assertRegex(token, r"^[0-9a-f]{32}$")
        entry = self.run / "instances" / "qwen38-27b.json"
        self.assertEqual((self.run / "qwen38-27b.watch-token").read_text(), token)
        self.assertEqual((self.run / "qwen38-27b.watch-cap").read_text(), "64")
        self.assertEqual((self.run / "qwen38-27b.watch-units").read_text().split(),
                         [f"raytone-watch-qwen38-27b-{token[:8]}.service"])
        self.assertEqual(self.calls[-1], ["start", "raytone-engine@qwen38-27b.service"])
        self.calls.clear(); self.watchers.clear()

        boom_calls = []

        def boom(iid, token):
            boom_calls.append(token)
            raise OSError("systemd-run missing")
        with self.assertRaisesRegex(helper.HelperError, "could not start the GPU permit supervisor"):
            self.start(amd_gpu_spec(), watcher_start=boom)
        self.assertEqual(self.calls[-1], ["stop", "raytone-engine@qwen38-27b.service"])
        self.assertFalse(entry.exists())
        self.assertFalse((self.run / "qwen38-27b.watch-token").exists())
        self.assertFalse((self.run / "qwen38-27b.watch-ready").exists())
        self.assertFalse((self.run / "qwen38-27b.watch-cap").exists())
        self.assertEqual(len(boom_calls), 1)                 # stop succeeded: no supervisor restart needed
        self.calls.clear()
        # a rollback whose stop fails keeps the registration and token so a later stop can retry,
        # and asks the supervisor to start again so a live supervisor keeps retrying the stop
        def failing_stop(args):
            self.calls.append(args)
            if args[0] == "start":
                return
            raise subprocess.CalledProcessError(1, ["systemctl", *args])
        with self.assertRaisesRegex(helper.HelperError, "did not stop and a stop-retry callback is running"):
            self.start(amd_gpu_spec(), watcher_start=boom, systemctl=failing_stop)
        self.assertTrue(entry.exists() and (self.run / "qwen38-27b.watch-token").exists())
        self.assertEqual(len(boom_calls), 3)                 # 1 for the failed start + 1 retry for the rollback
        self.assertEqual(len(self.retries), 1)               # neither stop nor supervisor restart worked: callback
        self.assertEqual(self.retries[0][0], "qwen38-27b")
        self.assertEqual(self.retries[0][1], (self.run / "qwen38-27b.watch-token").read_text())

        def clear():
            for p in (entry, self.run / "qwen38-27b.watch-token", self.run / "qwen38-27b.watch-ready",
                      self.run / "qwen38-27b.watch-cap", self.run / "qwen38-27b.watch-units"):
                p.unlink(missing_ok=True)
        self.calls.clear()
        self.assertTrue(helper.stop("qwen38-27b", **self.paths))    # the kept state can still be stopped
        self.assertFalse(entry.exists())
        self.calls.clear()
        # a supervisor restart that succeeds in the rollback keeps the engine supervised
        restarted = []

        def flaky_watch(iid, token):
            restarted.append((iid, token))
            if len(restarted) == 1:
                raise OSError("systemd-run busy")
        self.retries.clear()
        with self.assertRaisesRegex(helper.HelperError, "a supervisor was restarted to keep enforcing the stop"):
            self.start(amd_gpu_spec(), watcher_start=flaky_watch, systemctl=failing_stop)
        self.assertEqual(len(restarted), 2)
        self.assertEqual(self.retries, [])                   # the supervisor restart came first and succeeded
        self.assertTrue(entry.exists() and (self.run / "qwen38-27b.watch-token").exists())
        clear()
        # neither the supervisor nor the stop-retry callback can be started: the error says so
        def bad_retry(iid, token):
            raise OSError("no launcher")
        with self.assertRaisesRegex(helper.HelperError, "neither a supervisor nor a stop-retry callback could be started"):
            self.start(amd_gpu_spec(), watcher_start=boom, systemctl=failing_stop, stop_retry=bad_retry)
        self.assertTrue(entry.exists())
        clear()
        # run-wait rollback goes through the same closure chain
        self.retries.clear()
        with self.assertRaisesRegex(helper.HelperError, "did not reach its ExecStart within .* stop-retry callback is running"):
            self.start(amd_gpu_spec(), watcher_start=boom, systemctl=failing_stop, run_wait=0.01,
                       sleep=lambda s: None)
        self.assertEqual(len(self.retries), 1)
        clear()
        self.calls.clear()
        # GPU usage that cannot be read refuses before anything is started or stopped
        with self.assertRaisesRegex(helper.HelperError, "cannot read the certified GPU usage"):
            self.start(amd_gpu_spec(), usage=lambda plat: None)
        self.assertEqual(self.calls, [])

    def test_same_id_replacement_gets_a_new_generation_and_reaps_the_old_supervisor(self):
        self.write_handoff()
        self.start(amd_gpu_spec())
        first = self.watchers[0][1]
        self.calls.clear()
        old = helper._acquire_run_lock(self.run_lock, "qwen38-27b")
        helper._RUN_LOCK_FDS.append(old)

        def systemctl(args):
            self.calls.append(args)
            if args[0] == "start":
                helper._RUN_LOCK_FDS.append(helper._acquire_run_lock(self.run_lock, "qwen38-27b"))

        def sleep(_):
            old.close()
            helper._RUN_LOCK_FDS.remove(old)
        self.start(amd_gpu_spec(), systemctl=systemctl, run_wait=1.0, sleep=sleep)
        second = self.watchers[1][1]
        self.assertNotEqual(first, second)
        self.assertEqual((self.run / "qwen38-27b.watch-token").read_text(), second)
        first_unit = f"raytone-watch-qwen38-27b-{first[:8]}.service"
        self.assertEqual(self.calls, [["stop", "raytone-engine@qwen38-27b.service"],
                                      ["start", "raytone-engine@qwen38-27b.service"],
                                      ["stop", first_unit]])

    def test_cpu_replacement_rotates_the_generation_and_the_old_supervisor_yields(self):
        self.write_handoff()
        self.start(amd_gpu_spec())
        first = self.watchers[0][1]
        entry = self.run / "instances" / "qwen38-27b.json"
        token_file = self.run / "qwen38-27b.watch-token"
        self.calls.clear()
        # the GPU engine holds the run lock; a CPU start with the same id replaces it
        old = helper._acquire_run_lock(self.run_lock, "qwen38-27b")
        helper._RUN_LOCK_FDS.append(old)

        def systemctl(args):
            self.calls.append(args)
            if args[0] == "stop" and args[1] == "raytone-engine@qwen38-27b.service":
                old.close()
                helper._RUN_LOCK_FDS.remove(old)
        cpu = good(id="qwen38-27b", engine="kokoro", image=CPU_IMG, served_name="qwen38-27b", args={}, env={},
                   model=SNAPSHOT, port=18010)
        self.start(cpu, systemctl=systemctl, run_wait=1.0, sleep=lambda s: None)
        second = token_file.read_text()
        self.assertNotEqual(first, second)
        self.assertRegex(second, r"^[0-9a-f]{32}$")
        self.assertFalse((self.run / "qwen38-27b.watch-cap").exists())
        self.assertEqual(json.loads(entry.read_text())["engine"], "kokoro")
        self.assertEqual(self.watchers, [("qwen38-27b", first)])      # no supervisor for the CPU generation
        # the old GPU supervisor sees the rotated token first and yields without stopping anything
        self.calls.clear()
        self.assertIsNone(helper.watch("qwen38-27b", token=first, run_dir=self.run, handoff_path=self.handoff,
                                       hostname="raytone-gmktec-evox3", platform_probe=lambda: self.plat,
                                       systemctl=self.calls.append, now=lambda: 1000, sleep=lambda s: None,
                                       handoff_fstat=root_fstat(),
                                       usage=lambda plat: (self.gtt_total, self.gtt_used, self.mem_avail),
                                       instance_usage=lambda plat, proc_root, allowed: 0,
                                       proc_root=self.proc, kfd_node=self.kfd, docker_layout=self.docker_layout, docker_get=self.docker_get, lock_path=self.lock, max_ticks=2))
        self.assertEqual(self.calls, [])
        self.assertTrue(entry.exists())
        self.assertEqual(token_file.read_text(), second)
        # the old supervisor's ExecStopPost is a no-op for the CPU generation too
        self.assertEqual(helper.watch_ended("qwen38-27b", first, **self.paths), "superseded")
        self.assertTrue(entry.exists())
        self.assertEqual(token_file.read_text(), second)
        # stopping the CPU instance cleans the generation markers
        self.assertTrue(helper.stop("qwen38-27b", **self.paths))
        self.assertFalse(entry.exists() or token_file.exists())

    def test_stop_retry_loop_persists_until_stopped_or_superseded(self):
        self.write_handoff()
        self.start(amd_gpu_spec())
        tok = self.watchers[0][1]
        entry = self.run / "instances" / "qwen38-27b.json"
        token_file = self.run / "qwen38-27b.watch-token"
        self.calls.clear()
        # systemctl keeps failing past any bounded window: the loop keeps retrying until it works
        attempts = {"left": 5}

        def flaky(args):
            self.calls.append(args)
            if attempts["left"]:
                attempts["left"] -= 1
                raise subprocess.CalledProcessError(1, ["systemctl", *args])
        sleeps = []
        self.assertEqual(helper.stop_retry_loop("qwen38-27b", tok, run_dir=self.run, systemctl=flaky,
                                                lock_path=self.lock, sleep=sleeps.append), "stopped")
        self.assertEqual(len(self.calls), 6)
        self.assertEqual(len(sleeps), 5)
        self.assertFalse(entry.exists() or token_file.exists())
        # a newer generation takes over while the fallback is retrying: it yields (never stops it)
        entry.write_text(spec.load(amd_gpu_spec()).to_json())
        token_file.write_text(tok)
        self.calls.clear()

        def supersede(_):
            token_file.write_text("d" * 32)

        def failing(args):
            self.calls.append(args)
            raise subprocess.CalledProcessError(1, ["systemctl", *args])
        self.assertEqual(helper.stop_retry_loop("qwen38-27b", tok, run_dir=self.run, systemctl=failing,
                                                lock_path=self.lock, sleep=supersede), "superseded")
        self.assertTrue(entry.exists())
        self.assertEqual(token_file.read_text(), "d" * 32)
        # the registration vanishes while retrying: nothing left to stop
        token_file.write_text(tok)
        def vanish(_):
            entry.unlink()
        self.assertEqual(helper.stop_retry_loop("qwen38-27b", tok, run_dir=self.run, systemctl=failing,
                                                lock_path=self.lock, sleep=vanish), "gone")
        # transient token unread inside the generation check: not a superseded generation -> retry
        entry.write_text(spec.load(amd_gpu_spec()).to_json())
        token_file.write_text(tok)
        self.calls.clear()
        real_read = helper._read_text
        reads = {"n": 0}

        def flaky_read(path):
            if pathlib.Path(path) == token_file:
                reads["n"] += 1
                if reads["n"] == 2:
                    return None
            return real_read(path)
        sleeps = []
        with patch.object(helper, "_read_text", side_effect=flaky_read):
            self.assertEqual(helper.stop_retry_loop("qwen38-27b", tok, run_dir=self.run, systemctl=self.calls.append,
                                                    lock_path=self.lock, sleep=sleeps.append), "stopped")
        self.assertEqual(self.calls, [["stop", "raytone-engine@qwen38-27b.service"]])
        self.assertEqual(sleeps, [1.0])
        self.assertFalse(entry.exists() or token_file.exists())
        # a registration without any token is never stopped unverified; the loop keeps waiting
        entry.write_text(spec.load(amd_gpu_spec()).to_json())
        token_file.unlink(missing_ok=True)
        self.calls.clear()
        self.assertIsNone(helper.stop_retry_loop("qwen38-27b", tok, run_dir=self.run, systemctl=failing,
                                                 lock_path=self.lock, sleep=lambda s: None, max_cycles=2))
        self.assertEqual(self.calls, [])
        self.assertTrue(entry.exists())

    def test_default_stop_retry_runs_the_watch_ended_callback_detached(self):
        seen = []
        helper._default_stop_retry("qwen38-27b", "c" * 32, popen=lambda argv, **kw: seen.append((argv, kw)))
        self.assertEqual(seen[0][0], ["/usr/lib/raytone-models/raytone-models-helper", "stop-retry",
                                      "qwen38-27b", "c" * 32])
        self.assertTrue(seen[0][1]["start_new_session"])
        self.assertIs(seen[0][1]["stdin"], subprocess.DEVNULL)

    def test_a_refused_replacement_leaves_the_running_instance_untouched(self):
        self.write_handoff()
        self.start(amd_gpu_spec())
        self.calls.clear()
        old = helper._acquire_run_lock(self.run_lock, "qwen38-27b")
        helper._RUN_LOCK_FDS.append(old)
        self.fake_proc(800, "raytone-engine", ["docker", "run"], fds=[str(self.render)])
        # same id, arguments outside the permit: refused BEFORE the old instance is stopped
        looser = {"model-file": "Qwen3-0.6B-Q4_K_M.gguf", "ctx-size": 65536, "n-gpu-layers": 999,
                  "flash-attn": "on", "jinja": True}
        with self.assertRaisesRegex(helper.HelperError, r"ctx-size=65536"):
            self.start(amd_gpu_spec(args=looser))
        self.assertEqual(self.calls, [])
        self.assertEqual(helper._run_lock_info(self.run_lock), "qwen38-27b")
        self.assertTrue((self.run / "instances" / "qwen38-27b.json").exists())
        # an expired permit is also refused without touching the running instance
        self.write_handoff(expires=999)
        with self.assertRaisesRegex(helper.HelperError, "expired"):
            self.start(amd_gpu_spec())
        self.assertEqual(self.calls, [])
        self.assertEqual(helper._run_lock_info(self.run_lock), "qwen38-27b")

    def test_allowed_holder_identity_is_rechecked_at_the_device_scan(self):
        ident = helper.ExternalIdentity("strata", 23352, 1234, 1000, "/opt/strata/bin/strata")
        self.fake_proc(23352, "strata-host", ["/opt/strata/bin/strata"], uid=1000, fds=[str(self.kfd)])
        self.assertEqual(helper.device_holders([str(self.kfd)], self.proc, allowed={23352: ident}), [])
        for name, over in (("starttime", {"starttime": 7777}), ("uid", {"uid": 0}),
                           ("exe", {"exe": "/usr/bin/other"})):
            with self.subTest(name):
                self.fake_proc(23352, "strata-host", ["/opt/strata/bin/strata"], uid=over.get("uid", 1000),
                               starttime=over.get("starttime", 1234), exe=over.get("exe"), fds=[str(self.kfd)])
                with self.assertRaisesRegex(helper.HelperError, "does not match the identity"):
                    helper.device_holders([str(self.kfd)], self.proc, allowed={23352: ident})
        # an allowed pid's fd table is still scanned: unreadable is an error, not a skip
        self.fake_proc(23352, "strata-host", ["/opt/strata/bin/strata"], uid=1000, fds=[str(self.kfd)])
        os.chmod(self.proc / "23352" / "fd", 0)
        try:
            with self.assertRaisesRegex(helper.HelperError, "cannot read"):
                helper.device_holders([str(self.kfd)], self.proc, allowed={23352: ident})
        finally:
            os.chmod(self.proc / "23352" / "fd", 0o755)
        # an allowed identity that is not holding the device is not a holder
        self.fake_proc(23352, "strata-host", ["/opt/strata/bin/strata"], uid=1000)
        self.assertEqual(helper.device_holders([str(self.kfd)], self.proc, allowed={23352: ident}), [])
        # an unlisted process with the same Strata name holding the device is not exempt
        self.fake_proc(700, "strata-host", ["worker"], uid=1000, fds=[str(self.kfd)])
        got = helper.device_holders([str(self.kfd)], self.proc, allowed={23352: ident})
        self.assertEqual([(h["pid"], h["comm"]) for h in got], [(700, "strata-host")])
        # through the full shared-probe check: a same-name device holder whose cmdline cannot name
        # it to the user scan (empty) is still refused by the device scan
        self.shared_permit([(23352, "/opt/strata/bin/strata")])
        (self.proc / "700" / "cmdline").write_bytes(b"")
        handoff = helper.load_handoff(self.handoff, fstat=root_fstat())
        with self.assertRaisesRegex(helper.HelperError, r"device is held by: strata-host pid 700"):
            helper._check_external(handoff, self.plat, proc_root=self.proc, kfd_node=self.kfd)

    def test_identity_reading_handles_odd_comm_and_unreadable_exe(self):
        self.fake_proc(900, "strata (gpu) name", ["/opt/strata/bin/strata", "--serve"], uid=1000, starttime=4242)
        self.assertEqual(helper._proc_identity_now(self.proc / "900"), (1000, "/opt/strata/bin/strata", 4242))
        (self.proc / "900" / "exe").unlink()
        with self.assertRaisesRegex(helper.HelperError, "cannot read .* to verify an external GPU identity"):
            helper._proc_identity_now(self.proc / "900")
        shutil.rmtree(self.proc / "900")
        self.assertIsNone(helper._proc_identity_now(self.proc / "900"))   # gone process: None, not an error

    def test_s1_profile_admits_only_the_s1_probe_and_caps_n_predict(self):
        s1_args = {"ctx-size": 512, "n-gpu-layers": 99, "parallel": 1, "batch-size": 32, "ubatch-size": 32,
                   "flash-attn": "off", "jinja": True}
        self.write_handoff(profile={"args": s1_args, "memory_gib": 8, "max_tokens": 32})
        exact = {"model-file": "Qwen3-0.6B-Q4_K_M.gguf", **s1_args}
        self.start(amd_gpu_spec(args=exact, memory_gib=8))
        argv = helper.run_argv("qwen38-27b", **self.paths)
        self.assertEqual(argv[-2:], ["--n-predict", "32"])
        self.assertIn("llama-server-guard", argv)
        self.assertNotIn("llama-server", argv)
        self.assertEqual(helper._run_lock_info(self.run_lock), "qwen38-27b")
        for name, over, regex in (("ctx", dict(args={**exact, "ctx-size": 1024}), r"ctx-size=1024"),
                                  ("parallel", dict(args={**exact, "parallel": 2}), r"parallel=2"),
                                  ("batch", dict(args={**exact, "batch-size": 64}), r"batch-size=64"),
                                  ("layers", dict(args={**exact, "n-gpu-layers": 100}), r"n-gpu-layers=100"),
                                  ("memory", dict(memory_gib=9), "memory_gib 9")):
            with self.subTest(name):
                d = amd_gpu_spec(args=dict(exact), memory_gib=8)
                d.update(over)
                with self.assertRaisesRegex(helper.HelperError, regex):
                    self.start(d)

    def test_schema3_comfyui_profile_admits_only_the_pinned_comfyui_instance(self):
        # a token cap left by an earlier llamacpp generation of the same id is cleared on start
        self.run.mkdir(parents=True, exist_ok=True)
        (self.run / "pi-h3.watch-cap").write_text("64")
        self.write_handoff3()
        self.start(amd_comfy_spec())
        self.assertEqual(self.calls[-1], ["start", "raytone-engine@pi-h3.service"])
        self.assertFalse((self.run / "pi-h3.watch-cap").exists())
        self.assertTrue((self.run / "pi-h3.watch-token").exists())
        # the task admission the guard is started with is recorded for the supervisor
        self.assertEqual((self.run / "pi-h3.watch-task").read_text(), f"{TASK_SHA}:1")
        self.assertEqual(self.watchers[-1][0], "pi-h3")
        argv = helper.run_argv("pi-h3", **self.paths)
        self.assertIn("--device=/dev/kfd", argv)
        self.assertIn(f"--device={self.render}", argv)
        self.assertEqual(argv[argv.index("raytone-comfyui"):],
                         ["raytone-comfyui", "--models", "/hf/hub/" + H3, "--port", "8000",
                          "--single-task", TASK_SHA, "--max-tasks", "1"])
        self.assertNotIn("--n-predict", argv)
        # the permit's task admission is carried on the profile: digest and submission count
        self.assertEqual(dict(helper.load_handoff(self.handoff, fstat=root_fstat()).profile.task),
                         {"workflow_sha256": TASK_SHA, "max_tasks": 1})
        helper._RUN_LOCK_FDS.pop().close()      # the ExecStart run lock ended (nobody exec'd docker)
        self.assertTrue(helper.stop("pi-h3", **self.paths))
        self.assertFalse((self.run / "instances" / "pi-h3.json").exists())
        self.assertFalse((self.run / "pi-h3.watch-task").exists())
        # the same permit does not admit looser or different instances
        for name, spec_over, regex in (
                ("args", dict(args={"gpu-only": True}), r"args outside the GPU permit pi-h3: gpu-only"),
                ("memory", dict(memory_gib=51), r"memory_gib 51 is outside the GPU permit pi-h3 \(max 50\)"),
                ("snapshot", dict(model=SNAPSHOT), r"for snapshot " + H3),
                ("engine", dict(id="qwen38-27b", engine="llamacpp", image=AMD_IMG, model=GGUF,
                                served_name="qwen3.8-27b", args={"model-file": "Qwen3-0.6B-Q4_K_M.gguf",
                                                                 **self.PERMIT_ARGS}, memory_gib=64),
                 r"is for engine comfyui, not llamacpp")):
            with self.subTest(name):
                before = list(self.calls)
                with self.assertRaisesRegex(helper.HelperError, regex):
                    self.start(amd_comfy_spec(**spec_over))
                self.assertEqual(self.calls, before)
        # a comfyui instance carrying a model-file (not reachable through spec.load) is refused
        handoff = helper.load_handoff(self.handoff, fstat=root_fstat())
        with self.assertRaisesRegex(helper.HelperError, r"\(engine comfyui\) takes no model-file"):
            helper._check_profile(handoff, dataclasses.replace(spec.load(amd_comfy_spec()),
                                                               args={"model-file": "x.gguf"}))

    def acestep_profile(self, **over):
        """A schema 3/4 acestep profile: no model file, no token cap, no args, no task."""
        d = {"engine": "acestep", "image": ACESTEP_IMG, "snapshot": ACESTEP, "model_file": None,
             "args": {}, "memory_gib": 16, "max_tokens": None, **self.BUDGET}
        d.update(over)
        return d

    def test_schema3_acestep_profile_admits_only_the_pinned_acestep_instance(self):
        # leftovers of earlier generations of the same id (a llama.cpp cap, a comfyui task) are
        # cleared on start: acestep has neither
        self.run.mkdir(parents=True, exist_ok=True)
        (self.run / "ace-step1-5.watch-cap").write_text("64")
        (self.run / "ace-step1-5.watch-task").write_text(f"{TASK_SHA}:1")
        # bad schema 3 shapes: acestep names no model file, no token cap, no args and no task
        for name, prof in (
                ("model_file", self.acestep_profile(model_file="x.gguf")),
                ("max_tokens", self.acestep_profile(max_tokens=64)),
                ("args", self.acestep_profile(args={"gpu-only": True})),
                ("task", self.acestep_profile(task={"workflow_sha256": TASK_SHA, "max_tasks": 1}))):
            with self.subTest(name):
                self.write_handoff3(profile=prof, profile_id="ace-step1-5")
                with self.assertRaisesRegex(helper.HelperError, "no valid GPU permit record"):
                    self.start(amd_acestep_spec())
        self.assertEqual(self.calls, [])
        self.write_handoff3(profile=self.acestep_profile(), profile_id="ace-step1-5")
        self.start(amd_acestep_spec())
        self.assertEqual(self.calls[-1], ["start", "raytone-engine@ace-step1-5.service"])
        self.assertFalse((self.run / "ace-step1-5.watch-cap").exists())
        self.assertFalse((self.run / "ace-step1-5.watch-task").exists())
        self.assertTrue((self.run / "ace-step1-5.watch-token").exists())
        self.assertEqual(self.watchers[-1][0], "ace-step1-5")
        argv = helper.run_argv("ace-step1-5", **self.paths)
        self.assertIn("--device=/dev/kfd", argv)
        self.assertIn(f"--device={self.render}", argv)
        self.assertEqual(argv[argv.index(ACESTEP_IMG.split("@")[1]) + 1:], [
            "python3", "/app/ace_server.py"])
        self.assertIn("--env=ACE_MODEL_ROOT=/hf/hub/" + ACESTEP, argv)
        self.assertNotIn("--n-predict", argv)
        self.assertNotIn("--single-task", argv)
        helper._RUN_LOCK_FDS.pop().close()      # the ExecStart run lock ended (nobody exec'd docker)
        self.assertTrue(helper.stop("ace-step1-5", **self.paths))
        self.assertFalse((self.run / "instances" / "ace-step1-5.json").exists())
        # the same permit does not admit looser or different instances
        for name, spec_over, regex in (
                ("memory", dict(memory_gib=17), r"memory_gib 17 is outside the GPU permit ace-step1-5 \(max 16\)"),
                ("snapshot", dict(model=SNAPSHOT), r"for snapshot " + ACESTEP),
                ("env", dict(env={"ACE_DEVICE": "cpu"}), r"does not allow instance env: ACE_DEVICE"),
                ("engine", dict(id="pi-h3", memory_gib=16), r"the GPU permit ace-step1-5 is for engine acestep, not comfyui")):
            with self.subTest(name):
                before = list(self.calls)
                with self.assertRaisesRegex(helper.HelperError, regex):
                    self.start(amd_comfy_spec(**spec_over) if name == "engine" else amd_acestep_spec(**spec_over))
                self.assertEqual(self.calls, before)
        # an acestep instance carrying a model-file or arguments (not reachable through
        # spec.load) is refused by the engine's profile rules
        handoff = helper.load_handoff(self.handoff, fstat=root_fstat())
        with self.assertRaisesRegex(helper.HelperError, r"\(engine acestep\) takes no model-file"):
            helper._check_profile(handoff, dataclasses.replace(spec.load(amd_acestep_spec()),
                                                               args={"model-file": "x.gguf"}))
        with self.assertRaisesRegex(helper.HelperError, r"args outside the GPU permit ace-step1-5: gpu-only"):
            helper._check_profile(handoff, dataclasses.replace(spec.load(amd_acestep_spec()), args={"gpu-only": True}))

    def test_schema4_catalog_with_acestep_selects_the_music_profile(self):
        probe, comfy = self.schema4_profiles()
        acestep = self.acestep_profile()
        self.write_handoff4([("qwen3-probe", probe), ("pi-h3", comfy), ("ace-step1-5", acestep)])
        handoff = helper.load_handoff(self.handoff, fstat=root_fstat())
        self.assertEqual([pid for pid, _ in handoff.profiles], ["ace-step1-5", "pi-h3", "qwen3-probe"])
        # each engine is admitted by its own profile: the acestep one records no cap and no task
        self.start(amd_acestep_spec())
        self.assertEqual(self.calls[-1], ["start", "raytone-engine@ace-step1-5.service"])
        self.assertFalse((self.run / "ace-step1-5.watch-cap").exists())
        self.assertFalse((self.run / "ace-step1-5.watch-task").exists())
        argv = helper.run_argv("ace-step1-5", **self.paths)
        self.assertNotIn("--n-predict", argv)
        self.assertNotIn("--single-task", argv)
        helper._RUN_LOCK_FDS.pop().close()
        helper.stop("ace-step1-5", **self.paths)
        self.calls.clear()
        self.start(amd_gpu_spec())
        self.assertEqual(self.calls[-1], ["start", "raytone-engine@qwen38-27b.service"])
        self.assertEqual((self.run / "qwen38-27b.watch-cap").read_text(), "64")
        helper.stop("qwen38-27b", **self.paths)
        self.calls.clear()
        self.start(amd_comfy_spec())
        self.assertEqual(self.calls[-1], ["start", "raytone-engine@pi-h3.service"])
        self.assertEqual((self.run / "pi-h3.watch-task").read_text(), f"{TASK_SHA}:1")
        helper.stop("pi-h3", **self.paths)
        # two acestep profiles that both admit the instance: an ambiguous catalog is refused
        self.calls.clear()
        self.write_handoff4([("acestep-a", acestep), ("acestep-b", {**acestep, "memory_gib": 32})])
        with self.assertRaisesRegex(helper.HelperError,
                                    r"the GPU permit is ambiguous: profiles acestep-a, acestep-b all admit this instance"):
            self.start(amd_acestep_spec())
        self.assertEqual(self.calls, [])
        # malformed acestep catalog profiles: a task, a model file, a token cap or args never loads
        for name, prof in (
                ("task", {**acestep, "task": {"workflow_sha256": TASK_SHA, "max_tasks": 1}}),
                ("model_file", {**acestep, "model_file": "x.gguf"}),
                ("max_tokens", {**acestep, "max_tokens": 64}),
                ("args", {**acestep, "args": {"gpu-only": True}})):
            with self.subTest(name):
                self.write_handoff4([("ace-step1-5", prof)])
                with self.assertRaisesRegex(helper.HelperError, "no valid GPU permit record"):
                    self.start(amd_acestep_spec())
        self.assertEqual(self.calls, [])

    def test_execstart_refuses_a_task_the_supervisor_did_not_record(self):
        # the ExecStart (run_argv) re-reads the permit: a permit rewritten while the instance was
        # starting -- even one reverted before the first watch tick -- must not start a guard
        # with a task the supervisor did not record
        self.write_handoff3()
        self.start(amd_comfy_spec())
        argv = helper.run_argv("pi-h3", **self.paths)
        self.assertEqual(argv[-4:], ["--single-task", TASK_SHA, "--max-tasks", "1"])
        helper._RUN_LOCK_FDS.pop().close()
        other = {"workflow_sha256": "ab" * 32, "max_tasks": 3}
        self.write_handoff3(profile={"task": other})
        with self.assertRaisesRegex(helper.HelperError, "task admission changed while the instance was starting"):
            helper.run_argv("pi-h3", **self.paths)
        # reverted to the recorded task before anyone looked: the ExecStart still starts it
        self.write_handoff3()
        self.assertEqual(helper.run_argv("pi-h3", **self.paths)[-4:], ["--single-task", TASK_SHA, "--max-tasks", "1"])
        helper._RUN_LOCK_FDS.pop().close()
        # a new generation under the new task records it and starts with it
        helper.stop("pi-h3", **self.paths)
        self.write_handoff3(profile={"task": other})
        self.start(amd_comfy_spec())
        self.assertEqual((self.run / "pi-h3.watch-task").read_text(), f"{'ab' * 32}:3")
        argv = helper.run_argv("pi-h3", **self.paths)
        self.assertEqual(argv[-4:], ["--single-task", "ab" * 32, "--max-tasks", "3"])
        helper._RUN_LOCK_FDS.pop().close()
        helper.stop("pi-h3", **self.paths)

    def test_schema3_profile_rules_are_engine_specific_and_schema2_is_unchanged(self):
        self.write_handoff3()
        base = json.loads(self.handoff.read_text())

        def write(profile=None, **over):
            d = json.loads(json.dumps(base))
            if profile is not None:
                d["profile"] = profile
            d.update(over)
            self.handoff.write_text(json.dumps(d))

        # good llama.cpp profile under schema 3: needs model_file + positive max_tokens, and
        # keeps the old schema 2 meaning (a schema 2 record naming an engine is not a permit)
        llamacpp_profile = {"engine": "llamacpp", "image": AMD_IMG, "snapshot": GGUF,
                            "model_file": "Qwen3-0.6B-Q4_K_M.gguf", "args": dict(self.PERMIT_ARGS),
                            "memory_gib": 64, "max_tokens": 64, **self.BUDGET}
        write(llamacpp_profile, profile_id="qwen3-probe", schema=2)
        with self.assertRaisesRegex(helper.HelperError, "no valid GPU permit record"):
            self.start(amd_gpu_spec())
        # bad schema 3 shapes: unknown/missing engine, null model_file or max_tokens for llamacpp,
        # booleans or zero max_tokens, non-null fields or arguments for comfyui
        comfy = dict(base["profile"])
        for name, prof in (
                ("unknown engine", {**comfy, "engine": "sglang"}),
                ("no engine", {k: v for k, v in comfy.items() if k != "engine"}),
                ("comfy model_file", {**comfy, "model_file": "x.gguf"}),
                ("comfy max_tokens", {**comfy, "max_tokens": 64}),
                ("comfy args", {**comfy, "args": {"gpu-only": True}}),
                ("comfy no task", {k: v for k, v in comfy.items() if k != "task"}),
                ("comfy task not a dict", {**comfy, "task": TASK_SHA}),
                ("comfy task missing max", {**comfy, "task": {"workflow_sha256": TASK_SHA}}),
                ("comfy task missing sha", {**comfy, "task": {"max_tasks": 1}}),
                ("comfy task extra key", {**comfy, "task": {"workflow_sha256": TASK_SHA, "max_tasks": 1, "steps": 2}}),
                ("comfy task upper sha", {**comfy, "task": {"workflow_sha256": TASK_SHA.upper(), "max_tasks": 1}}),
                ("comfy task short sha", {**comfy, "task": {"workflow_sha256": TASK_SHA[:63], "max_tasks": 1}}),
                ("comfy task newline sha", {**comfy, "task": {"workflow_sha256": TASK_SHA + "\n", "max_tasks": 1}}),
                ("comfy task long sha", {**comfy, "task": {"workflow_sha256": TASK_SHA + "0", "max_tasks": 1}}),
                ("comfy task zero tasks", {**comfy, "task": {"workflow_sha256": TASK_SHA, "max_tasks": 0}}),
                ("comfy task bool tasks", {**comfy, "task": {"workflow_sha256": TASK_SHA, "max_tasks": True}}),
                ("comfy task string tasks", {**comfy, "task": {"workflow_sha256": TASK_SHA, "max_tasks": "1"}}),
                ("llamacpp task", {**llamacpp_profile, "task": {"workflow_sha256": TASK_SHA, "max_tasks": 1}}),
                ("llamacpp null file", {**llamacpp_profile, "model_file": None}),
                ("llamacpp null cap", {**llamacpp_profile, "max_tokens": None}),
                ("llamacpp bool cap", {**llamacpp_profile, "max_tokens": True}),
                ("llamacpp zero cap", {**llamacpp_profile, "max_tokens": 0})):
            with self.subTest(name):
                write(prof)
                spec_data = amd_comfy_spec() if name.startswith("comfy") else amd_gpu_spec()
                with self.assertRaisesRegex(helper.HelperError, "no valid GPU permit record"):
                    self.start(spec_data)
        self.assertEqual(self.calls, [])
        # the profile's engine must be the instance's engine, and its image an image of that engine
        write(comfy)
        handoff = helper.load_handoff(self.handoff, fstat=root_fstat())
        with self.assertRaisesRegex(helper.HelperError, r"for engine comfyui, not llamacpp"):
            helper._check_profile(handoff, dataclasses.replace(spec.load(amd_comfy_spec()), engine="llamacpp"))
        write({**comfy, "image": AMD_IMG})
        handoff = helper.load_handoff(self.handoff, fstat=root_fstat())
        with self.assertRaisesRegex(helper.HelperError, r"names image raytone/llamacpp-amd-gfx1151, not an image of comfyui"):
            helper._check_profile(handoff, spec.load(amd_comfy_spec()))

    def test_schema3_llamacpp_profile_keeps_the_model_file_cap_and_n_predict(self):
        self.write_handoff3(profile={"engine": "llamacpp", "image": AMD_IMG, "snapshot": GGUF,
                                     "model_file": "Qwen3-0.6B-Q4_K_M.gguf", "args": dict(self.PERMIT_ARGS),
                                     "memory_gib": 64, "max_tokens": 64}, profile_id="qwen3-probe")
        # a task record an earlier comfyui generation of this id left is removed: llamacpp has none
        self.run.mkdir(parents=True, exist_ok=True)
        (self.run / "qwen38-27b.watch-task").write_text(f"{TASK_SHA}:1")
        self.start(amd_gpu_spec())
        self.assertFalse((self.run / "qwen38-27b.watch-task").exists())
        self.assertEqual((self.run / "qwen38-27b.watch-cap").read_text(), "64")
        argv = helper.run_argv("qwen38-27b", **self.paths)
        self.assertEqual(argv[-2:], ["--n-predict", "64"])
        self.assertIn("llama-server-guard", argv)
        self.assertNotIn("llama-server", argv)
        # no token cap is not "no stricter": schema 3 llamacpp without max_tokens never loads
        self.write_handoff3(profile={"engine": "llamacpp", "image": AMD_IMG, "snapshot": GGUF,
                                     "model_file": "Qwen3-0.6B-Q4_K_M.gguf", "args": dict(self.PERMIT_ARGS),
                                     "memory_gib": 64, "max_tokens": None}, profile_id="qwen3-probe")
        with self.assertRaisesRegex(helper.HelperError, "no valid GPU permit record"):
            self.start(amd_gpu_spec())


    def test_schema4_catalog_selects_the_unique_profile_for_each_engine(self):
        probe, comfy = self.schema4_profiles()
        self.write_handoff4()
        handoff = helper.load_handoff(self.handoff, fstat=root_fstat())
        self.assertEqual((handoff.schema, handoff.mode), (4, "workstation"))
        self.assertIsNone(handoff.profile)
        self.assertIsNone(handoff.profile_id)            # nothing is selected until an instance is checked
        self.assertEqual([pid for pid, _ in handoff.profiles], ["pi-h3", "qwen3-probe"])
        # the llamacpp instance is admitted by its own profile: cap recorded, --n-predict passed
        self.start(amd_gpu_spec())
        self.assertEqual(self.calls[-1], ["start", "raytone-engine@qwen38-27b.service"])
        self.assertEqual((self.run / "qwen38-27b.watch-cap").read_text(), "64")
        self.assertFalse((self.run / "qwen38-27b.watch-task").exists())
        argv = helper.run_argv("qwen38-27b", **self.paths)
        self.assertEqual(argv[-2:], ["--n-predict", "64"])
        helper._RUN_LOCK_FDS.pop().close()
        # the comfyui instance is admitted by its own profile: task admission recorded and passed
        self.calls.clear()
        self.start(amd_comfy_spec())
        self.assertEqual(self.calls[-1], ["start", "raytone-engine@pi-h3.service"])
        self.assertFalse((self.run / "pi-h3.watch-cap").exists())
        self.assertEqual((self.run / "pi-h3.watch-task").read_text(), f"{TASK_SHA}:1")
        argv = helper.run_argv("pi-h3", **self.paths)
        self.assertEqual(argv[-4:], ["--single-task", TASK_SHA, "--max-tasks", "1"])
        helper._RUN_LOCK_FDS.pop().close()
        # a model the catalog does not cover is refused, and nothing is stopped or started
        self.calls.clear()
        with self.assertRaisesRegex(helper.HelperError,
                                    r"no profile of the GPU permit admits this instance: the GPU permit pi-h3 is for engine comfyui, not llamacpp"):
            self.start(amd_gpu_spec(model=SNAPSHOT))
        self.assertEqual(self.calls, [])
        # a single-profile catalog reports that profile's own reason (same as a single permit)
        self.write_handoff4([("probe-a", {**probe, "memory_gib": 1})])
        with self.assertRaisesRegex(helper.HelperError, "memory_gib 64 is outside the GPU permit probe-a \\(max 1\\)"):
            self.start(amd_gpu_spec())

    def test_schema4_catalog_refuses_ambiguity_and_malformed_records(self):
        probe, comfy = self.schema4_profiles()
        # two profiles that both admit the instance: an ambiguous catalog is refused
        self.write_handoff4([("probe-a", probe), ("probe-b", {**probe, "max_tokens": 128})])
        with self.assertRaisesRegex(helper.HelperError,
                                    r"the GPU permit is ambiguous: profiles probe-a, probe-b all admit this instance"):
            self.start(amd_gpu_spec())
        self.assertEqual(self.calls, [])
        self.assertFalse((self.run / "instances").exists())
        # a profile whose bounds exclude the instance is not a match: the one remaining profile decides
        self.write_handoff4([("probe-a", probe), ("probe-small", {**probe, "memory_gib": 32})])
        self.start(amd_gpu_spec())
        self.assertEqual(self.calls[-1], ["start", "raytone-engine@qwen38-27b.service"])
        self.assertEqual((self.run / "qwen38-27b.watch-cap").read_text(), "64")
        self.calls.clear()
        # the two axes: a catalog may be exclusive, and schema 3 may be a workstation record;
        # schema 2 keeps its original two modes and does not know workstation
        base = {"schema": 4, "mode": "workstation", "host": "raytone-gmktec-evox3", "pci_bdf": "0000:66:00.0",
                "confirmed_by": "levin", "decision_ref": "C:/TEMP/reviews/rm_amd_decision6.txt", "expires": 2000,
                "profiles": [{"profile_id": "qwen3-probe", **probe}, {"profile_id": "pi-h3", **comfy}],
                "external_identities": []}
        drop = object()

        def write(**over):
            d = json.loads(json.dumps(base))
            for k, v in over.items():
                if v is drop:
                    d.pop(k, None)
                else:
                    d[k] = v
            self.handoff.write_text(json.dumps(d))

        write(mode="exclusive")
        self.assertEqual(helper.load_handoff(self.handoff, fstat=root_fstat()).mode, "exclusive")
        self.write_handoff3(mode="workstation")
        self.assertEqual(helper.load_handoff(self.handoff, fstat=root_fstat()).mode, "workstation")
        self.write_handoff(mode="workstation")           # schema 2 + workstation: no permit
        cases = [
            ("schema 2 workstation", None),
            ("no profiles", {"profiles": drop}),
            ("empty profiles", {"profiles": []}),
            ("profiles not a list", {"profiles": {"qwen3-probe": probe}}),
            ("profile not an object", {"profiles": ["qwen3-probe"]}),
            ("profile without id", {"profiles": [probe, {"profile_id": "pi-h3", **comfy}]}),
            ("profile id blank", {"profiles": [{"profile_id": "  ", **probe}]}),
            ("profile id not a string", {"profiles": [{"profile_id": 7, **probe}]}),
            ("duplicate profile ids", {"profiles": [{"profile_id": "x", **probe}, {"profile_id": "x", **comfy}]}),
            ("duplicate ids after strip", {"profiles": [{"profile_id": "x", **probe}, {"profile_id": " x ", **comfy}]}),
            ("unknown engine", {"profiles": [{"profile_id": "x", **{**probe, "engine": "sglang"}}]}),
            ("comfy without task", {"profiles": [{"profile_id": "x", **{k: v for k, v in comfy.items() if k != "task"}}]}),
            ("llamacpp null cap", {"profiles": [{"profile_id": "x", **{**probe, "max_tokens": None}}]}),
            ("top-level profile_id", {"profile_id": "qwen3-probe"}),
            ("top-level profile", {"profile": probe}),
            ("single-profile schema with a catalog", {"schema": 3}),
            ("unknown schema", {"schema": 5}),
            ("boolean schema", {"schema": True}),
            ("shared-probe without identities", {"mode": "shared-probe"}),
            ("unknown mode", {"mode": "desktop"}),
            ("workstation with identities", {"external_identities": [
                {"kind": "desktop", "pid": 1899, "starttime": 1, "uid": 1000, "exe": "/usr/bin/Hyprland"}]}),
        ]
        for name, over in cases:
            with self.subTest(name):
                if over is None:
                    self.write_handoff(mode="workstation")
                else:
                    write(**over)
                with self.assertRaisesRegex(helper.HelperError, "no valid GPU permit record"):
                    self.start(amd_gpu_spec())
        self.assertEqual(self.calls, [])

    def test_workstation_mode_allows_unbound_desktop_render_holders_but_no_compute(self):
        probe, comfy = self.schema4_profiles()
        # the desktop's display clients hold the render node; a workstation catalog does not bind them
        self.fake_proc(1899, "Hyprland", ["/usr/bin/Hyprland"], uid=1000, fds=[str(self.render)])
        self.fake_proc(500, "quickshell", ["/usr/bin/quickshell"], uid=1000, fds=[str(self.render)])
        self.fake_proc(4699, "chrome", ["/opt/google/chrome/chrome"], uid=1000, fds=[str(self.render)])
        self.write_handoff4()
        self.start(amd_gpu_spec())
        self.assertIn(["start", "raytone-engine@qwen38-27b.service"], self.calls)
        self.calls.clear()
        # the desktop restarting (new pid, new executable) or opening another DRM client does not invalidate it
        self.fake_proc(7001, "Hyprland", ["/usr/sbin/Hyprland-next"], uid=1000, starttime=77, fds=[str(self.render)])
        shutil.rmtree(self.proc / "1899")
        self.start(amd_gpu_spec())
        self.assertIn(["start", "raytone-engine@qwen38-27b.service"], self.calls)
        self.calls.clear()
        # a holder of the compute device is refused, whoever it is ...
        self.fake_proc(600, "python3", ["python3", "train.py"], uid=1000, fds=[str(self.kfd)])
        with self.assertRaisesRegex(helper.HelperError, r"the GPU device is held by: python3 pid 600"):
            self.start(amd_gpu_spec())
        shutil.rmtree(self.proc / "600")
        # ... including the desktop itself opening /dev/kfd
        self.fake_proc(7001, "Hyprland", ["/usr/sbin/Hyprland-next"], uid=1000, starttime=77,
                       fds=[str(self.render), str(self.kfd)])
        with self.assertRaisesRegex(helper.HelperError, r"the GPU device is held by: Hyprland pid 7001"):
            self.start(amd_gpu_spec())
        self.fake_proc(7001, "Hyprland", ["/usr/sbin/Hyprland-next"], uid=1000, starttime=77, fds=[str(self.render)])
        # external GPU work is refused without being named or bound by the permit
        self.fake_proc(23352, "strata-host", ["/opt/strata/bin/strata", "--serve"], uid=1000)
        with self.assertRaisesRegex(helper.HelperError, "external GPU work is running: strata pid 23352"):
            self.start(amd_gpu_spec())
        shutil.rmtree(self.proc / "23352")
        self.fake_proc(400, "gpuworks-agent", ["/usr/local/bin/gpuworks-agent", "run"])
        with self.assertRaisesRegex(helper.HelperError, "external GPU work is running: gpuworks-agent pid 400"):
            self.start(amd_gpu_spec())
        shutil.rmtree(self.proc / "400")
        self.assertEqual(self.calls, [])
        # a schema 3 single-profile workstation permit applies the same rule
        self.write_handoff3(mode="workstation", profile=probe, profile_id="qwen3-probe")
        self.start(amd_gpu_spec())
        self.assertIn(["start", "raytone-engine@qwen38-27b.service"], self.calls)
        self.calls.clear()
        # a shared-probe catalog still binds its identities: only the bound desktop client may hold the render node
        shutil.rmtree(self.proc / "500")
        shutil.rmtree(self.proc / "4699")
        desktop = {"kind": "desktop", "pid": 7001, "starttime": 77, "uid": 1000, "exe": "/usr/sbin/Hyprland-next"}
        self.write_handoff4([("qwen3-probe", probe), ("pi-h3", comfy)], mode="shared-probe",
                            external_identities=[desktop])
        self.start(amd_gpu_spec())
        self.assertIn(["start", "raytone-engine@qwen38-27b.service"], self.calls)
        self.calls.clear()
        self.fake_proc(500, "quickshell", ["/usr/bin/quickshell"], uid=1000, fds=[str(self.render)])
        with self.assertRaisesRegex(helper.HelperError, r"device is held by: quickshell pid 500"):
            self.start(amd_gpu_spec())
        self.assertEqual(self.calls, [])


    def test_execstart_refuses_a_cap_changed_after_the_supervisor_recorded_it(self):
        probe, comfy = self.schema4_profiles()
        self.write_handoff4()
        self.start(amd_gpu_spec())
        self.assertEqual((self.run / "qwen38-27b.watch-cap").read_text(), "64")
        # the catalog is rewritten to another cap after start recorded 64 and before ExecStart
        # reads it: ExecStart must refuse -- even if the permit were restored before the first
        # watch tick, a guard started with 128 would look consistent with a recorded 64 later
        self.write_handoff4([("qwen3-probe", {**probe, "max_tokens": 128}), ("pi-h3", comfy)])
        with self.assertRaisesRegex(helper.HelperError, r"generation cap changed while the instance was "
                                    r"starting \(the supervisor recorded 64, the permit now admits 128\); start it again"):
            helper.run_argv("qwen38-27b", **self.paths)
        self.assertEqual(helper._RUN_LOCK_FDS, [])
        self.assertIsNone(helper._run_lock_info(self.run_lock))   # the refused ExecStart took no run lock
        # edits to another profile of the catalog do not concern this instance
        self.write_handoff4([("qwen3-probe", probe), ("pi-h3", {**self.far_comfy(comfy), "max_tokens": None})])
        argv = helper.run_argv("qwen38-27b", **self.paths)
        self.assertEqual(argv[-2:], ["--n-predict", "64"])
        helper._RUN_LOCK_FDS.pop().close()
        # a missing record (a generation that recorded no cap) is refused as well
        (self.run / "qwen38-27b.watch-cap").unlink()
        with self.assertRaisesRegex(helper.HelperError, r"generation cap changed while the instance was "
                                    r"starting \(the supervisor recorded None, the permit now admits 64\); start it again"):
            helper.run_argv("qwen38-27b", **self.paths)

    def test_watch_supervisor_follows_the_schema4_catalog_profile(self):
        spec_json = spec.load(amd_gpu_spec()).to_json()
        reg = self.run / "instances"
        reg.mkdir(parents=True, exist_ok=True)
        entry = reg / "qwen38-27b.json"
        tok = "c" * 32
        report = self.run / f"qwen38-27b.{tok[:8]}.watch.json"
        ready = self.run / "qwen38-27b.watch-ready"
        token_file = self.run / "qwen38-27b.watch-token"
        cap_file = self.run / "qwen38-27b.watch-cap"

        def run_watch(**over):
            self.calls.clear()
            if report.exists():
                report.unlink()
            entry.write_text(spec_json)
            token_file.write_text(tok)
            cap_file.write_text("64")
            t = {"v": 1000}
            kw = dict(token=tok, run_dir=self.run, handoff_path=self.handoff,
                      hostname="raytone-gmktec-evox3", platform_probe=lambda: self.plat, systemctl=self.calls.append,
                      now=lambda: t["v"], sleep=lambda s: t.__setitem__("v", t["v"] + 100), poll=1.0,
                      handoff_fstat=root_fstat(), usage=lambda plat: (self.gtt_total, self.gtt_used, self.mem_avail),
                      instance_usage=lambda plat, proc_root, allowed: self.instance_used,
                      proc_root=self.proc, kfd_node=self.kfd, docker_layout=self.docker_layout, docker_get=self.docker_get, lock_path=self.lock, max_ticks=8)
            kw.update(over)
            return helper.watch("qwen38-27b", **kw)

        def expect(reason, **over):
            self.calls.clear()
            if ready.exists():
                ready.unlink()
            got = run_watch(**over)
            self.assertEqual(got, reason)
            self.assertEqual(self.calls, [["stop", "raytone-engine@qwen38-27b.service"]])
            self.assertFalse(entry.exists() or token_file.exists() or ready.exists() or cap_file.exists())
            self.assertEqual(json.loads(report.read_text())["stopped_reason"], reason)

        probe, comfy = self.schema4_profiles()
        far = {**comfy, "snapshot": SNAPSHOT}
        # the matched profile admits the instance; an edit to another catalog profile does not concern it
        self.write_handoff4([("qwen3-probe", probe), ("pi-h3", comfy)], expires=5000)
        def edit_other(s):
            self.write_handoff4([("qwen3-probe", probe), ("pi-h3", {**far, "memory_gib": 1})], expires=5000)
        self.assertIsNone(run_watch(max_ticks=3, sleep=edit_other))
        self.assertEqual(self.calls, [])
        self.assertEqual(ready.read_text(), tok)
        self.assertTrue(entry.exists())
        # the matched profile tightened its generation cap: the running guard still enforces 64
        self.write_handoff4([("qwen3-probe", probe), ("pi-h3", far)], expires=5000)
        def tighten(s):
            self.write_handoff4([("qwen3-probe", {**probe, "max_tokens": 16}), ("pi-h3", far)], expires=5000)
        expect("the GPU permit changed the generation cap; the running engine enforces the cap it was started with (64)",
               sleep=tighten)
        # no catalog profile admits the registered instance any more
        self.write_handoff4([("qwen3-probe", probe), ("pi-h3", far)], expires=5000)
        def drop(s):
            self.write_handoff4([("embed", {**probe, "snapshot": SNAPSHOT}), ("pi-h3", far)], expires=5000)
        expect(f"no profile of the GPU permit admits this instance: the GPU permit embed is for snapshot "
               f"{SNAPSHOT}, not {GGUF}", sleep=drop)
        # a catalog rewritten while running so that two profiles admit the instance: ambiguous, refused
        self.write_handoff4([("qwen3-probe", probe), ("pi-h3", far)], expires=5000)
        def ambiguous(s):
            self.write_handoff4([("qwen3-probe", probe), ("probe-loose", {**probe, "max_tokens": 128}),
                                 ("pi-h3", far)], expires=5000)
        expect("the GPU permit is ambiguous: profiles probe-loose, qwen3-probe all admit this instance", sleep=ambiguous)
        # a corrupt catalog (duplicate ids) is no permit: the supervisor stops the engine
        self.write_handoff4([("qwen3-probe", probe), ("pi-h3", far)], expires=5000)
        def corrupt(s):
            self.write_handoff4([("qwen3-probe", probe), ("qwen3-probe", probe)], expires=5000)
        expect("the GPU permit is removed or invalid", sleep=corrupt)
        # the matched profile's own budget and deadline are the ones the supervisor enforces
        self.write_handoff4([("qwen3-probe", {**probe, "gpu_budget_gib": 1}), ("pi-h3", far)], expires=5000)
        expect("the instance's attributed GPU usage 2147483648 B is over the 1 GiB budget",
               instance_usage=lambda plat, proc_root, allowed: 2 * (1 << 30))
        self.write_handoff4([("qwen3-probe", {**probe, "deadline_s": 50}), ("pi-h3", far)], expires=5000)
        expect("the permit deadline of 50 s has passed")
        # the whole catalog expires
        self.write_handoff4([("qwen3-probe", probe), ("pi-h3", far)], expires=1050)
        expect("the GPU permit expired")

    def test_watch_supervisor_keeps_a_comfyui_generation_without_a_token_cap(self):
        spec_json = spec.load(amd_comfy_spec()).to_json()
        reg = self.run / "instances"
        reg.mkdir(parents=True, exist_ok=True)
        entry = reg / "pi-h3.json"
        tok = "c" * 32
        report = self.run / f"pi-h3.{tok[:8]}.watch.json"
        ready = self.run / "pi-h3.watch-ready"
        token_file = self.run / "pi-h3.watch-token"
        cap_file = self.run / "pi-h3.watch-cap"
        task_file = self.run / "pi-h3.watch-task"

        def run_watch(task=f"{TASK_SHA}:1", **over):
            self.calls.clear()
            if report.exists():
                report.unlink()
            entry.write_text(spec_json)
            token_file.write_text(tok)
            cap_file.unlink(missing_ok=True)
            if task is None:
                task_file.unlink(missing_ok=True)
            else:
                task_file.write_text(task)
            t = {"v": 1000}
            kw = dict(token=tok, run_dir=self.run, handoff_path=self.handoff, hostname="raytone-gmktec-evox3",
                      platform_probe=lambda: self.plat, systemctl=self.calls.append,
                      now=lambda: t["v"], sleep=lambda s: t.__setitem__("v", t["v"] + 100), poll=1.0,
                      handoff_fstat=root_fstat(), usage=lambda plat: (self.gtt_total, self.gtt_used, self.mem_avail),
                      instance_usage=lambda plat, proc_root, allowed: self.instance_used,
                      proc_root=self.proc, kfd_node=self.kfd, docker_layout=self.docker_layout, docker_get=self.docker_get, lock_path=self.lock, max_ticks=8)
            kw.update(over)
            return helper.watch("pi-h3", **kw)

        # no cap file and max_tokens null: the supervisor keeps the generation and writes ready
        self.write_handoff3()
        self.assertIsNone(run_watch(max_ticks=4))
        self.assertEqual(self.calls, [])
        self.assertEqual(ready.read_text(), tok)
        self.assertFalse(report.exists())

        def expect(reason, **over):
            self.calls.clear()
            if ready.exists():
                ready.unlink()
            got = run_watch(**over)
            self.assertEqual(got, reason)
            self.assertEqual(self.calls, [["stop", "raytone-engine@pi-h3.service"]])
            self.assertFalse(entry.exists() or token_file.exists() or ready.exists())
            self.assertFalse(cap_file.exists() or task_file.exists())
            self.assertEqual(json.loads(report.read_text())["stopped_reason"], reason)

        # the permit expires mid-run
        self.write_handoff3(expires=1100)
        expect("the GPU permit expired")
        # the permit is rewritten for another engine: the registered comfyui instance is no longer admitted
        self.write_handoff3()
        def rewrite_engine(s):
            self.write_handoff3(profile={"engine": "llamacpp", "model_file": "Qwen3-0.6B-Q4_K_M.gguf",
                                         "max_tokens": 64, "image": AMD_IMG, "snapshot": GGUF},
                                profile_id="qwen3-probe")
        expect("the GPU permit qwen3-probe is for engine llamacpp, not comfyui", sleep=rewrite_engine)
        # the permit now names another approved workflow: the running guard still admits the old one
        self.write_handoff3(profile={"task": {"workflow_sha256": "ab" * 32, "max_tasks": 1}})
        expect(f"the GPU permit changed the task admission; the running engine admits the task "
               f"it was started with ({TASK_SHA}:1)")
        # the permit tightened max_tasks (3 -> 1): the running guard was started with 3
        self.write_handoff3(profile={"task": {"workflow_sha256": TASK_SHA, "max_tasks": 1}})
        expect(f"the GPU permit changed the task admission; the running engine admits the task "
               f"it was started with ({TASK_SHA}:3)", task=f"{TASK_SHA}:3")
        # a comfyui generation without a recorded task is refused (the guard's admission is unknown)
        self.write_handoff3()
        expect("the GPU permit changed the task admission; the running engine admits the task it was started with (None)",
               task=None)
        # the same task record is kept across ticks when the permit is unchanged
        self.write_handoff3()
        self.assertIsNone(run_watch(max_ticks=3))
        self.assertEqual(self.calls, [])
        # hot update while the supervisor is running (changed on a later tick, not before start)
        self.write_handoff3()
        def hot_digest(s):
            self.write_handoff3(profile={"task": {"workflow_sha256": "ab" * 32, "max_tasks": 1}})
        expect(f"the GPU permit changed the task admission; the running engine admits the task "
               f"it was started with ({TASK_SHA}:1)", sleep=hot_digest)
        self.write_handoff3(profile={"task": {"workflow_sha256": TASK_SHA, "max_tasks": 3}})
        def hot_tighten(s):
            self.write_handoff3(profile={"task": {"workflow_sha256": TASK_SHA, "max_tasks": 1}})
        expect(f"the GPU permit changed the task admission; the running engine admits the task "
               f"it was started with ({TASK_SHA}:3)", task=f"{TASK_SHA}:3", sleep=hot_tighten)
        # over the attributed GPU budget
        self.write_handoff3()
        expect("the instance's attributed GPU usage 3221225472 B is over the 2 GiB budget",
               instance_usage=lambda plat, proc_root, allowed: 3 * (1 << 30))
        # the hard deadline from start
        self.write_handoff3(expires=5000)
        expect("the permit deadline of 300 s has passed")


    def test_watch_supervisor_rechecks_external_compute_while_running(self):
        spec_json = spec.load(amd_gpu_spec()).to_json()
        reg = self.run / "instances"
        reg.mkdir(parents=True, exist_ok=True)
        entry = reg / "qwen38-27b.json"
        tok = "d" * 32
        report = self.run / f"qwen38-27b.{tok[:8]}.watch.json"
        ready = self.run / "qwen38-27b.watch-ready"
        token_file = self.run / "qwen38-27b.watch-token"
        cap_file = self.run / "qwen38-27b.watch-cap"
        cid = "ab" * 32
        own_scope = self.fake_container("qwen38-27b", cid)

        def run_watch(**over):
            self.calls.clear()
            if report.exists():
                report.unlink()
            entry.write_text(spec_json)
            token_file.write_text(tok)
            cap_file.write_text("64")
            t = {"v": 1000}
            kw = dict(token=tok, run_dir=self.run, handoff_path=self.handoff,
                      hostname="raytone-gmktec-evox3", platform_probe=lambda: self.plat, systemctl=self.calls.append,
                      now=lambda: t["v"], sleep=lambda s: t.__setitem__("v", t["v"] + 100), poll=1.0,
                      handoff_fstat=root_fstat(), usage=lambda plat: (self.gtt_total, self.gtt_used, self.mem_avail),
                      instance_usage=lambda plat, proc_root, allowed: self.instance_used,
                      proc_root=self.proc, kfd_node=self.kfd, docker_layout=self.docker_layout,
                      docker_get=self.docker_get, lock_path=self.lock, max_ticks=8)
            kw.update(over)
            return helper.watch("qwen38-27b", **kw)

        def expect(reason, **over):
            self.calls.clear()
            if ready.exists():
                ready.unlink()
            got = run_watch(**over)
            self.assertEqual(got, reason)
            self.assertEqual(self.calls, [["stop", "raytone-engine@qwen38-27b.service"]])
            self.assertFalse(entry.exists() or token_file.exists() or ready.exists() or cap_file.exists())
            self.assertEqual(json.loads(report.read_text())["stopped_reason"], reason)

        self.write_handoff4()
        # the instance's own container processes hold /dev/kfd and the render node: attributed by
        # their container cgroup, they are not external holders
        self.fake_proc(800, "llama-server-guard", ["llama-server", "-m", "/hf/x.gguf"], uid=961,
                       fds=[str(self.kfd), str(self.render)], cgroup=f"0::{own_scope}")
        # the desktop's display client restarts during the run: still admitted in workstation mode
        self.fake_proc(7001, "Hyprland", ["/usr/sbin/Hyprland"], uid=1000, fds=[str(self.render)])
        self.assertIsNone(run_watch(max_ticks=4))
        self.assertEqual(self.calls, [])
        self.assertEqual(ready.read_text(), tok)
        self.assertTrue(entry.exists())
        # a new display client opening the render node later: still the desktop's, admitted
        def new_display_client(s):
            self.fake_proc(500, "quickshell", ["/usr/bin/quickshell"], uid=1000, fds=[str(self.render)])
        self.assertIsNone(run_watch(max_ticks=4, sleep=new_display_client))
        self.assertEqual(self.calls, [])
        # an external process opens the compute device after the instance became ready: stopped
        self.write_handoff4()
        def external_kfd(s):
            self.fake_proc(600, "python3", ["python3", "train.py"], uid=1000, fds=[str(self.kfd)])
        expect(f"the GPU device is held by: python3 pid 600 ({self.kfd})", sleep=external_kfd)
        shutil.rmtree(self.proc / "600")
        # ... even one that also holds the render node
        def external_both(s):
            self.fake_proc(601, "python3", ["python3", "train.py"], uid=1000, fds=[str(self.kfd), str(self.render)])
        expect(f"the GPU device is held by: python3 pid 601 ({self.kfd})", sleep=external_both)
        shutil.rmtree(self.proc / "601")
        # external GPU work appearing after ready (Strata, the gpuworks agent): stopped
        self.write_handoff4()
        def strata(s):
            self.fake_proc(23352, "strata-host", ["/opt/strata/bin/strata", "--serve"], uid=1000, fds=[str(self.kfd)])
        expect("external GPU work is running: strata pid 23352", sleep=strata)
        shutil.rmtree(self.proc / "23352")
        self.write_handoff4()
        def gpuworks(s):
            self.fake_proc(400, "gpuworks-agent", ["/usr/local/bin/gpuworks-agent", "run"])
        expect("external GPU work is running: gpuworks-agent pid 400", sleep=gpuworks)
        shutil.rmtree(self.proc / "400")
        # a holder whose cgroup cannot be read makes the attribution fail closed
        self.write_handoff4()
        def unreadable(s):
            self.fake_proc(602, "python3", ["python3", "train.py"], uid=1000, fds=[str(self.kfd)])
            (self.proc / "602" / "cgroup").unlink()
            (self.proc / "602" / "cgroup").mkdir()
        self.calls.clear()
        got = run_watch(sleep=unreadable)
        self.assertTrue(got and got.startswith(f"cannot read {self.proc / '602' / 'cgroup'} to attribute"),
                        got)
        self.assertEqual(self.calls, [["stop", "raytone-engine@qwen38-27b.service"]])
        shutil.rmtree(self.proc / "602")
        # a Docker daemon that cannot be asked fails closed as well
        self.write_handoff4()
        self.calls.clear()
        if ready.exists():
            ready.unlink()
        def broken_docker_get(path, socket_path=None):
            raise helper.HelperError("cannot query the Docker daemon at sock: connection refused")
        got = run_watch(docker_get=broken_docker_get)
        self.assertEqual(got, "cannot query the Docker daemon at sock: connection refused")
        self.assertEqual(self.calls, [["stop", "raytone-engine@qwen38-27b.service"]])
        # a shared-probe permit admits the instance's own container holders plus the bound
        # identities, and stops as soon as an unbound compute-device holder appears
        desktop = {"kind": "desktop", "pid": 7001, "starttime": 1234, "uid": 1000, "exe": "/usr/sbin/Hyprland"}
        shutil.rmtree(self.proc / "500")
        self.write_handoff4(mode="shared-probe", external_identities=[desktop])
        self.assertIsNone(run_watch(max_ticks=4))
        self.assertEqual(self.calls, [])
        self.write_handoff4(mode="shared-probe", external_identities=[desktop])
        def unbound_kfd(s):
            self.fake_proc(603, "python3", ["python3", "other.py"], uid=1000, fds=[str(self.kfd)])
        expect(f"the GPU device is held by: python3 pid 603 ({self.kfd})", sleep=unbound_kfd)


    def test_watch_attributes_holders_only_by_the_exact_container_cgroup_path(self):
        # the container's scope is derived from the Docker daemon's own container identity
        # (/system.slice/docker-<id>.scope); a same-named cgroup elsewhere, a forged record or a
        # malformed cgroup file is never attributed, in every permit mode
        spec_json = spec.load(amd_gpu_spec()).to_json()
        reg = self.run / "instances"
        reg.mkdir(parents=True, exist_ok=True)
        entry = reg / "qwen38-27b.json"
        tok = "e" * 32
        report = self.run / f"qwen38-27b.{tok[:8]}.watch.json"
        ready = self.run / "qwen38-27b.watch-ready"
        cid = "cd" * 32
        own = self.fake_container("qwen38-27b", cid)
        self.assertEqual(own, f"/system.slice/docker-{cid}.scope")
        # the instance's own processes: one at the scope root, one in a cgroup below it
        self.fake_proc(800, "llama-server-guard", ["llama-server", "-m", "/hf/x.gguf"], uid=961,
                       fds=[str(self.kfd), str(self.render)], cgroup=f"0::{own}")
        self.fake_proc(801, "llama-server", ["llama-server"], uid=961, fds=[str(self.kfd)],
                       cgroup=f"0::{own}/sub")
        self.fake_proc(7001, "Hyprland", ["/usr/sbin/Hyprland"], uid=1000, starttime=1234, fds=[str(self.render)])
        desktop = {"kind": "desktop", "pid": 7001, "starttime": 1234, "uid": 1000, "exe": "/usr/sbin/Hyprland"}

        def run_watch(**over):
            self.calls.clear()
            if report.exists():
                report.unlink()
            entry.write_text(spec_json)
            (self.run / "qwen38-27b.watch-token").write_text(tok)
            (self.run / "qwen38-27b.watch-cap").write_text("64")
            t = {"v": 1000}
            kw = dict(token=tok, run_dir=self.run, handoff_path=self.handoff,
                      hostname="raytone-gmktec-evox3", platform_probe=lambda: self.plat, systemctl=self.calls.append,
                      now=lambda: t["v"], sleep=lambda s: t.__setitem__("v", t["v"] + 100), poll=1.0,
                      handoff_fstat=root_fstat(), usage=lambda plat: (self.gtt_total, self.gtt_used, self.mem_avail),
                      instance_usage=lambda plat, proc_root, allowed: self.instance_used,
                      proc_root=self.proc, kfd_node=self.kfd, docker_layout=self.docker_layout,
                      docker_get=self.docker_get, lock_path=self.lock, max_ticks=8)
            kw.update(over)
            return helper.watch("qwen38-27b", **kw)

        def expect(reason, **over):
            self.calls.clear()
            if ready.exists():
                ready.unlink()
            got = run_watch(**over)
            self.assertEqual(got, reason)
            self.assertEqual(self.calls, [["stop", "raytone-engine@qwen38-27b.service"]])

        malformed = (f"{self.proc / '610' / 'cgroup'} is not a single well-formed cgroup v2 record; "
                     "cannot attribute the instance's GPU processes")
        held = f"the GPU device is held by: python3 pid 610 ({self.kfd})"
        spoofs = (("delegated user scope", f"0::/user.slice/user-1000.slice/user@1000.service/app.slice/docker-{cid}.scope", held),
                  ("delegated non-user slice", f"0::/system.slice/delegated.service/docker-{cid}.scope", held),
                  ("prefixed name", f"0::/system.slice/xdocker-{cid}.scope", held),
                  ("suffixed name", f"0::/system.slice/docker-{cid}.scope.evil", held),
                  ("parent of the scope", "0::/system.slice", held),
                  ("dot-dot below the scope", f"0::/system.slice/docker-{cid}.scope/../other", malformed),
                  ("control characters forging a record (CR)", f"0::/user.slice/user-1000.slice/x\r0::/system.slice/docker-{cid}.scope", malformed),
                  ("vertical tab in the path", f"0::/user.slice/user-1000.slice/x\x0b0::/system.slice/docker-{cid}.scope", malformed),
                  ("LF forging a second record", f"0::/user.slice/user-1000.slice/x\n0::/system.slice/docker-{cid}.scope", malformed),
                  ("a cgroupfs-style two-record hybrid", f"12:cpuset:/x\n0::/system.slice/docker-{cid}.scope", malformed),
                  ("trailing LF-only name", f"0::/system.slice/docker-{cid}.scope\n", malformed))
        permits = {"workstation": lambda: self.write_handoff4(),
                   "shared-probe": lambda: self.write_handoff4(mode="shared-probe", external_identities=[desktop]),
                   "exclusive": lambda: self.write_handoff4(mode="exclusive")}
        for mode, make in permits.items():
            with self.subTest(mode):
                if mode == "exclusive":
                    shutil.rmtree(self.proc / "7001")            # exclusive admits no desktop render holder
                make()
                self.assertIsNone(run_watch(max_ticks=4))        # own holders admitted, nothing stopped
                self.assertEqual(self.calls, [])
                self.assertEqual(ready.read_text(), tok)
                for name, cgroup, reason in spoofs:
                    with self.subTest(mode=mode, spoof=name):
                        make()
                        def add_spoof(s, cgroup=cgroup):
                            self.fake_proc(610, "python3", ["python3", "train.py"], uid=1000, fds=[str(self.kfd)],
                                           cgroup=cgroup)
                        expect(reason, sleep=add_spoof)
                        shutil.rmtree(self.proc / "610")
        # the state's Pid is not consulted (there is none in the container list): a container
        # listing with another container's running state does not widen this instance's scope
        self.write_handoff4()
        other = "ef" * 32
        self.fake_container("other", other)
        self.fake_proc(610, "python3", ["python3", "train.py"], uid=1000, fds=[str(self.kfd)],
                       cgroup=f"0::/system.slice/docker-{other}.scope")
        expect(held)
        shutil.rmtree(self.proc / "610")
        self.docker_containers.pop(other)
        # a container that is not running gets no exemption: its old holders are external
        self.fake_container("qwen38-27b", cid, running=False)
        self.calls.clear()
        got = run_watch()
        self.assertTrue(got and got.startswith("the GPU device is held by:")
                        and "pid 800" in got and "pid 801" in got, got)
        self.assertEqual(self.calls, [["stop", "raytone-engine@qwen38-27b.service"]])

    def test_docker_layout_requires_systemd_driver_and_a_trusted_daemon_config(self):
        def layout(info, **kw):
            kw.setdefault("docker_info", lambda path: dict(info))
            kw.setdefault("config_path", self.docker_config)       # absent unless created below
            return helper._docker_layout("sock", **kw)

        # the supported layout: systemd cgroup driver, default cgroup parent, trusted config
        self.assertEqual(layout({"DockerRootDir": "/var/lib/docker", "CgroupDriver": "systemd"}),
                         ("sock", "/system.slice/docker-"))
        self.assertEqual(layout({"DockerRootDir": "/srv/docker/", "CgroupDriver": "systemd"})[1],
                         "/system.slice/docker-")
        # only the systemd cgroup driver is supported (cgroupfs and unknown drivers refuse)
        for driver in ("cgroupfs", None, "", "SYSTEMD"):
            with self.subTest(driver=driver):
                with self.assertRaisesRegex(helper.HelperError, r"cgroup driver is .*only the systemd cgroup driver is supported"):
                    layout({"DockerRootDir": "/var/lib/docker", "CgroupDriver": driver})
        # unusable data roots
        for root in ("relative/path", "/srv/../x", "", 7, None):
            with self.subTest(root=root):
                with self.assertRaisesRegex(helper.HelperError, "unusable data root"):
                    layout({"DockerRootDir": root, "CgroupDriver": "systemd"})
        # the daemon cannot be asked: fail closed
        def broken(path):
            raise helper.HelperError(f"cannot query the Docker daemon at {path}: refused")
        with self.assertRaisesRegex(helper.HelperError, "cannot query the Docker daemon"):
            layout({}, docker_info=broken)
        # the root-owned daemon configuration is cross-checked: a cgroup-parent is not supported,
        # and a configuration that is not a trusted root-owned JSON object refuses the layout
        good = {"DockerRootDir": "/var/lib/docker", "CgroupDriver": "systemd"}
        cfg = self.docker_config
        cfg.write_text(json.dumps({"cgroup-parent": "/custom"}))
        with self.assertRaisesRegex(helper.HelperError, "cgroup-parent '/custom'; only Docker's default cgroup parent"):
            layout(good, fstat=root_fstat())
        cfg.write_text("{oops")
        with self.assertRaisesRegex(helper.HelperError, "/daemon.json is not a root-owned JSON object"):
            layout(good, fstat=root_fstat())
        cfg.write_text(json.dumps({"data-root": "/srv/docker", "log-driver": "json-file"}))
        self.assertEqual(layout(good, fstat=root_fstat())[1], "/system.slice/docker-")
        cfg.write_text(json.dumps({"cgroup-parent": ""}))
        self.assertEqual(layout(good, fstat=root_fstat())[1], "/system.slice/docker-")
        cfg.write_text(json.dumps({"cgroup-parent": ""}))
        with self.assertRaisesRegex(helper.HelperError, "/daemon.json is not a root-owned JSON object"):
            layout(good, fstat=lambda fd: root_fstat(uid=1000)(fd))   # not root-owned (also when run as root)
        with self.assertRaisesRegex(helper.HelperError, "/daemon.json is not a root-owned JSON object"):
            layout(good, fstat=root_fstat(mode=0o664))               # group-writable
        cfg.unlink()
        # an unsupported or untrusted layout refuses the start before anything is stopped or started
        self.write_handoff4()
        def unsupported():
            raise helper.HelperError("Docker's cgroup driver is 'cgroupfs'; only the systemd cgroup driver is supported")
        with self.assertRaisesRegex(helper.HelperError, r"cgroup driver is 'cgroupfs'"):
            self.start(amd_gpu_spec(), docker_layout=unsupported)
        self.assertEqual(self.calls, [])
        self.assertFalse((self.run / "instances").exists())

    def test_container_scope_comes_from_the_docker_daemon_api(self):
        cid1, cid2 = "1a" * 32, "2b" * 32
        call = lambda iid="qwen38-27b", prefix="/system.slice/docker-": helper._instance_cgroup_scope(
            iid, info_path="sock", docker_get=self.docker_get, scope_prefix=prefix)
        self.assertIsNone(call())                                      # no container
        self.fake_container("qwen38-27b", cid1)
        self.assertEqual(call(), f"/system.slice/docker-{cid1}.scope".encode("ascii"))
        self.assertIsNone(call("other"))                               # another instance's container
        self.fake_container("qwen38-27b", cid1, running=False)         # not running: no exemption
        self.assertIsNone(call())
        self.fake_container("qwen38-27b", cid1)
        self.fake_container("qwen38-27b", cid2)                        # two with the same name: refused
        with self.assertRaisesRegex(helper.HelperError, "more than one Docker container is named raytone-qwen38-27b"):
            call()
        self.docker_containers.clear()
        self.fake_container("qwen38-27b", cid1, parent="/custom")      # per-container cgroup parent: refused
        with self.assertRaisesRegex(helper.HelperError, "container raytone-qwen38-27b uses cgroup parent '/custom'; "
                                    "only Docker's default cgroup parent is supported"):
            call()
        # the daemon's answers are validated, not trusted blindly
        self.docker_containers.clear()
        def gets(listing):
            def g(path, socket_path=None):
                if path == "/containers/json?all=1":
                    return listing
                raise AssertionError(path)
            return g
        bad_listing = lambda: helper._instance_cgroup_scope("qwen38-27b", info_path="sock", docker_get=gets({}),
                                                            scope_prefix="/system.slice/docker-")
        with self.assertRaisesRegex(helper.HelperError, "unexpected container list"):
            bad_listing()
        bad_id = [{"Id": "not-a-digest", "Names": ["/raytone-qwen38-27b"], "State": "running"}]
        with self.assertRaisesRegex(helper.HelperError, "invalid ID for container raytone-qwen38-27b"):
            helper._instance_cgroup_scope("qwen38-27b", info_path="sock", docker_get=gets(bad_id),
                                          scope_prefix="/system.slice/docker-")
        bad_names = [{"Id": cid1, "Names": "/raytone-qwen38-27b", "State": "running"}]
        with self.assertRaisesRegex(helper.HelperError, "container without names"):
            helper._instance_cgroup_scope("qwen38-27b", info_path="sock", docker_get=gets(bad_names),
                                          scope_prefix="/system.slice/docker-")
        # an unusable layout prefix is refused
        self.fake_container("qwen38-27b", cid1)
        for prefix in ("system.slice/docker-", "/system.slice/docker-/", "/system.slice/../docker-", 7, "", "/"):
            with self.subTest(prefix=prefix):
                with self.assertRaisesRegex(helper.HelperError, "unusable Docker scope prefix"):
                    call(prefix=prefix)

    def test_cgroup_v2_record_parsing_is_strict(self):
        parse = helper._parse_cgroup_v2
        self.assertEqual(parse(b"0::/system.slice/docker-abc.scope\n"), b"/system.slice/docker-abc.scope")
        self.assertEqual(parse(b"0::/"), b"/")
        # a process exiting while its cgroup is read delivers nothing usable: not attributed
        self.fake_proc(611, "python3", ["python3", "x.py"], uid=1000, cgroup="")
        self.assertIsNone(helper._cgroup_path(self.proc, 611))
        # anything else that is not exactly one well-formed v2 record is refused
        for name, data in (("empty", b""), ("no trailing LF only", b"0::/a\n0::/b\n"),
                           ("v1 hybrid", b"12:cpuset:/x\n0::/y\n"), ("v1 only", b"2:cpu,cpuacct:/x\n"),
                           ("no hierarchy 0", b"1::/x\n"), ("controllers set", b"0:cpu:/x\n"),
                           ("relative path", b"0::x\n"), ("dot component", b"0::/a/./b\n"),
                           ("dot-dot component", b"0::/a/../b\n"), ("empty component", b"0::/a//b\n"),
                           ("CR inside", b"0::/a\rb\n"), ("VT inside", b"0::/a\x0bb\n"),
                           ("DEL inside", b"0::/a\x7fb\n"), ("blank line", b"0::/a\n\n"),
                           ("no colon", b"0:/a\n")):
            with self.subTest(name):
                self.assertIsNone(parse(data), name)
        # a live process with such a file fails the attribution closed (raises, not "external")
        self.fake_proc(612, "python3", ["python3", "x.py"], uid=1000, cgroup="0::/a/../b")
        with self.assertRaisesRegex(helper.HelperError, "not a single well-formed cgroup v2 record"):
            helper._in_container_scope(self.proc, 612, b"/system.slice/docker-c.scope")

    def test_instance_gpu_usage_attributes_clients_and_refuses_ambiguity(self):
        def fdinfo(cid, gtt, pdev="0000:66:00.0"):
            return f"drm-driver:\tamdgpu\ndrm-client-id:\t{cid}\ndrm-pdev:\t{pdev}\ndrm-total-gtt:\t{gtt} KiB\n"
        # our engine's render-node client: 600 MiB, counted
        self.fake_proc(800, "llama-server", ["llama-server"], fds=[str(self.kfd), "/dev/dri/renderD128"],
                       fdinfo={"4": fdinfo(43, 614400)})
        self.assertEqual(helper.instance_gpu_usage(self.plat, proc_root=self.proc), 614400 * 1024)
        # a Strata client named by the permit (verified identity) is excluded
        ident = helper.ExternalIdentity("strata", 23352, 1234, 1000, "/opt/strata/bin/strata")
        self.fake_proc(23352, "strata", ["/opt/strata/bin/strata"], uid=1000, fds=["/dev/dri/renderD128"],
                       fdinfo={"3": fdinfo(41, 33554432)})
        allowed = {23352: ident}
        self.assertEqual(helper.instance_gpu_usage(self.plat, proc_root=self.proc, allowed=allowed), 614400 * 1024)
        # the same DRM client seen in a second process is counted once (grouped by client id)
        self.fake_proc(801, "llama-server", ["llama-server"], fds=["/dev/dri/renderD128"],
                       fdinfo={"3": fdinfo(43, 614400)})
        self.assertEqual(helper.instance_gpu_usage(self.plat, proc_root=self.proc, allowed=allowed), 614400 * 1024)
        # a client shared between the allowed Strata pid and another process is unattributable
        self.fake_proc(700, "worker", ["worker"], fds=["/dev/dri/renderD128"], fdinfo={"3": fdinfo(41, 33554432)})
        self.assertIsNone(helper.instance_gpu_usage(self.plat, proc_root=self.proc, allowed=allowed))
        shutil.rmtree(self.proc / "700")
        # a DRM fd whose fdinfo is missing or has no drm-total-gtt: unattributable
        self.fake_proc(802, "worker", ["worker"], fds=["/dev/dri/renderD128"])
        self.assertIsNone(helper.instance_gpu_usage(self.plat, proc_root=self.proc, allowed=allowed))
        self.fake_proc(802, "worker", ["worker"], fds=["/dev/dri/renderD128"],
                       fdinfo={"3": "drm-client-id:\t44\ndrm-pdev:\t0000:66:00.0\n"})
        self.assertIsNone(helper.instance_gpu_usage(self.plat, proc_root=self.proc, allowed=allowed))
        # a DRM descriptor whose fdinfo does not name its device (driver is still amdgpu) is not
        # assumed to be another card; likewise one without a driver
        self.fake_proc(802, "worker", ["worker"], fds=["/dev/dri/renderD128"],
                       fdinfo={"3": "drm-driver:\tamdgpu\ndrm-client-id:\t44\ndrm-total-gtt:\t44 KiB\n"})
        self.assertIsNone(helper.instance_gpu_usage(self.plat, proc_root=self.proc, allowed=allowed))
        self.fake_proc(802, "worker", ["worker"], fds=["/dev/dri/renderD128"],
                       fdinfo={"3": "drm-pdev:\t0000:66:00.0\ndrm-client-id:\t44\ndrm-total-gtt:\t44 KiB\n"})
        self.assertIsNone(helper.instance_gpu_usage(self.plat, proc_root=self.proc, allowed=allowed))
        # another PCI device's client is ignored; a non-DRM fd is not read as fdinfo
        self.fake_proc(23352, "strata", ["/opt/strata/bin/strata"], uid=1000, fds=["/dev/dri/renderD128"],
                       fdinfo={"3": fdinfo(41, 33554432)})
        self.fake_proc(802, "worker", ["worker"], fds=["/dev/null", "/dev/dri/renderD129"],
                       fdinfo={"4": fdinfo(45, 999999, pdev="0000:67:00.0")})
        self.assertEqual(helper.instance_gpu_usage(self.plat, proc_root=self.proc, allowed=allowed), 614400 * 1024)
        # unreadable fd table of a live process, or an unreadable proc root: unattributable
        os.chmod(self.proc / "800" / "fd", 0)
        try:
            self.assertIsNone(helper.instance_gpu_usage(self.plat, proc_root=self.proc, allowed=allowed))
        finally:
            os.chmod(self.proc / "800" / "fd", 0o755)
        self.assertIsNone(helper.instance_gpu_usage(self.plat, proc_root=self.proc / "missing"))
        # a readlink ENOENT whose link still exists is a race (the descriptor number reused
        # meanwhile, as seen with gVisor sentries here): it is read again, never taken as an
        # unattributable client.  A client of its own (id 46, 200 MiB) shows the skip: a masked
        # read would lose that client from the total instead of counting it
        self.fake_proc(803, "llama-server", ["llama-server"], fds=["/dev/dri/renderD128"],
                       fdinfo={"3": fdinfo(46, 204800)})
        expected = (614400 + 204800) * 1024
        self.assertEqual(helper.instance_gpu_usage(self.plat, proc_root=self.proc, allowed=allowed), expected)
        real_readlink = os.readlink
        calls = []

        def raced(fd):
            calls.append(str(fd))
            if str(fd) == str(self.proc / "803" / "fd" / "3") and calls.count(str(fd)) == 1:
                raise FileNotFoundError(fd)
            return real_readlink(fd)
        with patch.object(helper.os, "readlink", side_effect=raced):
            self.assertEqual(helper.instance_gpu_usage(self.plat, proc_root=self.proc, allowed=allowed), expected)
        self.assertEqual(calls.count(str(self.proc / "803" / "fd" / "3")), 2)
        shutil.rmtree(self.proc / "803")
        # the allowed pid changed identity: unattributable, never zero (last, so it masks nothing)
        self.fake_proc(23352, "strata", ["/opt/strata/bin/strata"], uid=0, fds=["/dev/dri/renderD128"],
                       fdinfo={"3": fdinfo(41, 33554432)})
        self.assertIsNone(helper.instance_gpu_usage(self.plat, proc_root=self.proc, allowed=allowed))

    def test_watch_supervisor_enforces_permit_expiry_revocation_and_budgets(self):
        spec_json = spec.load(amd_gpu_spec()).to_json()
        reg = self.run / "instances"
        reg.mkdir(parents=True, exist_ok=True)
        entry = reg / "qwen38-27b.json"
        tok = "a" * 32
        report = self.run / f"qwen38-27b.{tok[:8]}.watch.json"
        ready = self.run / "qwen38-27b.watch-ready"
        token_file = self.run / "qwen38-27b.watch-token"
        cap_file = self.run / "qwen38-27b.watch-cap"

        def run_watch(**over):
            self.calls.clear()
            if report.exists():
                report.unlink()
            entry.write_text(spec_json)
            token_file.write_text(tok)
            cap_file.write_text("64")
            t = {"v": 1000}
            kw = dict(token=tok, run_dir=self.run, handoff_path=self.handoff,
                      hostname="raytone-gmktec-evox3", platform_probe=lambda: self.plat, systemctl=self.calls.append,
                      now=lambda: t["v"], sleep=lambda s: t.__setitem__("v", t["v"] + 100), poll=1.0,
                      handoff_fstat=root_fstat(), usage=lambda plat: (self.gtt_total, self.gtt_used, self.mem_avail),
                      instance_usage=lambda plat, proc_root, allowed: self.instance_used,
                      proc_root=self.proc, kfd_node=self.kfd, docker_layout=self.docker_layout, docker_get=self.docker_get, lock_path=self.lock, max_ticks=8)
            kw.update(over)
            return helper.watch("qwen38-27b", **kw)

        self.write_handoff()
        # normal end: the engine exits and its ExecStopPost unregisters it; the supervisor writes
        # the ready marker on its first good tick and returns None without stopping anything
        def unregister(s):
            entry.unlink()
        self.assertIsNone(run_watch(max_ticks=4, sleep=unregister))
        self.assertEqual(self.calls, [])
        self.assertEqual(ready.read_text(), tok)
        self.assertFalse(report.exists())
        # a newer generation's token supersedes this supervisor: it yields without touching anything
        def supersede(s):
            token_file.write_text("b" * 32)
        self.assertIsNone(run_watch(max_ticks=4, sleep=supersede))
        self.assertEqual(self.calls, [])
        self.assertTrue(entry.exists())
        self.assertEqual(json.loads(entry.read_text())["id"], "qwen38-27b")

        def expect(reason, **over):
            self.calls.clear()
            if ready.exists():
                ready.unlink()
            got = run_watch(**over)
            self.assertEqual(got, reason)
            self.assertEqual(self.calls, [["stop", "raytone-engine@qwen38-27b.service"]])
            self.assertFalse(entry.exists())                     # two-phase stop removed the registration
            self.assertFalse(token_file.exists())
            self.assertFalse(ready.exists())
            self.assertFalse(cap_file.exists())
            self.assertEqual(json.loads(report.read_text())["stopped_reason"], reason)
            self.assertEqual(json.loads(report.read_text())["token"], tok)

        # a first tick that already fails stops the engine and never writes the ready marker
        self.write_handoff(expires=950)
        self.calls.clear()
        if ready.exists():
            ready.unlink()
        self.assertEqual(run_watch(max_ticks=2), "the GPU permit expired")
        self.assertFalse(ready.exists())
        self.assertEqual(self.calls, [["stop", "raytone-engine@qwen38-27b.service"]])
        # permit expiry while the engine runs (expires 1250; ticks at 1000, 1100, ...)
        self.write_handoff(expires=1250)
        expect("the GPU permit expired")
        # permit removed (revoked)
        self.write_handoff()
        self.handoff.unlink()
        expect("the GPU permit is removed or invalid")
        # permit replaced so it no longer admits the registered instance
        self.write_handoff()
        def rewrite(s):
            self.write_handoff(profile={"memory_gib": 1})
        expect("memory_gib 64 is outside the GPU permit qwen3-probe (max 1)", sleep=rewrite)
        # a permit that only tightens max_tokens: the running guard still enforces the old cap
        self.write_handoff()
        def tighten_cap(s):
            self.write_handoff(profile={"max_tokens": 16})
        expect("the GPU permit changed the generation cap; the running engine enforces the cap it was started with (64)",
               sleep=tighten_cap)
        # the instance's attributed GPU memory over the 2 GiB budget (Strata freeing GTT cannot mask it)
        self.write_handoff()
        expect("the instance's attributed GPU usage 3221225472 B is over the 2 GiB budget",
               instance_usage=lambda plat, proc_root, allowed: 3 * (1 << 30))
        # attributed usage that cannot be determined is never zero
        self.write_handoff()
        expect("the GPU usage of this instance cannot be attributed",
               instance_usage=lambda plat, proc_root, allowed: None)
        # GTT free pool under the 32 GiB floor
        self.write_handoff()
        expect("GTT free 32212254720 B is under the 32 GiB floor",
               usage=lambda plat: (40 * (1 << 30), 10 * (1 << 30), self.mem_avail))
        # host MemAvailable under the 32 GiB floor
        self.write_handoff()
        expect("host MemAvailable 30064771072 B is under the 32 GiB floor",
               usage=lambda plat: (self.gtt_total, self.gtt_used, 28 * (1 << 30)))
        # telemetry unreadable
        self.write_handoff()
        expect("the GPU telemetry cannot be read", usage=lambda plat: None)
        # deadline from start (300 s)
        self.write_handoff(expires=5000)
        expect("the permit deadline of 300 s has passed")
        # a supervisor that cannot probe the platform fails closed and stops the engine
        self.write_handoff()
        def boom_plat():
            raise RuntimeError("sysfs gone")
        expect("the platform cannot be probed: sysfs gone", platform_probe=boom_plat)
        # a failing stop keeps the state and is retried on the next tick
        self.write_handoff(expires=950)
        if ready.exists():
            ready.unlink()
        self.calls.clear()
        attempts = {"left": 1}
        def flaky(args):
            self.calls.append(args)
            if attempts["left"]:
                attempts["left"] -= 1
                raise subprocess.CalledProcessError(1, ["systemctl", *args])
        self.assertEqual(run_watch(max_ticks=3, systemctl=flaky), "the GPU permit expired")
        self.assertEqual(self.calls, [["stop", "raytone-engine@qwen38-27b.service"],
                                      ["stop", "raytone-engine@qwen38-27b.service"]])
        self.assertFalse(entry.exists() or token_file.exists())

    def test_default_watcher_is_a_transient_systemd_unit_with_a_ready_handshake(self):
        tok = "0123456789abcdef0123456789abcdef"
        seen = []
        self.run.mkdir(parents=True, exist_ok=True)
        ready = self.run / "qwen38-27b.watch-ready"

        class R:
            def __init__(self, rc, err=""):
                self.returncode, self.stdout, self.stderr = rc, "", err

        def run(argv, **kw):
            seen.append(argv)
            if len(seen) == 1:
                ready.write_text(tok)          # the supervisor reports ready for this token
            return R(1, "Failed to start transient service unit") if len(seen) > 1 else R(0)
        helper._default_watcher_start("qwen38-27b", tok, run_dir=self.run, run=run, sleep=lambda s: None,
                                      monotonic=lambda: 0.0)
        self.assertEqual(seen[0], ["systemd-run", "--quiet", "--collect",
                                   "--unit=raytone-watch-qwen38-27b-01234567.service",
                                   "--description=Raytone Models GPU permit supervisor",
                                   "-p", f"ExecStopPost=/usr/lib/raytone-models/raytone-models-helper "
                                         f"watch-ended qwen38-27b {tok}",
                                   "/usr/lib/raytone-models/raytone-models-helper", "watch", "qwen38-27b",
                                   "--token", tok])
        with self.assertRaisesRegex(helper.HelperError, "systemd-run failed"):
            helper._default_watcher_start("qwen38-27b", tok, run_dir=self.run, run=run, sleep=lambda s: None,
                                          monotonic=lambda: 0.0)

        def mono(*seq):
            it = iter(seq)
            return lambda: next(it)

        def run_ok(argv, **kw):
            seen.append(argv)
            return R(0)
        # systemd-run succeeds but the supervisor never reports ready: the handshake times out
        ready.unlink()
        with self.assertRaisesRegex(helper.HelperError, "did not become ready within 15s"):
            helper._default_watcher_start("qwen38-27b", tok, run_dir=self.run, run=run_ok, sleep=lambda s: None,
                                          monotonic=mono(0.0, 0.5, 20.0), ready_timeout=15.0)
        # a stale ready marker of another generation does not satisfy the handshake
        ready.write_text("f" * 32)
        with self.assertRaisesRegex(helper.HelperError, "did not become ready within 15s"):
            helper._default_watcher_start("qwen38-27b", tok, run_dir=self.run, run=run_ok, sleep=lambda s: None,
                                          monotonic=mono(0.0, 0.5, 20.0), ready_timeout=15.0)

    def test_stop_is_two_phase_and_generation_checked(self):
        self.write_handoff()
        self.start(amd_gpu_spec())
        tok = self.watchers[0][1]
        entry = self.run / "instances" / "qwen38-27b.json"
        token_file = self.run / "qwen38-27b.watch-token"
        ready = self.run / "qwen38-27b.watch-ready"
        ready.write_text(tok)
        self.calls.clear()
        # wrong generation: nothing is stopped or removed
        self.assertFalse(helper.stop("qwen38-27b", **self.paths, expected_token="b" * 32))
        self.assertEqual(self.calls, [])
        self.assertTrue(entry.exists() and token_file.exists() and ready.exists())
        # a failing systemctl stop keeps the registration and the token for a retry
        def failing(args):
            self.calls.append(args)
            raise subprocess.CalledProcessError(1, ["systemctl", *args])
        with self.assertRaises(subprocess.CalledProcessError):
            helper.stop("qwen38-27b", **{**self.paths, "systemctl": failing})
        self.assertTrue(entry.exists() and token_file.exists() and ready.exists())
        self.calls.clear()
        # matching generation: the unit is stopped first, then the files go
        self.assertTrue(helper.stop("qwen38-27b", **self.paths, expected_token=tok))
        self.assertEqual(self.calls, [["stop", "raytone-engine@qwen38-27b.service"]])
        self.assertFalse(entry.exists() or token_file.exists() or ready.exists())

    def test_watch_ended_stops_only_its_own_generation(self):
        self.write_handoff()
        self.start(amd_gpu_spec())
        tok = self.watchers[0][1]
        entry = self.run / "instances" / "qwen38-27b.json"
        token_file = self.run / "qwen38-27b.watch-token"
        ready = self.run / "qwen38-27b.watch-ready"
        ready.write_text(tok)
        self.calls.clear()
        # a newer generation owns the registration: the old callback is a no-op
        self.assertEqual(helper.watch_ended("qwen38-27b", "b" * 32, **self.paths), "superseded")
        self.assertEqual(self.calls, [])
        self.assertTrue(entry.exists() and token_file.exists())
        # the registered generation lost its supervisor: the engine is stopped and the state removed
        self.assertEqual(helper.watch_ended("qwen38-27b", tok, **self.paths), "stopped")
        self.assertEqual(self.calls, [["stop", "raytone-engine@qwen38-27b.service"]])
        self.assertFalse(entry.exists() or token_file.exists() or ready.exists())
        # normal exit (the instance already unregistered itself): only this generation's files go
        ready.write_text(tok)
        token_file.write_text(tok)
        (self.run / "qwen38-27b.watch-cap").write_text("64")
        self.assertEqual(helper.watch_ended("qwen38-27b", tok, **self.paths), "clean")
        self.assertEqual(self.calls, [["stop", "raytone-engine@qwen38-27b.service"]])
        self.assertFalse(ready.exists() or token_file.exists() or (self.run / "qwen38-27b.watch-cap").exists())
        # the same clean-up is refused when the registration exists without any generation token
        entry.write_text(spec.load(amd_gpu_spec()).to_json())
        with self.assertRaisesRegex(helper.HelperError, "no generation token"):
            helper.watch_ended("qwen38-27b", tok, **self.paths)
        self.assertTrue(entry.exists())                       # never stopped without a generation proof
        entry.unlink()
        # a failing systemctl stop is retried while the callback still owns the generation
        entry.write_text(spec.load(amd_gpu_spec()).to_json())
        token_file.write_text(tok)
        self.calls.clear()
        attempts = {"left": 1}

        def flaky(args):
            self.calls.append(args)
            if attempts["left"]:
                attempts["left"] -= 1
                raise subprocess.CalledProcessError(1, ["systemctl", *args])
        sleeps = []
        self.assertEqual(helper.watch_ended("qwen38-27b", tok, **{**self.paths, "systemctl": flaky,
                                                                    "sleep": sleeps.append}), "stopped")
        self.assertEqual(self.calls, [["stop", "raytone-engine@qwen38-27b.service"]] * 2)
        self.assertEqual(sleeps, [0.5])
        self.assertFalse(entry.exists() or token_file.exists())
        # transient token unread inside the generation check: retried, not taken as superseded
        entry.write_text(spec.load(amd_gpu_spec()).to_json())
        token_file.write_text(tok)
        self.calls.clear()
        real_read = helper._read_text
        reads = {"n": 0}

        def flaky_read(path):
            if pathlib.Path(path) == token_file:
                reads["n"] += 1
                if reads["n"] == 2:
                    return None
            return real_read(path)
        sleeps = []
        with patch.object(helper, "_read_text", side_effect=flaky_read):
            self.assertEqual(helper.watch_ended("qwen38-27b", tok, **{**self.paths, "sleep": sleeps.append,
                                                                     "monotonic": iter([0.0, 0.1, 1.0]).__next__}),
                             "stopped")
        self.assertEqual(self.calls, [["stop", "raytone-engine@qwen38-27b.service"]])
        self.assertEqual(sleeps, [0.5])
        self.assertFalse(entry.exists() or token_file.exists())
        # gate contention: the callback waits while a start holds the gate, then stops
        entry.write_text(spec.load(amd_gpu_spec()).to_json())
        token_file.write_text(tok)
        held = open(self.lock, "a+")
        fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        sleeps = []

        def release(s):
            sleeps.append(s)
            fcntl.flock(held, fcntl.LOCK_UN)
            held.close()
        self.calls.clear()
        self.assertEqual(helper.watch_ended("qwen38-27b", tok, **{**self.paths, "sleep": release}), "stopped")
        self.assertEqual(sleeps, [0.5])
        self.assertEqual(self.calls, [["stop", "raytone-engine@qwen38-27b.service"]])
        # the wait is bounded: with the gate held past wait_s the callback fails loudly instead of
        # returning silently (the engine stays registered for a retry)
        entry.write_text(spec.load(amd_gpu_spec()).to_json())
        token_file.write_text(tok)
        held = open(self.lock, "a+")
        fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            with self.assertRaisesRegex(helper.HelperError, "GPU gate"):
                helper.watch_ended("qwen38-27b", tok, **{**self.paths, "sleep": lambda s: None,
                                                         "monotonic": iter([0.0, 1.0]).__next__, "wait_s": 0.5})
        finally:
            fcntl.flock(held, fcntl.LOCK_UN)
            held.close()
        self.assertTrue(entry.exists())

    def test_watch_attributes_only_strata_as_excluded(self):
        # shared-probe permit with a Strata identity and a desktop identity: the supervisor's
        # attribution may only exclude the Strata pid; desktop clients stay in the instance budget
        spec_json = spec.load(amd_gpu_spec()).to_json()
        reg = self.run / "instances"
        reg.mkdir(parents=True, exist_ok=True)
        (reg / "qwen38-27b.json").write_text(spec_json)
        tok = "c" * 32
        (self.run / "qwen38-27b.watch-token").write_text(tok)
        (self.run / "qwen38-27b.watch-cap").write_text("64")
        self.write_handoff(mode="shared-probe", external_identities=[
            {"kind": "strata", "pid": 23352, "starttime": 1234, "uid": 1000, "exe": "/opt/strata/bin/strata"},
            {"kind": "desktop", "pid": 1899, "starttime": 555, "uid": 1000, "exe": "/usr/bin/Hyprland"}])
        seen = {}

        def inst(plat, proc_root, allowed):
            seen["allowed"] = sorted(allowed)
            return 0
        self.assertEqual(helper.watch("qwen38-27b", token=tok, run_dir=self.run, handoff_path=self.handoff,
                                      hostname="raytone-gmktec-evox3", platform_probe=lambda: self.plat,
                                      systemctl=self.calls.append, now=lambda: 1000, sleep=lambda s: None,
                                      handoff_fstat=root_fstat(),
                                      usage=lambda plat: (self.gtt_total, self.gtt_used, self.mem_avail),
                                      instance_usage=inst, proc_root=self.proc, kfd_node=self.kfd,
                                      docker_layout=self.docker_layout, docker_get=self.docker_get, lock_path=self.lock,
                                      max_ticks=1), None)
        self.assertEqual(seen["allowed"], [23352])

    def test_helper_watch_command_line(self):
        a = helper.parse_args(["watch", "qwen38-27b", "--token", "a" * 32])
        self.assertEqual((a.command, a.id, a.token), ("watch", "qwen38-27b", "a" * 32))
        b = helper.parse_args(["watch-ended", "qwen38-27b", "a" * 32])
        self.assertEqual((b.command, b.id, b.token), ("watch-ended", "qwen38-27b", "a" * 32))
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            helper.parse_args(["watch", "qwen38-27b"])


    def test_unreadable_proc_or_fd_table_refuses(self):
        self.write_handoff()
        with self.assertRaisesRegex(helper.HelperError, "cannot inspect"):
            self.start(amd_gpu_spec(), proc_root=str(self.proc / "missing"))
        self.fake_proc(600, "raytone-engine", ["docker", "run"])      # fd dir created, then removed
        (self.proc / "600" / "fd").rmdir()
        with self.assertRaisesRegex(helper.HelperError, "cannot read"):
            self.start(amd_gpu_spec())

    def test_run_argv_double_gate_and_amd_device_injection(self):
        self.write_handoff()
        self.start(amd_gpu_spec())
        argv = helper.run_argv("qwen38-27b", **self.paths)
        self.assertIn("--device=/dev/kfd", argv)
        self.assertIn(f"--device={self.render}", argv)
        self.assertNotIn("--device=nvidia.com/gpu=all", argv)
        self.assertIn(DIGEST, argv)
        # the permit's generation cap is passed to llama-server as its default --n-predict
        self.assertEqual(argv[-2:], ["--n-predict", "64"])
        # ExecStart re-checks the opt-in
        with self.assertRaisesRegex(helper.HelperError, "disabled"):
            helper.run_argv("qwen38-27b", **{**self.paths, "policy_loader": lambda: platform_mod.Policy(False)})
        # ExecStart re-checks the handoff window
        self.handoff.unlink()
        with self.assertRaisesRegex(helper.HelperError, "handoff"):
            helper.run_argv("qwen38-27b", **self.paths)
        # ExecStart re-checks external GPU work
        self.write_handoff()
        self.fake_proc(23352, "strata-host", ["/opt/strata/bin/strata", "--serve"])
        with self.assertRaisesRegex(helper.HelperError, "external GPU work"):
            helper.run_argv("qwen38-27b", **self.paths)
        # while the first ExecStart holds the run lock (tagged with its instance id), a second
        # ExecStart and a start of a DIFFERENT instance are refused
        shutil.rmtree(self.proc / "23352")
        self.assertEqual(helper._run_lock_info(self.run_lock), "qwen38-27b")
        with self.assertRaisesRegex(helper.HelperError, "already running"):
            helper.run_argv("qwen38-27b", **self.paths)
        with self.assertRaisesRegex(helper.HelperError, r"already running \(qwen38-27b\)"):
            self.start(amd_gpu_spec(id="other", served_name="other", port=18002))

    def test_start_waits_for_execstart_then_releases_the_gate(self):
        self.write_handoff()

        def systemctl(args):
            self.calls.append(args)
            if args[0] == "start":
                helper._RUN_LOCK_FDS.append(helper._acquire_run_lock(self.run_lock, "qwen38-27b"))
        self.start(amd_gpu_spec(), systemctl=systemctl, run_wait=1.0, sleep=lambda s: None)
        self.assertEqual(self.calls, [["start", "raytone-engine@qwen38-27b.service"]])
        self.assertEqual(helper._run_lock_info(self.run_lock), "qwen38-27b")
        with self.assertRaisesRegex(helper.HelperError, r"already running \(qwen38-27b\)"):
            self.start(amd_gpu_spec(id="other", served_name="other", port=18002))

    def test_replacing_the_same_instance_stops_the_old_engine_and_waits_for_its_release(self):
        self.write_handoff()
        self.start(amd_gpu_spec())              # registers the instance (run_wait=0: no ExecStart yet)
        self.calls.clear()
        old = helper._acquire_run_lock(self.run_lock, "qwen38-27b")
        helper._RUN_LOCK_FDS.append(old)
        # the old engine's container is alive: its process holds the render node
        self.fake_proc(800, "raytone-engine", ["docker", "run"], fds=[str(self.render)])

        def systemctl(args):
            self.calls.append(args)
            if args[0] == "start":
                helper._RUN_LOCK_FDS.append(helper._acquire_run_lock(self.run_lock, "qwen38-27b"))

        def sleep(_):
            # `systemctl stop` ends the old unit: its process exits, releasing the device and lock
            old.close()
            helper._RUN_LOCK_FDS.remove(old)
            shutil.rmtree(self.proc / "800")
        self.start(amd_gpu_spec(), systemctl=systemctl, run_wait=1.0, sleep=sleep)
        self.assertEqual(self.calls, [["stop", "raytone-engine@qwen38-27b.service"],
                                      ["start", "raytone-engine@qwen38-27b.service"],
                                      ["stop", f"raytone-watch-qwen38-27b-{self.watchers[0][1][:8]}.service"]])
        self.assertEqual(helper._run_lock_info(self.run_lock), "qwen38-27b")
        self.assertEqual(self.watchers[1][0], "qwen38-27b")
        self.assertNotEqual(self.watchers[0][1], self.watchers[1][1])

    def test_replacement_that_never_releases_the_device_is_refused(self):
        self.write_handoff()
        self.start(amd_gpu_spec())
        self.calls.clear()
        old = helper._acquire_run_lock(self.run_lock, "qwen38-27b")
        helper._RUN_LOCK_FDS.append(old)
        with self.assertRaisesRegex(helper.HelperError, "did not release the GPU"):
            self.start(amd_gpu_spec(), run_wait=0.05, sleep=lambda s: None)
        self.assertEqual(self.calls, [["stop", "raytone-engine@qwen38-27b.service"]])

    def test_unreadable_cmdline_fd_table_or_fd_link_refuses(self):
        self.write_handoff()
        self.fake_proc(700, "worker", ["worker"])
        (self.proc / "700" / "cmdline").unlink()
        with self.assertRaisesRegex(helper.HelperError, "cannot read .*cmdline"):
            self.start(amd_gpu_spec())
        shutil.rmtree(self.proc / "700")
        self.fake_proc(701, "worker", ["worker"], fds=["/dev/null"])
        fd_dir = self.proc / "701" / "fd"
        os.chmod(fd_dir, 0)
        try:
            with self.assertRaisesRegex(helper.HelperError, "cannot read"):
                self.start(amd_gpu_spec())
        finally:
            os.chmod(fd_dir, 0o755)
        self.assertEqual(self.calls, [])

    def test_run_lock_is_tagged_and_survives_exec(self):
        import sys
        import core
        root = str(pathlib.Path(core.__file__).resolve().parents[1])
        code = ("import os, sys\n"
                "sys.path.insert(0, sys.argv[2])\n"
                "from core import helper\n"
                "f = helper._acquire_run_lock(sys.argv[1], 'qwen38-27b')\n"
                "os.execv(sys.executable, [sys.executable, '-c', 'import time; time.sleep(30)', 'exec-marked'])\n")
        child = subprocess.Popen([sys.executable, "-c", code, str(self.run_lock), root])
        try:
            # wait for the child to have EXECed the marker program while still holding the lock
            executed = False
            for _ in range(200):
                cmd = pathlib.Path(f"/proc/{child.pid}/cmdline")
                try:
                    if b"\x00exec-marked" in cmd.read_bytes():
                        executed = True
                        break
                except OSError:
                    pass
                __import__("time").sleep(0.02)
            self.assertTrue(executed, "child never reached the exec'd program")
            self.assertEqual(helper._run_lock_info(self.run_lock), "qwen38-27b")
            self.assertIsNone(helper._run_lock_info(self.run_lock.parent / "absent.lock"))
            self.write_handoff()
            with self.assertRaisesRegex(helper.HelperError, r"already running \(qwen38-27b\)"):
                self.start(amd_gpu_spec(id="other", served_name="other", port=18002))
        finally:
            child.kill()
            child.wait(timeout=5)
        for _ in range(100):
            if helper._run_lock_info(self.run_lock) is None:
                break
            __import__("time").sleep(0.02)
        self.assertIsNone(helper._run_lock_info(self.run_lock))

    def test_start_fails_if_execstart_never_takes_the_run_lock(self):
        self.write_handoff()
        with self.assertRaisesRegex(helper.HelperError, "did not reach its ExecStart"):
            self.start(amd_gpu_spec(), run_wait=0.05, sleep=lambda s: None)
        self.assertEqual(self.calls[-1], ["stop", "raytone-engine@qwen38-27b.service"])
        self.assertFalse((self.run / "instances" / "qwen38-27b.json").exists())

    def test_cpu_engine_run_argv_has_no_device_and_needs_no_handoff(self):
        self.start(amd_cpu_spec())
        argv = helper.run_argv("kokoro-82m", **self.paths)
        self.assertIn("--cpus=4", argv)
        self.assertFalse(any(x.startswith("--device") for x in argv))

    def test_one_gpu_gate_at_a_time(self):
        self.write_handoff()
        with open(self.lock, "a+") as held:
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self.assertRaisesRegex(helper.HelperError, "GPU gate"):
                self.start(amd_gpu_spec())
        self.assertEqual(self.calls, [])

    def test_handoff_file_must_be_root_owned_and_not_group_writable(self):
        self.write_handoff()
        self.assertIsNotNone(helper.load_handoff(self.handoff, fstat=root_fstat()))
        self.assertIsNotNone(helper.load_handoff(self.handoff, fstat=root_fstat(mode=0o600)))
        for fstat in (root_fstat(uid=1000), root_fstat(mode=0o664), root_fstat(mode=0o646),
                      root_fstat(kind=stat.S_IFDIR | 0o755)):
            self.assertIsNone(helper.load_handoff(self.handoff, fstat=fstat))
        self.assertIsNone(helper.load_handoff(self.handoff.parent / "missing", fstat=root_fstat()))
        self.handoff.write_text(json.dumps({"schema": 2, "host": "h", "expires": 5}))
        self.assertIsNone(helper.load_handoff(self.handoff, fstat=root_fstat()))
        if os.name == "posix":
            link = self.handoff.parent / "link.json"
            link.symlink_to(self.handoff)
            self.assertIsNone(helper.load_handoff(link, fstat=root_fstat()))

    def test_external_gpu_users_scans_argv_and_comm(self):
        self.fake_proc(10, "python3", ["/home/u/.local/share/strata/terminal/1/python3", "-m", "serve.server"])
        self.fake_proc(11, "python3", ["python3", "-m", "strata_control.runtime"])
        self.fake_proc(12, "python3", ["python3", "-m", "unittest"])
        self.fake_proc(13, "gpuworks-agent", ["gpuworks-agent"])
        self.fake_proc(14, "llama-server", ["llama-server", "-m", "/hf/hub/models--x--y/strata-model.gguf"])
        self.fake_proc(15, "python3", ["python3", "/home/u/strata/server.py", "--port", "8080"])
        self.fake_proc(16, "stratagem", ["stratagem-ng", "--serve"])
        self.fake_proc(17, "python3", ["python3", "-c", "import strata"])
        self.fake_proc(18, "gpuworks-agentx", ["gpuworks-agentx"])
        kinds = {u["pid"]: u["kind"] for u in helper.external_gpu_users(self.proc)}
        self.assertEqual(kinds, {10: "strata", 11: "strata", 13: "gpuworks-agent", 15: "strata"})
        with self.assertRaises(helper.HelperError):
            helper.external_gpu_users(self.proc / "missing")

    def test_fd_link_gone_is_skipped_but_unreadable_link_refuses(self):
        self.fake_proc(30, "worker", ["worker"], fds=[str(self.kfd)])

        def vanished(fd):
            os.unlink(fd)              # the descriptor closed between listing and readlink
            raise FileNotFoundError(fd)
        with patch.object(helper.os, "readlink", side_effect=vanished):
            self.assertEqual(helper.device_holders([str(self.kfd)], self.proc), [])
        self.fake_proc(31, "worker2", ["worker2"], fds=[str(self.kfd)])
        with patch.object(helper.os, "readlink", side_effect=FileNotFoundError("boom")):
            with self.assertRaisesRegex(helper.HelperError, "cannot read fd link"):
                helper.device_holders([str(self.kfd)], self.proc)
        # a readlink ENOENT whose link still exists can be a race (the descriptor number was
        # reused between the listing and the read, as with gVisor sentries here): the link is
        # read again, and a transient failure gives the real target of the reused descriptor
        for pid in (30, 31):
            shutil.rmtree(self.proc / str(pid), ignore_errors=True)
        real_readlink = os.readlink
        self.fake_proc(32, "worker3", ["worker3"], fds=[str(self.kfd)])
        seen = []

        def reused(fd):
            seen.append(str(fd))
            if str(fd) == str(self.proc / "32" / "fd" / "3") and seen.count(str(fd)) == 1:
                raise FileNotFoundError(fd)      # the old descriptor closed, a new one took its number
            return real_readlink(fd)
        with patch.object(helper.os, "readlink", side_effect=reused):
            got = helper.device_holders([str(self.kfd), str(self.render)], self.proc)
        self.assertEqual([(h["pid"], h["device"]) for h in got], [(32, str(self.kfd))])
        self.assertEqual(seen.count(str(self.proc / "32" / "fd" / "3")), 2)   # one retry was enough
        # the retried link is a harmless one: not a holder, and the scan does not refuse
        self.fake_proc(33, "worker4", ["worker4"], fds=["/dev/null"])
        seen.clear()

        def reused_harmless(fd):
            seen.append(str(fd))
            if "/33/" in str(fd):
                return "/dev/null" if seen.count(str(fd)) > 1 else (_ for _ in ()).throw(FileNotFoundError(fd))
            return real_readlink(fd)
        with patch.object(helper.os, "readlink", side_effect=reused_harmless):
            got = helper.device_holders([str(self.kfd)], self.proc)
        self.assertEqual([(h["pid"], h["device"]) for h in got], [(32, str(self.kfd))])
        self.assertEqual(seen.count(str(self.proc / "33" / "fd" / "3")), 2)
        # a link that reads unreadable while it still exists on every attempt refuses
        shutil.rmtree(self.proc / "32")
        with patch.object(helper.os, "readlink", side_effect=FileNotFoundError("boom")) as rl:
            with self.assertRaisesRegex(helper.HelperError, "cannot read fd link"):
                helper.device_holders([str(self.kfd)], self.proc)
        self.assertEqual(rl.call_count, 3)       # worker4's fd: 3 attempts, then the scan refuses

    def test_device_holders_match_only_the_selected_nodes(self):
        self.fake_proc(20, "strata-host", ["strata-host"], fds=[str(self.kfd), "/dev/null"])
        self.fake_proc(21, "python3", ["python3", "x.py"], fds=["/dev/dri/renderD129"])
        got = helper.device_holders([str(self.kfd), str(self.render)], self.proc)
        self.assertEqual([(h["pid"], h["device"]) for h in got], [(20, str(self.kfd))])

    def test_engine_user_uses_real_supplementary_groups_on_amd(self):
        pw = types.SimpleNamespace(pw_uid=961, pw_gid=961)
        with patch.object(helper.pwd, "getpwnam", return_value=pw), \
                patch.object(helper.os, "getgrouplist", return_value=[961, 987, 983]):
            self.assertEqual(helper._engine_user(self.plat), ((961, 961), (987, 983)))
        groups = {n: types.SimpleNamespace(gr_gid=g) for n, g in (("video", 983), ("render", 987))}
        with patch.object(helper.pwd, "getpwnam", return_value=pw), \
                patch.object(helper.grp, "getgrnam", side_effect=groups.__getitem__):
            self.assertEqual(helper._engine_user(platform_mod.Platform("nvidia", "aarch64", vendor="nvidia")),
                             ((961, 961), (983, 987)))


class AmdLiveTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        from tests.test_platform import _amd_tree
        self.sys_root, self.dev_root, pci = _amd_tree(self.tmp.name)
        (pci / "gpu_busy_percent").write_text("37\n")
        hwmon = pci / "hwmon" / "hwmon5"
        hwmon.mkdir(parents=True)
        (hwmon / "temp1_input").write_text("46500\n")
        (hwmon / "power1_average").write_text("31250000\n")
        self.plat = amd_platform(self.dev_root / "dri" / "renderD128")
        self.sys = self.sys_root

    def test_amd_readings_are_bound_to_the_selected_pci_function(self):
        got = live._amd_gpu(self.plat, sys_root=self.sys)
        self.assertEqual((got["busy"], got["temperature"], got["watts"]), (37, 46.5, 31.25))
        self.assertEqual((got["vendor"], got["arch_id"], got["pci_bdf"]), ("amd", "gfx1151", "0000:66:00.0"))
        self.assertEqual(got["capacity_source"], "gtt_pool")
        self.assertEqual(got["capacity_total_bytes"], 125019508736)
        self.assertEqual(got["capacity_used_bytes"], 36000000000)
        self.assertEqual(got["vram_total_bytes"], 1073741824)
        self.assertEqual(got["gtt_total_bytes"], 125019508736)

    def test_missing_or_malformed_files_stay_unknown(self):
        hwmon = self.sys / "bus/pci/devices/0000:66:00.0/hwmon/hwmon5"
        (hwmon / "temp1_input").write_text("-5\n")
        (hwmon / "power1_average").write_text("n/a\n")
        (self.sys / "bus/pci/devices/0000:66:00.0/gpu_busy_percent").unlink()
        got = live._amd_gpu(self.plat, sys_root=self.sys)
        for key in ("busy", "temperature", "watts"):
            self.assertNotIn(key, got)
        other = dataclasses.replace(self.plat, pci_bdf="0000:99:00.0")
        self.assertNotIn("busy", live._amd_gpu(other, sys_root=self.sys))
        with patch.object(live, "_amd_gpu", return_value={"capacity_source": None}):
            self.assertIsNone(live.gpu(platform=other))

    def test_gpu_with_platform_dispatches_to_amd_not_nvidia_smi(self):
        with patch.object(live, "_amd_gpu", return_value={"busy": 1, "capacity_source": None}) as amd, \
                patch.object(live.subprocess, "check_output") as nv:
            self.assertEqual(live.gpu(platform=self.plat)["busy"], 1)
            amd.assert_called_once()
            nv.assert_not_called()
        with patch.object(live, "_amd_gpu", return_value={"capacity_source": None}):
            self.assertIsNone(live.gpu(platform=self.plat))
        # certified capacity is a valid reading even when busy/temperature/power are missing
        with patch.object(live, "_amd_gpu", return_value={"capacity_source": "gtt_pool",
                                                           "capacity_total_bytes": 125019508736}):
            self.assertEqual(live.gpu(platform=self.plat)["capacity_source"], "gtt_pool")

    def test_amd_video_sizes_never_auto_opens_768p(self):
        missing = pathlib.Path(self.tmp.name) / "no-nvfancontrol.conf"
        self.assertEqual(live.video_sizes(missing, platform=self.plat), ["480p"])
        uncertified = platform_mod.Platform(platform_mod.PROFILE_UNSUPPORTED, "x86_64", vendor="amd", reason="x")
        self.assertEqual(live.video_sizes(missing, platform=uncertified), ["480p"])
        self.assertEqual(live.video_sizes(missing), ["480p", "768p"])   # legacy hosts unchanged


class AmdCatalogTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.t = pathlib.Path(self.tmp.name)
        self.amd = self.t / "standard-amd-gfx1151"
        self.amd.mkdir()
        self.policy_on = platform_mod.Policy(True)
        self.policy_off = platform_mod.Policy(False)

    def sign(self, directory, data, key):
        path = directory / (data["id"] + ".json")
        path.write_text(json.dumps(data))
        subprocess.run(["ssh-keygen", "-q", "-Y", "sign", "-f", str(key), "-n", "raytone-recipe", str(path)],
                       check=True, capture_output=True)
        return path

    def make_keys(self):
        if not __import__("shutil").which("ssh-keygen"):
            self.skipTest("no ssh-keygen")
        for name in ("a", "b"):
            subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(self.t / name)], check=True)
        pub = (self.t / "a.pub").read_text().split()
        (self.amd / "system_recipe_signers").write_text(f"recipes@raytone.ai {pub[0]} {pub[1]}\n")

    def amd_recipe(self, base="kokoro-82m", **over):
        data = recipe_data(id=delivery.PROFILE_AMD + "-" + base, platforms=[delivery.PROFILE_AMD],
                           components=[{
                               "role": "tts", "served_name": "kokoro-82m",
                               "model": {"repo": "hexgrad/Kokoro-82M-v1.1-zh", "revision": SHA},
                               "engine": "kokoro", "image": "raytone/scene-cpu-amd64@local",
                               "args": {}, "env": {}}],
                           agents={"default_model": "kokoro-82m"})
        data.update(over)
        return data

    def test_target_list_is_thirteen_ids_and_includes_qwen36(self):
        self.assertEqual(len(delivery.AMD_IDS), 13)
        self.assertEqual(len(delivery.AMD_TARGETS), 13)
        self.assertIn("amd-gfx1151-qwen36-35b", delivery.AMD_IDS)
        self.assertEqual(delivery.AMD_IDS, {f"amd-gfx1151-{x}" for x in delivery.IDS | {"qwen36-35b"}})
        cat = delivery.catalog(delivery.PROFILE_AMD)
        self.assertEqual(cat.directory, delivery.AMD_DIRECTORY)
        self.assertEqual(cat.signer_path, delivery.AMD_DIRECTORY / "system_recipe_signers")
        self.assertEqual(cat.base_id("amd-gfx1151-pi-h3"), "pi-h3")
        self.assertEqual(delivery.catalog().ids, delivery.IDS)
        self.assertEqual(len(delivery.IDS), 12)
        # the Spark delivery IDs are frozen literals, not derived from the scene presets
        self.assertEqual(set().union(*delivery.SCENES.values()), delivery.IDS)
        # stage expectations are explicit, disjoint, and cover all 13
        stages = delivery.STAGES
        flat = [x for ids in stages.values() for x in ids]
        self.assertEqual(len(flat), len(set(flat)))
        self.assertEqual(set(flat), delivery.AMD_TARGETS)
        self.assertEqual({k: len(v) for k, v in stages.items()}, {"s0": 4, "s2": 5, "s3": 1, "s4": 3})

    def test_dirs_do_not_fall_back_to_spark(self):
        with patch.object(delivery, "AMD_DIRECTORY", self.amd):
            self.assertEqual(recipes.default_dirs(platform=amd_platform(), policy=self.policy_off), [])
            self.assertEqual(recipes.default_dirs(platform=amd_platform(), policy=self.policy_on), [self.amd])
            # an uncertified AMD host is still AMD: no Spark fallback, same policy switch
            uncertified = platform_mod.Platform(platform_mod.PROFILE_UNSUPPORTED, "x86_64", vendor="amd",
                                                reason="KFD node does not uniquely match")
            self.assertTrue(uncertified.is_amd_host)
            self.assertEqual(recipes.default_dirs(platform=uncertified, policy=self.policy_off), [])
            self.assertEqual(recipes.default_dirs(platform=uncertified, policy=self.policy_on), [self.amd])
        # a non-AMD host is unchanged
        self.assertTrue(recipes.default_dirs(self.t / "user", platform=platform_mod.Platform("cpu", "aarch64")))

    def test_missing_amd_catalog_or_closed_opt_in_never_shows_spark(self):
        missing = self.t / "does-not-exist"
        with patch.object(delivery, "AMD_DIRECTORY", missing):
            with self.assertRaisesRegex(recipes.RecipeError, "missing"):
                recipes.available(platform=amd_platform(), policy=self.policy_on)
            self.assertEqual(recipes.available(platform=amd_platform(), policy=self.policy_off), ([], []))

    def test_amd_recipe_validation_and_signer_isolation(self):
        self.make_keys()
        with patch.object(delivery, "AMD_DIRECTORY", self.amd):
            path = self.sign(self.amd, self.amd_recipe(), self.t / "a")
            good, bad = recipes.available([self.amd], platform=amd_platform(), policy=self.policy_on)
            self.assertEqual(([r.id for r in good], bad), (["amd-gfx1151-kokoro-82m"], []))
            # signed by another key than the catalog's signer file: refused
            other = self.amd_recipe("bge-reranker-v2-m3")
            self.sign(self.amd, other, self.t / "b")
            good, bad = recipes.available([self.amd], platform=amd_platform(), policy=self.policy_on)
            self.assertEqual([r.id for r in good], ["amd-gfx1151-kokoro-82m"])
            self.assertEqual(len(bad), 1)
            # a target ID whose recipe declares the Spark platform instead: refused even when signed
            spark_id = self.amd_recipe(platforms=["spark-n1x"])
            spark_id["id"] = "amd-gfx1151-qwen36-35b"
            self.sign(self.amd, spark_id, self.t / "a")
            bad_ids = {pathlib.Path(b["file"]).stem: b["error"] for b in recipes.available(
                [self.amd], platform=amd_platform(), policy=self.policy_on)[1]}
            self.assertIn("must declare platform amd-gfx1151", bad_ids["amd-gfx1151-qwen36-35b"])

    def test_amd_recipe_rules(self):
        self.make_keys()
        with patch.object(delivery, "AMD_DIRECTORY", self.amd):
            cases = {
                "two components": self.amd_recipe(components=[self.amd_recipe()["components"][0],
                                                              {**self.amd_recipe()["components"][0], "served_name": "x"}]),
                "not amd": self.amd_recipe(id="kokoro-82m"),
                "registry image": self.amd_recipe(components=[{**self.amd_recipe()["components"][0],
                                                               "image": f"raytone/scene-cpu-amd64@{DIGEST}"}]),
            }
            for name, data in cases.items():
                with self.subTest(name):
                    (self.amd / (data["id"] + ".json")).unlink(missing_ok=True)
                    (self.amd / (data["id"] + ".json.sig")).unlink(missing_ok=True)
                    self.sign(self.amd, data, self.t / "a")
                    good, bad = recipes.available([self.amd], platform=amd_platform(), policy=self.policy_on)
                    self.assertEqual(good, [], name)
                    self.assertTrue(bad, name)

    def test_trust_root_check_helpers(self):
        self.assertFalse(recipes._root_controlled(self.amd, lstat=root_lstat(is_dir=True, uid=1000)))
        self.assertFalse(recipes._root_controlled(self.amd, lstat=root_lstat(is_dir=True, mode=0o775)))
        self.assertTrue(recipes._root_controlled(self.amd, lstat=root_lstat(is_dir=True, mode=0o755)))
        self.assertFalse(recipes._root_controlled(self.amd / "s", lstat=root_lstat(link=True)))
        self.assertTrue(recipes._root_controlled(self.amd / "s", lstat=root_lstat(mode=0o644)))


class AmdCliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = pathlib.Path(self.tmp.name)
        self.hf, self.reg = t / "hf", t / "reg"
        self.reg.mkdir()
        put(self.hf / "hub", "unsloth/Qwen3-0.6B-GGUF", SHA, {"config.json": b"{}"})
        put(self.hf / "hub", "hexgrad/Kokoro-82M-v1.1-zh", SHA, {"config.json": b"{}"})
        self.helper_calls = []
        self.plat = amd_platform()
        self.policy = platform_mod.Policy(True)
        self.env = self.make_env(recipe_dirs=[t / "recipes"])

    def tearDown(self):
        self.tmp.cleanup()

    def make_env(self, **over):
        t = pathlib.Path(self.tmp.name)
        kw = dict(hf_home=self.hf, registry=self.reg, state=t / "state", home=t / "home", current=t / "current",
                  recipe_dirs=[t / "recipes"], platform=self.plat, policy=self.policy,
                  engines={}, inspect_image=lambda ref: platform_mod.ImageInfo(DIGEST, "linux", "amd64"),
                  helper=lambda args, stdin=None: self.helper_calls.append((args, stdin)) or {"ok": True},
                  probe=lambda url: False, ollama=ollama_mod.Ollama("http://127.0.0.1:1"))
        kw.update(over)
        return cli.Env(**kw)

    def run_cli(self, *argv, env=None):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = cli.main(list(argv), env=env or self.env)
        return rc, out.getvalue(), err.getvalue()

    def test_select_image_uses_only_the_amd_record_on_amd(self):
        entries = {"llamacpp": {"image": "raytone/llamacpp@sha256:" + "a" * 64},
                   "llamacpp-amd-gfx1151": {"image": AMD_IMG},
                   "scene-cpu-amd64": {"image": CPU_IMG}}
        self.assertEqual(cli.select_image("llamacpp", platform=self.plat, entries=entries), AMD_IMG)
        self.assertEqual(cli.select_image("scene-cpu", platform=self.plat, entries=entries), CPU_IMG)
        for engine in ("kokoro", "sensevoice", "ppocr", "bge-reranker"):
            self.assertEqual(cli.select_image(engine, platform=self.plat, entries=entries), CPU_IMG, engine)
        self.assertIsNone(cli.select_image("vllm", platform=self.plat, entries=entries))
        self.assertIsNone(cli.select_image("scene-cpu", platform=platform_mod.Platform("cpu", "aarch64"), entries=entries))
        self.assertEqual(cli.select_image("llamacpp", platform=platform_mod.Platform("cpu", "aarch64"), entries=entries),
                         entries["llamacpp"]["image"])
        # an uncertified AMD host still never falls back to the Spark/NVIDIA record
        uncertified = platform_mod.Platform(platform_mod.PROFILE_UNSUPPORTED, "x86_64", vendor="amd", reason="no kfd")
        self.assertEqual(cli.select_image("kokoro", platform=uncertified, entries=entries), CPU_IMG)
        self.assertIsNone(cli.select_image("vllm", platform=uncertified, entries=entries))

    def test_uncertified_amd_host_still_refuses_scenes_and_never_shows_spark(self):
        uncertified = platform_mod.Platform(platform_mod.PROFILE_UNSUPPORTED, "x86_64", vendor="amd", reason="no kfd")
        env = self.make_env(platform=uncertified, recipe_dirs=[pathlib.Path(self.tmp.name) / "none"])
        rc, _, err = self.run_cli("scene", "start", "all", env=env)
        self.assertEqual(rc, 1)
        self.assertIn("not available on the AMD", err)
        rc, out, _ = self.run_cli("recipes", "--json", env=env)
        self.assertEqual((rc, json.loads(out)["scenes"]), (0, []))

    def test_start_on_amd_refuses_without_amd_record_and_uses_it_when_recorded(self):
        rc, _, err = self.run_cli("start", "unsloth/Qwen3-0.6B-GGUF", "--engine", "llamacpp", "--name", "q",
                                  "--arg", "model-file=Qwen3-0.6B-Q4_K_M.gguf")
        self.assertEqual(rc, 1)
        self.assertIn("llamacpp-amd-gfx1151", err)
        self.assertEqual(self.helper_calls, [])
        env = self.make_env(recipe_dirs=[pathlib.Path(self.tmp.name) / "recipes"],
                            engines={"llamacpp": {"image": "raytone/llamacpp@sha256:" + "a" * 64},
                                     "llamacpp-amd-gfx1151": {"image": AMD_IMG}})
        rc, out, err = self.run_cli("start", "unsloth/Qwen3-0.6B-GGUF", "--engine", "llamacpp", "--name", "q",
                                    "--arg", "model-file=Qwen3-0.6B-Q4_K_M.gguf", "--json", env=env)
        self.assertEqual(rc, 0, err)
        [(args, stdin)] = self.helper_calls
        self.assertEqual(args, ["start"])
        self.assertEqual(json.loads(stdin)["image"], AMD_IMG)

    def test_engines_rows_carry_installed_compatible_platform(self):
        d = pathlib.Path(self.tmp.name) / "standard-amd-gfx1151"
        d.mkdir()
        self.addCleanup(lambda: d.exists() and d.rmdir())
        entries = {"llamacpp-amd-gfx1151": {"image": AMD_IMG, "tag": "local"}}
        env = self.make_env(recipe_dirs=[d], engines=entries)
        r = recipes.Recipe("amd-gfx1151-kokoro-82m", "t", "", (delivery.PROFILE_AMD,), 1, 1, "",
                           (recipes.Component("tts", "kokoro-82m", "hexgrad/Kokoro-82M-v1.1-zh", SHA, (), "kokoro",
                                              "raytone/scene-cpu-amd64@local", {}, {}),), "kokoro-82m")
        with patch.object(delivery, "AMD_DIRECTORY", d), patch.object(cli, "_recipes", return_value=([r], [])):
            rows = cli.cmd_engines(env)
        [row] = rows
        self.assertEqual((row["engine"], row["configured"], row["installed"], row["compatible"]),
                         ("scene-cpu-amd64", False, False, None))
        self.assertEqual((row["platform"], row["cpu_arch"]), (delivery.PROFILE_AMD, "amd64"))
        env.engines = {"scene-cpu-amd64": {"image": CPU_IMG}}
        with patch.object(delivery, "AMD_DIRECTORY", d), patch.object(cli, "_recipes", return_value=([r], [])):
            [row] = cli.cmd_engines(env)
        self.assertEqual((row["configured"], row["installed"], row["compatible"], row["reason"]),
                         (True, True, True, ""))
        # unknown when docker cannot be asked; False only on a definite "no such image"
        for exc, installed in ((platform_mod.PlatformError("cannot inspect image x: permission denied"), None),
                               (platform_mod.PlatformError("cannot inspect image x: No such image: x"), False)):
            env.inspect_image = lambda ref, exc=exc: (_ for _ in ()).throw(exc)
            with patch.object(delivery, "AMD_DIRECTORY", d), patch.object(cli, "_recipes", return_value=([r], [])):
                [row] = cli.cmd_engines(env)
            self.assertIs(row["installed"], installed)
            self.assertTrue(row["reason"])

    def test_scene_refuses_on_amd_without_side_effects(self):
        rc, out, err = self.run_cli("scene", "start", "all")
        self.assertEqual(rc, 1)
        self.assertIn("not available on the AMD", err)
        self.assertEqual(self.helper_calls, [])

    def test_recipes_on_amd_report_coverage_and_no_spark_scenes(self):
        rc, out, _ = self.run_cli("recipes", "--json")
        got = json.loads(out)
        self.assertEqual(got["recipes"], [])
        self.assertEqual(got["scenes"], [])
        self.assertEqual(got["platform"]["profile"], delivery.PROFILE_AMD)
        self.assertEqual(got["catalog"]["expected"], sorted(delivery.AMD_IDS))
        self.assertEqual(got["catalog"]["missing"], sorted(delivery.AMD_IDS))
        with patch.object(cli, "_recipes", side_effect=recipes.RecipeError("AMD recipe catalog /x is missing")):
            rc, out, _ = self.run_cli("recipes", "--json")
        got = json.loads(out)
        self.assertIn("missing", got["catalog"]["error"])
        self.assertEqual(got["scenes"], [])

    def test_instances_platform_comes_from_the_image_record(self):
        self.env.engines = {"scene-cpu-amd64": {"image": CPU_IMG}}
        (self.reg / "kokoro.json").write_text(json.dumps(
            {"id": "kokoro-82m", "served_name": "kokoro-82m", "engine": "kokoro", "port": 18010, "image": CPU_IMG}))
        (self.reg / "qwen.json").write_text(json.dumps(
            {"id": "qwen", "served_name": "qwen3.8-27b", "engine": "vllm", "port": 18011,
             "image": "vllm/vllm-openai@sha256:" + "b" * 64}))
        self.env.probe = lambda url: url.startswith("http://127.0.0.1:18010")
        rc, out, _ = self.run_cli("instances", "--json")
        got = {i["id"]: i for i in json.loads(out)}
        self.assertEqual((got["kokoro-82m"]["platform"], got["kokoro-82m"]["cpu_arch"]), (delivery.PROFILE_AMD, "amd64"))
        self.assertEqual((got["kokoro-82m"]["ready"], got["kokoro-82m"]["running"]), (True, True))
        self.assertIsNone(got["qwen"]["platform"])
        self.assertEqual((got["qwen"]["ready"], got["qwen"]["running"]), (False, False))

    def test_default_video_sizes_and_stats_follow_the_amd_platform(self):
        self.assertEqual(self.env.video_sizes(), ["480p"])
        with patch.object(live, "_amd_gpu", return_value={"capacity_source": None}):
            self.assertIsNone(self.env.gpu())      # capacity alone is not a GPU reading
        with patch.object(live, "_amd_gpu", return_value={"busy": 4, "capacity_source": None}):
            self.assertEqual(self.env.gpu()["busy"], 4)


if __name__ == "__main__":
    unittest.main()
