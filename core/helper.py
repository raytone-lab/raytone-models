"""The privileged helper, the only part of Raytone Models that runs as root.

    raytone-models-helper start      (spec JSON on stdin)  register the instance, start its unit
    raytone-models-helper start-workspace                   start the local RaytoneOS cluster
    raytone-models-helper stop-workspace --confirm          stop the local cluster and its containers
    raytone-models-helper stop ID                           stop the unit, unregister
    raytone-models-helper run ID                            the unit's ExecStart: exec the docker run
    raytone-models-helper unregister ID                     the unit's ExecStopPost
    raytone-models-helper watch ID --token T                the GPU permit supervisor unit
    raytone-models-helper watch-ended ID T                  the supervisor unit's ExecStopPost
    raytone-models-helper stop-retry ID T                   persistent stop fallback (detached)

Users reach it through pkexec (polkit action org.raytone.models.manage), which clears the
environment; the paths below are fixed here, never taken from arguments or the environment.
Engine requests must pass spec.load(), re-checked at every step, with the model resolved
inside the store: a user who can start engines cannot turn that into root on the host.
"""
import argparse
import contextlib
import dataclasses
import fcntl
import grp
import json
import os
import pathlib
import pwd
import re
import socket
import stat
import subprocess
import sys
import syslog
import tempfile
import time
import uuid

from . import console, engines, platform as platform_mod, spec as spec_mod, workspace

CONFIG = pathlib.Path("/etc/raytone-models/helper.json")   # {"store": "/home/USER/.local/share/raytone/hf"}
LOCAL_ENGINES = pathlib.Path("/etc/raytone-models/engines.json")   # written by build-engine, as root
RUN_DIR = pathlib.Path("/run/raytone-models")
CACHE = pathlib.Path("/var/cache/raytone-models")
ENGINE_USER = "raytone-engine"                 # created by the package (sysusers.d)
ENGINE_GROUPS = ("video", "render")            # /dev/nvmap and /dev/dri on the Thor
STORE_ROOT = "/var/lib/raytone-models/"
# AMD gfx1151: the GPU permit (schemas 2-4 gpu-handoff.json) and the two-lock host protocol.
# gpu.lock serialises the check -> register -> start step; gpu-run.lock is taken by the unit's
# ExecStart (run_argv) and inherited by the docker run process, so it is held for the engine's
# whole life.  start() does not release gpu.lock until ExecStart has taken gpu-run.lock.  The
# locks order raytone-models' own operations only; they cannot constrain an external scheduler.
HANDOFF_PATH = pathlib.Path("/etc/raytone-models/gpu-handoff.json")
# Docker: the supervisor recognises the processes of its own engine container (docker run
# --name raytone-<id>) among the /dev/kfd holders by the exact host cgroup path Docker's systemd
# driver gives a container, /system.slice/docker-<container id>.scope.  Everything it relies on
# comes from the running daemon over its Unix socket (the root-only control API): GET /info for
# the cgroup driver, GET /containers/json for the container ID of raytone-<id>, and GET
# /containers/<id>/json for that container's effective cgroup parent.  Only the default layout
# is supported: a rootful daemon with the systemd cgroup driver and Docker's default cgroup
# parent (no cgroup-parent in daemon.json or per container -- rootless Docker and custom cgroup
# parents are refused).  The root-owned daemon.json, when present, must be a trusted JSON object.
# An unsupported or untrusted layout refuses the start before an engine is stopped; the
# supervisor cannot run under it either.
DOCKER_SOCKET = pathlib.Path("/var/run/docker.sock")
DOCKER_CONFIG = pathlib.Path("/etc/docker/daemon.json")
SCOPE_PREFIX = "/system.slice/docker-"
GPU_LOCK = pathlib.Path("/run/raytone-models/gpu.lock")
GPU_RUN_LOCK = pathlib.Path("/run/raytone-models/gpu-run.lock")


class HelperError(RuntimeError):
    pass


def _systemctl(args):
    subprocess.run(["systemctl", *args], check=True)


def _engine_user(platform=None):
    pw = pwd.getpwnam(ENGINE_USER)
    if platform is not None and platform.is_amd_host:
        # Use the account's real supplementary groups (os.getgrouplist), not fixed group names:
        # an AMD host that does not run Steam/Thor services may have no video/render groups at
        # all, and a 0660 render node must still be granted through the group that owns it.
        try:
            gids = tuple(g for g in os.getgrouplist(ENGINE_USER, pw.pw_gid) if g != pw.pw_gid)
        except OSError:
            gids = ()
        return (pw.pw_uid, pw.pw_gid), gids
    groups = tuple(g.gr_gid for g in (grp.getgrnam(n) for n in ENGINE_GROUPS))
    return (pw.pw_uid, pw.pw_gid), groups


def local_engines(path=LOCAL_ENGINES, *, opener=os.open, fstat=os.fstat):
    """repo -> the engines.json record build-engine wrote, from a root-owned file nobody else can
    write (one open file description: the checked inode is the parsed one)."""
    data = platform_mod.read_root_json(path, opener=opener, fstat=fstat)
    if not data:
        return {}
    out = {}
    for e in data.values():
        if isinstance(e, dict) and spec_mod.is_local(e.get("image")):
            out[e["image"].split("@", 1)[0]] = e
    return out


def local_images(path=LOCAL_ENGINES, *, opener=os.open, fstat=os.fstat):
    """image repository -> the image build-engine recorded."""
    return {repo: e["image"] for repo, e in local_engines(path, opener=opener, fstat=fstat).items()}


def _check_image(s, local_images, *, platform=None, inspect=None, entries=None):
    # a local engine runs by its bare image ID: only the ID built and recorded here may run
    if spec_mod.is_local(s.image) and local_images().get(s.image.split("@", 1)[0]) != s.image:
        raise HelperError(f"{s.image} is not the image built on this machine (raytone-models-build-engine)")
    if platform is not None and platform.is_amd_host:
        # AMD runs only images built and recorded on this machine, and the record must say it was
        # built for this delivery; docker inspect then proves the exact image ID, linux/amd64 and
        # an environment that inherits no NVIDIA/CUDA/HIP/ROCR visibility or arch spoof variable.
        if not spec_mod.is_local(s.image):
            raise HelperError(f"{s.image}: AMD engines must be images built and recorded on this machine")
        repo = s.image.split("@", 1)[0]
        entries = (entries or (lambda: {}))()
        record = entries.get(repo)
        if not isinstance(record, dict) or record.get("image") != s.image:
            raise HelperError(f"{s.image}: no platform build record in {LOCAL_ENGINES}")
        if record.get("platform") != platform_mod.PROFILE_AMD:
            raise HelperError(f"{s.image}: build record is for {record.get('platform')!r}, "
                              f"not {platform_mod.PROFILE_AMD}")
        if platform_mod.arch_name(record.get("cpu_arch")) != "amd64":
            raise HelperError(f"{s.image}: build record cpu_arch {record.get('cpu_arch')!r} is not amd64")
        image_id = s.image.split("@", 1)[1]
        inspect = inspect or platform_mod.inspect_image
        try:
            info = inspect(image_id)
        except platform_mod.PlatformError as e:
            raise HelperError(str(e)) from None
        if info.image_id != image_id:
            raise HelperError(f"{image_id}: docker reports {info.image_id}")
        if info.os != "linux" or info.architecture != "amd64":
            raise HelperError(f"{image_id} is {info.os}/{info.architecture}, not linux/amd64")
        bad = platform_mod.forbidden_image_env(info.env)
        if bad:
            raise HelperError(f"{image_id} inherits forbidden environment: {', '.join(bad)}")
        return info
    return None


HANDOFF_SCHEMA = 2
HANDOFF_SCHEMA_3 = 3
HANDOFF_SCHEMA_4 = 4
HANDOFF_SCHEMAS = (HANDOFF_SCHEMA, HANDOFF_SCHEMA_3, HANDOFF_SCHEMA_4)
HANDOFF_MODES = ("shared-probe", "exclusive", "workstation")
# Schema 3 binds the engine: a profile is admitted only for these engines (capability whitelist)
# and the fields follow the engine's capability.  llamacpp keeps the schema 2 rules (a root-level
# GGUF model_file and a positive max_tokens the in-image guard enforces); comfyui has neither a
# model file nor a token-capped server, so both fields must be null and it takes no arguments.
# ComfyUI has no token cap, so the permit bounds its work by a task admission instead: "task"
# names the one workflow (sha256 of its canonical JSON, core/video.workflow_sha256) the engine's
# guard accepts and how many submissions it may take.  The helper passes both to the AMD image's
# raytone-comfyui guard (--single-task/--max-tasks), which admits exactly that workflow and
# refuses every other submission route; nothing else can reach ComfyUI's /prompt.  acestep has
# neither a model file nor a token-capped server nor a task admission: its model_file and
# max_tokens are null, it takes no arguments and no task, and its runs are bounded by the
# profile's budgets, floors and deadline like every other GPU profile.
#
# Schema 4 is the catalog permit: "profiles" is a list of the schema 3 profile shape, each with
# its own unique "profile_id".  One root file covers several models of a workstation; an instance
# is admitted only when exactly ONE profile admits it (no match and more than one match are both
# refused), and the matched profile supplies the cap, task admission, budgets and deadline to the
# start gate, run_argv and the watch supervisor alike.
#
# Mode "workstation" is the root-explicit desktop mode: the render node may be held by the
# desktop's own display clients without binding them by pid (they restart and open DRM clients
# freely), while /dev/kfd must have no holder and no external GPU work (Strata, gpuworks agent)
# may be running.  It does not try to prove from process names or uids that no external compute
# is present; those two kernel-level facts, the global single-GPU gate lock, the per-profile
# budget/floors and the deadline supervisor are kept.  A workstation record names no
# external_identities.  Schema 2 keeps its original two modes; schemas 3 and 4 may be
# workstation records.
PROFILE_ENGINES = ("llamacpp", "comfyui", "acestep")
TASK_KEYS = ("workflow_sha256", "max_tasks")
_SHA256_RE = re.compile(r"[0-9a-f]{64}")          # a full digest: exactly 64 chars, no newline


@dataclasses.dataclass(frozen=True)
class ExternalIdentity:
    """A process outside raytone-models that a shared-probe permit allows on the GPU: its pid,
    kernel start time (guards against pid reuse), uid and executable path must all still match
    when a GPU engine starts."""
    kind: str
    pid: int
    starttime: int
    uid: int
    exe: str


@dataclasses.dataclass(frozen=True)
class HandoffProfile:
    """What a GPU permit covers: one engine on one image, one model snapshot (and, for llamacpp,
    its GGUF file), the arguments with their upper bounds, the memory cap, the generation cap of
    the server (--n-predict; llama.cpp only) and the runtime budgets the root supervisor enforces:
    GTT increment over the pre-start reading, GTT free floor, host MemAvailable floor and the hard
    deadline from start.  An instance is admitted only when it is the same engine (schema 3),
    image and snapshot and its arguments are no looser.  engine is None in a schema 2 record
    (the original llamacpp-only rules); a schema 3 record names its engine, and a comfyui or
    acestep profile has model_file None and max_tokens None (no model file arg, no token cap
    to enforce) and takes no arguments.  A comfyui profile names one admitted task: its
    workflow sha256 and the submission count (task is a sorted tuple of the task's fields;
    empty for llamacpp and acestep)."""
    engine: str                 # None in schema 2; a PROFILE_ENGINES member in schema 3
    image: str
    snapshot: str
    model_file: str             # a root-level GGUF file name; None for comfyui
    args: tuple                 # ((name, value), ...) sorted
    memory_gib: int
    max_tokens: int             # the guard's --n-predict; None for comfyui
    gpu_budget_gib: int
    gtt_free_floor_gib: int
    mem_free_floor_gib: int
    deadline_s: int
    task: tuple = ()            # comfyui only: (("max_tasks", N), ("workflow_sha256", HEX64))


