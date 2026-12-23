"""Read-only media samples and the timing of local ACE-Step requests.

The ComfyUI queue contains complete workflows. Only emit task IDs, sampler node IDs
and counts. ACE-Step has no task API on the Spark image, so time our own requests.
"""
import fcntl
import http.client
import json
import os
from pathlib import Path
import shutil
import tempfile
import time

STATE = Path(os.environ.get("XDG_RUNTIME_DIR") or
             os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "raytone-models" / "music"


def read_json(port, route):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=0.5)
    try:
        conn.request("GET", route)
        response = conn.getresponse()
        if response.status == 200:
            return json.loads(response.read(2 << 20))
    except (OSError, http.client.HTTPException, ValueError):
        pass
    finally:
        conn.close()


def video_queue(port):
    queue = read_json(port, "/queue")
    if not isinstance(queue, dict):
        return None
    running, pending = queue.get("queue_running"), queue.get("queue_pending")
    if not isinstance(running, list) or not isinstance(pending, list):
        return None
    result = {"running": len(running), "waiting": len(pending)}
    if running:
        # [number, prompt_id, workflow, extra_data, outputs, ...]
        job = running[0]
        if isinstance(job, list) and len(job) >= 3 and isinstance(job[1], str) and isinstance(job[2], dict):
            result["job"] = job[1]
            result["samplers"] = [k for k, node in job[2].items() if isinstance(node, dict)
                                  and node.get("class_type") in ("SamplerCustomAdvanced", "SamplerCustom",
                                                                  "KSampler", "KSamplerAdvanced")]
    return result


def music_status(port, model, directory=STATE):
    result = {}
    try:
        with (directory / f"{port}.json").open() as f:
            record = json.load(f)
        if record["model"] == model:
            if record["state"] == "running":
                with (directory / f"{port}.lock").open("rb") as lock:
                    try:
                        fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
                    except BlockingIOError:
                        result.update(state="running", seconds=max(0, time.monotonic() - record["start"]))
                    else:
                        result["state"] = "interrupted"
            else:
                result.update(state=record["state"], seconds=record["seconds"], task=record.get("start"))
    except (OSError, KeyError, ValueError, TypeError):
        pass
    # A synchronous generation can block the server's event loop.
    if result.get("state") != "running":
        info = read_json(port, "/ready")
        if isinstance(info, dict) and isinstance(info.get("ready"), bool):
            result["ready"] = info["ready"]
    return result


def music(port, model, request, output, directory=STATE):
    """Forward JSON to the registered engine. Keep only timing metadata, never lyrics or audio."""
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (directory / f"{port}.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("a Raytone music request is already running") from None
        start = time.monotonic()

        def write(state):
            with tempfile.NamedTemporaryFile(dir=directory, delete=False, mode="w") as f:
                json.dump(dict(model=model, start=start, state=state, seconds=time.monotonic() - start), f)
            os.replace(f.name, directory / f"{port}.json")

        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=1800)
        write("running")
        state = "failed"
        try:
            conn.request("POST", "/v1/music", json.dumps(request), {"Content-Type": "application/json"})
            response = conn.getresponse()
            if response.status != 200 or response.headers.get_content_type() not in ("audio/wav", "audio/x-wav"):
                raise ValueError(f"ACE-Step did not return WAV audio (HTTP {response.status})")
            shutil.copyfileobj(response, output)
            if response.length:
                raise ValueError("incomplete WAV response")
            state = "completed"
        finally:
            conn.close()
            write(state)
