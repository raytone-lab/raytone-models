"""The AMD x86_64 CPU delivery templates: four scene-cpu recipes for raytone/scene-cpu-amd64.

The repository ships unsigned templates (like engines/scene-cpu/recipes for Spark); the release
process signs the installed copies into /etc/raytone-models/standard-amd-gfx1151 with the key
named in that directory's system_recipe_signers.
"""
import json
import pathlib
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from core import delivery, recipes, spec
from tests.test_store import put

ROOT = pathlib.Path(__file__).resolve().parents[1]
SPARK = ROOT / "engines/scene-cpu/recipes"
AMD = ROOT / "recipes/amd"


class AmdSceneCpuTemplateTests(unittest.TestCase):
    def test_four_templates_cover_the_cpu_stage(self):
        files = [f for f in sorted(AMD.glob("*.json"))
                 if json.loads(f.read_text(encoding="utf-8"))["components"][0]["engine"] in spec.SCENE_CPU]
        self.assertEqual(len(files), 4)
        ids = {f.stem for f in files}
        self.assertEqual(ids, {f"amd-gfx1151-{x}" for x in delivery.STAGES["s0"]})
        for f in files:
            with self.subTest(f.name):
                r = recipes.load(json.loads(f.read_text(encoding="utf-8")))
                self.assertEqual(r.id, f.stem)
                self.assertEqual(r.platforms, ("amd-gfx1151",))
                self.assertEqual(len(r.components), 1)
                c = r.components[0]
                self.assertIn(c.engine, spec.SCENE_CPU)
                self.assertEqual(c.image, "raytone/scene-cpu-amd64@local")
                # same model binding as the Spark template of the same base recipe
                base = json.loads((SPARK / (f.stem[len("amd-gfx1151-"):] + ".json")).read_text(encoding="utf-8"))
                bc = base["components"][0]
                self.assertEqual((c.repo, c.revision, c.include), (bc["model"]["repo"], bc["model"]["revision"],
                                                                   tuple(bc["model"]["include"])))
                self.assertEqual((c.role, c.served_name, c.memory_gib),
                                 (bc["role"], bc["served_name"], bc["memory_gib"]))

    def test_templates_sign_and_resolve_against_the_amd_engine_record(self):
        if not shutil.which("ssh-keygen"):
            self.skipTest("no ssh-keygen")
        with tempfile.TemporaryDirectory() as tmp:
            t = pathlib.Path(tmp)
            subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(t / "k")], check=True)
            pub = (t / "k.pub").read_text().split()
            catalog = t / "standard-amd-gfx1151"
            catalog.mkdir()
            (catalog / "system_recipe_signers").write_text(f"recipes@raytone.ai {pub[0]} {pub[1]}\n")
            for f in sorted(AMD.glob("*.json")):
                shutil.copy(f, catalog / f.name)
                subprocess.run(["ssh-keygen", "-q", "-Y", "sign", "-f", str(t / "k"), "-n", "raytone-recipe",
                                str(catalog / f.name)], check=True, capture_output=True)
            hf = t / "hf"
            for f in sorted(AMD.glob("*.json")):
                d = json.loads(f.read_text(encoding="utf-8"))
                m = d["components"][0]["model"]
                root = put(hf / "hub", m["repo"], m["revision"], {x: b"{}" for x in m["include"]})
                (root / "trees").mkdir()
                (root / "trees" / f"{m['revision']}.json").write_text(
                    json.dumps({"files": {x: {"size": 2} for x in m["include"]}}))
            from core import platform as platform_mod
            with patch.object(delivery, "AMD_DIRECTORY", catalog):
                good, bad = recipes.available([catalog], platform=platform_mod.Platform(
                    platform_mod.PROFILE_AMD, "x86_64", vendor="amd", arch_id="gfx1151", pci_bdf="0000:66:00.0",
                    render_node="/dev/dri/renderD128", driver="amdgpu"), policy=platform_mod.Policy(True))
            self.assertEqual((sorted(r.id for r in good), bad), (sorted(f.stem for f in AMD.glob("*.json")), []))
            images = {"scene-cpu-amd64": {"image": "raytone/scene-cpu-amd64@sha256:" + "a" * 64},
                      "llamacpp-amd-gfx1151": {"image": "raytone/llamacpp-amd-gfx1151@sha256:" + "b" * 64},
                      "comfyui-amd-gfx1151": {"image": "raytone/comfyui-amd-gfx1151@sha256:" + "c" * 64},
                      "acestep-amd-gfx1151": {"image": "raytone/acestep-amd-gfx1151@sha256:" + "d" * 64}}
            for r in good:
                self.assertEqual(recipes.status(r, hf)["state"], "ready")
                s, = recipes.specs(r, hf, images=images)
                c = r.components[0]
                if c.engine in spec.SCENE_CPU:
                    self.assertEqual(s.image, images["scene-cpu-amd64"]["image"])
                    self.assertIn(s.engine, spec.SCENE_CPU)
                elif c.engine == "llamacpp":
                    self.assertEqual(s.image, images["llamacpp-amd-gfx1151"]["image"])
                    self.assertEqual(s.engine, "llamacpp")
                    # the permit binds one GGUF file name without a directory: the first shard
                    self.assertEqual(s.args["model-file"], c.args["model-file"])
                    self.assertNotIn("/", s.args["model-file"])
                    # the spec keeps the recipe's role: chat/coder models and the embedding model
                    # share this image and each role decides how the instance is listed
                    self.assertEqual(s.role, c.role)
                    self.assertIn(s.role, ("chat", "coder", "embedding"))
                elif c.engine == "comfyui":
                    # the ComfyUI ROCm engine serves video and stills: the whole snapshot is the
                    # model, no per-instance args, and the role says which kind of media it makes
                    self.assertEqual((c.engine, s.engine), ("comfyui", "comfyui"))
                    self.assertEqual(s.role, c.role)
                    self.assertIn(s.role, ("video", "image"))
                    self.assertEqual(s.image, images["comfyui-amd-gfx1151"]["image"])
                    self.assertEqual(s.args, {})
                else:
                    # the ACE-Step ROCm engine serves music: the whole snapshot is the model, no
                    # per-instance args, and the role is music
                    self.assertEqual((c.engine, s.engine), ("acestep", "acestep"))
                    self.assertEqual(s.role, "music")
                    self.assertEqual(s.image, images["acestep-amd-gfx1151"]["image"])
                    self.assertEqual(s.args, {})
            # the AMD catalog covers every role the three GPU engines serve
            self.assertTrue({"chat", "coder", "embedding", "video", "image", "music"}
                            <= {r.components[0].role for r in good},
                            {r.components[0].role for r in good})