@dataclasses.dataclass(frozen=True)
class Handoff:
    schema: int
    mode: str                   # "shared-probe", "exclusive" or "workstation"
    host: str
    pci_bdf: str
    confirmed_by: str
    decision_ref: str
    expires: int
    profile_id: str             # the one profile (schema 2/3); None in a schema 4 catalog until selected
    profile: HandoffProfile     # None in a schema 4 catalog until selected
    external_identities: tuple  # ExternalIdentity, shared-probe only
    profiles: tuple = ()        # schema 4 only: ((profile_id, HandoffProfile), ...) sorted by id


def _handoff_profile(raw, schema=HANDOFF_SCHEMA):
    if not isinstance(raw, dict):
        return None
    if schema not in HANDOFF_SCHEMAS:
        return None
    named_engine = schema in (HANDOFF_SCHEMA_3, HANDOFF_SCHEMA_4)
    if schema == HANDOFF_SCHEMA:
        if "engine" in raw:
            return None             # a profile naming an engine is schema 3/4, never read as schema 2
        engine = None
    else:
        engine = raw.get("engine")
    image, snapshot, model_file = raw.get("image"), raw.get("snapshot"), raw.get("model_file")
    args, memory_gib, max_tokens = raw.get("args"), raw.get("memory_gib"), raw.get("max_tokens")
    budget, gtt_floor = raw.get("gpu_budget_gib"), raw.get("gtt_free_floor_gib")
    mem_floor, deadline = raw.get("mem_free_floor_gib"), raw.get("deadline_s")
    for v in (image, snapshot):
        if not (isinstance(v, str) and v.strip()):
            return None
    if named_engine and engine not in PROFILE_ENGINES:
        return None                 # schema 3/4 profiles name their engine; unknown engines refused
    if not isinstance(args, dict):
        return None
    for k, v in args.items():
        if not (isinstance(k, str) and k):
            return None
        if isinstance(v, bool) or isinstance(v, str):
            continue
        if isinstance(v, int) and not isinstance(v, bool):
            continue
        return None
    task = ()
    if named_engine and engine == "comfyui":
        # comfyui has no model-file argument and no token-capped server: both fields are null
        # and a comfyui profile carries no arguments (the instance must therefore run with none).
        # Its work is bounded by a task admission instead: exactly one workflow digest and a
        # positive submission count; a comfyui profile without it is not a permit.
        if model_file is not None or max_tokens is not None or args:
            return None
        raw_task = raw.get("task")
        if not isinstance(raw_task, dict) or tuple(sorted(raw_task)) != tuple(sorted(TASK_KEYS)):
            return None
        digest, max_tasks = raw_task["workflow_sha256"], raw_task["max_tasks"]
        if not (isinstance(digest, str) and _SHA256_RE.fullmatch(digest)):
            return None
        if not (isinstance(max_tasks, int) and not isinstance(max_tasks, bool) and max_tasks > 0):
            return None
        task = (("max_tasks", max_tasks), ("workflow_sha256", digest))
    elif named_engine and engine == "acestep":
        # acestep has no model-file argument, no token-capped server and no task admission:
        # both fields are null, the profile carries no arguments and no task field.  Its runs
        # are bounded by the profile's budgets, floors and deadline.
        if model_file is not None or max_tokens is not None or args or "task" in raw:
            return None
    else:
        # schema 2 (llamacpp only) and schema 3 llamacpp: one root-level GGUF name, a positive
        # generation cap the in-image guard enforces; no task admission (and a task field is
        # refused rather than silently ignored)
        if "task" in raw:
            return None
        if not (isinstance(model_file, str) and model_file and "/" not in model_file
                and model_file not in (".", "..")):
            return None
        if not (isinstance(max_tokens, int) and not isinstance(max_tokens, bool) and max_tokens > 0):
            return None
    if not (isinstance(memory_gib, int) and not isinstance(memory_gib, bool) and memory_gib > 0):
        return None
    for v in (budget, deadline):
        if not (isinstance(v, int) and not isinstance(v, bool) and v > 0):
            return None
    for v in (gtt_floor, mem_floor):
        if not (isinstance(v, int) and not isinstance(v, bool) and v >= 0):
            return None
    return HandoffProfile(engine, image, snapshot, model_file, tuple(sorted(args.items())), memory_gib, max_tokens,
                          budget, gtt_floor, mem_floor, deadline, task)


def _handoff_identity(raw):
    """A permit-bound external GPU identity: kind "strata" (the GPU server processes that may run
    on the GPU and hold the compute device) or kind "desktop" (display clients that may hold the
    render node only)."""
    if not isinstance(raw, dict) or raw.get("kind") not in ("strata", "desktop"):
        return None
    kind = raw["kind"]
    pid, starttime, uid, exe = raw.get("pid"), raw.get("starttime"), raw.get("uid"), raw.get("exe")
    for v in (pid, starttime, uid):
        if not (isinstance(v, int) and not isinstance(v, bool) and v >= 0):
            return None
    if not (pid > 0 and isinstance(exe, str) and exe.startswith("/")):
        return None
    return ExternalIdentity(kind, pid, starttime, uid, exe)


def load_handoff(path=HANDOFF_PATH, *, opener=os.open, fstat=os.fstat):
    """The GPU permit: a root-owned JSON record naming this host, its PCI function, who confirmed
    the permit and until when (epoch seconds), the decision it rests on and what it covers.  A
    schema 2 record covers one llamacpp profile under mode "exclusive" or "shared-probe"; a schema
    3 record also names the engine its profile covers (PROFILE_ENGINES) and may be a mode
    "workstation" record; a schema 4 record is the catalog: "profiles" is a non-empty list of
    schema 3 profile objects, each with its own unique "profile_id", and no top-level
    profile/profile_id.  A workstation record names no external_identities; an exclusive record
    none either; a shared-probe record lists the external Strata processes it allows to keep the
    GPU and desktop identities bound by (pid, starttime, uid, exe).  Anything else, including
    mixed or duplicated shapes, means no permit."""
    data = platform_mod.read_root_json(path, opener=opener, fstat=fstat)
    schema = data.get("schema") if isinstance(data, dict) else None
    if not data or not isinstance(schema, int) or isinstance(schema, bool) or schema not in HANDOFF_SCHEMAS:
        return None
    mode, host, bdf = data.get("mode"), data.get("host"), data.get("pci_bdf")
    by, ref = data.get("confirmed_by"), data.get("decision_ref")
    expires = data.get("expires")
    if mode not in HANDOFF_MODES:
        return None
    if schema == HANDOFF_SCHEMA and mode == "workstation":
        return None                 # schema 2 keeps its original two modes
    if not all(isinstance(v, str) and v.strip() for v in (host, bdf, by, ref)):
        return None
    if not (isinstance(expires, int) and not isinstance(expires, bool)):
        return None
    profile = profile_id = None
    profiles = ()
    if schema == HANDOFF_SCHEMA_4:
        if "profile" in data or "profile_id" in data:
            return None             # a catalog names its profiles only in "profiles"
        raw_profiles = data.get("profiles")
        if not isinstance(raw_profiles, list) or not raw_profiles:
            return None
        items = []
        for raw in raw_profiles:
            if not isinstance(raw, dict):
                return None
            pid = raw.get("profile_id")
            if not (isinstance(pid, str) and pid.strip()):
                return None
            prof = _handoff_profile({k: v for k, v in raw.items() if k != "profile_id"}, schema)
            if prof is None:
                return None
            items.append((pid.strip(), prof))
        if len({pid for pid, _ in items}) != len(items):
            return None             # duplicate profile ids: the catalog does not say which is meant
        profiles = tuple(sorted(items, key=lambda item: item[0]))
    else:
        if "profiles" in data:
            return None             # a catalog shape in a single-profile schema
        profile_id = data.get("profile_id")
        if not (isinstance(profile_id, str) and profile_id.strip()):
            return None
        profile = _handoff_profile(data.get("profile"), schema)
        if profile is None:
            return None
        profile_id = profile_id.strip()
    raw_ids = data.get("external_identities", [])
    if not isinstance(raw_ids, list):
        return None
    identities = []
    for raw in raw_ids:
        ident = _handoff_identity(raw)
        if ident is None:
            return None
        identities.append(ident)
    if len({i.pid for i in identities}) != len(identities):
        return None
    if mode in ("exclusive", "workstation") and identities:
        return None
    if mode == "shared-probe" and not identities:
        return None
    return Handoff(schema, mode, host, bdf, by.strip(), ref.strip(), expires, profile_id, profile,
                   tuple(identities), profiles)


def _proc_identity(pid_dir):
    """(comm, argv tokens) of a live process, or None when it exited or has an empty cmdline
    (kernel threads, zombies).  A process that still exists but whose cmdline or comm cannot be
    read makes the scan inconclusive: raise, never skip."""
    try:
        raw = (pid_dir / "cmdline").read_bytes()
    except FileNotFoundError:
        if pid_dir.exists():
            raise HelperError(f"cannot read {pid_dir}/cmdline to verify external GPU work") from None
        return None
    except OSError as e:
        raise HelperError(f"cannot read {pid_dir}/cmdline to verify external GPU work: {e}") from None
    tokens = [t.decode("utf-8", "replace") for t in raw.split(b"\0") if t]
    if not tokens:
        return None
    try:
        comm = (pid_dir / "comm").read_text(errors="replace").strip()
    except FileNotFoundError:
        if pid_dir.exists():
            raise HelperError(f"cannot read {pid_dir}/comm to verify external GPU work") from None
        return None
    except OSError as e:
        raise HelperError(f"cannot read {pid_dir}/comm to verify external GPU work: {e}") from None
    return comm, tokens


_INTERPRETERS = ("python", "pypy", "node", "bash", "sh", "dash", "zsh", "perl", "ruby")


def _name_kind(name):
    """The external GPU manager a binary/comm name belongs to, or None.

    Exact names or a name followed by a separator only: 'strata' and 'strata-*'/'strata_*' match,
    'stratagem' does not; 'gpuworks-agent' and 'gpuworks-agent-*' match, nothing else does."""
    low = os.path.basename((name or "").strip().lower())
    if low == "strata" or low.startswith(("strata-", "strata_", "strata.")):
        return "strata"
    if low == "gpuworks-agent" or low.startswith("gpuworks-agent-"):
        return "gpuworks-agent"
    return None


def _path_kind(path):
    """strata checkouts are named by their directory component; gpuworks-agent by its basename."""
    low = (path or "").lower()
    parts = [p for p in low.replace("\\", "/").split("/") if p]
    if "strata" in parts:
        return "strata"
    return _name_kind(parts[-1] if parts else "")


def _gpu_work_kind(comm, tokens):
    """strata / gpuworks-agent from the process name and the interpreter's first program
    argument (script path or `-m module`).  Data arguments (model paths and the like) are never
    inspected, so a model file named strata* is not a match."""
    for name in (comm, tokens[0]):
        kind = _name_kind(name) or _path_kind(tokens[0] if name == tokens[0] else "")
        if kind:
            return kind
    base0 = os.path.basename(tokens[0].lower())
    if any(base0.startswith(x) for x in _INTERPRETERS):
        rest = tokens[1:4]
        i = 0
        while i < len(rest) and rest[i].startswith("-") and rest[i] != "-m":
            if rest[i] in ("-c", "-e"):
                return None            # inline code: no script/module to identify
            i += 1
        if i < len(rest):
            if rest[i] == "-m" and i + 1 < len(rest):
                module = rest[i + 1].lower().split(".")[0]
                if module in ("strata", "strata_control", "gpuworks", "gpuworks_agent"):
                    return "strata" if module.startswith("strata") else "gpuworks-agent"
            elif not rest[i].startswith("-"):
                return _path_kind(rest[i])
    return None


