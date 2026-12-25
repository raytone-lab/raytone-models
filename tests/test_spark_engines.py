"""Spark adapter tests use temporary snapshots and inspect argv without starting containers."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from core import engines, recipes, spec
from tests.test_recipes import REPO, recipe
from tests.test_spec import DIGEST, SNAPSHOT, good, sglang
from tests.test_store import SHA, put


def argv(instance):
    return engines.docker_argv(instance, store="/srv/hf", cache="/cache/test", user=(961, 961), groups=())


def local(engine, image, args=None, env=None):
    return spec.load(good(engine=engine, image=f"raytone/{image}@{DIGEST}", args=args or {}, env=env or {}))


class SparkEngineTests(unittest.TestCase):
    def test_media_servers_have_their_own_entry_points_and_stay_out_of_chat(self):
        for engine, image, script in [("yue2", "media", "yue2_server.py"), ("moss", "media", "moss_server.py"),
                                      ("qwenimage", "qwenimage", "server.py")]:
            with self.subTest(engine=engine):
                instance = local(engine, image)
                cmd = argv(instance)
                self.assertEqual(cmd[-3], DIGEST)
                self.assertEqual(cmd[-1], "/app/" + script)
                name = "QWENIMG_MODEL" if engine == "qwenimage" else "MEDIA_MODEL_ROOT"
                self.assertIn(f"--env={name}=/hf/hub/{SNAPSHOT}", cmd)
                self.assertFalse(engines.serves_chat(engine))
                self.assertEqual(engines.health_path(engine), "/health")

    def test_local_sglang_accepts_qwen4_and_muse_options(self):
        instance = spec.load(sglang(image=f"raytone/sglang-muse15@{DIGEST}",
                                    args={"no-ple-offload-embedding": True,
                                          "speculative-draft-model-quantization": "modelopt_fp4"},
                                    env={"RAYTONE_LOAD_THREADS": "8"}))
        cmd = argv(instance)
        self.assertIn(DIGEST, cmd)
        self.assertIn("--env=RAYTONE_LOAD_THREADS=8", cmd)
        self.assertIn("--no-ple-offload-embedding", cmd)
        self.assertEqual(cmd[cmd.index("--speculative-draft-model-quantization") + 1], "modelopt_fp4")

    def test_sglang_rejects_unsupported_settings(self):
        for options in [dict(env={"RAYTONE_LOAD_THREADS": "65"}), dict(env={"RAYTONE_LOAD_THREADS": 4}),
                        dict(args={"speculative-draft-model-quantization": "unknown"}),
                        dict(image=f"raytone/sglang-@{DIGEST}")]:
            with self.subTest(options=options), self.assertRaises(spec.SpecError):
                spec.load(sglang(**options))

    def test_tensorfold_drafter_comes_from_the_recipe_snapshot(self):
        data = recipe()
        data["components"][0].update(engine="tensorfold", image="raytone/tensorfold-glm53@local",
                                     draft={"repo": "test/drafter", "revision": SHA}, args={})
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            for repo in (REPO, "test/drafter"):
                root = put(home / "hub", repo, SHA, {"config.json": b"{}"})
                (root / "trees").mkdir()
                (root / "trees" / f"{SHA}.json").write_text(json.dumps({"files": {"config.json": {"size": 2}}}))
            images = {"glm": {"image": f"raytone/tensorfold-glm53@{DIGEST}"}}
            instance, = recipes.specs(recipes.load(data), home, images=images)
        cmd = argv(instance)
        self.assertEqual(cmd[cmd.index("--entrypoint") + 1], "/usr/local/bin/tensorfold-native")
        self.assertEqual(cmd.count("--drafter"), 1)
        self.assertEqual(cmd[cmd.index("--drafter") + 1], f"/hf/hub/models--test--drafter/snapshots/{SHA}")

    def test_dsv41_snapshot_mounts_and_session_settings(self):
        instance = local("tensorfold-dsv41", "tensorfold-dsv41", {"context": 8192, "parallel": 2})
        cmd = argv(instance)
        for source, dest in [("", "/model"), ("/engram", "/engram"), ("/tf-assets", "/assets")]:
            self.assertIn(f"--volume=/srv/hf/hub/{SNAPSHOT}{source}:{dest}:ro", cmd)
        self.assertIn("--env=TF_DSV41_CONTEXT=8192", cmd)
        self.assertIn("--env=TF_DSV41_SLOTS=2", cmd)

    def test_dsv41_ignores_installed_spark_attic(self):
        instance = local("tensorfold-dsv41", "tensorfold-dsv41")
        paths = {"/run/spark-attic/attic.sock", "/etc/spark-attic/key"}
        with patch("os.path.exists", side_effect=paths.__contains__):
            cmd = argv(instance)
        self.assertFalse(any("spark-attic" in arg for arg in cmd))
        self.assertFalse(any("TF_CUDA_CARVEOUT" in arg for arg in cmd))

    def test_ds4_passes_snapshot_paths_and_memory_budget(self):
        args = {"model-file": "model.gguf", "vision-gguf": "vision.gguf", "zchain": "zchain.bin",
                "engram-dir": "assets/engram", "posttrain": "posttrain", "mem-budget-mb": 90000}
        cmd = argv(local("ds4", "ds4", args, {"DS4_AVAIL_FLOOR_GB": "6"}))
        self.assertIn(f"/hf/hub/{SNAPSHOT}/assets/engram", cmd)
        self.assertEqual(cmd[cmd.index("--mem-budget-mb") + 1], "90000")
        self.assertIn("--env=DS4_AVAIL_FLOOR_GB=6", cmd)
        self.assertNotIn("--env=DS4_AVAIL_FLOOR_GB=4", cmd)

    def test_ds4_restricts_asset_paths_to_relative_components(self):
        for path in ("../other", "/outside", "a/../b", "--option"):
            with self.subTest(path=path), self.assertRaises(spec.SpecError):
                local("ds4", "ds4", {"model-file": "model.gguf", "engram-dir": path})
