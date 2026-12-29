"""Platform detection and policy gates for engine containers.

NVIDIA hosts keep the historical NVIDIA CDI path unchanged.  An AMD Strix Halo
(Ryzen AI Max+ 395, gfx1151) host is recognised only when the PCI function,
its single render node and its KFD topology node all agree; anything ambiguous
is refused rather than treated as NVIDIA.  An AMD host that fails certification
still keeps vendor="amd" (is_amd_host): it never falls back to the Spark
delivery, it only loses the ability to start AMD GPU engines.

The AMD opt-in lives in a root-owned file (/etc/raytone-models/platform.json,
{"amd_gfx1151": true}) so a user environment cannot grant itself the device.
"""
from __future__ import annotations

import dataclasses
import json
import os
import pathlib
import platform as platform_mod
import re
import stat
import subprocess

PROFILE_NVIDIA = "nvidia"
PROFILE_AMD = "amd-gfx1151"
PROFILE_CPU = "cpu"
PROFILE_UNSUPPORTED = "unsupported"

AMD_VENDOR_ID = "0x1002"
AMD_STRIX_HALO_DEVICE = "0x1586"
AMD_VENDOR_NUMERIC = 0x1002
AMD_DEVICE_NUMERIC = 0x1586
AMD_GFX1151_TARGET = 110501
AMD_ARCH = "gfx1151"
NVIDIA_VENDOR_ID = "0x10de"
# KFD heap_type of the public (GPU-visible) memory bank
KFD_HEAP_PUBLIC = 1

POLICY_PATH = pathlib.Path("/etc/raytone-models/platform.json")

_BDF_RE = re.compile(r"^([0-9a-fA-F]{4}):([0-9a-fA-F]{2}):([0-9a-fA-F]{2})\.([0-7])$")
_RENDER_RE = re.compile(r"^renderD(\d+)$")
_ARCH_NAMES = {"x86_64": "amd64", "amd64": "amd64", "aarch64": "arm64", "arm64": "arm64"}

# Variables an AMD image must not inherit: NVIDIA/CDI visibility, vendor device
# selection (the container gets only the certified devices), and architecture
# spoofing.  Docker keeps image ENV even when `--env` does not repeat it.
FORBIDDEN_IMAGE_ENV_PREFIXES = ("NVIDIA_",)
FORBIDDEN_IMAGE_ENV_NAMES = frozenset({
    "CUDA_VISIBLE_DEVICES", "CUDA_DEVICE_ORDER",
    "HIP_VISIBLE_DEVICES", "ROCR_VISIBLE_DEVICES", "AMD_VISIBLE_DEVICES",
    "GPU_DEVICE_ORDINAL", "HSA_OVERRIDE_GFX_VERSION", "GGML_HIP_ARCH_OVERRIDE",
})


class PlatformError(RuntimeError):
    pass


@dataclasses.dataclass(frozen=True)
class Platform:
    profile: str
    cpu_arch: str
    vendor: str = None
    arch_id: str = None
    pci_bdf: str = None
    render_node: str = None
    driver: str = None
    reason: str = ""

    @property
    def is_amd(self):
        """Certified AMD gfx1151: AMD GPU engines may start when the opt-in and window hold."""
        return self.profile == PROFILE_AMD

    @property
    def is_amd_host(self):
        """An AMD GPU host, certified or not: AMD delivery rules apply and Spark never does."""
        return self.profile == PROFILE_AMD or (self.vendor == "amd")

    def to_json(self):
        return {k: getattr(self, k) for k in
                ("profile", "cpu_arch", "vendor", "arch_id", "pci_bdf", "render_node", "driver", "reason")}


@dataclasses.dataclass(frozen=True)
class Policy:
    amd_enabled: bool = False


@dataclasses.dataclass(frozen=True)
class ImageInfo:
    image_id: str = None
    os: str = None
    architecture: str = None
    env: tuple = ()


def _read(path):
    try:
        return pathlib.Path(path).read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return None


def _read_int(path):
    text = _read(path)
    if text is None:
        return None
    try:
        return int(text, 0)
    except ValueError:
        return None


