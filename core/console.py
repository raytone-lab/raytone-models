"""Privileged, on-demand management of the shared RaytoneOS cluster.

Park the optional services BEFORE shutting down. A cold Console start must not
race the kubelet by scaling workloads down after they have already started.
Only the original counts/UIDs are saved. Never delete a workload, claim or PVC.
"""
import json
import os
import subprocess
import tempfile
import time

from . import workspace

K3S = "/usr/local/bin/k3s"
SAVED = workspace.SAVED
CONTROLLER = "agent-sandbox-system/deployment/agent-sandbox-controller"
STORE = "infra/statefulset/minio"
OPTIONAL = (CONTROLLER, "codesphere/deployment/codesphere-backend",
            "codesphere/deployment/codesphere-frontend",
            "agent-sandbox-system/deployment/sandbox-api",
            "agent-sandbox-system/deployment/sandbox-edge",
            "agent-sandbox-system/deployment/sandbox-router",
            "marketing/deployment/loom", "marketing/deployment/loopback-gateway",
            "marketing/deployment/mingjian", "marketing/deployment/panshi",
            "skill-plaza/deployment/plaza", STORE)
# The host resolves raytone.lan through workspace-zone-dns even without sandboxes.
CORE = ("agent-sandbox-system/deployment/workspace-zone-dns",
        "rdai/deployment/rdai", "infra/statefulset/postgres", "infra/statefulset/redis")
NAMESPACES = {key.split("/")[0] for key in OPTIONAL} | {"sandbox"}


class Error(RuntimeError):
    pass


def kubectl(*args):
    cmd = [K3S, "kubectl", "--kubeconfig=/etc/rancher/k3s/k3s.yaml", "--request-timeout=8s", *args]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=15,
                              env={"PATH": "/usr/local/bin:/usr/bin", "HOME": "/root"})
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise Error("Cannot reach the local Kubernetes API.") from exc
    if proc.returncode:
        raise Error("K3s: " + " ".join(proc.stderr.split())[:300])
    return proc.stdout


def inventory():
    items = json.loads(kubectl("get", "deployments,statefulsets", "-A", "-o", "json"))["items"]
    data = {}
    for row in items:
        meta, spec = row["metadata"], row["spec"]
        key = "/".join((meta["namespace"], row["kind"].lower(), meta["name"]))
        if key not in OPTIONAL and key not in CORE:
            continue
        if key == STORE and spec.get("persistentVolumeClaimRetentionPolicy", {}).get("whenScaled", "Retain") != "Retain":
            raise Error("MinIO storage would not be retained.")
        data[key] = (meta["uid"], spec.get("replicas", 1))
    if not all(key in data and data[key][1] for key in CORE) or any(key not in data for key in OPTIONAL):
        raise Error("The local Raytone services have changed. Check the deployment.")
    return {key: data[key] for key in OPTIONAL}


def snapshot():
    original = json.loads(SAVED.read_text())
    if (not isinstance(original, dict) or set(original) != set(OPTIONAL)
            or any(not isinstance(row, list) or len(row) != 2 or not isinstance(row[0], str)
                   or type(row[1]) is not int or row[1] < 0 for row in original.values())):
        raise Error("Invalid Raytone service inventory.")
    return original


def save(data):
    with tempfile.NamedTemporaryFile(mode="w", dir=SAVED.parent, delete=False) as out:
        json.dump(data, out)
        out.flush()
        os.fsync(out.fileno())
    os.replace(out.name, SAVED)


def scale(key, uid, before, after):
    if before == after:
        return
    namespace, kind, name = key.split("/")
    ops = [{"op": "test", "path": "/metadata/uid", "value": uid},
           {"op": "test", "path": "/spec/replicas", "value": before},
           {"op": "replace", "path": "/spec/replicas", "value": after}]
    kubectl("-n", namespace, "patch", kind, name, "--type=json", "-p", json.dumps(ops))


