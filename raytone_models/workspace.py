"""Manage the local RaytoneOS workspace on demand."""
from pathlib import Path
import subprocess
import time

URL = "https://raytone.lan"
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
    accepted = ("200", "401") if path == "/workspace/api/auth/me" else ("200",)
    return response.returncode == 0 and response.stdout in accepted


def ensure_ready(helper, timeout=120):
    state = _state()
    if state not in ("active", "activating", "reloading"):
        try:
            helper(["start-workspace"])
        except (OSError, SystemExit):
            raise SystemExit(START_ERROR) from None
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if state == "active" and all(_ready(path, deadline) for path in CHECKS):
            return
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        time.sleep(min(2, remaining))
        if time.monotonic() >= deadline:
            break
        state = _state()
        if state == "failed":
            raise SystemExit(START_ERROR)
    raise SystemExit("Raytone AI startup timed out. Check K3s and raytone.lan, then retry.")
