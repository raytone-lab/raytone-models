"""AMD gfx1151 delivery import flow (recipes/amd/import): manifest vs recipes, multi-source
snapshot layout, the Qwen4 root aliases the GPU permit binds, and a complete pi-H3 snapshot."""
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

from core import recipes
from tests.test_spec import DIGEST

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "recipes" / "amd"
IMPORT = BASE / "import"
MODULE = importlib.util.spec_from_file_location("amd_import_models", IMPORT / "import_models.py")
importer = importlib.util.module_from_spec(MODULE)
MODULE.loader.exec_module(importer)
IMAGES = {"llamacpp-amd-gfx1151": {"image": f"raytone/llamacpp-amd-gfx1151@{DIGEST}"},
          "comfyui-amd-gfx1151": {"image": f"raytone/comfyui-amd-gfx1151@{DIGEST}"}}


def load_recipe(name):
    return recipes.load(json.loads((BASE / name).read_text(encoding="utf-8")))


def fake_manifest(models, content):
    """The same names/sources/aliases as the shipped manifest, with digests of synthetic content."""
    out = {}
    for repo, record in models.items():
        files = {}
        for name, meta in record["files"].items():
            data = content(repo, meta, name)
            files[name] = {**{k: v for k, v in meta.items() if k != "source"},
                           "sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}
            if "source" in meta:
                files[name]["source"] = dict(meta["source"])
        out[repo] = {"revision": record["revision"], "files": files,
                     **({"aliases": dict(record["aliases"])} if record.get("aliases") else {})}
    return out


def write_source(source, models, content):
    for repo, record in models.items():
        for name, meta in record["files"].items():
            origin = meta.get("source") or {}
            path = source / origin.get("repo", repo) / origin.get("path", name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content(repo, meta, name))


class AmdImportTests(unittest.TestCase):
    def setUp(self):
        self.models = json.loads((IMPORT / "models.json").read_text(encoding="utf-8"))

    def test_manifest_is_well_formed_and_covers_the_amd_recipes(self):
        for repo, record in self.models.items():
            with self.subTest(repo):
                importer.check_record(repo, record)
        for name in ("amd-gfx1151-qwen4-35b-a3b.json", "amd-gfx1151-pi-h3.json"):
            with self.subTest(name):
                c, = load_recipe(name).components
                self.assertIn(c.repo, self.models)
                record = self.models[c.repo]
                self.assertEqual(c.revision, record["revision"])
                self.assertLessEqual(set(c.include), set(record["files"]))
        h3 = self.models["Comfy-Org--MiniMax-H3".replace("--", "/")]["files"]
        for step in ("2step", "4step"):
            meta = h3[f"loras/minimax_pi_h3_{step}_fl2va_pruned_rank_64_fp16.safetensors"]
            self.assertEqual(meta["source"]["repo"], "Kijai/MiniMax-H3_comfy")
            self.assertEqual(meta["source"]["revision"], "01187b7590c2b2d9a4317ad35570604b7f3e8267")
            self.assertEqual(meta["source"]["path"], f"loras/pi-H3/minimax_pi_h3_{step}_fl2va_pruned_rank_64_fp16.safetensors")
        # the remaining Comfy-Org files are plain files of their own repository
        for path in ("diffusion_models/minimax_h3_fl2va_pruned_int8_convrot.safetensors",
                     "text_encoders/qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors",
                     "vae/minimax_h3_video_vae_fp16.safetensors",
                     "vae/minimax_h3_audio_vae_fp32.safetensors"):
            self.assertNotIn("source", h3[path])
        qwen = self.models["unsloth/Qwen4-35B-A3B-GGUF"]
        self.assertEqual(set(qwen["aliases"].values()), set(qwen["files"]))

    def test_stage_lays_out_blobs_links_aliases_and_trees(self):
        content = lambda repo, meta, name: b"FAKE:" + name.encode()
        models = fake_manifest(self.models, content)
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            write_source(t / "src", models, content)
            root = importer.stage("Comfy-Org/MiniMax-H3", models["Comfy-Org/MiniMax-H3"], t / "src", t / "out")
            snap = root / "snapshots" / models["Comfy-Org/MiniMax-H3"]["revision"]
            for name, meta in models["Comfy-Org/MiniMax-H3"]["files"].items():
                link = snap / name
                self.assertTrue(link.is_symlink())
                self.assertEqual(link.resolve(), (root / "blobs" / meta["sha256"]).resolve())
                self.assertEqual(link.stat().st_size, meta["size"])
            trees = json.loads((root / "trees" / f"{models['Comfy-Org/MiniMax-H3']['revision']}.json").read_text())
            self.assertEqual(trees, {"files": {n: {"size": m["size"]} for n, m in models["Comfy-Org/MiniMax-H3"]["files"].items()}})
            self.assertEqual((root / "refs" / "main").read_text(), models["Comfy-Org/MiniMax-H3"]["revision"])
            # a wrong digest is refused before anything is published
            bad = json.loads(json.dumps(models["unsloth/Qwen4-35B-A3B-GGUF"]))
            first = next(iter(bad["files"]))
            bad["files"][first]["size"] += 1
            with self.assertRaisesRegex(ValueError, "mismatch"):
                importer.stage("unsloth/Qwen4-35B-A3B-GGUF", bad, t / "src", t / "out2")

    def test_a_corrupt_manifest_record_is_refused(self):
        good = self.models["unsloth/Qwen4-35B-A3B-GGUF"]
        for mutate, why in ((lambda r: r.update(revision="x"), "revision"),
                            (lambda r: r["files"][next(iter(r["files"]))].update(sha256="abc"), "sha256"),
                            (lambda r: r["files"][next(iter(r["files"]))].update(size=0), "size"),
                            (lambda r: r.update(aliases={"a.gguf": "missing.gguf"}), "alias"),
                            (lambda r: r["files"].update({"../x.gguf": {"sha256": "0" * 64, "size": 1}}), "snapshot path")):
            with self.subTest(why):
                bad = json.loads(json.dumps(good))
                if why == "snapshot path":
                    mutate(bad)
                elif why == "alias":
                    mutate(bad)
                else:
                    mutate(bad)
                with self.assertRaises(ValueError):
                    importer.check_record("unsloth/Qwen4-35B-A3B-GGUF", bad)

    def test_qwen4_snapshot_from_the_manifest_finds_the_permit_file_and_second_shard(self):
        content = lambda repo, meta, name: b"GGUF:" + name.encode()
        models = fake_manifest(self.models, content)
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            write_source(t / "src", models, content)
            hf = t / "hf"
            importer.install(models, t / "src", hf)
            r = load_recipe("amd-gfx1151-qwen4-35b-a3b.json")
            self.assertEqual(recipes.status(r, hf)["state"], "ready")
            with self.assertRaises(FileExistsError):
                importer.install(models, t / "src", hf)       # never replaces an existing repository
            s, = recipes.specs(r, hf, images=IMAGES)
            model_file = s.args["model-file"]
            self.assertEqual(model_file, r.components[0].args["model-file"])
            self.assertNotIn("/", model_file)                 # the GPU permit binds a root-level name
            snap = hf / "hub" / s.model
            first = snap / model_file
            second = first.parent / model_file.replace("00001-of-00002", "00002-of-00002")
            self.assertTrue(first.is_file() and second.is_file())
            self.assertEqual((first.parent, second.parent), (snap, snap))   # both beside each other at the root
            # both the manifest paths and the root aliases resolve to the verified blobs
            for shard in (model_file, model_file.replace("00001-of-00002", "00002-of-00002")):
                meta = models["unsloth/Qwen4-35B-A3B-GGUF"]["files"]["UD-Q4_K_M/" + shard]
                self.assertEqual((snap / shard).resolve(), (hf / "hub" / "models--unsloth--Qwen4-35B-A3B-GGUF" / "blobs" / meta["sha256"]).resolve())
                self.assertTrue((snap / "UD-Q4_K_M" / shard).is_file())

    def test_pih3_snapshot_from_the_manifest_is_complete_and_resolves(self):
        content = lambda repo, meta, name: b"H3:" + name.encode()
        models = fake_manifest(self.models, content)
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            write_source(t / "src", models, content)
            # the Kijai files only exist under the Kijai source layout: the importer must look there
            self.assertFalse((t / "src" / "Comfy-Org" / "MiniMax-H3" / "loras").exists())
            hf = t / "hf"
            importer.install(models, t / "src", hf)
            r = load_recipe("amd-gfx1151-pi-h3.json")
            self.assertEqual(recipes.status(r, hf)["state"], "ready")
            s, = recipes.specs(r, hf, images=IMAGES)
            self.assertEqual((s.engine, s.role, s.args), ("comfyui", "video", {}))
            snap = hf / "hub" / s.model
            for name in r.components[0].include:
                self.assertTrue((snap / name).is_file(), name)


if __name__ == "__main__":
    unittest.main()
