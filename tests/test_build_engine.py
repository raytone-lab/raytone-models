"""scripts/build-engine: builds an engine image on this machine and records its image ID in the
local engines file, next to what is already there."""
import json
import os
import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
ID = "sha256:" + "1c" * 32


class BuildEngineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = pathlib.Path(self.tmp.name)
        self.log, self.engines = t / "docker.log", t / "engines.json"
        fake = t / "docker"
        fake.write_text(f"""#!/bin/bash
echo "$@" >> {self.log}
# build --iidfile FILE ...: the ID of this build, as docker writes it
while [ $# -gt 0 ]; do [ "$1" = --iidfile ] && echo -n {ID} > "$2"; shift; done
""")
        fake.chmod(0o755)
        env = {k: v for k, v in os.environ.items() if not k.startswith("RAYTONE_")}
        self.env = dict(env, RAYTONE_DOCKER=str(fake), RAYTONE_SUDO="", RAYTONE_ENGINES_FILE=str(self.engines))

    def tearDown(self):
        self.tmp.cleanup()

    def run_script(self, *args):
        return subprocess.run([str(ROOT / "scripts" / "build-engine"), *args], env=self.env, capture_output=True, text=True)

    def test_builds_and_records_the_image_id(self):
        self.engines.write_text(json.dumps({"llamacpp": {"image": "raytone/llamacpp@sha256:" + "0" * 64}}))
        r = self.run_script("comfyui")
        self.assertEqual(r.returncode, 0, r.stderr)
        log = self.log.read_text()
        # every engine build names its Dockerfile explicitly; only the RAYTONE_* overrides add args
        self.assertIn(f"-f {ROOT}/engines/comfyui/Dockerfile -t raytone/comfyui:local {ROOT}/engines/comfyui", log)
        self.assertNotIn("--build-arg", log)
        self.assertIn("--iidfile", log)
        self.assertNotIn("image inspect", log)
        d = json.loads(self.engines.read_text())
        self.assertEqual(d["comfyui"]["image"], f"raytone/comfyui@{ID}")
        self.assertIn("built", d["comfyui"])
        self.assertIn("llamacpp", d)                  # other engines stay

    def test_an_image_built_from_a_directory_of_its_own(self):
        # e.g. a vLLM image with a model's own patches, which are not ours to ship
        d = pathlib.Path(self.tmp.name) / "flashnext"
        d.mkdir()
        (d / "Dockerfile").write_text("FROM x\n")
        r = self.run_script("vllm-flashnext", str(d))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(f"-t raytone/vllm-flashnext:local {d}", self.log.read_text())
        self.assertEqual(json.loads(self.engines.read_text())["vllm-flashnext"]["image"], f"raytone/vllm-flashnext@{ID}")

    def test_amd_engine_names_record_their_platform_and_arch(self):
        d = pathlib.Path(self.tmp.name) / "amd"
        d.mkdir()
        (d / "Dockerfile").write_text("FROM x\n")
        for name, arch in (("scene-cpu-amd64", "amd64"), ("llamacpp-amd-gfx1151", "x86_64"),
                           ("comfyui-amd-gfx1151", "x86_64"), ("acestep-amd-gfx1151", "x86_64")):
            r = self.run_script(name, str(d))
            self.assertEqual(r.returncode, 0, r.stderr)
            rec = json.loads(self.engines.read_text())[name]
            self.assertEqual((rec["platform"], rec["cpu_arch"], rec["image"]), ("amd-gfx1151", arch, f"raytone/{name}@{ID}"))
        r = self.run_script("comfyui")
        self.assertNotIn("platform", json.loads(self.engines.read_text())["comfyui"])

    def test_scene_cpu_amd64_uses_its_own_dockerfile_and_base_override(self):
        r = self.run_script("scene-cpu-amd64")
        self.assertEqual(r.returncode, 0, r.stderr)
        log = self.log.read_text()
        self.assertIn(f"-f {ROOT}/engines/scene-cpu/Dockerfile.amd64 -t raytone/scene-cpu-amd64:local {ROOT}/engines/scene-cpu", log)
        # no RAYTONE_* override: the Dockerfile's own defaults (official sources) are used
        self.assertNotIn("--build-arg", log)
        rec = json.loads(self.engines.read_text())["scene-cpu-amd64"]
        self.assertEqual((rec["platform"], rec["cpu_arch"], rec["image"]),
                         ("amd-gfx1151", "amd64", f"raytone/scene-cpu-amd64@{ID}"))
        self.log.unlink()
        env = dict(self.env, RAYTONE_ENGINE_BASE="mirror.example/library/python:3.12-slim",
                   RAYTONE_APT_MIRROR="https://mirror.example/debian",
                   RAYTONE_PYPI_INDEX="https://mirror.example/pypi/simple",
                   RAYTONE_PYTORCH_INDEX="https://mirror.example/pytorch/cpu",
                   RAYTONE_PYTORCH_FIND_LINKS="https://mirror.example/pytorch-wheels/cpu/")
        r = subprocess.run([str(ROOT / "scripts" / "build-engine"), "scene-cpu-amd64"], env=env,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        log = self.log.read_text()
        self.assertIn("--build-arg ENGINE_BASE=mirror.example/library/python:3.12-slim", log)
        self.assertIn("--build-arg APT_MIRROR=https://mirror.example/debian", log)
        self.assertIn("--build-arg PYPI_INDEX=https://mirror.example/pypi/simple", log)
        self.assertIn("--build-arg PYTORCH_INDEX=https://mirror.example/pytorch/cpu", log)
        self.assertIn("--build-arg PYTORCH_FIND_LINKS=https://mirror.example/pytorch-wheels/cpu/", log)
        self.assertLess(log.index("--build-arg ENGINE_BASE"), log.index("-f "))   # args precede the Dockerfile

    def test_llamacpp_amd_gfx1151_uses_its_own_dockerfile_and_rocm_overrides(self):
        r = self.run_script("llamacpp-amd-gfx1151")
        self.assertEqual(r.returncode, 0, r.stderr)
        log = self.log.read_text()
        self.assertIn(f"-f {ROOT}/engines/llamacpp/Dockerfile.amd-gfx1151 -t raytone/llamacpp-amd-gfx1151:local {ROOT}/engines/llamacpp", log)
        self.assertNotIn("--build-arg", log)
        rec = json.loads(self.engines.read_text())["llamacpp-amd-gfx1151"]
        self.assertEqual((rec["platform"], rec["cpu_arch"], rec["image"]),
                         ("amd-gfx1151", "x86_64", f"raytone/llamacpp-amd-gfx1151@{ID}"))
        # the Spark llama.cpp build is not renamed or redirected
        self.log.unlink()
        r = self.run_script("llamacpp")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(f"-f {ROOT}/engines/llamacpp/Dockerfile -t raytone/llamacpp:local {ROOT}/engines/llamacpp", self.log.read_text())
        self.log.unlink()
        env = dict(self.env, RAYTONE_ROCM_BASE="mirror.example/rocm/dev-ubuntu-24.04:latest",
                   RAYTONE_APT_MIRROR="https://mirror.example/ubuntu",
                   RAYTONE_LLAMA_CPP_JOBS="12")
        r = subprocess.run([str(ROOT / "scripts" / "build-engine"), "llamacpp-amd-gfx1151"], env=env,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        log = self.log.read_text()
        self.assertIn("--build-arg ROCM_BASE=mirror.example/rocm/dev-ubuntu-24.04:latest", log)
        self.assertIn("--build-arg APT_MIRROR=https://mirror.example/ubuntu", log)
        self.assertIn("--build-arg LLAMA_CPP_JOBS=12", log)
        self.assertLess(log.index("--build-arg ROCM_BASE"), log.index("-f "))

    def test_comfyui_amd_gfx1151_uses_its_own_dockerfile_and_torch_index_override(self):
        r = self.run_script("comfyui-amd-gfx1151")
        self.assertEqual(r.returncode, 0, r.stderr)
        log = self.log.read_text()
        self.assertIn(f"-f {ROOT}/engines/comfyui/Dockerfile.amd-gfx1151 -t raytone/comfyui-amd-gfx1151:local {ROOT}/engines/comfyui", log)
        self.assertNotIn("--build-arg", log)
        rec = json.loads(self.engines.read_text())["comfyui-amd-gfx1151"]
        self.assertEqual((rec["platform"], rec["cpu_arch"], rec["image"]),
                         ("amd-gfx1151", "x86_64", f"raytone/comfyui-amd-gfx1151@{ID}"))
        # the Spark ComfyUI build is not renamed or redirected
        self.log.unlink()
        r = self.run_script("comfyui")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(f"-f {ROOT}/engines/comfyui/Dockerfile -t raytone/comfyui:local {ROOT}/engines/comfyui", self.log.read_text())
        self.log.unlink()
        env = dict(self.env, RAYTONE_ENGINE_BASE="docker.m.daocloud.io/library/python:3.13-slim-bookworm",
                   RAYTONE_APT_MIRROR="https://mirrors.aliyun.com/debian",
                   RAYTONE_PYPI_INDEX="https://mirrors.aliyun.com/pypi/simple/",
                   RAYTONE_TORCH_INDEX="https://torch.example/rocm7.2",
                   RAYTONE_COMFYUI_URL="https://ghproxy.net/https://github.com/Comfy-Org/ComfyUI.git")
        r = subprocess.run([str(ROOT / "scripts" / "build-engine"), "comfyui-amd-gfx1151"], env=env,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        log = self.log.read_text()
        self.assertIn("--build-arg ENGINE_BASE=docker.m.daocloud.io/library/python:3.13-slim-bookworm", log)
        self.assertIn("--build-arg APT_MIRROR=https://mirrors.aliyun.com/debian", log)
        self.assertIn("--build-arg PYPI_INDEX=https://mirrors.aliyun.com/pypi/simple/", log)
        self.assertIn("--build-arg TORCH_INDEX=https://torch.example/rocm7.2", log)
        self.assertLess(log.index("--build-arg TORCH_INDEX"), log.index("-f "))
        self.assertIn("--build-arg COMFYUI_URL=https://ghproxy.net/https://github.com/Comfy-Org/ComfyUI.git", log)
        self.assertLess(log.index("--build-arg COMFYUI_URL"), log.index("-f "))

    def test_acestep_amd_gfx1151_uses_its_own_dockerfile_and_build_overrides(self):
        r = self.run_script("acestep-amd-gfx1151")
        self.assertEqual(r.returncode, 0, r.stderr)
        log = self.log.read_text()
        self.assertIn(f"-f {ROOT}/engines/acestep/Dockerfile.amd-gfx1151 -t raytone/acestep-amd-gfx1151:local {ROOT}/engines/acestep", log)
        self.assertNotIn("--build-arg", log)
        rec = json.loads(self.engines.read_text())["acestep-amd-gfx1151"]
        self.assertEqual((rec["platform"], rec["cpu_arch"], rec["image"]),
                         ("amd-gfx1151", "x86_64", f"raytone/acestep-amd-gfx1151@{ID}"))
        # the Spark acestep image is not built from this repository: only the gfx1151 context ships
        self.log.unlink()
        r = self.run_script("acestep")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("no Dockerfile for acestep", r.stderr)
        self.assertFalse(self.log.exists())
        env = dict(self.env, RAYTONE_ENGINE_BASE="docker.m.daocloud.io/library/python:3.13-slim-bookworm",
                   RAYTONE_APT_MIRROR="https://mirrors.aliyun.com/debian",
                   RAYTONE_PYPI_INDEX="https://mirrors.aliyun.com/pypi/simple/",
                   RAYTONE_TORCH_INDEX="https://torch.example/rocm7.2")
        r = subprocess.run([str(ROOT / "scripts" / "build-engine"), "acestep-amd-gfx1151"], env=env,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        log = self.log.read_text()
        self.assertIn("--build-arg ENGINE_BASE=docker.m.daocloud.io/library/python:3.13-slim-bookworm", log)
        self.assertIn("--build-arg APT_MIRROR=https://mirrors.aliyun.com/debian", log)
        self.assertIn("--build-arg PYPI_INDEX=https://mirrors.aliyun.com/pypi/simple/", log)
        self.assertIn("--build-arg TORCH_INDEX=https://torch.example/rocm7.2", log)
        self.assertLess(log.index("--build-arg TORCH_INDEX"), log.index("-f "))

    def test_amd_engine_built_from_an_explicit_directory_uses_its_plain_dockerfile(self):
        d = pathlib.Path(self.tmp.name) / "ctx"
        d.mkdir()
        (d / "Dockerfile").write_text("FROM x\n")
        (d / "Dockerfile.amd64").write_text("FROM y\n")
        (d / "Dockerfile.amd-gfx1151").write_text("FROM z\n")
        for name, record_arch in (("scene-cpu-amd64", "amd64"), ("llamacpp-amd-gfx1151", "x86_64"),
                                  ("comfyui-amd-gfx1151", "x86_64"), ("acestep-amd-gfx1151", "x86_64")):
            if self.log.exists():
                self.log.unlink()
            r = self.run_script(name, str(d))
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn(f"-f {d}/Dockerfile -t raytone/{name}:local {d}", self.log.read_text())
            rec = json.loads(self.engines.read_text())[name]
            self.assertEqual((rec["platform"], rec["cpu_arch"]), ("amd-gfx1151", record_arch))

    def test_spark_llamacpp_keeps_its_own_dockerfile_when_rocm_overrides_are_set(self):
        # the ROCm build arguments only make sense for the gfx1151 build; the Spark image is
        # still engines/llamacpp/Dockerfile and its record carries no AMD platform
        env = dict(self.env, RAYTONE_ROCM_BASE="mirror.example/rocm/dev-ubuntu-24.04:latest",
                   RAYTONE_LLAMA_CPP_JOBS="12", RAYTONE_APT_MIRROR="https://mirror.example/ubuntu")
        r = subprocess.run([str(ROOT / "scripts" / "build-engine"), "llamacpp"], env=env,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        log = self.log.read_text()
        self.assertIn(f"-f {ROOT}/engines/llamacpp/Dockerfile -t raytone/llamacpp:local {ROOT}/engines/llamacpp", log)
        rec = json.loads(self.engines.read_text())["llamacpp"]
        self.assertEqual(rec["image"], f"raytone/llamacpp@{ID}")
        self.assertNotIn("platform", rec)
        self.assertNotIn("cpu_arch", rec)

    def test_names_follow_the_spec(self):
        # From Codex's review of PR #13: a name the spec refuses must not build
        d = pathlib.Path(self.tmp.name) / "x"
        d.mkdir()
        (d / "Dockerfile").write_text("FROM x\n")
        self.assertNotEqual(self.run_script("vllm-flashnext.v1", str(d)).returncode, 0)

    def test_an_unknown_engine_is_refused(self):
        r = self.run_script("../../etc")
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse(self.log.exists())


if __name__ == "__main__":
    unittest.main()