def external_gpu_users(proc_root="/proc", *, exclude=()):
    """Processes outside raytone-models that may hold or schedule the GPU: the Strata server
    (which has no knowledge of rm) and the gpuworks agent (which may be placing work here).
    A running agent is a fail-closed signal; its absence is not a handoff.  An unreadable proc
    root is an error: the caller must refuse rather than assume the GPU is free."""
    proc_root = pathlib.Path(proc_root)
    skip = {os.getpid(), *exclude}
    try:
        entries = sorted(proc_root.iterdir(), key=lambda p: p.name)
    except OSError as e:
        raise HelperError(f"cannot inspect {proc_root} to verify external GPU work: {e}") from None
    out = []
    for d in entries:
        if not d.name.isdigit() or int(d.name) in skip:
            continue
        ident = _proc_identity(d)
        if ident is None:
            continue
        kind = _gpu_work_kind(*ident)
        if kind:
            out.append({"pid": int(d.name), "kind": kind, "comm": ident[0]})
    return out


FD_LINK_ATTEMPTS = 3        # re-reads of an fd link whose readlink raced with the number being reused
FD_LINK_PAUSE_S = 0.02


def _fd_link_target(fd, proc_dir):
    """The target of a /proc/<pid>/fd/<n> link, or None when the descriptor is closed meanwhile.
    A readlink ENOENT can be a race: the descriptor is closed and its number reused between the
    directory listing and the read (lstat still sees a link), as observed on this host with
    gVisor sentry processes' fd tables.  The link is read again a bounded number of times; a
    link that still exists and still cannot be read refuses (the scan is inconclusive), and
    only the link ITSELF disappearing (lstat ENOENT, never following the link) proves the
    descriptor was closed.  A process that exited meanwhile (proc_dir gone) yields None too."""
    for attempt in range(FD_LINK_ATTEMPTS):
        try:
            return os.readlink(fd)
        except FileNotFoundError:
            try:
                os.lstat(fd)
            except FileNotFoundError:
                return None
            except OSError as e:
                raise HelperError(f"cannot read fd link {fd} to verify device holders: {e}") from None
            if attempt + 1 < FD_LINK_ATTEMPTS:
                time.sleep(FD_LINK_PAUSE_S)
                continue
            raise HelperError(f"cannot read fd link {fd} to verify device holders") from None
        except OSError as e:
            if proc_dir.exists():
                raise HelperError(f"cannot read fd link {fd} to verify device holders: {e}") from None
            return None
    return None


def device_holders(devices, proc_root="/proc", *, exclude=(), allowed=None):
    """Processes that have one of the selected device nodes open.  Running as root the helper can
    read every /proc/<pid>/fd; a process whose fd table cannot be read (and that has not simply
    exited) makes the scan inconclusive: raise instead of assuming no one holds the device.

    `allowed` maps a pid to the ExternalIdentity a shared-probe permit names for it.  Its pid is
    not exempt: the fd table is scanned like any other, and when it does hold a selected node its
    identity (start time, uid, executable) is verified again at that moment, so a pid reused or
    exec'd between the process scan and the device scan is refused."""
    targets = {str(d) for d in devices if d}
    allowed = dict(allowed or {})
    proc_root = pathlib.Path(proc_root)
    skip = {os.getpid(), *exclude}
    try:
        entries = list(proc_root.iterdir())
    except OSError as e:
        raise HelperError(f"cannot inspect {proc_root} to verify device holders: {e}") from None
    out = []
    for d in entries:
        if not d.name.isdigit() or int(d.name) in skip:
            continue
        fd_dir = d / "fd"
        try:
            fds = list(fd_dir.iterdir())
        except FileNotFoundError:
            if d.exists():
                raise HelperError(f"cannot read {fd_dir} to verify device holders") from None
            continue                       # the process exited during the scan
        except PermissionError:
            raise HelperError(f"cannot read {fd_dir} to verify device holders") from None
        except OSError:
            if d.exists():
                raise HelperError(f"cannot read {fd_dir} to verify device holders") from None
            continue
        for fd in fds:
            target = _fd_link_target(fd, d)
            if target is None:
                continue                   # the descriptor was closed meanwhile (or the process exited)
            if target in targets:
                ident = allowed.get(int(d.name))
                if ident is not None:
                    seen = _proc_identity_now(d)
                    if seen is None:
                        break                  # the process exited meanwhile
                    if seen != (ident.uid, ident.exe, ident.starttime):
                        raise HelperError(f"process {int(d.name)} holding {target} does not match the identity "
                                          "recorded in the GPU permit")
                    break                      # a named, re-verified Strata process may hold the device
                try:
                    comm = (d / "comm").read_text(errors="replace").strip()
                except OSError:
                    comm = ""
                out.append({"pid": int(d.name), "kind": "device", "device": target, "comm": comm})
                break
    return out


def _proc_identity_now(pid_dir):
    """(uid, exe, starttime) of a live process, or None when it has exited meanwhile.  An
    existing process whose identity files cannot be read makes the scan inconclusive: raise."""
    try:
        exe = os.readlink(pid_dir / "exe")
        status = (pid_dir / "status").read_text(errors="replace")
        stat = (pid_dir / "stat").read_text(errors="replace")
    except FileNotFoundError:
        if pid_dir.exists():
            raise HelperError(f"cannot read {pid_dir} to verify an external GPU identity") from None
        return None
    except OSError as e:
        raise HelperError(f"cannot read {pid_dir} to verify an external GPU identity: {e}") from None
    uid = None
    for line in status.splitlines():
        if line.startswith("Uid:"):
            parts = line.split()
            if len(parts) >= 2 and parts[1].isdigit():
                uid = int(parts[1])
            break
    rp = stat.rfind(")")
    fields = stat[rp + 2:].split() if rp >= 0 else []
    if uid is None or len(fields) < 20 or not fields[19].isdigit():
        raise HelperError(f"cannot read {pid_dir} to verify an external GPU identity")
    return uid, exe, int(fields[19])


def _check_profile_one(profile_id, p, s):
    """The instance must be the profile the permit names, or stricter: same engine (schema 3/4),
    same image, same model snapshot and (for llamacpp) model file, the same argument names with
    values no greater than the permit's (a numeric bound is an upper limit; flags and choices
    must be equal), no instance env, and a memory cap no larger than the permit's (no cap is not
    stricter).  A profile naming an engine is admitted only for that engine, on an image the
    engine's spec allows; a llamacpp profile binds its root-level GGUF file name and generation
    cap, a comfyui or acestep profile has no model-file and no token cap (the instance must
    therefore carry neither a model-file argument nor arguments at all, since the profile
    carries none)."""
    if p.engine is not None:
        if p.engine != s.engine:
            raise HelperError(f"the GPU permit {profile_id} is for engine {p.engine}, not {s.engine}")
        base = p.image.split("@", 1)[0]
        allowed_images = spec_mod.ENGINES.get(p.engine, {}).get("images", ())
        if not spec_mod._image_allowed(base, allowed_images):
            raise HelperError(f"the GPU permit {profile_id} names image {base}, not an image of {p.engine}")
    if p.image != s.image:
        raise HelperError(f"the GPU permit {profile_id} is for image {p.image}, not {s.image}")
    if p.snapshot != s.model:
        raise HelperError(f"the GPU permit {profile_id} is for snapshot {p.snapshot}, not {s.model}")
    if p.engine is None or p.engine == "llamacpp":
        if s.args.get("model-file") != p.model_file:
            raise HelperError(f"the GPU permit {profile_id} is for model file {p.model_file!r}, "
                              f"not {s.args.get('model-file')!r}")
    elif "model-file" in s.args:
        raise HelperError(f"the GPU permit {profile_id} (engine {p.engine}) takes no model-file")
    allowed = dict(p.args)
    extra = sorted(set(s.args) - set(allowed) - {"model-file"})
    if extra:
        raise HelperError(f"args outside the GPU permit {profile_id}: {', '.join(extra)}")
    missing = sorted(set(allowed) - set(s.args))
    if missing:
        raise HelperError(f"args the GPU permit {profile_id} requires are missing: {', '.join(missing)}")
    for k, limit in allowed.items():
        v = s.args.get(k)
        if isinstance(limit, bool):
            ok = v is limit
        elif isinstance(limit, int):
            ok = isinstance(v, int) and not isinstance(v, bool) and v <= limit
        else:
            ok = v == limit
        if not ok:
            raise HelperError(f"arg {k}={v!r} is outside the GPU permit {profile_id} (max {limit!r})")
    if s.env:
        raise HelperError(f"the GPU permit {profile_id} does not allow instance env: {', '.join(sorted(s.env))}")
    if not (isinstance(s.memory_gib, int) and not isinstance(s.memory_gib, bool) and 0 < s.memory_gib <= p.memory_gib):
        raise HelperError(f"memory_gib {s.memory_gib!r} is outside the GPU permit {profile_id} "
                          f"(max {p.memory_gib})")




def _select_profile(handoff, s):
    """The permit's profile for this instance.  A schema 2/3 record has one profile, which must
    admit the instance (the error says how it does not).  A schema 4 catalog is searched: exactly
    one profile must admit the instance and its id and profile are returned in the handoff (the
    caller then uses that profile's cap, task admission, budgets and deadline); no match and more
    than one match (an ambiguous catalog) are both refused."""
    if handoff.schema != HANDOFF_SCHEMA_4:
        _check_profile_one(handoff.profile_id, handoff.profile, s)
        return handoff
    matched, problems = [], []
    for pid, prof in handoff.profiles:
        try:
            _check_profile_one(pid, prof, s)
        except HelperError as e:
            problems.append(str(e))
        else:
            matched.append((pid, prof))
    if not matched:
        if len(handoff.profiles) == 1:
            raise HelperError(problems[0])
        raise HelperError(f"no profile of the GPU permit admits this instance: {problems[0]}")
    if len(matched) > 1:
        raise HelperError("the GPU permit is ambiguous: profiles "
                          + ", ".join(pid for pid, _ in matched) + " all admit this instance")
    pid, prof = matched[0]
    return dataclasses.replace(handoff, profile_id=pid, profile=prof)


def _check_profile(handoff, s):
    """The permitted profile for the instance (see _select_profile); kept as the name of the
    profile check entry point and returns the handoff carrying the selected profile."""
    return _select_profile(handoff, s)


def _check_gpu_permit(platform, spec, *, handoff_path=HANDOFF_PATH, hostname=None, now=None,
                      handoff_opener=os.open, handoff_fstat=os.fstat):
    """The static permit gate, checked before anything is stopped or started: a root-owned schema
    2, 3 or 4 permit for this host and PCI function, unexpired, whose profile (for schema 4: the
    one profile of the catalog that admits this instance, and only when exactly one does) admits
    this exact instance.  Returns the loaded permit carrying that profile."""
    handoff = load_handoff(handoff_path, opener=handoff_opener, fstat=handoff_fstat)
    host = socket.gethostname() if hostname is None else hostname
    now = time.time() if now is None else now
    if handoff is None:
        raise HelperError(f"no valid GPU permit record at {handoff_path} (root-owned JSON, schema "
                          f"{' or '.join(str(x) for x in HANDOFF_SCHEMAS)}: "
                          "mode shared-probe|exclusive|workstation, host, pci_bdf, confirmed_by, decision_ref, "
                          "expires, then profile_id + profile{image, snapshot, model_file, args, memory_gib, "
                          "max_tokens, gpu_budget_gib, gtt_free_floor_gib, mem_free_floor_gib, deadline_s[, "
                          "engine]} or, schema 4 only, profiles[{profile_id, image, snapshot, ...}], comfyui "
                          "profiles also task{workflow_sha256, max_tasks}, external_identities)")
    if handoff.host != host:
        raise HelperError(f"GPU permit record is for {handoff.host}, not {host}")
    if handoff.pci_bdf != platform.pci_bdf:
        raise HelperError(f"GPU permit record is for {handoff.pci_bdf}, not {platform.pci_bdf}")
    if handoff.expires <= now:
        raise HelperError("the GPU permit record has expired")
    return _select_profile(handoff, spec)