def reconcile(original, paused):
    current = inventory()
    for key, (uid, count) in current.items():
        previous, target = original[key]
        if previous != uid or type(target) is not int or target < 0 or count not in (0, target):
            raise Error("The replica configuration changed for " + key)
    for key in (OPTIONAL if paused else reversed(OPTIONAL)):
        uid, count = current[key]
        scale(key, uid, count, 0 if paused else original[key][1])


def optional_pods():
    pods = json.loads(kubectl("get", "pods", "-A", "-o", "json"))["items"]
    return [p for p in pods if p["metadata"]["namespace"] in NAMESPACES
            and not (p["metadata"]["namespace"] == "agent-sandbox-system" and
                     p["metadata"]["name"].startswith("workspace-zone-dns-"))
            and p["status"].get("phase") not in ("Succeeded", "Failed")
            and not (p["metadata"]["namespace"] == "infra" and
                     p["metadata"]["name"] in ("postgres-0", "redis-0"))]


def wait_for(condition, message, timeout=90):
    deadline = time.monotonic() + timeout
    while not condition():
        if time.monotonic() >= deadline:
            raise Error(message)
        time.sleep(1)


def drain():
    # After the controller stops, leave the Sandbox objects (including warm
    # pool members) and their persistent workspaces in place for reconciliation.
    wait_for(lambda: all(p["metadata"]["namespace"] == "sandbox" for p in optional_pods()),
             "Some optional services did not stop.")
    pods = optional_pods()
    for p in pods:
        m = p["metadata"]
        if (m["namespace"] != "sandbox" or not any(o.get("kind") == "Sandbox"
                and o.get("controller") and o.get("name") == m["name"]
                for o in m.get("ownerReferences", [])) or not any(
                v.get("persistentVolumeClaim", {}).get("claimName") == "workspace-" + m["name"]
                for v in p["spec"].get("volumes", []))):
            raise Error("An unmanaged sandbox is active. Check its storage before stopping.")
    if pods:
        kubectl("-n", "sandbox", "delete", "pod", "--wait=false", "--ignore-not-found",
                *[p["metadata"]["name"] for p in pods])
        wait_for(lambda: not optional_pods(), "Sandbox shutdown timed out.")


def check_parked():
    if not SAVED.exists() or optional_pods():
        raise Error("Raytone AI is running. Stop it from the Raytone AI card.")
    saved = snapshot()
    for key, (uid, count) in inventory().items():
        if count or uid != saved[key][0]:
            raise Error("Raytone AI is running. Stop it from the Raytone AI card.")


def park():
    original = snapshot() if SAVED.exists() else inventory()
    if not SAVED.exists():
        save(original)
    try:
        reconcile(original, True)
        drain()
        check_parked()
    except Exception:
        restore()
        raise


def restore():
    if SAVED.exists():
        reconcile(snapshot(), False)
        SAVED.unlink()


def api_ready():
    try:
        return kubectl("get", "--raw=/readyz").strip() == "ok"
    except Error:
        return False


def manage(command, start, stop):
    state = workspace.status()
    if command == "stop-console":
        if state != "inactive":
            check_parked()
            stop()
        return
    if command == "stop-workspace":
        if state == "active":
            park()
        elif state not in ("inactive", "residual"):
            raise Error("A workspace operation is already in progress.")
        stop()
        return
    if state not in ("active", "inactive"):
        raise Error("A workspace operation is already in progress.")
    if command == "start-console" and state == "inactive" and not SAVED.exists():
        raise Error("Start and stop Raytone AI once to prepare Console mode.")
    if state == "inactive":
        start()
    # A normal full launch needs no privileged polling. The caller checks HTTP readiness.
    if command == "start-workspace" and not SAVED.exists():
        return
    wait_for(api_ready, "The K3s API did not become ready.", timeout=120)
    if command == "start-workspace":
        restore()
    elif SAVED.exists():
        check_parked()