class AmdQwen4TemplateTests(unittest.TestCase):
    """The GPU stage's first LLM template: Qwen4-35B-A3B on the llama.cpp HIP image.

    The weights are unsloth's UD-Q4_K_M split GGUF (two shards); the permit profile requires the
    model file to be a bare name, so the first shard is also linked at the snapshot root while
    the manifest paths stay under UD-Q4_K_M/ for the recipe's include patterns."""

    def test_template_matches_the_amd_delivery_and_the_hip_engine(self):
        f = AMD / "amd-gfx1151-qwen4-35b-a3b.json"
        r = recipes.load(json.loads(f.read_text(encoding="utf-8")))
        self.assertEqual(r.id, "amd-gfx1151-qwen4-35b-a3b")
        self.assertIn(r.id, delivery.AMD_IDS)
        self.assertEqual(r.platforms, ("amd-gfx1151",))
        self.assertEqual(len(r.components), 1)
        self.assertEqual(r.default_model, "qwen4-35b-a3b")
        c = r.components[0]
        self.assertEqual((c.role, c.served_name, c.engine, c.image, c.memory_gib),
                         ("chat", "qwen4-35b-a3b", "llamacpp", "raytone/llamacpp-amd-gfx1151@local", 56))
        self.assertEqual((c.repo, c.revision), ("unsloth/Qwen4-35B-A3B-GGUF",
                                                "b068eeccbecff93347583944ec4d42bca763b8ce"))
        self.assertEqual(c.include, ("UD-Q4_K_M/Qwen4-35B-A3B-UD-Q4_K_M-00001-of-00002.gguf",
                                     "UD-Q4_K_M/Qwen4-35B-A3B-UD-Q4_K_M-00002-of-00002.gguf"))
        self.assertEqual(c.args, {"model-file": "Qwen4-35B-A3B-UD-Q4_K_M-00001-of-00002.gguf",
                                  "ctx-size": 32768, "n-gpu-layers": 99, "parallel": 1,
                                  "batch-size": 2048, "ubatch-size": 512, "flash-attn": "auto",
                                  "jinja": True})
        self.assertEqual(c.env, {})
        self.assertLessEqual(c.memory_gib, r.memory_gib)
        # both shards are covered by the include patterns and the model-file names the first shard
        second = c.args["model-file"].replace("00001-of-00002", "00002-of-00002")
        self.assertTrue(any(p.endswith(second) for p in c.include))
        self.assertTrue(any(p.endswith(c.args["model-file"]) for p in c.include))