def _docker_get(path, socket_path=DOCKER_SOCKET, *, timeout=15.0):
    """GET `path` from the Docker daemon's Unix socket (the daemon's root-only API) and return
    the parsed JSON.  Raises HelperError when the daemon cannot be asked or answers unusably:
    the supervisor must not guess the container layout or identity."""
    import http.client

    class _UnixConnection(http.client.HTTPConnection):
        def connect(self):
            sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            sock.settimeout(self.timeout)
            sock.connect(str(socket_path))
            self.sock = sock

    conn = _UnixConnection("localhost", timeout=timeout)
    try:
        conn.request("GET", path)
        resp = conn.getresponse()
        body = resp.read(64 * 1024 * 1024)
        status = resp.status
    except (OSError, http.client.HTTPException) as e:
        raise HelperError(f"cannot query the Docker daemon at {socket_path}: {e}") from None
    finally:
        conn.close()
    if status != 200:
        raise HelperError(f"the Docker daemon at {socket_path} answered {path} with HTTP {status}")
    try:
        return json.loads(body)
    except ValueError:
        raise HelperError(f"the Docker daemon at {socket_path} returned an unreadable {path}") from None


def _docker_info(socket_path=DOCKER_SOCKET, *, docker_get=_docker_get):
    """The Docker daemon's own runtime facts (GET /info)."""
    data = docker_get("/info", socket_path)
    if not isinstance(data, dict):
        raise HelperError(f"the Docker daemon at {socket_path} returned an unexpected /info")
    return data


def _docker_layout(info_path=DOCKER_SOCKET, *, docker_info=_docker_info, config_path=DOCKER_CONFIG,
                   opener=os.open, fstat=os.fstat):
    """(socket path, scope prefix) of the supported Docker layout.  The running daemon is asked
    (/info): its cgroup driver must be systemd and it must report a usable data root.  The
    root-owned daemon configuration, when present, must be a trusted JSON object with no
    cgroup-parent (only Docker's default parent is supported).  Per-container overrides are
    checked on the container itself when its scope is derived.  Any other layout raises: the
    start gate refuses before anything is stopped, and the supervisor does not run."""
    data = docker_info(info_path)
    driver = data.get("CgroupDriver")
    if driver != "systemd":
        raise HelperError(f"Docker's cgroup driver is {driver!r}; only the systemd cgroup driver is supported")
    root = data.get("DockerRootDir")
    if not (isinstance(root, str) and root.startswith("/") and ".." not in pathlib.PurePosixPath(root).parts):
        raise HelperError(f"Docker reports an unusable data root {root!r}")
    cfg = pathlib.Path(config_path)
    try:
        cfg.lstat()
    except FileNotFoundError:
        pass
    except OSError as e:
        raise HelperError(f"cannot inspect {cfg} to validate Docker's layout: {e}") from None
    else:
        conf = platform_mod.read_root_json(cfg, opener=opener, fstat=fstat)
        if conf is None:
            raise HelperError(f"{cfg} is not a root-owned JSON object; cannot validate Docker's layout")
        parent = conf.get("cgroup-parent")
        if parent not in (None, ""):
            raise HelperError(f"{cfg} sets cgroup-parent {parent!r}; only Docker's default cgroup parent is supported")
    return info_path, SCOPE_PREFIX


def _cgroup_path(proc_root, pid):
    """The host cgroup path of process `pid` from /proc/<pid>/cgroup (cgroup v2: exactly one
    record, "0::<path>"), as raw bytes.  The file is read as bytes and never newline-translated;
    it must hold one well-formed v2 record whose path has no empty, "." or ".." component and no
    control character, so a name containing LF, CR, VT or bytes that forge path components can
    never yield a path equal to (or below) the container's scope.  Returns None when the process
    has exited (a dying task's record is empty); an unreadable or malformed record of a live
    process raises (attribution fails closed)."""
    path = pathlib.Path(proc_root) / str(pid) / "cgroup"
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        if path.parent.exists():
            raise HelperError(f"cannot read {path} to attribute the instance's GPU processes") from None
        return None
    except OSError as e:
        raise HelperError(f"cannot read {path} to attribute the instance's GPU processes: {e}") from None
    if not data.strip():
        return None                          # a task that is exiting has no cgroup record
    own = _parse_cgroup_v2(data)
    if own is None:
        # a process can exit between opening the file and reading it; an unreadable record of a
        # process that is gone is "exited", anything else fails closed
        if not path.parent.exists():
            return None
        raise HelperError(f"{path} is not a single well-formed cgroup v2 record; "
                          "cannot attribute the instance's GPU processes")
    return own


def _parse_cgroup_v2(data):
    """The cgroup path of a /proc/<pid>/cgroup file holding exactly one well-formed cgroup v2
    record ("0::<path>"), as bytes; None when the bytes are not that (the caller decides whether
    the process merely exited).  The path must be absolute with no empty, "." or ".." component
    and no control character."""
    lines = data.split(b"\n")
    if lines and lines[-1] == b"":
        lines.pop()                          # the record's terminating LF
    if len(lines) != 1:
        return None
    parts = lines[0].split(b":", 2)
    if len(parts) != 3 or parts[0] != b"0" or parts[1] != b"" or not parts[2].startswith(b"/"):
        return None
    own = parts[2]
    segments = own.split(b"/")[1:]
    if own != b"/" and (not segments or any(s in (b"", b".", b"..") or any(c < 0x20 or c == 0x7f for c in s)
                                            for s in segments)):
        return None
    return own


def _instance_cgroup_scope(instance_id, *, info_path, docker_get=_docker_get, scope_prefix=SCOPE_PREFIX):
    """The exact host cgroup path (bytes) of the instance's running engine container, from the
    Docker daemon itself: GET /containers/json lists the container named raytone-<instance_id>
    with its ID and state; only a running container is attributed, and its inspect record must
    show Docker's default cgroup parent (an empty HostConfig.CgroupParent -- a per-container
    override would move the scope elsewhere).  The systemd cgroup driver places container <id>
    in scope_prefix + <id> + ".scope".  Returns None when no such container is running (nothing
    is exempt).  An ambiguous listing, an invalid ID or an unsupported cgroup parent raises."""
    name = f"/raytone-{instance_id}"
    if not (isinstance(scope_prefix, str) and scope_prefix.startswith("/") and not scope_prefix.endswith("/")
            and ".." not in pathlib.PurePosixPath(scope_prefix).parts):
        raise HelperError(f"unusable Docker scope prefix {scope_prefix!r}")
    listing = docker_get("/containers/json?all=1", info_path)
    if not isinstance(listing, list):
        raise HelperError(f"the Docker daemon at {info_path} returned an unexpected container list")
    found = []
    for item in listing:
        if not isinstance(item, dict):
            raise HelperError(f"the Docker daemon at {info_path} returned an unexpected container entry")
        names = item.get("Names")
        if not isinstance(names, list):
            raise HelperError(f"the Docker daemon at {info_path} returned a container without names")
        if name in names:
            found.append(item)
    if len(found) > 1:
        raise HelperError(f"more than one Docker container is named {name[1:]}; "
                          "cannot attribute the instance's GPU processes")
    if not found or found[0].get("State") != "running":
        return None                     # absent or not running: any device holder is external
    cid = found[0].get("Id")
    if not (isinstance(cid, str) and _SHA256_RE.fullmatch(cid)):
        raise HelperError(f"the Docker daemon at {info_path} reports an invalid ID for container {name[1:]}; "
                          "cannot attribute the instance's GPU processes")
    inspect = docker_get(f"/containers/{cid}/json", info_path)
    host_config = inspect.get("HostConfig") if isinstance(inspect, dict) else None
    parent = host_config.get("CgroupParent") if isinstance(host_config, dict) else None
    if not isinstance(parent, str):
        raise HelperError(f"the Docker daemon at {info_path} returned an unexpected inspect record for {name[1:]}; "
                          "cannot attribute the instance's GPU processes")
    if parent:
        raise HelperError(f"container {name[1:]} uses cgroup parent {parent!r}; only Docker's default cgroup "
                          "parent is supported, so the instance's GPU processes cannot be attributed")
    return (scope_prefix + cid + ".scope").encode("ascii")


def _in_container_scope(proc_root, pid, own_scope):
    """Whether process `pid` runs in the container's cgroup: its /proc/<pid>/cgroup path must be
    `own_scope` (the exact path derived for the container) or a cgroup below it.  A cgroup that
    merely carries the same scope name elsewhere in the hierarchy is not the container.  A
    process that exited meanwhile is not attributed; an unreadable or malformed cgroup file
    fails closed."""
    own = _cgroup_path(proc_root, pid)
    if own is None:
        return False
    return own == own_scope or own.startswith(own_scope + b"/")


def _check_external(handoff, platform, *, proc_root="/proc", kfd_node="/dev/kfd", own_scope=None):
    """exclusive: nothing external on the GPU.  shared-probe: only the Strata processes the permit
    names, each still with the recorded pid, start time, uid and executable, may run on the GPU;
    the render node may only be held by a process the permit binds (Strata or desktop identity,
    re-verified now) and the compute device /dev/kfd only by a bound Strata process; every other
    external user or device holder is refused.  workstation: no external GPU work may be running
    and /dev/kfd must have no holder; the render node may be held by the desktop's display
    clients without pid binding.  own_scope (the supervisor's running instance): device holders
    whose process is in that container cgroup -- the exact host cgroup path of the container's
    processes -- are the instance itself, not external holders; it is None before the container
    exists (the start gate), so nothing is exempt there."""
    shared = handoff.mode == "shared-probe"
    workstation = handoff.mode == "workstation"
    strata = {i.pid: i for i in handoff.external_identities if i.kind == "strata"} if shared else {}
    bound = {i.pid: i for i in handoff.external_identities} if shared else {}
    for u in external_gpu_users(proc_root):
        ident = strata.get(u["pid"]) if u["kind"] == "strata" else None
        if ident is None:
            raise HelperError(f"external GPU work is running: {u['kind']} pid {u['pid']}")
        seen = _proc_identity_now(pathlib.Path(proc_root) / str(u["pid"]))
        if seen is None:
            continue                        # exited during the scan
        if seen != (ident.uid, ident.exe, ident.starttime):
            raise HelperError(f"external GPU work is running: strata pid {u['pid']} does not match the "
                              "identity recorded in the GPU permit")
    if workstation:
        holders = device_holders([kfd_node], proc_root)        # render holders are the desktop's
    else:
        holders = (device_holders([kfd_node], proc_root, allowed=strata)
                   + device_holders([platform.render_node], proc_root, allowed=bound))
    if own_scope is not None:
        holders = [h for h in holders if not _in_container_scope(proc_root, h["pid"], own_scope)]
    if holders:
        raise HelperError("the GPU device is held by: "
                          + ", ".join(f"{h['comm'] or '?'} pid {h['pid']} ({h['device']})" for h in holders))


