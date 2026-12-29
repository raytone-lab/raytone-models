"""Exercise signed scene plans without starting any engine."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from core import cli, recipes, scenes, spec


class ScenesTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.env = SimpleNamespace(registry=self.folder, engines={}, hf_home=self.folder, probe=Mock(return_value=True),
                                   helper=Mock(side_effect=self.helper), meminfo=lambda: {"available": 120 << 30})
        self.enterContext(patch.object(scenes, "PROFILES", scenes.profiles(False)))
        self.ids = scenes.PROFILES["media"][2]
        self.signed = {key: SimpleNamespace(id=key, memory_gib=20, components=[
            SimpleNamespace(served_name=key, engine="comfyui", role="image")]) for key in self.ids}
        self.specs = [spec.Spec(key, "comfyui", "image", "snapshot", key, 18000 + i, {}, {})
                      for i, key in enumerate(self.ids)]

    def helper(self, args, stdin=None):
        if args == ["start"]:
            (self.folder / (json.loads(stdin)["id"] + ".json")).write_text(stdin)
        else:
            (self.folder / (args[1] + ".json")).unlink()

    def test_catalog_has_five_profiles_and_never_invents_weights(self):
        rows = [{"id": rid, "state": "ready", "running": False} for rid in self.ids]
        profiles = scenes.catalog(list(self.signed.values()), rows)
        self.assertEqual([p["id"] for p in profiles], ["all", "daily", "code", "media", "kb"])
        self.assertTrue(profiles[1]["missing"])
        self.assertEqual(profiles[3]["missing"], [])
        self.assertFalse(profiles[3]["registered"])
        rows[0]["state"] = "missing"
        self.assertTrue(scenes.catalog(list(self.signed.values()), rows)[3]["missing"])

    def test_preflight_all_specs_and_memory_before_launch(self):
        with patch.object(recipes, "specs", side_effect=[[s] for s in self.specs]) as resolve:
            self.env.meminfo = lambda: {"available": 59 << 30}
            with self.assertRaisesRegex(SystemExit, "60 GiB"):
                scenes.plan("media", self.signed, self.env)
            self.assertEqual(resolve.call_count, 3)
        self.env.helper.assert_not_called()
        with self.assertRaisesRegex(SystemExit, "Unavailable"):
            scenes.plan("daily", self.signed, self.env)

    def test_only_registered_healthy_instances_count(self):
        scenes.start(self.specs, self.env)
        self.assertEqual(self.env.probe.call_count, 3)
        self.assertEqual(len(list(self.folder.glob("*.json"))), 3)
        self.env.helper.reset_mock()
        with self.assertRaisesRegex(SystemExit, "Already registered"):
            scenes.start(self.specs, self.env)
        self.env.helper.assert_not_called()

    def test_timeout_rolls_back_only_new_entries(self):
        other = self.folder / "other.json"
        other.write_text("{}")
        self.env.probe.side_effect = [True, False]
        with self.assertRaisesRegex(SystemExit, "Not ready"):
            scenes.start(self.specs, self.env, timeout=0)
        self.assertEqual(list(self.folder.glob("*.json")), [other])

    def test_dont_stop_a_replaced_entry(self):
        entry = self.folder / (self.ids[0] + ".json")

        def replaced(url):
            entry.write_text("{}")
            return False

        self.env.probe.side_effect = replaced
        with self.assertRaises(SystemExit):
            scenes.start(self.specs, self.env, timeout=0)
        self.assertEqual(entry.read_text(), "{}")

    def test_stop_requires_the_whole_matching_group(self):
        with patch.object(cli, "_recipes", return_value=(list(self.signed.values()), [])), \
                patch.object(cli, "_matching", side_effect=[({"a": "one"}, []), ({}, ["two"])]), \
                patch.object(cli.activity, "acquire"):
            with self.assertRaisesRegex(SystemExit, "Scene changed"):
                cli.cmd_scene(SimpleNamespace(action="stop", id="media"), self.env)
        self.env.helper.assert_not_called()

    def test_device_catalog_resolves_display_start_and_stop_ids(self):
        self.env.scene_catalog = SimpleNamespace(recipe_id=lambda rid: "device-" + rid)
        profiles = scenes.profiles_for(self.env)
        self.assertEqual(list(profiles), ["all", "daily", "code", "media", "kb"])
        cards = scenes.catalog([], [], self.env)
        self.assertEqual(cards[1]["missing"], ["device-qwen4-35b-a3b"])
        with self.assertRaisesRegex(SystemExit, "device-qwen4-35b-a3b"):
            scenes.plan("daily", {}, self.env)
        self.env.helper.assert_not_called()

    def test_device_preflight_blocks_launch_but_preserves_registered_stop(self):
        self.env.platform = object()
        self.env.scene_catalog = SimpleNamespace(recipe_id=lambda rid: "device-" + rid,
                                                 launch_problem=lambda specs, platform: "Check the device")
        rid = "device-qwen4-35b-a3b"
        r = next(iter(self.signed.values()))
        r.id = rid
        row = dict(id=rid, state="ready", running=False)
        with patch.object(recipes, "specs", return_value=[self.specs[0]]):
            card = scenes.catalog([r], [row], self.env)[1]
            self.assertEqual(card["blocked"], "Check the device")
            self.assertEqual(card["missing"], [])
            with self.assertRaisesRegex(SystemExit, "Check the device"):
                scenes.plan("daily", {rid: r}, self.env)
        self.env.helper.assert_not_called()
        row["running"] = True
        self.assertNotIn("blocked", scenes.catalog([r], [row], self.env)[1])
        with patch.object(cli, "_recipes", return_value=([r], [])), \
                patch.object(cli, "_matching", return_value=({"chat": "one"}, [])), \
                patch.object(cli.activity, "acquire"), patch.object(self.env, "helper") as stop:
            cli.cmd_scene(SimpleNamespace(action="stop", id="daily"), self.env)
            stop.assert_called_once_with(["stop", "one"])
