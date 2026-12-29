"""Offline planning only. No systemd, Docker or model execution."""
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from core import cli, delivery, engines, recipes, scenes, spec
from tests.test_store import put

ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = [*sorted((ROOT / "recipes/standard").glob("*.json")),
             *sorted((ROOT / "engines/scene-cpu/recipes").glob("*.json"))]


class StandardDeliveryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.signed = {p.stem: recipes.load(json.loads(p.read_text())) for p in TEMPLATES}

    def test_qwen4_recipe_can_request_sglang_cache_reporting(self):
        data = json.loads((ROOT / "recipes/standard/qwen4-35b-a3b.json").read_text())
        data["components"][0]["args"]["enable-cache-report"] = True
        component, = recipes.load(data).components
        self.assertIs(component.args["enable-cache-report"], True)

    def test_plans_the_five_groups_from_local_snapshots(self):
        self.assertEqual(len(TEMPLATES), 12)
        self.assertEqual(set(self.signed), delivery.IDS)
        images, snapshots = {}, set()
        for key, r in self.signed.items():
            self.assertEqual(r.id, key)
            c, = r.components
            repo = c.image.removesuffix("@local")
            self.assertEqual(c.image, repo + "@local")
            images[repo.split("/")[1]] = {"image": repo + "@sha256:" + "a" * 64}
            for name, rev in [(c.repo, c.revision), (c.draft_repo, c.draft_revision)]:
                if not name:
                    continue
                snapshots.add((name, rev))
                files = {pattern.replace("*", "file"): b"{}" for pattern in c.include or ["config.json"]}
                folder = put(self.home / "hub", name, rev, files)
                (folder / "trees").mkdir()
                (folder / "trees" / f"{rev}.json").write_text(json.dumps({"files": dict.fromkeys(files, 2)}))
        self.assertEqual((len(snapshots), len(images)), (14, 8))
        env = SimpleNamespace(engines=images, hf_home=self.home, meminfo=lambda: {"available": 120 << 30})
        rows = [dict(recipes.status(r, self.home), running=False) for r in self.signed.values()]
        expected = {"all": 99, "daily": 88.9, "code": 88.7, "media": 89, "kb": 60.7}
        with patch.object(scenes, "PROFILES", scenes.profiles(True)):
            for scene in scenes.catalog(list(self.signed.values()), rows):
                key = scene["id"]
                self.assertEqual(scene["missing"], [])
                self.assertAlmostEqual(sum(p[3] for p in scene["parts"]), expected[key])
                specs = scenes.plan(key, self.signed, env)
                self.assertEqual(len(set(s.port for s in specs)), len(delivery.SCENES[key]))
                self.assertTrue(all(spec.is_local(s.image) for s in specs))
                self.assertEqual(sum(engines.serves_chat(s.engine, s.role) for s in specs), int(key != "media"))
            env.meminfo = lambda: {"available": int(60.6 * (1 << 30))}
            with self.assertRaisesRegex(SystemExit, "60.7 GiB"):
                scenes.plan("kb", self.signed, env)
        with patch.object(cli, "_recipes", return_value=(list(self.signed.values()), [])):
            env.recipe_dirs = [delivery.DIRECTORY]
            env.engines["unused"] = {}
            self.assertEqual({r["engine"] for r in cli.cmd_engines(env)}, set(images) - {"unused"})

    def test_tuned_parameters_and_drafts(self):
        def component(key):
            return self.signed[key].components[0]
        qwen = component("qwen38-27b-coder")
        self.assertTrue(qwen.repo.startswith("RadixArk/"))
        self.assertEqual(qwen.args["max-model-len"], 32768)
        self.assertLessEqual(qwen.args["gpu-memory-utilization"], 0.30)
        daily = component("qwen4-35b-a3b")
        self.assertEqual(daily.args["ple-offload-backend"], "file")
        self.assertTrue(daily.draft_repo)
        self.assertEqual(component("nemochonk-nano-95b-a7b").args["max-num-seqs"], 4)
        muse = component("muse-glimmer-15-30b")
        self.assertTrue(muse.draft_repo)
        self.assertEqual(muse.args["mem-fraction-static"], 0.26)
        self.assertEqual(muse.args["context-length"], 131072)

    def test_stock_catalog_cannot_override_or_fill_an_incomplete_delivery(self):
        directory = self.home / "standard"
        with patch.object(delivery, "DIRECTORY", directory):
            self.assertIn(recipes.KIT_DIR, recipes.default_dirs())
            directory.mkdir()
            self.assertEqual(recipes.default_dirs(self.home / "user"), [directory])
            self.assertEqual(recipes.available(), ([], []))
            (directory / "qwen38-27b-coder.json").write_bytes((ROOT / "recipes/standard/qwen38-27b-coder.json").read_bytes())
            good, refused = recipes.available()
            self.assertFalse(good)
            self.assertIn("not signed", refused[0]["error"])
            with patch.object(recipes, "verify") as verify:
                good, _ = recipes.available()
                self.assertEqual(len(good), 1)
                self.assertEqual(verify.call_args.args[2], directory / "system_recipe_signers")
                (directory / "other.json").write_bytes(TEMPLATES[0].read_bytes())
                self.assertEqual(len(recipes.available()[1]), 1)

    def test_only_estimates_can_use_tenths(self):
        for key, value in (("memory_gib", True), ("memory_gib", float("nan")), ("disk_gib", 1.2),
                           ("memory_gib", 2.55), ("memory_gib", float("inf"))):
            obj = json.loads(TEMPLATES[0].read_text())
            obj["requires"][key] = value
            with self.assertRaises(recipes.RecipeError):
                recipes.load(obj)
