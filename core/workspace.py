"""Manage the local RaytoneOS workspace on demand."""
import json
from pathlib import Path
import subprocess
import time

URL = "https://raytone.lan"
CONSOLE_URL = URL + "/console"
SAVED = Path("/var/lib/raytone-models/workspace-replicas.json")
CONSOLE_CHECKS = ("/health", "/models", "/api/users/list")
# An unrelated K3s installation must never be started by the Agents page.
NODE_UNIT = Path("/etc/systemd/system/raytone-k3s-node.service")
START_ERROR = "Could not start K3s. Check permissions and the K3s service log."
SERVICE_GROUP = Path("/sys/fs/cgroup/system.slice/k3s.service")
CHECKS = ("/health", "/workspace/", "/workspace/api/auth/me")


def _state():
    try:
        result = subprocess.run(["/usr/bin/systemctl", "show", "k3s.service", "-p", "ActiveState", "--value"],
                                capture_output=True, text=True, timeout=3, check=True)
    except (OSError, subprocess.SubprocessError):
        raise SystemExit("Cannot check the local K3s service.") from None
    return result.stdout.strip()


def populated(group=None):
    try:
        return "populated 1" in ((group or SERVICE_GROUP) / "cgroup.events").read_text().splitlines()
    except FileNotFoundError:
        return False


def status():
    """Report the cluster lifecycle separately from agent configuration and HTTP readiness."""
    try:
        state = _state()
        if state in ("inactive", "failed"):
            return "residual" if populated() else "inactive"
        if state in ("active", "activating", "deactivating", "reloading"):
            return state
    except (OSError, SystemExit):
        pass
    return "unknown"


def _ready(path, deadline):
    # DNS itself lives in the cluster. Bound the whole process, including name
    # resolution. Check ingress on loopback first, then the browser's real DNS path.
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        return False
    args = ["/usr/bin/curl", "--disable", "--noproxy", "*", "--silent", "--max-time", "3",
            "--proto", "=https", "--output", "/dev/null", "--write-out", "%{http_code}"]
    if path == "/health":
        args += ["--resolve", "raytone.lan:443:127.0.0.1"]
    try:
        response = subprocess.run([*args, URL + path], capture_output=True, text=True, timeout=min(4, remaining))
    except subprocess.TimeoutExpired:
        return False
    except OSError:
        raise SystemExit("Cannot run curl to check Raytone AI.") from None
    if response.returncode == 60:
        raise SystemExit("Raytone AI certificate verification failed. Check the system clock and local CA.")
    # The frontend can already return HTML while the workspace API still
    # returns 502. Its session endpoint answers anonymous requests with 401.
    accepted = ("200", "401") if path in ("/workspace/api/auth/me", "/api/users/list") else ("200",)
    return response.returncode == 0 and response.stdout in accepted


def entries():
    """Only report live pages as openable. No elevated access on desktop polls."""
    state = status()
    console_ready = ai_ready = False
    if state == "active":
        deadline = time.monotonic() + 2
        try:
            # Poll pages without sending repeated anonymous requests to user APIs.
            # The launcher checks each backend before handing off to the browser.
            console_ready = _ready("/models", deadline)
            ai_ready = console_ready and _ready("/workspace/", deadline)
        except SystemExit:
            pass
    # A failing workspace API must never turn a full-cluster stop into a
    # single-service stop. The helper also checks real replicas under its lock.
    shared = state in ("active", "residual") and (ai_ready or not SAVED.exists() or state == "residual")
    ai_state = "inactive" if state == "active" and not shared else state
    return {"console": dict(workspace_state=state, web_ready=console_ready, shared=shared),
            "codesphere": dict(workspace_state=ai_state, web_ready=ai_ready)}


def run_helper(helper, *args):
    try:
        helper(list(args))
    except OSError as exc:
        raise SystemExit(f"Cannot run the workspace helper: {exc}") from None
    except SystemExit as exc:
        # Keep the single helper error line translatable by the desktop.
        detail = str(exc).strip()
        try:
            payload = json.loads(detail.splitlines()[-1])
        except (ValueError, IndexError):
            payload = None
        if isinstance(payload, dict) and payload.get("error"):
            detail = str(payload["error"])
        raise SystemExit(" ".join(detail.splitlines())[:512] or "Cannot check the local K3s service.") from None


def ensure_ready(helper, timeout=120, *, console=False):
    state = status()
    if state in ("unknown", "deactivating", "residual"):
        raise SystemExit("Check the local K3s service before opening this page.")
    if state == "inactive" or (not console and SAVED.exists()):
        run_helper(helper, "start-console" if console else "start-workspace")
        state = _state()
    deadline = time.monotonic() + timeout
    checks = CONSOLE_CHECKS if console else CHECKS
    while time.monotonic() < deadline:
        if state == "active" and all(_ready(path, deadline) for path in checks):
            return
        if state == "failed":
            raise SystemExit(START_ERROR)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        time.sleep(min(2, remaining))
        if time.monotonic() >= deadline:
            break
        state = _state()
    if console:
        raise SystemExit("Raytone Console startup timed out. Check RDAI and raytone.lan.")
    raise SystemExit("Raytone AI startup timed out. Check K3s and raytone.lan, then retry.")