def _pci_class(pci_dir):
    text = _read(pci_dir / "class")
    if text is None:
        return None
    try:
        return int(text, 16)
    except ValueError:
        return None


def _is_display(pci_dir):
    """A display function (PCI class 0x03xxxx).  Audio and other companion functions of the
    same card are not display devices; a missing class file is treated as a display device so
    that an unknown AMD function is refused rather than ignored."""
    cls = _pci_class(pci_dir)
    return cls is None or (cls >> 16) == 0x03


def _driver_name(pci_dir):
    link = pci_dir / "driver"
    try:
        return link.resolve().name or None
    except OSError:
        try:
            return os.readlink(link).rstrip("/").split("/")[-1] or None
        except OSError:
            return None


def _read_props(path):
    props = {}
    text = _read(path)
    if text is None:
        return None
    for line in text.splitlines():
        key, _, value = line.partition(" ")
        if key and value:
            try:
                props[key] = int(value.strip(), 0)
            except ValueError:
                props[key] = value.strip()
    return props


def _kfd_nodes(sys_root):
    out = []
    nodes = sys_root / "class" / "kfd" / "kfd" / "topology" / "nodes"
    try:
        entries = sorted(nodes.iterdir(), key=lambda p: p.name)
    except OSError:
        return out
    for node in entries:
        props = _read_props(node / "properties")
        if props is None:
            continue
        banks = []
        try:
            for bank in sorted((node / "mem_banks").iterdir()):
                bank_props = _read_props(bank / "properties")
                if bank_props is not None:
                    banks.append(bank_props)
        except OSError:
            pass
        out.append({"node": node.name, "props": props, "banks": banks})
    return out


def _gpu_nodes(nodes):
    """KFD nodes that represent a GPU: an AMD vendor id or a non-zero gfx target."""
    return [n for n in nodes
            if n["props"].get("vendor_id") == AMD_VENDOR_NUMERIC
            or (isinstance(n["props"].get("gfx_target_version"), int) and n["props"]["gfx_target_version"] > 0)]


def _machine_arch(machine=None):
    text = (machine or platform_mod.machine() or "").lower()
    return text


def _location_and_domain(bdf):
    m = _BDF_RE.fullmatch(bdf or "")
    if not m:
        return None
    return int(m.group(1), 16), (int(m.group(2), 16) << 8) | int(m.group(3), 16)


def _matches_node(node, bdf, minor):
    domain_location = _location_and_domain(bdf)
    if domain_location is None:
        return False
    domain, location = domain_location
    p = node["props"]
    return (p.get("vendor_id") == AMD_VENDOR_NUMERIC and p.get("device_id") == AMD_DEVICE_NUMERIC
            and p.get("domain") == domain and p.get("location_id") == location
            and p.get("drm_render_minor") == minor)