def gpu_usage(platform, *, sys_root="/sys", meminfo="/proc/meminfo"):
    """(gtt_total, gtt_used, mem_available) in bytes from the certified PCI device's sysfs files
    and /proc/meminfo; None when any of them cannot be read or is inconsistent."""
    pci = pathlib.Path(sys_root) / "bus" / "pci" / "devices" / (platform.pci_bdf or "")
    try:
        total = int((pci / "mem_info_gtt_total").read_text())
        used = int((pci / "mem_info_gtt_used").read_text())
        avail = None
        for line in pathlib.Path(meminfo).read_text().splitlines():
            if line.startswith("MemAvailable:"):
                avail = int(line.split()[1]) * 1024
                break
    except (OSError, ValueError, IndexError):
        return None
    if avail is None or total <= 0 or used < 0 or used > total:
        return None
    return total, used, avail


GIB = 1 << 30
HELPER_LAUNCHER = "/usr/lib/raytone-models/raytone-models-helper"
TOKEN_RE = re.compile(r"[0-9a-f]{32}")


def _token_path(run_dir, instance_id):
    return pathlib.Path(run_dir) / f"{instance_id}.watch-token"


def _ready_path(run_dir, instance_id):
    return pathlib.Path(run_dir) / f"{instance_id}.watch-ready"


def _units_path(run_dir, instance_id):
    return pathlib.Path(run_dir) / f"{instance_id}.watch-units"


def _cap_path(run_dir, instance_id):
    return pathlib.Path(run_dir) / f"{instance_id}.watch-cap"


def _task_path(run_dir, instance_id):
    return pathlib.Path(run_dir) / f"{instance_id}.watch-task"


def _task_record(task):
    """How the task admission a generation was started with is recorded for its supervisor:
    the workflow digest and the submission count, e.g. <64 hex>:1."""
    t = dict(task)
    return f"{t['workflow_sha256']}:{t['max_tasks']}"


def _report_path(run_dir, instance_id, token):
    return pathlib.Path(run_dir) / f"{instance_id}.{token[:8]}.watch.json"


def _watch_unit(instance_id, token):
    return f"raytone-watch-{instance_id}-{token[:8]}.service"


def _read_text(path):
    try:
        return pathlib.Path(path).read_text().strip()
    except OSError:
        return None


def instance_gpu_usage(platform, *, proc_root="/proc", allowed=None):
    """GPU memory (drm-total-gtt, bytes) held by DRM clients on the certified PCI function that
    are not the Strata identities in `allowed` (the permit's kind "strata" entries).  Clients are
    grouped by (drm-pdev, drm-client-id) before the allowed pids are excluded, so a client shared
    between a Strata process and anything else is unattributable (None), as are a named pid whose
    identity changed, an unreadable /proc entry or fdinfo, a DRM descriptor that cannot be placed
    on a device, or a DRM fdinfo without drm-total-gtt.  None must never be read as zero."""
    allowed = dict(allowed or {})
    pci = platform.pci_bdf
    proc_root = pathlib.Path(proc_root)
    skip = {os.getpid()}
    try:
        entries = list(proc_root.iterdir())
    except OSError:
        return None
    clients = {}                       # (pdev, client_id) -> {"gtt": bytes, "pids": set()}
    for d in entries:
        if not d.name.isdigit() or int(d.name) in skip:
            continue
        fd_dir = d / "fd"
        try:
            fds = list(fd_dir.iterdir())
        except FileNotFoundError:
            if d.exists():
                return None
            continue
        except OSError:
            if d.exists():
                return None
            continue
        for fd in fds:
            try:
                target = _fd_link_target(fd, d)
            except HelperError:
                return None
            if target is None:
                continue
            if not target.startswith("/dev/dri/"):
                continue
            try:
                text = (d / "fdinfo" / fd.name).read_text(errors="replace")
            except FileNotFoundError:
                if d.exists():
                    return None            # a DRM descriptor of a live process without fdinfo
                break
            except OSError:
                return None
            kv = {}
            for line in text.splitlines():
                key, sep, value = line.partition(":")
                if sep:
                    kv[key.strip()] = value.strip()
            if kv.get("drm-driver") is None or kv.get("drm-pdev") is None:
                return None                # a DRM descriptor that cannot be placed on a device
            if kv["drm-pdev"] != pci:
                continue
            cid, gtt_text = kv.get("drm-client-id"), kv.get("drm-total-gtt")
            if not cid or not gtt_text:
                return None
            parts = gtt_text.split()
            unit = parts[1] if len(parts) > 1 else "KiB"
            try:
                gtt = int(parts[0]) * {"KiB": 1024, "MiB": 1 << 20, "GiB": 1 << 30}[unit]
            except (ValueError, IndexError, KeyError):
                return None
            c = clients.setdefault((kv["drm-pdev"], cid), {"gtt": gtt, "pids": set()})
            c["gtt"] = max(c["gtt"], gtt)
            c["pids"].add(int(d.name))
    total = 0
    for c in clients.values():
        kinds = set()
        for pid in c["pids"]:
            ident = allowed.get(pid)
            if ident is None:
                kinds.add("other")
                continue
            seen = _proc_identity_now(proc_root / str(pid))
            if seen is None:
                kinds.add("gone")
                continue
            if seen != (ident.uid, ident.exe, ident.starttime):
                return None                # a named Strata pid changed identity: not attributable
            kinds.add("allowed")
        if kinds <= {"allowed", "gone"}:
            continue                       # only the permit's own Strata clients
        if "allowed" in kinds:
            return None                    # a client shared between Strata and another process
        total += c["gtt"]                  # every non-allowed client on the device is ours
    return total


def _default_watcher_start(instance_id, token, *, run_dir=RUN_DIR, run=subprocess.run, ready_timeout=15.0,
                           sleep=time.sleep, monotonic=time.monotonic, helper_launcher=HELPER_LAUNCHER):
    """Start the root lifecycle supervisor of one GPU instance as a transient systemd unit and
    wait until it reports ready for this generation token.  ExecStopPost binds the supervisor's
    exit to the engine: if the supervisor ends while its token still owns the registration,
    watch-ended stops the engine."""
    unit = _watch_unit(instance_id, token)
    r = run(["systemd-run", "--quiet", "--collect", f"--unit={unit}",
             "--description=Raytone Models GPU permit supervisor",
             "-p", f"ExecStopPost={helper_launcher} watch-ended {instance_id} {token}",
             helper_launcher, "watch", instance_id, "--token", token],
            capture_output=True, text=True, timeout=30)
    if r.returncode:
        raise HelperError(f"systemd-run failed ({(r.stderr or '').strip()[-200:] or r.returncode})")
    ready = _ready_path(run_dir, instance_id)
    deadline = monotonic() + ready_timeout
    while True:
        if _read_text(ready) == token:
            return
        if monotonic() >= deadline:
            raise HelperError(f"the GPU permit supervisor did not become ready within {ready_timeout:g}s")
        sleep(0.2)


def watch(instance_id, *, token, run_dir=RUN_DIR, handoff_path=HANDOFF_PATH, hostname=None,
          platform_probe=platform_mod.detect, systemctl=_systemctl, now=time.time, sleep=time.sleep, poll=1.0,
          handoff_opener=os.open, handoff_fstat=os.fstat, usage=gpu_usage, instance_usage=instance_gpu_usage,
          proc_root="/proc", kfd_node="/dev/kfd", docker_layout=_docker_layout, docker_get=_docker_get,
          lock_path=GPU_LOCK, max_ticks=None):
    """Root lifecycle supervisor for one GPU instance (`raytone-models-helper watch ID --token T`),
    a transient systemd unit whose ExecStopPost is `watch-ended`.

    Until the instance is unregistered, or a newer generation's token replaces this one, it
    re-reads the permit every `poll` seconds and stops the engine (two-phase `stop` under the GPU
    gate; the engine unit has Restart=no, so it is not restarted) as soon as the permit is
    removed, replaced or expired, no longer admits the registered instance, external GPU work
    is running or a device is held by someone other than the permit allows (the instance's own
    container processes are recognised as such by their cgroup and are not external), the deadline
    from start has passed, the GPU telemetry cannot be read, the GTT free pool or host
    MemAvailable is under its floors, or the instance's attributed GPU memory (DRM clients on the
    certified PCI function other than the permit's own Strata identities) is over gpu_budget_gib
    or cannot be attributed.  The ready marker ID.watch-ready (content: the token) is written after the first
    tick that passes every check.  The stop reason goes to ID.<token8>.watch.json.  Returns the
    stop reason, or None when the instance ended on its own or a newer generation took over."""
    _check_id(instance_id)
    if not isinstance(token, str) or not TOKEN_RE.fullmatch(token):
        raise HelperError("watch requires the 32-hex generation token of its registration")
    info_path, scope_prefix = docker_layout()
    entry = _registry(run_dir) / f"{instance_id}.json"
    report = _report_path(run_dir, instance_id, token)
    ready = _ready_path(run_dir, instance_id)
    cap = _read_text(_cap_path(run_dir, instance_id))
    task = _read_text(_task_path(run_dir, instance_id))
    started = now()
    ticks = max_ticks
    ready_written = False
    while True:
        if not entry.exists():
            return None                    # the instance ended (normal exit)
        if _read_text(_token_path(run_dir, instance_id)) != token:
            return None                    # a newer generation owns the registration
        t = now()
        reason, handoff = None, None
        try:
            s = spec_mod.load(json.loads(entry.read_text()))
        except (OSError, ValueError, spec_mod.SpecError):
            s, reason = None, "the registration is unreadable"
        if reason is None:
            try:
                plat = platform_probe()
            except Exception as e:       # fail closed: a supervisor that cannot probe stops the engine
                plat, reason = None, f"the platform cannot be probed: {e}"
        if reason is None:
            try:
                handoff = load_handoff(handoff_path, opener=handoff_opener, fstat=handoff_fstat)
            except Exception:
                handoff = None
            host = socket.gethostname() if hostname is None else hostname
            if handoff is None:
                reason = "the GPU permit is removed or invalid"
            elif handoff.host != host or handoff.pci_bdf != plat.pci_bdf:
                reason = "the GPU permit is for another host or device"
            elif handoff.expires <= t:
                reason = "the GPU permit expired"
            else:
                try:
                    handoff = _select_profile(handoff, s)
                except HelperError as e:
                    reason = str(e)
                else:
                    # a profile with a token cap (llamacpp) must still be the cap the running
                    # guard enforces; a comfyui profile has none (max_tokens is null)
                    if handoff.profile.max_tokens is not None and (
                            cap is None or str(handoff.profile.max_tokens) != cap):
                        # the guard in the running engine enforces the cap it was started with
                        reason = ("the GPU permit changed the generation cap; the running engine enforces "
                                  f"the cap it was started with ({cap})")
                    elif handoff.profile.task and (task is None or _task_record(handoff.profile.task) != task):
                        # the admission proxy in the running engine admits the task it was started
                        # with; a permit that now names another workflow or count revokes it
                        reason = ("the GPU permit changed the task admission; the running engine admits "
                                  f"the task it was started with ({task})")
        if reason is None:
            p = handoff.profile
            # the external rules are enforced for the whole run, not only at the start gate: no
            # external GPU work and no external device holder, except the permit's bound identities
            # (shared-probe) and, in workstation mode, the desktop's render-node clients; the
            # instance's own container processes are attributed by their cgroup scope
            try:
                own_scope = _instance_cgroup_scope(instance_id, info_path=info_path, docker_get=docker_get,
                                                   scope_prefix=scope_prefix)
                _check_external(handoff, plat, proc_root=proc_root, kfd_node=kfd_node, own_scope=own_scope)
            except HelperError as e:
                reason = str(e)
        if reason is None:
            if t - started > p.deadline_s:
                reason = f"the permit deadline of {p.deadline_s} s has passed"
            else:
                try:
                    u = usage(plat)
                except Exception:
                    u = None
                if u is None:
                    reason = "the GPU telemetry cannot be read"
                else:
                    total, used, avail = u
                    if total - used < p.gtt_free_floor_gib * GIB:
                        reason = f"GTT free {total - used} B is under the {p.gtt_free_floor_gib} GiB floor"
                    elif avail < p.mem_free_floor_gib * GIB:
                        reason = f"host MemAvailable {avail} B is under the {p.mem_free_floor_gib} GiB floor"
                    else:
                        # only the permit's Strata processes are excluded from the attribution;
                        # permit-bound desktop clients stay counted (conservative upper bound)
                        allowed = ({i.pid: i for i in handoff.external_identities if i.kind == "strata"}
                                   if handoff.mode == "shared-probe" else {})
                        try:
                            inst = instance_usage(plat, proc_root=proc_root, allowed=allowed)
                        except Exception:
                            inst = None
                        if inst is None:
                            reason = "the GPU usage of this instance cannot be attributed"
                        elif inst > p.gpu_budget_gib * GIB:
                            reason = (f"the instance's attributed GPU usage {inst} B is over the "
                                      f"{p.gpu_budget_gib} GiB budget")
        if reason is not None:
            stopped = None
            try:
                stopped = stop(instance_id, run_dir=run_dir, systemctl=systemctl, expected_token=token,
                               lock_path=lock_path)
            except HelperError as e:
                if "GPU gate" not in str(e):
                    raise
                # a start holds the gate: re-evaluate on a later tick (the token may have changed)
            except Exception as e:
                print(f"watch: stopping {instance_id} failed: {e}", file=sys.stderr, flush=True)
            if stopped is None:
                if ticks is not None:
                    ticks -= 1
                    if ticks <= 0:
                        return None
                sleep(poll)
                continue
            if not stopped:
                return None               # superseded between the check and the stop
            report.write_text(json.dumps({"id": instance_id, "token": token, "stopped_reason": reason, "time": t}))
            return reason
        if not ready_written:
            ready.write_text(token)
            ready_written = True
        if ticks is not None:
            ticks -= 1
            if ticks <= 0:
                return None
        sleep(poll)


