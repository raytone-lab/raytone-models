"""The privileged helper, the only part of Raytone Models that runs as root.

    raytone-models-helper start      (spec JSON on stdin)  register the instance, start its unit
    raytone-models-helper start-workspace                   start the local RaytoneOS cluster
    raytone-models-helper stop-workspace --confirm          stop the local cluster and its containers
    raytone-models-helper stop ID                           stop the unit, unregister
    raytone-models-helper run ID                            the unit's ExecStart: exec the docker run
    raytone-models-helper unregister ID                     the unit's ExecStopPost

Users reach it through pkexec (polkit action org.raytone.models.manage), which clears the
environment; the paths below are fixed here, never taken from arguments or the environment.
Engine requests must pass spec.load(), re-checked at every step, with the model resolved
inside the store: a user who can start engines cannot turn that into root on the host.
"""
import argparse
import fcntl
import grp
import json
import os
import pathlib
import pwd
import re
import stat
import subprocess
import sys
import syslog
import tempfile
import time

from . import console, engines, spec as spec_mod, workspace

CONFIG = pathlib.Path("/etc/raytone-models/helper.json")   # {"store": "/home/USER/.local/share/raytone/hf"}
LOCAL_ENGINES = pathlib.Path("/etc/raytone-models/engines.json")   # written by build-engine, as root
RUN_DIR = pathlib.Path("/run/raytone-models")
CACHE = pathlib.Path("/var/cache/raytone-models")
ENGINE_USER = "raytone-engine"                 # created by the package (sysusers.d)
ENGINE_GROUPS = ("video", "render")            # /dev/nvmap and /dev/dri on the Thor
STORE_ROOT = "/var/lib/raytone-models/"


class HelperError(RuntimeError):
    pass


def _systemctl(args):
    subprocess.run(["systemctl", *args], check=True)


def _engine_user():
    pw = pwd.getpwnam(ENGINE_USER)
    groups = tuple(g.gr_gid for g in (grp.getgrnam(n) for n in ENGINE_GROUPS))
    return (pw.pw_uid, pw.pw_gid), groups


def local_images(path=LOCAL_ENGINES, *, lstat=os.lstat):
    """image repository -> the image build-engine recorded, from a root-owned file nobody else can write."""
    try:
        st = lstat(path)
        if not stat.S_ISREG(st.st_mode) or st.st_uid != 0 or st.st_mode & 0o022:
            return {}
        data = json.loads(pathlib.Path(path).read_text())
    except (OSError, ValueError):
        return {}
    return {e["image"].split("@", 1)[0]: e["image"] for e in data.values()
            if isinstance(e, dict) and spec_mod.is_local(e.get("image"))}


def _check_image(s, local_images):
    # a local engine runs by its bare image ID: only the ID built and recorded here may run
    if spec_mod.is_local(s.image) and local_images().get(s.image.split("@", 1)[0]) != s.image:
        raise HelperError(f"{s.image} is not the image built on this machine (raytone-models-build-engine)")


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


def start(text, *, store, run_dir=RUN_DIR, cache=CACHE, systemctl=_systemctl, engine_user=_engine_user, chown=os.chown,
          local_images=local_images):
    s = _load(text)
    _check_model(s, store)
    _check_image(s, local_images)
    registered = _registered(run_dir)
    for other_id, other in registered.items():
        if other_id == s.id:
            continue
        if other.port == s.port:
            raise HelperError(f"port {s.port} is used by {other_id}")
        if other.served_name == s.served_name:
            raise HelperError(f"{s.served_name} is already served by {other_id}")
    (uid, gid), _ = engine_user()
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
    unit = f"raytone-engine@{s.id}.service"
    if s.id in registered:
        # `systemctl start` leaves a running unit as it is: stop the old instance first
        systemctl(["stop", unit])
    entry = _registry(run_dir) / f"{s.id}.json"
    _write(entry, s.to_json())
    try:
        systemctl(["start", unit])
    except subprocess.CalledProcessError as e:
        entry.unlink(missing_ok=True)
        raise HelperError(f"{unit} did not start ({e.returncode})") from None
    return s


def _check_id(instance_id):
    if not spec_mod.ID_RE.fullmatch(instance_id or ""):
        raise HelperError("bad instance id")


def stop(instance_id, *, store=None, run_dir=RUN_DIR, cache=CACHE, systemctl=_systemctl, **_):
    _check_id(instance_id)
    systemctl(["stop", f"raytone-engine@{instance_id}.service"])
    (_registry(run_dir) / f"{instance_id}.json").unlink(missing_ok=True)


def unregister(instance_id, *, run_dir=RUN_DIR, **_):
    """The unit's ExecStopPost: an engine that ended, however, leaves the registry."""
    _check_id(instance_id)
    (_registry(run_dir) / f"{instance_id}.json").unlink(missing_ok=True)


def run_argv(instance_id, *, store, run_dir=RUN_DIR, cache=CACHE, systemctl=None, engine_user=_engine_user,
             local_images=local_images, **_):
    _check_id(instance_id)
    try:
        text = (_registry(run_dir) / f"{instance_id}.json").read_text()
    except OSError:
        raise HelperError(f"{instance_id} is not registered") from None
    s = _load(text)
    if s.id != instance_id:
        raise HelperError("registry entry does not match its name")
    _check_model(s, store)
    _check_image(s, local_images)
    user, groups = engine_user()
    return engines.docker_argv(s, store=str(store), cache=str(pathlib.Path(cache) / s.id), user=user, groups=groups)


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