def detect(*, sys_root="/sys", dev_root="/dev", machine=None) -> Platform:
    """Identify the GPU platform of this host from sysfs/dev nodes alone."""
    sys_root = pathlib.Path(sys_root)
    dev_root = pathlib.Path(dev_root)
    arch = _machine_arch(machine)
    devices_dir = sys_root / "bus" / "pci" / "devices"
    try:
        pci_dirs = sorted(devices_dir.iterdir(), key=lambda p: p.name)
    except OSError:
        pci_dirs = []
    pci = [(d, (_read(d / "vendor") or "").lower(), (_read(d / "device") or "").lower()) for d in pci_dirs]
    nvidia = [d for d, vendor, _ in pci if vendor == NVIDIA_VENDOR_ID]
    amd_display = [d for d, vendor, _ in pci if vendor == AMD_VENDOR_ID and _is_display(d)]

    def unsupported(reason, vendor="amd"):
        return Platform(PROFILE_UNSUPPORTED, arch, vendor=vendor, reason=reason)

    if arch not in ("x86_64", "amd64"):
        if nvidia:
            return Platform(PROFILE_NVIDIA, arch, vendor="nvidia", driver=_driver_name(nvidia[0]))
        if amd_display:
            return unsupported("AMD GPU is not certified on %s" % (arch or "unknown"))
        return Platform(PROFILE_CPU, arch, reason="gpu platform not certified for %s" % (arch or "unknown"))

    if amd_display:
        strix = [d for d in amd_display if (_read(d / "device") or "").lower() == AMD_STRIX_HALO_DEVICE]
        if len(amd_display) > 1:
            return unsupported("more than one AMD display function: " + ", ".join(d.name for d in amd_display))
        if not strix:
            return unsupported("AMD display device %s is not certified" % amd_display[0].name)
        pci_dir = strix[0]
        bdf = pci_dir.name
        if not _BDF_RE.fullmatch(bdf):
            return unsupported("unexpected PCI name %r" % bdf)
        driver = _driver_name(pci_dir)
        if driver != "amdgpu":
            return unsupported("Strix Halo is not bound to amdgpu (%s)" % driver)
        try:
            pci_real = os.path.realpath(pci_dir)
        except OSError:
            pci_real = None
        renders = []
        drm = sys_root / "class" / "drm"
        try:
            entries = sorted(drm.iterdir(), key=lambda p: p.name)
        except OSError:
            entries = []
        for entry in entries:
            if not _RENDER_RE.match(entry.name):
                continue
            try:
                dev_real = os.path.realpath(entry / "device")
            except OSError:
                continue
            if pci_real and dev_real == pci_real:
                renders.append(entry.name)
        if len(renders) != 1:
            return unsupported("expected one render node for %s, found %d" % (bdf, len(renders)))
        render_name = renders[0]
        render_node = str(dev_root / "dri" / render_name)
        if not (dev_root / "kfd").exists():
            return unsupported("/dev/kfd is missing")
        if not pathlib.Path(render_node).exists():
            return unsupported("%s is missing" % render_node)
        minor = int(_RENDER_RE.match(render_name).group(1))
        all_nodes = _kfd_nodes(sys_root)
        gpu_nodes = _gpu_nodes(all_nodes)
        if len(gpu_nodes) != 1:
            return unsupported("expected one KFD GPU node, found %d" % len(gpu_nodes))
        matched = [n for n in gpu_nodes if _matches_node(n, bdf, minor)]
        if len(matched) != 1:
            return unsupported("KFD node does not uniquely match %s/renderD%d" % (bdf, minor))
        target = matched[0]["props"].get("gfx_target_version")
        if target != AMD_GFX1151_TARGET:
            return unsupported("unsupported gfx target %r" % (target,))
        return Platform(PROFILE_AMD, arch, vendor="amd", arch_id=AMD_ARCH, pci_bdf=bdf,
                        render_node=render_node, driver=driver)
    if nvidia:
        return Platform(PROFILE_NVIDIA, arch, vendor="nvidia", driver=_driver_name(nvidia[0]))
    return Platform(PROFILE_CPU, arch)


def capacity(platform: Platform, *, sys_root="/sys") -> dict:
    """Certified GPU memory accounting for the selected device.

    For gfx1151 the unified pool is reported as the GTT pool only when the KFD
    node agrees with the PCI device and the render minor, the node is the only
    KFD GPU, local_mem_size is 0 and its single bank is the public (heap_type 1)
    bank whose size equals mem_info_gtt_total.  Otherwise capacity stays unknown;
    host RAM is never substituted and GTT and VRAM are never added together.
    """
    out = {"capacity_source": None, "capacity_total_bytes": None, "capacity_used_bytes": None,
           "gtt_total_bytes": None, "gtt_used_bytes": None,
           "vram_total_bytes": None, "vram_used_bytes": None}
    if platform is None or platform.profile != PROFILE_AMD or not platform.pci_bdf:
        return out
    sys_root = pathlib.Path(sys_root)
    pci_dir = sys_root / "bus" / "pci" / "devices" / platform.pci_bdf
    gtt_total = _read_int(pci_dir / "mem_info_gtt_total")
    gtt_used = _read_int(pci_dir / "mem_info_gtt_used")
    vram_total = _read_int(pci_dir / "mem_info_vram_total")
    vram_used = _read_int(pci_dir / "mem_info_vram_used")
    out.update(gtt_total_bytes=gtt_total, gtt_used_bytes=gtt_used,
               vram_total_bytes=vram_total, vram_used_bytes=vram_used)
    render_name = pathlib.Path(platform.render_node).name if platform.render_node else ""
    rm = _RENDER_RE.match(render_name)
    if not rm or gtt_total is None or gtt_used is None:
        return out
    minor = int(rm.group(1))
    all_nodes = _kfd_nodes(sys_root)
    gpu_nodes = _gpu_nodes(all_nodes)
    matched = [n for n in gpu_nodes if _matches_node(n, platform.pci_bdf, minor)]
    if len(gpu_nodes) != 1 or len(matched) != 1:
        return out
    props, banks = matched[0]["props"], matched[0]["banks"]
    if (props.get("gfx_target_version") != AMD_GFX1151_TARGET
            or props.get("local_mem_size") != 0
            or props.get("mem_banks_count") != 1 or len(banks) != 1
            or banks[0].get("heap_type") != KFD_HEAP_PUBLIC
            or banks[0].get("size_in_bytes") != gtt_total):
        return out
    if gtt_total <= 0 or gtt_used < 0 or gtt_used > gtt_total:
        return out
    out.update(capacity_source="gtt_pool", capacity_total_bytes=gtt_total, capacity_used_bytes=gtt_used)
    return out