@contextlib.contextmanager
def gpu_lock(path=GPU_LOCK):
    """One raytone-models GPU check -> register -> start at a time on this host."""
    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a+") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise HelperError("another raytone-models operation is using the GPU gate") from None
        yield f


def _handshake_path(run_lock_path):
    return pathlib.Path(str(run_lock_path) + ".handshake")


def _handshake(path):
    """Short critical section shared by run_argv (flock run lock + write its id label) and
    start()/observers (test the run lock + read the label).  Without it an observer could see
    a lock just taken by B while the label file still says A, or the reverse.  It is never held
    while waiting for another lock, so it cannot deadlock with gpu.lock."""
    p = pathlib.Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    return open(p, "a+")


@contextlib.contextmanager
def _handshake_locked(run_lock_path):
    with _handshake(_handshake_path(run_lock_path)) as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def _run_lock_info(path):
    """None when the run lock is free, else the instance id recorded in it (or "unknown").
    The flock test and the label read happen under the handshake lock of the lock path."""
    p = pathlib.Path(path)
    with _handshake_locked(p):
        if not p.exists():
            return None
        with open(p, "a+") as f:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                pass                       # held: read who holds it
            else:
                fcntl.flock(f, fcntl.LOCK_UN)
                return None
        try:
            return p.read_text(encoding="utf-8", errors="replace").strip() or "unknown"
        except OSError:
            return "unknown"


def _acquire_run_lock(path, instance_id):
    """Take gpu-run.lock for the life of this process (kept inheritable across execvp) and write
    the instance id into it, so a waiting start() knows which ExecStart took the lock.  Lock and
    label are one atomic step under the handshake lock."""
    p = pathlib.Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with _handshake_locked(p):
        f = open(p, "a+")
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            f.close()
            raise HelperError("a raytone-models GPU engine is already running") from None
        try:
            f.seek(0)
            f.truncate()
            f.write(instance_id)
            f.flush()
        except OSError:
            f.close()
            raise
        os.set_inheritable(f.fileno(), True)
    return f


def _registry(run_dir):
    return pathlib.Path(run_dir) / "instances"


def _load(text):
    try:
        return spec_mod.load(json.loads(text))
    except (ValueError, spec_mod.SpecError) as e:
        raise HelperError(f"spec refused: {e}") from None


def _check_model(s, store):
    hub = pathlib.Path(store, "hub").resolve()
    snap = (hub / s.model).resolve()
    if not snap.is_dir() or hub not in snap.parents:
        raise HelperError(f"{s.model} is not a snapshot in the store")


def _registered(run_dir):
    out = {}
    for f in _registry(run_dir).glob("*.json"):
        try:
            out[f.stem] = spec_mod.load(json.loads(f.read_text()))
        except (OSError, ValueError, spec_mod.SpecError):
            continue
    return out


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
    with os.fdopen(fd, "w") as f:
        f.write(text)
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)


def _amd_gpu_engine(s, plat):
    return plat is not None and plat.is_amd and s.engine not in spec_mod.SCENE_CPU


def _default_stop_retry(instance_id, token, *, popen=subprocess.Popen, launcher=HELPER_LAUNCHER):
    """Detached fallback when neither stopping the engine nor restarting its supervisor worked:
    run the persistent stop-retry loop in its own session; it keeps retrying the generation-
    checked stop until systemctl confirms it, the registration is gone or the generation was
    superseded, without needing systemd-run."""
    popen([launcher, "stop-retry", instance_id, token], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
          stderr=subprocess.DEVNULL, start_new_session=True, close_fds=True)


def stop_retry_loop(instance_id, token, *, run_dir=RUN_DIR, systemctl=_systemctl, lock_path=GPU_LOCK, sleep=time.sleep,
                    poll=1.0, max_cycles=None, **_):
    """Persistent stop fallback (`raytone-models-helper stop-retry ID TOKEN`): until the engine is
    confirmed stopped by a generation-checked stop, the registration is gone, or a newer token
    superseded this generation, retry on every poll.  Gate contention and failing systemctl stops
    are retried forever (never a silent timeout); only a registration whose own token vanished is
    left alone, because stopping it could not be proven to be this generation's engine."""
    _check_id(instance_id)
    if not isinstance(token, str) or not TOKEN_RE.fullmatch(token):
        raise HelperError("stop-retry requires the 32-hex generation token of its registration")
    entry = _registry(run_dir) / f"{instance_id}.json"
    cycles = 0
    while True:
        tok = _read_text(_token_path(run_dir, instance_id))
        if not entry.exists():
            return "gone"
        if tok is not None and tok != token:
            return "superseded"
        cycles += 1
        try:
            if stop(instance_id, run_dir=run_dir, systemctl=systemctl, expected_token=token, lock_path=lock_path):
                return "stopped"
            cur = _read_text(_token_path(run_dir, instance_id))
            if cur is not None and cur != token:
                return "superseded"       # another generation was confirmed
            if cur is None and entry.exists():
                print(f"stop-retry: {instance_id} is registered without its generation token; refusing an "
                      "unverified stop, waiting", file=sys.stderr, flush=True)
            # cur == token: the token was only transiently unreadable inside stop(); retry
        except HelperError as e:
            if "GPU gate" not in str(e):
                raise
        except Exception as e:
            print(f"stop-retry: stopping {instance_id} failed: {e}", file=sys.stderr, flush=True)
        if max_cycles is not None and cycles >= max_cycles:
            return None
        sleep(poll)


def _rollback_start(systemctl, unit, files, *, watcher_start=None, watch_args=None, stop_retry=None, retry_args=None,
                    attempts=3, sleep=time.sleep):
    """Stop the engine unit and confirm it stopped before the registration files are removed.

    Returns ("stopped", None) when the unit is confirmed stopped and the files are gone.  When
    the stop keeps failing the files are kept and closure is attempted in order: restart the
    supervisor (watcher_start) so it keeps enforcing the permit and retrying the stop
    ("supervised"), then a detached stop-retry callback ("retrying").  If neither can be
    started the result is ("unresolved", detail) - the failure is never swallowed."""
    errors = []
    for attempt in range(max(1, attempts)):
        try:
            systemctl(["stop", unit])
        except Exception as e:
            errors.append(f"stop attempt {attempt + 1}: {e}")
            if attempt + 1 < attempts:
                sleep(0.2)
            continue
        for p in files:
            p.unlink(missing_ok=True)
        return "stopped", None
    if watcher_start is not None and watch_args is not None:
        try:
            watcher_start(*watch_args)
            return "supervised", "; ".join(errors)
        except Exception as e:
            errors.append(f"supervisor restart: {e}")
    if stop_retry is not None and retry_args is not None:
        try:
            stop_retry(*retry_args)
            return "retrying", "; ".join(errors)
        except Exception as e:
            errors.append(f"stop-retry callback: {e}")
    return "unresolved", "; ".join(errors)


def _rollback_reason(systemctl, unit, files, why, *, watcher_start=None, watch_args=None, stop_retry=None,
                     retry_args=None):
    """Run the rollback of a failed start and return the HelperError to raise: the original
    failure when the engine is confirmed stopped and the files are gone, or a message naming
    what still runs and what keeps watching it (supervisor restarted / stop-retry callback) or
    that neither could be started (never silent)."""
    status, detail = _rollback_start(systemctl, unit, files, watcher_start=watcher_start, watch_args=watch_args,
                                     stop_retry=stop_retry, retry_args=retry_args)
    if status == "stopped":
        return HelperError(why)
    if status == "supervised":
        return HelperError(f"{why}; {unit} did not stop and a supervisor was restarted to keep enforcing the stop "
                           f"({detail})")
    if status == "retrying":
        return HelperError(f"{why}; {unit} did not stop and a stop-retry callback is running ({detail})")
    return HelperError(f"{why}; {unit} did not stop and neither a supervisor nor a stop-retry callback could be "
                       f"started: {detail}")


