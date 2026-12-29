"""Platform detection, certified memory accounting and the AMD opt-in gate."""
import dataclasses
import json
import os
import pathlib
import stat
import tempfile
import types
import unittest
from contextlib import contextmanager
from unittest.mock import patch

from core import platform as P
from core import spec

_REAL_REALPATH = os.path.realpath


@contextmanager
def _certified(pci, driver="amdgpu"):
    """Fake the sysfs render-node symlink and driver link for a temp PCI tree."""
    def rp(path):
        text = str(path)
        if text.endswith(os.sep + "device") and "render" in text:
            return _REAL_REALPATH(str(pci))
        return _REAL_REALPATH(text)
    with patch.object(P, "_driver_name", return_value=driver), \
            patch.object(P.os.path, "realpath", side_effect=rp):
        yield


def _write(path, text):
    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _amd_tree(root, *, device="0x1586", gfx=110501, minor=128, local_mem=0, bank=125019508736,
              gtt_total=125019508736, gtt_used=36000000000, vram_total=1073741824,
              vram_used=500000000, kfd=True, renders=("renderD128",), heap_type=1,
              pci_class="0x038000", extra_kfd_gpu=False):
    sys_root = pathlib.Path(root) / "sys"
    dev_root = pathlib.Path(root) / "dev"
    pci = sys_root / "bus" / "pci" / "devices" / "0000:66:00.0"
    _write(pci / "vendor", "0x1002")
    _write(pci / "device", device)
    if pci_class is not None:
        _write(pci / "class", pci_class)
    if gtt_total is not None:
        _write(pci / "mem_info_gtt_total", str(gtt_total))
    if gtt_used is not None:
        _write(pci / "mem_info_gtt_used", str(gtt_used))
    if vram_total is not None:
        _write(pci / "mem_info_vram_total", str(vram_total))
    if vram_used is not None:
        _write(pci / "mem_info_vram_used", str(vram_used))
    for name in renders:
        d = sys_root / "class" / "drm" / name
        (d / "device").mkdir(parents=True)
    props = "\n".join([
        "vendor_id 4098", "device_id %d" % (int(device, 16),),
        "gfx_target_version %d" % gfx, "location_id 26112", "domain 0",
        "drm_render_minor %d" % minor, "local_mem_size %d" % local_mem,
        "mem_banks_count 1", "simd_count 80", ""])
    _write(sys_root / "class/kfd/kfd/topology/nodes/1/properties", props)
    _write(sys_root / "class/kfd/kfd/topology/nodes/1/mem_banks/0/properties",
           "heap_type %d\nsize_in_bytes %d\nflags 0\n" % (heap_type, bank))
    _write(sys_root / "class/kfd/kfd/topology/nodes/0/properties",
           "vendor_id 0\ndevice_id 0\ngfx_target_version 0\nlocal_mem_size 0\nmem_banks_count 0\n")
    if extra_kfd_gpu:
        _write(sys_root / "class/kfd/kfd/topology/nodes/2/properties",
               "vendor_id 4098\ndevice_id 5510\ngfx_target_version 110501\nlocation_id 32768\ndomain 0\n"
               "drm_render_minor 129\nlocal_mem_size 0\nmem_banks_count 1\nsimd_count 80\n")
    if kfd:
        _write(dev_root / "kfd", "")
    for name in renders:
        _write(dev_root / "dri" / name, "")
    return sys_root, dev_root, pci


class DetectTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_certifies_strix_halo(self):
        sys_root, dev_root, pci = _amd_tree(self.tmp.name)
        with _certified(pci):
            plat = P.detect(sys_root=sys_root, dev_root=dev_root, machine="x86_64")
        self.assertEqual(plat.profile, P.PROFILE_AMD)
        self.assertEqual(plat.vendor, "amd")
        self.assertEqual(plat.arch_id, "gfx1151")
        self.assertEqual(plat.pci_bdf, "0000:66:00.0")
        self.assertTrue(plat.render_node.endswith("renderD128"))
        self.assertEqual(plat.driver, "amdgpu")
        self.assertTrue(plat.is_amd)

    def test_refuses_when_kfd_missing_or_ambiguous(self):
        sys_root, dev_root, pci = _amd_tree(self.tmp.name, kfd=False)
        with _certified(pci):
            self.assertEqual(P.detect(sys_root=sys_root, dev_root=dev_root, machine="x86_64").profile,
                             P.PROFILE_UNSUPPORTED)
        # two render nodes for the same PCI: ambiguous
        tmp2 = tempfile.TemporaryDirectory()
        self.addCleanup(tmp2.cleanup)
        sys_root, dev_root, pci = _amd_tree(tmp2.name, renders=("renderD128", "renderD129"))
        with _certified(pci):
            plat = P.detect(sys_root=sys_root, dev_root=dev_root, machine="x86_64")
        self.assertEqual(plat.profile, P.PROFILE_UNSUPPORTED)
        self.assertIn("render", plat.reason)

    def test_refuses_wrong_device_or_gfx_target_or_driver(self):
        sys_root, dev_root, pci = _amd_tree(self.tmp.name, gfx=110500)
        with _certified(pci):
            plat = P.detect(sys_root=sys_root, dev_root=dev_root, machine="x86_64")
        self.assertEqual(plat.profile, P.PROFILE_UNSUPPORTED)
        tmp2 = tempfile.TemporaryDirectory()
        self.addCleanup(tmp2.cleanup)
        sys_root, dev_root, pci = _amd_tree(tmp2.name)
        with _certified(pci, driver="simpledrm"):
            plat = P.detect(sys_root=sys_root, dev_root=dev_root, machine="x86_64")
        self.assertEqual(plat.profile, P.PROFILE_UNSUPPORTED)

    def test_non_x86_64_does_not_certify_strix_halo(self):
        sys_root, dev_root, pci = _amd_tree(self.tmp.name)
        with patch.object(P, "_driver_name", return_value="amdgpu"):
            plat = P.detect(sys_root=sys_root, dev_root=dev_root, machine="aarch64")
        self.assertNotEqual(plat.profile, P.PROFILE_AMD)

    def test_nvidia_and_cpu_hosts(self):
        sys_root = pathlib.Path(self.tmp.name) / "sys"
        _write(sys_root / "bus/pci/devices/0000:01:00.0/vendor", "0x10de")
        plat = P.detect(sys_root=sys_root, dev_root=pathlib.Path(self.tmp.name) / "dev", machine="x86_64")
        self.assertEqual(plat.profile, P.PROFILE_NVIDIA)
        plat = P.detect(sys_root=pathlib.Path(self.tmp.name) / "empty", dev_root=pathlib.Path(self.tmp.name) / "dev",
                        machine="x86_64")
        self.assertEqual(plat.profile, P.PROFILE_CPU)
        self.assertFalse(plat.is_amd_host)

    def test_audio_companion_is_not_a_display_device(self):
        sys_root, dev_root, pci = _amd_tree(self.tmp.name)
        audio = sys_root / "bus/pci/devices/0000:66:00.1"
        _write(audio / "vendor", "0x1002")
        _write(audio / "device", "0x1640")
        _write(audio / "class", "0x040300")
        with _certified(pci):
            plat = P.detect(sys_root=sys_root, dev_root=dev_root, machine="x86_64")
        self.assertEqual(plat.profile, P.PROFILE_AMD)

    def test_uncertified_amd_hosts_keep_their_amd_identity(self):
        # a second AMD display function (dGPU) or a second KFD GPU node is refused, but the host
        # is still an AMD host: it must never fall back to the Spark delivery
        sys_root, dev_root, pci = _amd_tree(self.tmp.name, extra_kfd_gpu=True)
        with _certified(pci):
            plat = P.detect(sys_root=sys_root, dev_root=dev_root, machine="x86_64")
        self.assertEqual(plat.profile, P.PROFILE_UNSUPPORTED)
        self.assertTrue(plat.is_amd_host)
        self.assertIn("KFD GPU node", plat.reason)
        tmp2 = tempfile.TemporaryDirectory()
        self.addCleanup(tmp2.cleanup)
        sys_root, dev_root, pci = _amd_tree(tmp2.name)
        other = sys_root / "bus/pci/devices/0000:67:00.0"
        _write(other / "vendor", "0x1002")
        _write(other / "device", "0x744c")
        _write(other / "class", "0x030000")
        with _certified(pci):
            plat = P.detect(sys_root=sys_root, dev_root=dev_root, machine="x86_64")
        self.assertEqual(plat.profile, P.PROFILE_UNSUPPORTED)
        self.assertTrue(plat.is_amd_host)
        # a non-certified AMD display device alone is refused, not treated as no AMD GPU
        tmp3 = tempfile.TemporaryDirectory()
        self.addCleanup(tmp3.cleanup)
        sys_root, dev_root, pci = _amd_tree(tmp3.name, device="0x744c")
        with _certified(pci):
            plat = P.detect(sys_root=sys_root, dev_root=dev_root, machine="x86_64")
        self.assertEqual(plat.profile, P.PROFILE_UNSUPPORTED)
        self.assertTrue(plat.is_amd_host)

    def test_aarch64_amd_gpu_is_not_an_amd_delivery_host_but_is_not_spark_either(self):
        sys_root, dev_root, pci = _amd_tree(self.tmp.name)
        with patch.object(P, "_driver_name", return_value="amdgpu"):
            plat = P.detect(sys_root=sys_root, dev_root=dev_root, machine="aarch64")
        self.assertEqual(plat.profile, P.PROFILE_UNSUPPORTED)
        self.assertTrue(plat.is_amd_host)


class CapacityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def _platform(self, root=None, **kw):
        sys_root, dev_root, pci = _amd_tree(root or self.tmp.name, **kw)
        return P.Platform(P.PROFILE_AMD, "x86_64", vendor="amd", arch_id="gfx1151",
                          pci_bdf="0000:66:00.0", render_node=str(dev_root / "dri" / "renderD128"),
                          driver="amdgpu"), sys_root

    def test_gtt_pool_when_kfd_agrees(self):
        plat, sys_root = self._platform()
        cap = P.capacity(plat, sys_root=sys_root)
        self.assertEqual(cap["capacity_source"], "gtt_pool")
        self.assertEqual(cap["capacity_total_bytes"], 125019508736)
        self.assertEqual(cap["capacity_used_bytes"], 36000000000)
        self.assertEqual(cap["vram_total_bytes"], 1073741824)
        # never the host RAM and never vram+gtt
        self.assertNotEqual(cap["capacity_total_bytes"], 124 * 1024 ** 3)

    def test_unknown_when_bank_differs_or_used_exceeds_total(self):
        plat, sys_root = self._platform(bank=64 * 1024 ** 3)
        self.assertIsNone(P.capacity(plat, sys_root=sys_root)["capacity_source"])
        # a non-public heap (heap_type 0) is host RAM, never the certified GTT pool
        tmp2 = tempfile.TemporaryDirectory()
        self.addCleanup(tmp2.cleanup)
        plat, sys_root = self._platform(tmp2.name, heap_type=0)
        self.assertIsNone(P.capacity(plat, sys_root=sys_root)["capacity_source"])
        tmp3 = tempfile.TemporaryDirectory()
        self.addCleanup(tmp3.cleanup)
        plat, sys_root = self._platform(tmp3.name, gtt_used=200000000000)
        cap = P.capacity(plat, sys_root=sys_root)
        self.assertIsNone(cap["capacity_source"])
        self.assertEqual(cap["gtt_total_bytes"], 125019508736)

    def test_non_amd_platform_has_no_gpu_capacity(self):
        nv = P.Platform(P.PROFILE_NVIDIA, "aarch64", vendor="nvidia")
        self.assertEqual(P.capacity(nv)["capacity_source"], None)


class PolicyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.file = pathlib.Path(self.tmp.name) / "platform.json"

    def _fstat(self, mode=stat.S_IFREG | 0o644, uid=0):
        return lambda fd: os.stat_result((mode, 0, 0, 0, uid, 0, 0, 0, 0, 0))

    def _load(self, fstat):
        return P.load_policy(self.file, fstat=fstat)

    def test_missing_or_malformed_is_disabled(self):
        self.assertFalse(self._load(self._fstat(uid=1000)).amd_enabled)
        self.file.write_text("not json", encoding="utf-8")
        self.assertFalse(self._load(self._fstat()).amd_enabled)
        self.file.write_text(json.dumps({"amd_gfx1151": "yes"}), encoding="utf-8")
        self.assertFalse(self._load(self._fstat()).amd_enabled)

    def test_root_owned_enabled_file(self):
        self.file.write_text(json.dumps({"amd_gfx1151": True}), encoding="utf-8")
        self.assertTrue(self._load(self._fstat()).amd_enabled)
        # writable by group/others, wrong owner, or not a regular file: disabled
        self.assertFalse(self._load(self._fstat(mode=stat.S_IFREG | 0o664)).amd_enabled)
        self.assertFalse(self._load(self._fstat(uid=1000)).amd_enabled)
        self.assertFalse(self._load(self._fstat(mode=stat.S_IFDIR | 0o755)).amd_enabled)

    def test_a_symlink_is_refused_when_opened(self):
        if os.name != "posix":
            self.skipTest("O_NOFOLLOW")
        real = pathlib.Path(self.tmp.name) / "real.json"
        real.write_text(json.dumps({"amd_gfx1151": True}), encoding="utf-8")
        self.file.symlink_to(real)
        self.assertFalse(P.load_policy(self.file).amd_enabled)
        self.assertTrue(P.load_policy(real, fstat=self._fstat()).amd_enabled)


class AuthorizeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.kfd = pathlib.Path(self.tmp.name) / "kfd"
        self.render = pathlib.Path(self.tmp.name) / "renderD128"
        self.kfd.write_text("", encoding="utf-8")
        self.render.write_text("", encoding="utf-8")
        # device nodes are character devices with the given mode/owner; other paths use real stat
        self.modes = {str(self.kfd): [stat.S_IFCHR | 0o666, 0, 0],
                      str(self.render): [stat.S_IFCHR | 0o666, 0, 0]}
        real_stat = os.stat

        def fake_stat(path, *a, **k):
            entry = self.modes.get(str(path))
            if entry is not None:
                mode, uid, gid = entry
                return os.stat_result((mode, 0, 0, 0, uid, gid, 0, 0, 0, 0))
            return real_stat(path, *a, **k)
        patcher = patch.object(P.os, "stat", side_effect=fake_stat)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.plat = P.Platform(P.PROFILE_AMD, "x86_64", vendor="amd", arch_id="gfx1151",
                               pci_bdf="0000:66:00.0", render_node=str(self.render), driver="amdgpu")
        self.img = P.ImageInfo("sha256:" + "a" * 64, "linux", "amd64")
        self.gpu = types.SimpleNamespace(engine="vllm")
        self.cpu = types.SimpleNamespace(engine="kokoro")

    def auth(self, spec_obj, plat, policy, img=None, user=(961, 961), groups=()):
        return P.authorize(spec_obj, platform=plat, policy=policy, image_info=img or self.img,
                           user=user, groups=groups, kfd_node=str(self.kfd))

    def test_disabled_policy_refuses_amd_gpu(self):
        with self.assertRaisesRegex(P.PlatformError, "disabled"):
            self.auth(self.gpu, self.plat, P.Policy(amd_enabled=False))

    def test_enabled_policy_with_amd64_image_passes(self):
        self.auth(self.gpu, self.plat, P.Policy(amd_enabled=True))

    def test_wrong_architecture_and_unsupported_platform_refuse(self):
        with self.assertRaisesRegex(P.PlatformError, "amd64"):
            self.auth(self.gpu, self.plat, P.Policy(amd_enabled=True),
                      img=P.ImageInfo("sha256:" + "b" * 64, "linux", "arm64"))
        bad = dataclasses.replace(self.plat, profile=P.PROFILE_UNSUPPORTED, reason="no kfd")
        with self.assertRaisesRegex(P.PlatformError, "not supported"):
            self.auth(self.gpu, bad, P.Policy(amd_enabled=True))
        with self.assertRaisesRegex(P.PlatformError, "image identity"):
            P.authorize(self.gpu, platform=self.plat, policy=P.Policy(amd_enabled=True),
                        image_info=None, user=(961, 961), kfd_node=str(self.kfd))

    def test_image_inheriting_gpu_visibility_is_refused(self):
        for env in (("NVIDIA_VISIBLE_DEVICES=all",), ("NVIDIA_DRIVER_CAPABILITIES=compute",),
                    ("HIP_VISIBLE_DEVICES=0",), ("HSA_OVERRIDE_GFX_VERSION=11.0.0",), ("CUDA_VISIBLE_DEVICES=0",)):
            with self.subTest(env), self.assertRaisesRegex(P.PlatformError, "forbidden environment"):
                self.auth(self.gpu, self.plat, P.Policy(amd_enabled=True),
                          img=P.ImageInfo("sha256:" + "a" * 64, "linux", "amd64", env=env))
        self.auth(self.gpu, self.plat, P.Policy(amd_enabled=True),
                  img=P.ImageInfo("sha256:" + "a" * 64, "linux", "amd64", env=("PATH=/usr/bin", "HF_HUB_OFFLINE=1")))

    def test_nvidia_keeps_old_path_without_policy(self):
        nv = P.Platform(P.PROFILE_NVIDIA, "aarch64", vendor="nvidia")
        self.auth(self.gpu, nv, P.Policy(amd_enabled=False), img=P.ImageInfo("sha256:" + "c" * 64, "linux", "arm64"))

    def test_cpu_engine_needs_matching_arch_but_no_gpu(self):
        self.auth(self.cpu, P.Platform(P.PROFILE_CPU, "x86_64"), P.Policy(amd_enabled=False))
        with self.assertRaisesRegex(P.PlatformError, "linux/amd64"):
            self.auth(self.cpu, P.Platform(P.PROFILE_CPU, "x86_64"), P.Policy(amd_enabled=False),
                      img=P.ImageInfo("sha256:" + "d" * 64, "linux", "arm64"))

    def test_unreadable_device_refuses(self):
        self.modes[str(self.kfd)][0] = stat.S_IFCHR | 0o600
        with self.assertRaisesRegex(P.PlatformError, "cannot access"):
            self.auth(self.gpu, self.plat, P.Policy(amd_enabled=True), user=(961, 961))

    def test_posix_permission_classes_do_not_fall_through(self):
        kfd, render = str(self.kfd), str(self.render)
        # owner matches: owner bits decide
        self.modes[kfd] = [stat.S_IFCHR | 0o600, 961, 0]
        self.auth(self.gpu, self.plat, P.Policy(amd_enabled=True), user=(961, 961))
        # owner matches with no read bit, even though 'other' is rw: refused
        self.modes[kfd] = [stat.S_IFCHR | 0o206, 961, 0]
        with self.assertRaisesRegex(P.PlatformError, "cannot access"):
            self.auth(self.gpu, self.plat, P.Policy(amd_enabled=True), user=(961, 961))
        # group matches (primary), 0660: allowed
        self.modes[kfd] = [stat.S_IFCHR | 0o660, 0, 961]
        self.auth(self.gpu, self.plat, P.Policy(amd_enabled=True), user=(961, 961))
        # group matches via a supplementary group: allowed
        self.modes[kfd] = [stat.S_IFCHR | 0o660, 0, 987]
        self.auth(self.gpu, self.plat, P.Policy(amd_enabled=True), user=(961, 961), groups=(987,))
        with self.assertRaisesRegex(P.PlatformError, "cannot access"):
            self.auth(self.gpu, self.plat, P.Policy(amd_enabled=True), user=(961, 961), groups=())
        # group matches but has no group bits, while 'other' is rw: refused (no fall-through)
        self.modes[kfd] = [stat.S_IFCHR | 0o604, 0, 987]
        with self.assertRaisesRegex(P.PlatformError, "cannot access"):
            self.auth(self.gpu, self.plat, P.Policy(amd_enabled=True), user=(961, 961), groups=(987,))
        # a regular file at the device path is never a device
        self.modes[kfd] = [stat.S_IFREG | 0o666, 0, 0]
        with self.assertRaisesRegex(P.PlatformError, "cannot access"):
            self.auth(self.gpu, self.plat, P.Policy(amd_enabled=True), user=(961, 961))
        self.modes[kfd] = [stat.S_IFCHR | 0o666, 0, 0]
        self.modes[render] = [stat.S_IFCHR | 0o660, 0, 987]
        self.auth(self.gpu, self.plat, P.Policy(amd_enabled=True), user=(961, 961), groups=(987,))


if __name__ == "__main__":
    unittest.main()