class AmdPiH3TemplateTests(unittest.TestCase):
    """The gfx1151 pi-h3 template: the kit-v4 six-file store on the ComfyUI ROCm image."""

    def test_template_matches_the_amd_delivery_and_the_comfyui_engine(self):
        from core import video
        f = AMD / "amd-gfx1151-pi-h3.json"
        r = recipes.load(json.loads(f.read_text(encoding="utf-8")))
        self.assertEqual(r.id, "amd-gfx1151-pi-h3")
        self.assertIn(r.id, delivery.AMD_IDS)
        self.assertIn(r.id, {f"amd-gfx1151-{x}" for x in delivery.STAGES["s4"]})
        self.assertEqual(r.platforms, ("amd-gfx1151",))
        self.assertEqual(len(r.components), 1)
        self.assertEqual(r.default_model, "pi-h3")
        c = r.components[0]
        self.assertEqual((c.role, c.served_name, c.engine, c.image, c.memory_gib),
                         ("video", "pi-h3", "comfyui", "raytone/comfyui-amd-gfx1151@local", 50))
        self.assertEqual((c.repo, c.revision), ("Comfy-Org/MiniMax-H3",
                                                "bf92c4091e333e69b8ca1998e0a669f15cb0832b"))
        self.assertEqual(c.args, {})
        self.assertEqual(c.env, {})
        self.assertLessEqual(c.memory_gib, r.memory_gib)
        # every file the pi-H3 workflow loads is in the include list, and nothing else
        needed = {video.FILES["unet"], video.FILES["clip"], video.FILES["vae"], video.FILES["audio_vae"],
                  video.FILES["lora2"], video.FILES["lora4"]}
        self.assertEqual({p.rsplit("/", 1)[-1] for p in c.include}, needed)
        self.assertEqual(len(c.include), 6)
        self.assertNotIn(video.FILES["lora"], {p.rsplit("/", 1)[-1] for p in c.include})