def start(text, *, store, run_dir=RUN_DIR, cache=CACHE, systemctl=_systemctl, engine_user=_engine_user, chown=os.chown,
          local_images=local_images, local_entries=local_engines, platform_probe=platform_mod.detect,
          policy_loader=platform_mod.load_policy, inspect=None, handoff_path=HANDOFF_PATH, lock_path=GPU_LOCK,
          run_lock_path=GPU_RUN_LOCK, handoff_opener=os.open, handoff_fstat=os.fstat,
          hostname=None, now=None, proc_root="/proc", kfd_node="/dev/kfd", run_wait=20.0, sleep=time.sleep,
          usage=gpu_usage, watcher_start=_default_watcher_start, stop_retry=_default_stop_retry,
          docker_layout=_docker_layout):
    s = _load(text)
    plat = platform_probe()
    policy = policy_loader()
    _check_model(s, store)
    info = _check_image(s, local_images, platform=plat, inspect=inspect, entries=local_entries)
    amd_gpu = _amd_gpu_engine(s, plat)
    # On an AMD host every start takes the GPU gate: a CPU start that replaces a GPU instance of
    # the same id must rotate the generation, not race the old supervisor outside the lock.
    gated = plat is not None and plat.is_amd
    replacing = None
    old_units = []
    token = token_path = ready_path = cap_path = task_path = None
    with (gpu_lock(lock_path) if gated else contextlib.nullcontext()):
        if gated:
            holder = _run_lock_info(run_lock_path)
            if holder is not None:
                if holder != s.id:
                    raise HelperError(f"a raytone-models GPU engine is already running ({holder})")
                # the same instance may be replaced: a running same-id engine is stopped first
                replacing = holder
        user, groups = engine_user(plat) if (plat is not None and plat.is_amd_host) else engine_user()
        try:
            platform_mod.authorize(s, platform=plat, policy=policy, image_info=info, user=user, groups=groups,
                                   kfd_node=kfd_node)
        except platform_mod.PlatformError as e:
            raise HelperError(str(e)) from None
        registered = _registered(run_dir)
        for other_id, other in registered.items():
            if other_id == s.id:
                continue
            if other.port == s.port:
                raise HelperError(f"port {s.port} is used by {other_id}")
            if other.served_name == s.served_name:
                raise HelperError(f"{other.served_name} is already served by {other_id}")
        unit = f"raytone-engine@{s.id}.service"
        handoff = None
        if amd_gpu:
            # the permit, its expiry and the profile binding are checked BEFORE anything is
            # stopped: a same-id start with arguments the permit does not admit must leave a
            # running instance alone
            handoff = _check_gpu_permit(plat, s, handoff_path=handoff_path, hostname=hostname, now=now,
                                        handoff_opener=handoff_opener, handoff_fstat=handoff_fstat)
            # the supervisor recognises the instance's own GPU holders by the exact cgroup path
            # Docker gives the container; an unsupported or untrusted Docker layout refuses the
            # start here, before anything is stopped
            docker_layout()
        if amd_gpu or (gated and _token_path(run_dir, s.id).exists()):
            # a new generation: a GPU start always, and any start (even a CPU engine) that
            # replaces a registration with a generation token (the old supervisor yields on it)
            token = uuid.uuid4().hex
            token_path = _token_path(run_dir, s.id)
            ready_path = _ready_path(run_dir, s.id)
            cap_path = _cap_path(run_dir, s.id)
            task_path = _task_path(run_dir, s.id)
            old_units = [u for u in (_read_text(_units_path(run_dir, s.id)) or "").splitlines()
                         if u and u != _watch_unit(s.id, token)]
        stopped_old = False
        if replacing is not None:
            # the running same-id engine's container holds /dev/kfd and the render node until it
            # has exited: stop it and wait for its ExecStart to release the run lock before the
            # device-holder check below
            systemctl(["stop", unit])
            stopped_old = True
            if run_wait > 0:
                deadline = time.monotonic() + run_wait
                while _run_lock_info(run_lock_path) is not None:
                    if time.monotonic() >= deadline:
                        raise HelperError(f"the previous {s.id} did not release the GPU within {run_wait:g}s")
                    sleep(0.05)
        if amd_gpu:
            _check_external(handoff, plat, proc_root=proc_root, kfd_node=kfd_node)
            if usage(plat) is None:
                raise HelperError("cannot read the certified GPU usage for the permit budget")
        (uid, gid), _ = user, groups
        pathlib.Path(cache).mkdir(parents=True, exist_ok=True, mode=0o711)
        mine = pathlib.Path(cache) / s.id
        mine.mkdir(exist_ok=True, mode=0o700)
        os.chmod(mine, 0o700)
        chown(mine, uid, gid)
        if s.engine == "tensorfold-dsv41":
            for sub in ("prepared", "sessions"):
                d = mine / sub
                d.mkdir(exist_ok=True, mode=0o700)
                chown(d, uid, gid)
        if s.id in registered and not stopped_old:
            # `systemctl start` leaves a running unit as it is: stop the old instance first
            systemctl(["stop", unit])
        if token is not None:
            # the new generation owns the registration from here on: its token is written before
            # the entry so an older supervisor yields instead of acting on the new registration;
            # the cap the running guard enforces is recorded so a permit tightening it later is
            # seen by the supervisor (a CPU generation has no guard and no cap)
            _write(token_path, token)
            if amd_gpu:
                # llamacpp records the cap its guard enforces; a comfyui permit has no token cap,
                # and any cap left by an earlier generation of this id is removed here. A comfyui
                # permit records the task admission its guard enforces (workflow digest and
                # count); llamacpp has none and removes a record an earlier comfyui generation left
                if handoff.profile.max_tokens is None:
                    cap_path.unlink(missing_ok=True)
                else:
                    _write(cap_path, str(handoff.profile.max_tokens))
                if handoff.profile.task:
                    _write(task_path, _task_record(handoff.profile.task))
                else:
                    task_path.unlink(missing_ok=True)
            else:
                cap_path.unlink(missing_ok=True)
                task_path.unlink(missing_ok=True)
                _units_path(run_dir, s.id).unlink(missing_ok=True)
            ready_path.unlink(missing_ok=True)
        entry = _registry(run_dir) / f"{s.id}.json"
        _write(entry, s.to_json())
        try:
            systemctl(["start", unit])
        except Exception as e:
            entry.unlink(missing_ok=True)
            if token is not None:
                token_path.unlink(missing_ok=True)
                ready_path.unlink(missing_ok=True)
                cap_path.unlink(missing_ok=True)
                task_path.unlink(missing_ok=True)
            if isinstance(e, subprocess.CalledProcessError):
                raise HelperError(f"{unit} did not start ({e.returncode})") from None
            raise
        if amd_gpu and run_wait > 0:
            # The unit is Type=simple: systemctl returns before the gate in ExecStart has run.
            # Keep gpu.lock until THIS instance's ExecStart holds gpu-run.lock (the id written in
            # the lock proves it is ours, not a still-exiting previous engine), so a second start
            # cannot pass the gate in the window between registration and the device opening.
            deadline = time.monotonic() + run_wait
            while _run_lock_info(run_lock_path) != s.id:
                if time.monotonic() >= deadline:
                    raise _rollback_reason(systemctl, unit, [entry, token_path, ready_path, cap_path, task_path],
                                           f"{unit} did not reach its ExecStart within {run_wait:g}s",
                                           watcher_start=watcher_start, watch_args=(s.id, token),
                                           stop_retry=stop_retry, retry_args=(s.id, token))
                sleep(0.05)
        if amd_gpu:
            # the root lifecycle supervisor enforces the permit's expiry/revocation and budgets;
            # without it the engine must not keep running
            try:
                watcher_start(s.id, token)
            except Exception as e:
                raise _rollback_reason(systemctl, unit, [entry, token_path, ready_path, cap_path, task_path],
                                       f"could not start the GPU permit supervisor: {e}",
                                       watcher_start=watcher_start, watch_args=(s.id, token),
                                       stop_retry=stop_retry, retry_args=(s.id, token)) from e
            with open(_units_path(run_dir, s.id), "a") as f:
                f.write(_watch_unit(s.id, token) + "\n")
    # the gate is released: older supervisors of this instance are reaped best effort (they also
    # yield on their own when they see the new token)
    for old in old_units:
        with contextlib.suppress(Exception):
            systemctl(["stop", old])
    return s


def _check_id(instance_id):
    if not spec_mod.ID_RE.fullmatch(instance_id or ""):
        raise HelperError("bad instance id")


def stop(instance_id, *, store=None, run_dir=RUN_DIR, cache=CACHE, systemctl=_systemctl, expected_token=None,
         lock_path=GPU_LOCK, **_):
    """Two-phase stop under the GPU gate: when expected_token is given it must still be the
    registered generation (else nothing is touched and False is returned); the engine unit is
    stopped first and only after systemctl confirms the stop are the registration, generation
    token, ready marker and watch-unit list removed.  A failing stop raises and keeps the state."""
    _check_id(instance_id)
    with gpu_lock(lock_path):
        if expected_token is not None and _read_text(_token_path(run_dir, instance_id)) != expected_token:
            return False
        systemctl(["stop", f"raytone-engine@{instance_id}.service"])
        for p in (_registry(run_dir) / f"{instance_id}.json", _token_path(run_dir, instance_id),
                  _ready_path(run_dir, instance_id), _cap_path(run_dir, instance_id),
                  _task_path(run_dir, instance_id), _units_path(run_dir, instance_id)):
            p.unlink(missing_ok=True)
        return True


def unregister(instance_id, *, run_dir=RUN_DIR, **_):
    """The unit's ExecStopPost: an engine that ended, however, leaves the registry."""
    _check_id(instance_id)
    (_registry(run_dir) / f"{instance_id}.json").unlink(missing_ok=True)


def watch_ended(instance_id, token, *, run_dir=RUN_DIR, systemctl=_systemctl, lock_path=GPU_LOCK, wait_s=60.0,
                sleep=time.sleep, monotonic=time.monotonic, **_):
    """The supervisor unit's ExecStopPost: when the supervisor ends for any reason while its
    token still owns a registered instance, stop the engine under the GPU gate with the
    generation check (only the callback's own token can stop it) and remove the state only after
    systemctl confirmed the stop.  When the instance already ended (the normal exit) this
    generation's ready, token and cap markers are removed under the gate after re-checking that
    no newer registration took over.  A token that is no longer the registered one is left
    alone.  Gate contention and failing stops are retried for up to wait_s; failure is raised."""
    _check_id(instance_id)
    entry = _registry(run_dir) / f"{instance_id}.json"
    deadline = monotonic() + wait_s
    while True:
        tok = _read_text(_token_path(run_dir, instance_id))
        if tok is not None and tok != token:
            return "superseded"
        if not entry.exists():
            try:
                with gpu_lock(lock_path):
                    if _read_text(_token_path(run_dir, instance_id)) != token or entry.exists():
                        return "superseded"      # a newer generation or registration appeared meanwhile
                    for p in (_ready_path(run_dir, instance_id), _token_path(run_dir, instance_id),
                              _cap_path(run_dir, instance_id), _task_path(run_dir, instance_id)):
                        p.unlink(missing_ok=True)
                return "clean"
            except HelperError as e:
                if "GPU gate" not in str(e) or monotonic() >= deadline:
                    raise
            except Exception as e:
                print(f"watch-ended: cleaning {instance_id} failed: {e}", file=sys.stderr, flush=True)
                if monotonic() >= deadline:
                    raise
            sleep(0.5)
            continue
        try:
            ok = stop(instance_id, run_dir=run_dir, systemctl=systemctl, expected_token=token, lock_path=lock_path)
        except HelperError as e:
            if "GPU gate" not in str(e) or monotonic() >= deadline:
                raise
            sleep(0.5)
            continue
        except Exception as e:
            print(f"watch-ended: stopping {instance_id} failed: {e}", file=sys.stderr, flush=True)
            if monotonic() >= deadline:
                raise
            sleep(0.5)
            continue
        if ok:
            return "stopped"
        cur = _read_text(_token_path(run_dir, instance_id))
        if cur is None and entry.exists():
            raise HelperError("the registration has no generation token; refusing an unverified stop")
        if cur == token:
            # the token was only transiently unreadable inside stop(): confirm again while in time
            if monotonic() >= deadline:
                raise HelperError(f"could not confirm the generation of {instance_id} for a stop within {wait_s:g}s")
            sleep(0.5)
            continue
        return "superseded"


_RUN_LOCK_FDS = []          # keeps the ExecStart run lock open until os.execvp (inheritable)