def read_root_json(path, *, opener=os.open, fstat=os.fstat):
    """A root-owned, not group/other-writable regular JSON object, read through one open file
    description so the checked inode is the parsed one.  Symlinks are refused at open time."""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
    try:
        fd = opener(path, flags)
    except OSError:
        return None
    try:
        st = fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_uid != 0 or st.st_mode & 0o022:
            os.close(fd)
            return None
        with os.fdopen(fd, "r", encoding="utf-8") as f:
            fd = None
            data = json.load(f)
    except (OSError, ValueError, UnicodeError):
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass
        return None
    return data if isinstance(data, dict) else None


def load_policy(path=POLICY_PATH, *, opener=os.open, fstat=os.fstat) -> Policy:
    """Root-owned opt-in file; missing, malformed, symlinked or writable by the
    user's group/others all mean AMD is disabled."""
    data = read_root_json(path, opener=opener, fstat=fstat)
    if data is None:
        return Policy()
    return Policy(amd_enabled=data.get("amd_gfx1151") is True)


def _arch_ok(host_arch, image_arch):
    want = _ARCH_NAMES.get((host_arch or "").lower())
    return bool(want) and (image_arch or "").lower() == want


def arch_name(host_arch):
    """The docker/Oci name of a host CPU architecture, or None when unknown."""
    return _ARCH_NAMES.get((host_arch or "").lower())


def image_compatible(platform, image_info) -> bool:
    """A linux image of this host's CPU architecture can run here."""
    return bool(image_info is not None and platform is not None
                and image_info.os == "linux" and _arch_ok(platform.cpu_arch, image_info.architecture))


def forbidden_image_env(env) -> list:
    """Names of image environment variables an AMD engine must not inherit."""
    bad = []
    for item in env or ():
        name = str(item).split("=", 1)[0]
        if name in FORBIDDEN_IMAGE_ENV_NAMES or name.startswith(FORBIDDEN_IMAGE_ENV_PREFIXES):
            bad.append(name)
    return sorted(set(bad))


