"""CPU recipe and cache checks. No Docker or model execution."""
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

from raytone_models import engines, recipes, spec
from tests.test_spec import DIGEST, good
from tests.test_store import put

BASE = Path(__file__).resolve().parents[1] / "engines" / "scene-cpu"
MODULE = importlib.util.spec_from_file_location("import_models", BASE / "import_models.py")
importer = importlib.util.module_from_spec(MODULE)
MODULE.loader.exec_module(importer)
IMAGES = {"scene-cpu": {"image": f"raytone/scene-cpu@{DIGEST}"}}


class SceneCpuTests(unittest.TestCase):
    def test_four_recipes_are_bound_to_their_files_and_local_image(self):
        models = json.loads((BASE / "models.json").read_text())
        seen = set()
        for path in (BASE / "recipes").glob("*.json"):
            with self.subTest(path=path), tempfile.TemporaryDirectory() as tmp:
                recipe = recipes.load(json.loads(path.read_text()))
                c, = recipe.components
                seen.add(c.engine)
                files = models[c.repo]["files"]
                self.assertEqual(set(c.include), set(files))
                self.assertEqual(c.revision, models[c.repo]["revision"])
                root = put(Path(tmp) / "hub", c.repo, c.revision, {name: b"{}" for name in files})
                (root / "trees").mkdir()
                (root / "trees" / f"{c.revision}.json").write_text(json.dumps({"files": files}))
                with self.assertRaises(recipes.RecipeError):
                    recipes.specs(recipe, tmp, images={})
                instance, = recipes.specs(recipe, tmp, images=IMAGES)
                cmd = engines.docker_argv(instance, store="/hf", cache="/cache", user=(999, 999), groups=())
                self.assertEqual(cmd[-5:], [DIGEST, "/opt/asr/bin/python", "/app/scene_server.py",
                                            c.engine, f"/hf/hub/{instance.model}"])
                self.assertFalse(any(flag.startswith("--device") for flag in cmd))
                for flag in ("--cpus=4", "--pull=never", "--volume=/hf:/hf:ro", "--memory=8g",
                             f"--publish=127.0.0.1:{instance.port}:8000"):
                    self.assertIn(flag, cmd)
                self.assertFalse(engines.serves_chat(c.engine))
                self.assertEqual(engines.health_path(c.engine), "/health")
                (root / "snapshots" / c.revision / c.include[-1]).unlink()
                self.assertEqual(recipes.status(recipe, tmp)["state"], "missing")
        self.assertEqual(seen, spec.SCENE_CPU)
        self.assertEqual(len(seen), 4)

    def test_no_custom_flags_images_or_environment(self):
        for engine in spec.SCENE_CPU:
            for change in ({"env": {"PYTHONPATH": "/cache"}}, {"args": {"command": "id"}},
                           {"image": "raytone/funasr@" + DIGEST}):
                data = good(engine=engine, args={}, env={}, image=IMAGES["scene-cpu"]["image"])
                with self.subTest(engine=engine, change=change), self.assertRaises(spec.SpecError):
                    spec.load({**data, **change})

    def test_import_is_verified_before_publish_and_never_replaces_a_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            hub = home / "hub"
            hub.mkdir()
            source = home / "org/repo/voices/a.pt"
            source.parent.mkdir(parents=True)
            models = {"org/repo": {"revision": "a" * 40, "files": {"voices/a.pt": {
                "sha256": hashlib.sha256(b"ok").hexdigest(), "size": 2}}}}
            source.write_bytes(b"no")
            with self.assertRaises(ValueError):
                importer.install(models, home, home)
            self.assertFalse(list(hub.iterdir()))
            source.write_bytes(b"ok")
            importer.install(models, home, home)
            source.unlink()
            link = hub / "models--org--repo/snapshots" / ("a" * 40) / "voices/a.pt"
            self.assertEqual(link.read_bytes(), b"ok")
            self.assertFalse(link.readlink().is_absolute())
            with self.assertRaises(FileExistsError):
                importer.install(models, home, home)