def run_argv(instance_id, *, store, run_dir=RUN_DIR, cache=CACHE, systemctl=None, engine_user=_engine_user,
             local_images=local_images, local_entries=local_engines, platform_probe=platform_mod.detect,
             policy_loader=platform_mod.load_policy, inspect=None, handoff_path=HANDOFF_PATH,
             handoff_opener=os.open, handoff_fstat=os.fstat, hostname=None, now=None, proc_root="/proc",
             kfd_node="/dev/kfd", run_lock_path=GPU_RUN_LOCK, docker_layout=_docker_layout, **_):
    _check_id(instance_id)
    try:
        text = (_registry(run_dir) / f"{instance_id}.json").read_text()
    except OSError:
        raise HelperError(f"{instance_id} is not registered") from None
    s = _load(text)
    if s.id != instance_id:
        raise HelperError("registry entry does not match its name")
    # The ExecStart re-checks everything start() did: a unit restart or a stale registration
    # cannot bypass the opt-in, the image identity, the platform or the GPU permit.
    plat = platform_probe()
    policy = policy_loader()
    _check_model(s, store)
    info = _check_image(s, local_images, platform=plat, inspect=inspect, entries=local_entries)
    user, groups = engine_user(plat) if (plat is not None and plat.is_amd_host) else engine_user()
    try:
        platform_mod.authorize(s, platform=plat, policy=policy, image_info=info, user=user, groups=groups,
                               kfd_node=kfd_node)
    except platform_mod.PlatformError as e:
        raise HelperError(str(e)) from None
    amd_gpu = _amd_gpu_engine(s, plat)
    handoff = None
    task_args = []
    if amd_gpu:
        handoff = _check_gpu_permit(plat, s, handoff_path=handoff_path, hostname=hostname, now=now,
                                    handoff_opener=handoff_opener, handoff_fstat=handoff_fstat)
        docker_layout()
        _check_external(handoff, plat, proc_root=proc_root, kfd_node=kfd_node)
        if s.engine == "comfyui":
            # The permit is read again here; the admission the supervisor recorded when this
            # generation started must be the one this ExecStart passes to the guard. A permit
            # rewritten while the instance was starting -- even one reverted before the first
            # watch tick -- must not start a guard with another task: mismatch refuses the start.
            recorded = _read_text(_task_path(run_dir, s.id))
            current = _task_record(handoff.profile.task)
            if recorded != current:
                raise HelperError(f"the GPU permit's task admission changed while the instance was starting "
                                  f"(the supervisor recorded {recorded}, the permit now admits {current}); start it again")
            task = dict(handoff.profile.task)
            task_args = ["--single-task", task["workflow_sha256"], "--max-tasks", str(task["max_tasks"])]
        elif handoff.profile.max_tokens is not None:
            # the cap the supervisor recorded when this generation started must still be the cap
            # this ExecStart passes to the guard.  A permit rewritten while the instance was
            # starting -- even one restored before the first watch tick -- must not start a guard
            # with another cap: missing record or mismatch refuses the start.
            recorded = _read_text(_cap_path(run_dir, s.id))
            current = str(handoff.profile.max_tokens)
            if recorded != current:
                raise HelperError(f"the GPU permit's generation cap changed while the instance was starting "
                                  f"(the supervisor recorded {recorded}, the permit now admits {current}); start it again")
        # Held until docker run exits (inherited across execvp) and tagged with this instance id;
        # a second GPU engine or a restart while it runs is refused by the same lock.
        _RUN_LOCK_FDS.append(_acquire_run_lock(run_lock_path, s.id))
    argv = engines.docker_argv(s, store=str(store), cache=str(pathlib.Path(cache) / s.id), user=user,
                               groups=groups, platform=plat)
    if amd_gpu and s.engine == "llamacpp":
        # the guard in the AMD image enforces this cap on every generation request; llama-server
        # itself treats --n-predict only as its default
        argv += ["--n-predict", str(handoff.profile.max_tokens)]
    if task_args:
        # the guard in the AMD image (raytone-comfyui) puts ComfyUI behind an admission proxy that
        # accepts only this workflow digest, at most max_tasks times, and refuses every other
        # submission route; a comfyui instance without the permit's task never starts
        argv += task_args
    return argv


# On RaytoneOS K3s uses KillMode=process. Its container scopes survive a service stop,
# including gVisor shims installed outside the K3s binary directory. Only use the local
# runtime's task IDs. A global killall would also reset unrelated CNI and network state.
TASKS = pathlib.Path("/run/k3s/containerd/io.containerd.runtime.v2.task/k8s.io")
PODS = pathlib.Path("/sys/fs/cgroup/kubepods.slice")
WORKSPACE_LOCK = pathlib.Path("/run/raytone-models-workspace.lock")


def _workspace_scopes():
    names = {"cri-containerd-" + task.name + ".scope" for task in TASKS.glob("*")
             if re.fullmatch("[a-f0-9]{64}", task.name)}
    return {p for p in PODS.rglob("cri-containerd-*.scope") if p.name in names}


def _workspace_log(message, level=syslog.LOG_WARNING):
    syslog.openlog("raytone-models-helper")
    syslog.syslog(level, "stop-workspace: " + message)


def _stop_units(units, *, no_block=False):
    """Submit only local task scopes or the fixed K3s service. Verify cgroups separately."""
    cmd = ["/usr/bin/systemctl", "stop"]
    if no_block:
        cmd.append("--no-block")
    try:
        result = subprocess.run([*cmd, *units], capture_output=True, text=True,
                                errors="replace", timeout=5 if no_block else 60)
    except subprocess.TimeoutExpired:
        _workspace_log(f"systemctl timed out for {units[0]} ({len(units)} units)")
        return False
    if result.returncode:
        detail = " ".join(result.stderr.splitlines())[:1024]
        _workspace_log(f"systemctl exited {result.returncode} for {units[0]} ({len(units)} units): {detail}")
        return False
    return True


def _require_stopped():
    if workspace._state() not in ("inactive", "failed"):
        raise HelperError("K3s is still active or restarted during shutdown.")


def _live_scopes(scopes):
    # gVisor can leave empty cgroups for which systemd no longer has a unit.
    # Including one in a batch can reject the entire stop transaction.
    return sorted(p for p in scopes if workspace.populated(p))


def _stop_workspace():
    if not (workspace.SERVICE_GROUP.parent.parent / "cgroup.controllers").is_file():
        raise HelperError("Stopping K3s requires cgroup v2")
    scopes = _workspace_scopes()
    state = workspace._state()
    if state == "active" and not scopes:
        raise HelperError("Cannot identify the local K3s containers")
    if state not in ("inactive", "failed"):
        if not _stop_units(["k3s.service"]):
            raise HelperError("Could not stop k3s.service. Check the helper log.")
    _require_stopped()
    # Include containers that appeared while the server was shutting down.
    scopes |= _workspace_scopes()
    live = _live_scopes(scopes)
    _workspace_log(f"{len(live)} populated scopes, {len(scopes) - len(live)} empty or gone", syslog.LOG_INFO)
    if live:
        ok = _stop_units([p.name for p in live])
        # A unit can vanish between reading cgroup.events and submitting the
        # batch. Independent jobs isolate that failure without serial stop waits.
        remaining = _live_scopes(scopes)
        if remaining:
            _require_stopped()
            _workspace_log(f"retrying {len(remaining)} scopes individually (batch success={ok})")
            deadline = time.monotonic() + 30
            for group in remaining:
                if time.monotonic() >= deadline:
                    break
                if workspace.populated(group):
                    _stop_units([group.name], no_block=True)
            for _ in range(100):
                if not any(workspace.populated(p) for p in remaining):
                    break
                time.sleep(0.1)

    # Fail closed if a task survived, including one added after the first scan.
    remaining = _live_scopes(scopes | _workspace_scopes())
    if remaining:
        _workspace_log(f"{len(remaining)} scopes still populated: " + ", ".join(p.name for p in remaining[:5]))
        raise HelperError("Some K3s containers are still running. Check the helper log.")
    if workspace.populated():
        _require_stopped()
        try:
            with (workspace.SERVICE_GROUP / "cgroup.kill").open("w") as stream:
                stream.write("1")
        except FileNotFoundError:
            pass
    for _ in range(50):
        if not workspace.populated():
            break
        time.sleep(0.1)
    if workspace.status() != "inactive":
        raise HelperError("K3s runtime processes are still running. Check the helper log.")
    _workspace_log("verified shutdown of K3s, containers and runtime", syslog.LOG_INFO)


def _manage_workspace(command):
    if not workspace.NODE_UNIT.is_file():
        raise HelperError("RaytoneOS workspace is not installed")
    try:
        with WORKSPACE_LOCK.open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise HelperError("A workspace operation is already in progress.") from None
            console.manage(command, lambda: _systemctl(["--no-block", "start", "k3s.service"]),
                           _stop_workspace)
    except console.Error as exc:
        raise HelperError(str(exc)) from None
    except (OSError, subprocess.SubprocessError, SystemExit, ValueError) as exc:
        raise HelperError(f"Cannot change workspace state: {exc}") from exc


def parse_args(argv):
    p = argparse.ArgumentParser(prog="raytone-models-helper")
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("start")
    sub.add_parser("start-console")
    sub.add_parser("stop-console").add_argument("--confirm", action="store_true", required=True)
    sub.add_parser("start-workspace")
    sub.add_parser("stop-workspace").add_argument("--confirm", action="store_true", required=True)
    for name in ("stop", "run", "unregister"):
        sub.add_parser(name).add_argument("id")
    w = sub.add_parser("watch")
    w.add_argument("id")
    w.add_argument("--token", required=True)
    e = sub.add_parser("watch-ended")
    e.add_argument("id")
    e.add_argument("token")
    r = sub.add_parser("stop-retry")
    r.add_argument("id")
    r.add_argument("token")
    return p.parse_args(argv)


def check_store(path, *, lstat=os.lstat):
    """The store is checked here and then handed to docker by path, so nobody but root may be able
    to replace it in between: /var/lib/raytone-models/NAME, and every directory from / down to it
    root-owned, not group- or other-writable, and not a link. (What is inside, hub/ and xet/, may
    be the user's: renaming them needs write access to the store itself.)"""
    p = str(path)
    parts = p.split("/")
    if not p.startswith(STORE_ROOT) or len(parts) < 5 or not all(parts[1:]) or ".." in parts or "." in parts:
        raise HelperError(f"store {p!r} must be {STORE_ROOT}NAME")
    for i in range(1, len(parts) + 1):
        prefix = "/".join(parts[:i]) or "/"
        try:
            st = lstat(prefix)
        except OSError:
            raise HelperError(f"store: {prefix} does not exist") from None
        if not stat.S_ISDIR(st.st_mode):
            raise HelperError(f"store: {prefix} is not a directory (or is a link)")
        if st.st_uid != 0 or st.st_mode & 0o022:
            raise HelperError(f"store: {prefix} must be root's and writable by root only")
    return pathlib.Path(p)


def _store_from_config():
    try:
        store = json.loads(CONFIG.read_text())["store"]
    except (OSError, ValueError, KeyError):
        raise HelperError(f"no store configured in {CONFIG}") from None
    return check_store(store)


def main(argv=None):
    a = parse_args(sys.argv[1:] if argv is None else argv)
    try:
        if a.command in ("start-workspace", "stop-workspace", "start-console", "stop-console"):
            _manage_workspace(a.command)
            return 0
        if a.command == "watch":
            print(json.dumps({"watched": a.id, "stopped_reason": watch(a.id, token=a.token)}))
            return 0
        if a.command == "watch-ended":
            print(json.dumps({"watch_ended": a.id, "result": watch_ended(a.id, a.token)}))
            return 0
        if a.command == "stop-retry":
            print(json.dumps({"stop_retry": a.id, "result": stop_retry_loop(a.id, a.token)}))
            return 0
        store = _store_from_config()
        if a.command == "start":
            s = start(sys.stdin.read(), store=store)
            print(json.dumps({"started": s.id, "served_name": s.served_name, "port": s.port}))
        elif a.command == "stop":
            stop(a.id, store=store)
            print(json.dumps({"stopped": a.id}))
        elif a.command == "unregister":
            unregister(a.id)
        else:
            argv = run_argv(a.id, store=store)
            os.execvp(argv[0], argv)
    except (HelperError, subprocess.CalledProcessError) as e:
        if a.command in ("stop-workspace", "stop-console"):
            _workspace_log(str(e), syslog.LOG_ERR)
        print(json.dumps({"error": str(e)}), file=sys.stderr)
        return 1
    return 0