def inspect_image(ref, *, runner=subprocess.run, timeout=5.0) -> ImageInfo:
    """Ask the local docker daemon what an image ID is: linux/amd64 is certified for gfx1151.

    The image's own ENV is returned too, so the helper can refuse an image that inherits
    NVIDIA/CUDA/HIP/ROCR visibility or architecture-spoofing variables.  Any failure (no
    permission, no such image, no daemon) is an error, never treated as absent.
    """
    fmt = "{{.Id}}\n{{.Os}}\n{{.Architecture}}\n{{json .Config.Env}}"
    try:
        r = runner(["docker", "image", "inspect", "--format", fmt, ref],
                   capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as e:
        raise PlatformError(f"cannot inspect image {ref}: {e}") from None
    if r.returncode:
        detail = (r.stderr or "").strip().splitlines()
        raise PlatformError(f"cannot inspect image {ref}: {detail[-1] if detail else r.returncode}")
    lines = (r.stdout or "").strip().splitlines()
    if len(lines) < 3 or not lines[0].startswith("sha256:"):
        raise PlatformError(f"unexpected docker inspect output for {ref}")
    image_id, os_name, arch = lines[0], lines[1], lines[2]
    env = ()
    if len(lines) > 3:
        raw = "\n".join(lines[3:]).strip()
        try:
            parsed = json.loads(raw) if raw and raw != "null" else []
        except ValueError:
            raise PlatformError(f"unexpected docker inspect env output for {ref}") from None
        if not isinstance(parsed, list) or not all(isinstance(x, str) for x in parsed):
            raise PlatformError(f"unexpected docker inspect env output for {ref}")
        env = tuple(parsed)
    return ImageInfo(image_id, os_name, arch, env)


def _can_access(path, uid, gid, groups):
    """POSIX permission classes in order: owner, else group (primary or supplementary), else
    other.  The first matching class decides; a matching group with no group bits does not
    fall through to the other bits.  The target must be a character device."""
    try:
        st = os.stat(path)
    except OSError:
        return False
    if not stat.S_ISCHR(st.st_mode):
        return False
    mode = stat.S_IMODE(st.st_mode)
    if st.st_uid == uid:
        return mode & 0o600 == 0o600
    if st.st_gid == gid or st.st_gid in set(groups or ()):
        return mode & 0o060 == 0o060
    return mode & 0o006 == 0o006


def authorize(spec, *, platform: Platform, policy: Policy, image_info: ImageInfo = None,
              user=None, groups=(), kfd_node="/dev/kfd") -> None:
    """Gate a GPU (or CPU) engine start on the trusted platform facts.

    * Any AMD host (certified or not) requires the root-owned opt-in.
    * CPU engines never receive a device and only need an image of this host's architecture.
    * NVIDIA hosts keep their historical behaviour (no new gate here).
    * AMD GPU engines additionally require a certified gfx1151 platform, a required
      linux/amd64 image and a user that can open /dev/kfd and the render node as character
      devices under POSIX permission classes.
    """
    from . import spec as spec_mod  # local import: spec imports nothing from platform
    engine = spec.engine
    arch = platform.cpu_arch if platform is not None else None
    if platform is not None and platform.is_amd_host and not policy.amd_enabled:
        raise PlatformError("AMD GPU engines are disabled; enable amd_gfx1151 in /etc/raytone-models/platform.json")
    if engine in spec_mod.SCENE_CPU:
        if image_info is not None and not (image_info.os == "linux" and _arch_ok(arch, image_info.architecture)):
            raise PlatformError("image %s is %s/%s, not linux/%s"
                                % (image_info.image_id or "?", image_info.os, image_info.architecture,
                                   _ARCH_NAMES.get((arch or "").lower(), arch)))
        return
    if platform is None:
        raise PlatformError("a trusted platform is required to start a GPU engine")
    if platform.profile == PROFILE_NVIDIA:
        return
    if platform.profile != PROFILE_AMD:
        raise PlatformError("GPU engines are not supported on this platform (%s%s)"
                            % (platform.profile, (": " + platform.reason) if platform.reason else ""))
    if not platform.vendor == "amd" or platform.arch_id != AMD_ARCH or not platform.render_node:
        raise PlatformError("AMD platform is not certified: %s" % (platform.reason or "missing identity"))
    if image_info is None:
        raise PlatformError("image identity is required for AMD GPU engines")
    if image_info.os != "linux" or not _arch_ok(arch, image_info.architecture):
        raise PlatformError("image %s is %s/%s, not linux/amd64"
                            % (image_info.image_id or "?", image_info.os, image_info.architecture))
    bad = forbidden_image_env(image_info.env)
    if bad:
        raise PlatformError("image inherits forbidden environment: " + ", ".join(bad))
    if user is None:
        raise PlatformError("engine user is required to check device access")
    uid, gid = user
    if not _can_access(kfd_node, uid, gid, tuple(groups or ())):
        raise PlatformError("engine user %d:%d cannot access %s" % (uid, gid, kfd_node))
    if not _can_access(platform.render_node, uid, gid, tuple(groups or ())):
        raise PlatformError("engine user %d:%d cannot access %s" % (uid, gid, platform.render_node))