class AmdAceStepTemplateTests(unittest.TestCase):
    """The gfx1151 ace-step template: the kit-v4 Ace-Step 1.5 store on the ACE-Step ROCm image."""

    def test_template_matches_the_amd_delivery_and_the_acestep_engine(self):
        f = AMD / "amd-gfx1151-ace-step1-5.json"
        r = recipes.load(json.loads(f.read_text(encoding="utf-8")))
        self.assertEqual(r.id, "amd-gfx1151-ace-step1-5")
        self.assertIn(r.id, delivery.AMD_IDS)
        self.assertIn(r.id, {f"amd-gfx1151-{x}" for x in delivery.STAGES["s4"]})
        self.assertEqual(r.platforms, ("amd-gfx1151",))
        self.assertEqual(len(r.components), 1)
        self.assertEqual(r.default_model, "ace-step1.5")
        c = r.components[0]
        self.assertEqual((c.role, c.served_name, c.engine, c.image, c.memory_gib),
                         ("music", "ace-step1.5", "acestep", "raytone/acestep-amd-gfx1151@local", 16))
        self.assertEqual((c.repo, c.revision), ("AceStep/Ace-Step1.5",
                                                "43ddeb11a212a4efd19e4f1d6396ca70f45c7628"))
        self.assertEqual(c.args, {})
        self.assertEqual(c.env, {})
        self.assertLessEqual(c.memory_gib, r.memory_gib)
        # the kit-v4 ace-step1.5 store: 31 files, the three large weights the adapter loads and
        # the 5Hz LM weights it keeps but does not load
        self.assertEqual(len(c.include), 31)
        for needed in ("acestep-v15-turbo/model.safetensors", "acestep-v15-turbo/silence_latent.pt",
                       "vae/diffusion_pytorch_model.safetensors", "Qwen3-Embedding-0.6B/model.safetensors",
                       "acestep-5Hz-lm-1.7B/model.safetensors"):
            self.assertIn(needed, c.include)
        # the adapter loads the three weights and the silence latent; the 5Hz LM stays unused
        self.assertEqual(len(set(c.include)), 31)


class AmdSceneCpuDockerfileTests(unittest.TestCase):
    def test_dockerfile_is_x86_64_based_and_not_the_arm_image(self):
        text = (ROOT / "engines/scene-cpu/Dockerfile.amd64").read_text(encoding="utf-8")
        self.assertIn("ARG ENGINE_BASE=python:3.12-slim@sha256:", text)
        self.assertIn("FROM ${ENGINE_BASE}", text)
        self.assertIn("ARG APT_MIRROR=http://deb.debian.org/debian", text)
        self.assertIn("ARG PYPI_INDEX=https://pypi.org/simple", text)
        self.assertIn("ARG PYTORCH_INDEX=https://download.pytorch.org/whl/cpu", text)
        live = "\n".join(l for l in text.splitlines() if not l.strip().startswith("#"))
        self.assertNotIn("raytone/funasr", live)
        self.assertNotIn("FROM raytone/", live)
        self.assertIn("/opt/asr/bin/python", live)
        self.assertIn("torch==2.6.0", live)
        self.assertIn("funasr==1.2.6", live)
        self.assertIn("torchaudio==2.6.0", live)
        self.assertIn("download.pytorch.org/whl/cpu", text)
        self.assertIn("--find-links \"$PYTORCH_FIND_LINKS\"", live)
        self.assertIn("--extra-index-url \"$PYPI_INDEX\"", live)
        # bootstrap tools and the server stack are pinned (validated versions) and use PYPI_INDEX
        self.assertIn('--index-url "$PYPI_INDEX" "pip==26.3.1" "setuptools==84.2.1" "wheel==0.48.0"', live)
        self.assertNotIn("--upgrade pip", live)
        for pin in ('"flask==3.1.3"', '"waitress==3.0.2"', '"soundfile==0.14.0"', '"scipy==1.17.1"',
                    '"pyyaml==6.0.5"', '"numpy==1.26.4"'):
            self.assertIn(pin, live)
        # every pip install names its index explicitly (no implicit pypi.org with a mirror configured)
        installs = [l for l in live.splitlines() if "/opt/asr/bin/pip install" in l]
        self.assertEqual(len(installs), 6)
        for line in installs:
            self.assertTrue(any(opt in line for opt in ("--index-url", "--no-index")), line)
        # an APT_MIRROR that did not match the base image's sources must fail, not be ignored
        self.assertIn('grep -qF "$APT_MIRROR" /etc/apt/sources.list.d/debian.sources', live)
        self.assertIn("APT_MIRROR did not replace", live)
        self.assertIn("--network=none", live)
        self.assertIn("-m unittest -v test_server", live)
        self.assertIn("org.raytone.models.engine=scene-cpu", live)


if __name__ == "__main__":
    unittest.main()
