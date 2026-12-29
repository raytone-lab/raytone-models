"""The privileged helper: the only code that runs as root. It registers an instance from a spec,
starts and stops its systemd unit, and (as the unit's ExecStart) builds the confined docker run.
Paths are parameters here; the installed entry point fixes them."""
import json
import os
import pathlib
import stat
import tempfile
import unittest

from core import helper
from core import platform as platform_mod
from tests.test_spec import DIGEST, H3, SNAPSHOT, comfyui, good

# legacy tests describe the NVIDIA/Thor delivery; pin the probe so they do not read the host
NVIDIA = platform_mod.Platform(platform_mod.PROFILE_NVIDIA, "aarch64", vendor="nvidia")


class HelperTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = pathlib.Path(self.tmp.name)
        self.store, self.run, self.cache = t / "hf", t / "run", t / "cache"
        (self.store / "hub" / SNAPSHOT).mkdir(parents=True)
        (self.store / "hub" / H3).mkdir(parents=True)
        self.built = {"raytone/comfyui": f"raytone/comfyui@{DIGEST}"}
        self.calls = []
        self.chowned = []
        self.paths = dict(store=self.store, run_dir=self.run, cache=self.cache, systemctl=self.calls.append,
                          engine_user=lambda platform=None: ((961, 961), (983, 987)), local_images=lambda: self.built,
                          chown=lambda p, uid, gid: self.chowned.append((pathlib.Path(p).name, uid, gid)),
                          platform_probe=lambda: NVIDIA, policy_loader=lambda: platform_mod.Policy(),
                          lock_path=t / "gpu.lock")

    def tearDown(self):
        self.tmp.cleanup()

    def start(self, **over):
        return helper.start(json.dumps(good(**over)), **self.paths)

    def test_start_registers_and_starts_the_unit(self):
        self.start()
        entry = self.run / "instances" / "qwen38-27b.json"
        self.assertEqual(json.loads(entry.read_text())["served_name"], "qwen3.8-27b")
        self.assertEqual(stat.S_IMODE(entry.stat().st_mode), 0o644)
        self.assertEqual(self.calls, [["start", "raytone-engine@qwen38-27b.service"]])
        self.assertTrue((self.cache / "qwen38-27b").is_dir())
        # the cache is the engine user's alone
        self.assertEqual(self.chowned, [("qwen38-27b", 961, 961)])
        self.assertEqual(stat.S_IMODE((self.cache / "qwen38-27b").stat().st_mode), 0o700)

    def test_a_bad_spec_changes_nothing(self):
        with self.assertRaises(helper.HelperError):
            self.start(image="vllm/vllm-openai:latest")
        self.assertFalse((self.run / "instances").exists() and any((self.run / "instances").iterdir()))
        self.assertEqual(self.calls, [])

    def test_the_model_must_be_in_the_store(self):
        with self.assertRaises(helper.HelperError):
            self.start(model="models--x--y/snapshots/" + "1" * 40)

    def test_a_snapshot_linked_out_of_the_store_is_refused(self):
        outside = pathlib.Path(self.tmp.name) / "elsewhere"
        outside.mkdir()
        link = self.store / "hub" / "models--x--y" / "snapshots" / ("2" * 40)
        link.parent.mkdir(parents=True)
        link.symlink_to(outside)
        with self.assertRaises(helper.HelperError):
            self.start(model="models--x--y/snapshots/" + "2" * 40)

    def test_ports_and_names_do_not_collide(self):
        self.start()
        with self.assertRaises(helper.HelperError):
            self.start(id="other", served_name="other")          # same port
        with self.assertRaises(helper.HelperError):
            self.start(id="other", port=18002)                   # same served name
        self.start(id="qwen38-27b", port=18003)                 # the same instance may be restarted
        self.assertEqual(self.calls[-1], ["start", "raytone-engine@qwen38-27b.service"])

    def test_restarting_an_instance_stops_the_old_one_first(self):
        # From Codex's PR review: `systemctl start` on a running unit does nothing, so a new port in
        # the registry would point the router at nobody
        self.start()
        self.start(port=18005)
        self.assertEqual(self.calls[-2:], [["stop", "raytone-engine@qwen38-27b.service"],
                                           ["start", "raytone-engine@qwen38-27b.service"]])
        self.assertEqual(json.loads((self.run / "instances" / "qwen38-27b.json").read_text())["port"], 18005)

    def test_a_failed_start_is_unregistered(self):
        def failing(args):
            if args[0] == "start":
                raise helper.subprocess.CalledProcessError(1, ["systemctl", *args])
        with self.assertRaises(helper.HelperError):
            helper.start(json.dumps(good()), **{**self.paths, "systemctl": failing})
        self.assertFalse((self.run / "instances" / "qwen38-27b.json").exists())

    def test_the_unit_unregisters_when_it_ends(self):
        self.start()
        helper.unregister("qwen38-27b", **self.paths)
        self.assertFalse((self.run / "instances" / "qwen38-27b.json").exists())

    def test_stop_stops_and_unregisters(self):
        self.start()
        helper.stop("qwen38-27b", **self.paths)
        self.assertEqual(self.calls[-1], ["stop", "raytone-engine@qwen38-27b.service"])
        self.assertFalse((self.run / "instances" / "qwen38-27b.json").exists())

    def test_dsv41_prepares_private_cache_directories(self):
        image = "raytone/tensorfold-dsv41"
        self.built[image] = f"{image}@{DIGEST}"
        self.start(id="ds41", engine="tensorfold-dsv41", image=self.built[image], args={})
        for name in ("prepared", "sessions"):
            folder = self.cache / "ds41" / name
            self.assertTrue(folder.is_dir())
            self.assertEqual(stat.S_IMODE(folder.stat().st_mode), 0o700)
            self.assertIn((name, 961, 961), self.chowned)

    def test_a_local_image_must_be_the_one_built_here(self):
        # From Codex's review of PR #5: docker runs a local engine by its bare image ID, so any
        # image on the machine could be named raytone/comfyui@<its id>; only the ID build-engine
        # recorded in root's engines file may run
        helper.start(json.dumps(comfyui(model=H3)), **self.paths)
        self.assertIn(DIGEST, helper.run_argv("qwen38-27b", **self.paths))
        other = "raytone/comfyui@sha256:" + "f" * 64
        with self.assertRaises(helper.HelperError):
            helper.start(json.dumps(comfyui(model=H3, image=other, id="other", port=18002, served_name="other")), **self.paths)
        self.built = {}
        with self.assertRaises(helper.HelperError):
            helper.run_argv("qwen38-27b", **self.paths)

    def test_a_local_vllm_image_must_be_recorded_too(self):
        from tests.test_spec import good as g
        with self.assertRaises(helper.HelperError):
            helper.start(json.dumps(g(image=f"raytone/vllm-flashnext@{DIGEST}")), **self.paths)
        self.built["raytone/vllm-flashnext"] = f"raytone/vllm-flashnext@{DIGEST}"
        helper.start(json.dumps(g(image=f"raytone/vllm-flashnext@{DIGEST}")), **self.paths)

    def test_the_local_engines_file_is_root_s(self):
        t = pathlib.Path(self.tmp.name)
        f = t / "engines.json"
        f.write_text(json.dumps({"comfyui": {"image": f"raytone/comfyui@{DIGEST}"}, "vllm": {"image": "x"}}))
        open_real = lambda p, flags: os.open(p, os.O_RDONLY)
        root = lambda fd: os.stat_result((stat.S_IFREG | 0o644, 0, 0, 0, 0, 0, 0, 0, 0, 0))
        self.assertEqual(helper.local_images(f, opener=open_real, fstat=root),
                         {"raytone/comfyui": f"raytone/comfyui@{DIGEST}"})
        user = lambda fd: os.stat_result((stat.S_IFREG | 0o644, 0, 0, 0, 1000, 0, 0, 0, 0, 0))
        writable = lambda fd: os.stat_result((stat.S_IFREG | 0o666, 0, 0, 0, 0, 0, 0, 0, 0, 0))
        for fstat in (user, writable):
            self.assertEqual(helper.local_images(f, opener=open_real, fstat=fstat), {})
        self.assertEqual(helper.local_images(t / "missing.json", opener=open_real, fstat=root), {})

    def test_stop_refuses_a_bad_id(self):
        with self.assertRaises(helper.HelperError):
            helper.stop("../../etc/passwd", **self.paths)
        with self.assertRaises(helper.HelperError):
            helper.stop("qwen\n", **self.paths)

    def test_run_builds_the_argv_from_the_registered_spec_only(self):
        self.start()
        argv = helper.run_argv("qwen38-27b", **self.paths)
        self.assertEqual(argv[:3], ["docker", "run", "--rm"])
        self.assertIn(f"--volume={self.store}:/hf:ro", argv)
        # a registry entry edited behind the helper's back is validated again
        entry = self.run / "instances" / "qwen38-27b.json"
        d = json.loads(entry.read_text())
        d["image"] = "evil.example/x@sha256:" + "b" * 64
        entry.write_text(json.dumps(d))
        with self.assertRaises(helper.HelperError):
            helper.run_argv("qwen38-27b", **self.paths)

    def lstat_of(self, tree):
        """A fake lstat over {path: (is_dir, is_link, uid, mode)}."""
        def lstat(p):
            if p not in tree:
                raise FileNotFoundError(p)
            is_dir, is_link, uid, mode = tree[p]
            kind = stat.S_IFLNK if is_link else (stat.S_IFDIR if is_dir else stat.S_IFREG)
            return os.stat_result((kind | mode, 0, 0, 0, uid, 0, 0, 0, 0, 0))
        return lstat

    def test_the_store_is_a_path_the_user_cannot_swap(self):
        # From Codex's review: the path is checked and then handed to docker, so it must not be
        # replaceable in between: root-owned, not group/other-writable, from / down, no links.
        good_tree = {"/": (1, 0, 0, 0o755), "/var": (1, 0, 0, 0o755), "/var/lib": (1, 0, 0, 0o755),
                     "/var/lib/raytone-models": (1, 0, 0, 0o755), "/var/lib/raytone-models/hf": (1, 0, 0, 0o755)}
        self.assertEqual(helper.check_store("/var/lib/raytone-models/hf", lstat=self.lstat_of(good_tree)),
                         pathlib.Path("/var/lib/raytone-models/hf"))
        bad = {
            "user-owned store": {**good_tree, "/var/lib/raytone-models/hf": (1, 0, 1000, 0o755)},
            "group-writable parent": {**good_tree, "/var/lib/raytone-models": (1, 0, 0, 0o775)},
            "a link on the way": {**good_tree, "/var/lib": (1, 1, 0, 0o777)},
        }
        for name, tree in bad.items():
            with self.subTest(name), self.assertRaises(helper.HelperError):
                helper.check_store("/var/lib/raytone-models/hf", lstat=self.lstat_of(tree))
        for path in ("/home/nvidia/.local/share/raytone/hf", "/", "/var/lib/raytone-models", "/var/lib/raytone-models/../x",
                     "relative/hf"):
            with self.subTest(path), self.assertRaises(helper.HelperError):
                helper.check_store(path, lstat=self.lstat_of(good_tree))

    def test_the_cli_reads_the_spec_from_stdin(self):
        # pkexec passes no environment and arguments are visible in ps: the spec comes on stdin
        self.assertEqual(helper.parse_args(["start"]).command, "start")
        with self.assertRaises(SystemExit):
            helper.parse_args(["start", "--store", "/"])


if __name__ == "__main__":
    unittest.main()
