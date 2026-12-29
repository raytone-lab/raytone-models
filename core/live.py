"""Live data for the app: the unified memory pool, each engine's token counters (Prometheus
/metrics, which vLLM, SGLang and llama.cpp serve), and a chat streamed through the router as JSON lines.

The app computes tokens per second from two counter samples; nothing here keeps state.
"""
import json
import math
import os
import pathlib
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request

METRIC_NAMES = {"vllm:generation_tokens_total": "generation_tokens", "vllm:prompt_tokens_total": "prompt_tokens",
                "vllm:num_requests_running": "running", "vllm:num_requests_waiting": "waiting",
                "vllm:kv_cache_usage_perc": "kv_fraction",
                "vllm:time_to_first_token_seconds_sum": "ttft_sum",
                "vllm:time_to_first_token_seconds_count": "ttft_count",
                "sglang:generation_tokens_total": "generation_tokens", "sglang:prompt_tokens_total": "prompt_tokens",
                "sglang:num_running_reqs": "running", "sglang:num_queue_reqs": "waiting",
                "sglang:token_usage": "kv_fraction",
                "sglang:time_to_first_token_seconds_sum": "ttft_sum",
                "sglang:time_to_first_token_seconds_count": "ttft_count",
                "llamacpp:tokens_predicted_total": "generation_tokens", "llamacpp:prompt_tokens_total": "prompt_tokens",
                "llamacpp:requests_processing": "running", "llamacpp:requests_deferred": "waiting"}
LINE_RE = re.compile(r"^([a-zA-Z_:][a-zA-Z0-9_:]*)(\{[^}]*\})?\s+([0-9.eE+-]+)")


def memory(meminfo="/proc/meminfo"):
    """Bytes in the pool CPU and GPU share on the Thor, and how much is available."""
    values = {}
    for line in open(meminfo):
        k, _, rest = line.partition(":")
        values[k] = int(rest.split()[0]) * 1024
    return {"total": values["MemTotal"], "available": values["MemAvailable"]}


def video_sizes(fan_conf="/etc/nvfancontrol.conf", *, platform=None):
    """768p held a Thor at 96 C with JetPack's fan curve, past the thermal guard's 95 C: offered only
    where nvfancontrol uses the Thor edition's curve, or where there is no nvfancontrol at all.
    On an AMD gfx1151 host no video size is certified yet, so the absence of nvfancontrol there
    must not open 768p."""
    if platform is not None and platform.is_amd_host:
        return ["480p"]
    try:
        os.lstat(fan_conf)
    except FileNotFoundError:
        return ["480p", "768p"]
    except OSError:           # cannot even tell: the safe choice
        return ["480p"]
    try:
        text = pathlib.Path(fan_conf).read_text()
    except OSError:           # there, but unreadable (or a link to nothing): the safe choice
        return ["480p"]
    m = re.search(r"(?m)^\s*FAN_DEFAULT_PROFILE\s+(\S+)", text)
    return ["480p", "768p"] if m and m.group(1) == "raytone" else ["480p"]


def _number(path):
    try:
        text = pathlib.Path(path).read_text().strip()
    except OSError:
        return None
    return float(text) if re.fullmatch(r"-?\d+(?:\.\d+)?", text) else None


def _amd_gpu(platform, *, sys_root="/sys"):
    """Readings bound to the certified PCI function: busy percent, hwmon temperature (m°C -> °C)
    and average power (µW -> W), plus unified-memory capacity from platform.capacity().
    Missing or malformed files stay absent; nothing is filled with zero."""
    from . import platform as platform_mod
    sys_root = pathlib.Path(sys_root)
    out = {"vendor": platform.vendor, "arch_id": platform.arch_id, "pci_bdf": platform.pci_bdf,
           "render_node": platform.render_node}
    pci_dir = sys_root / "bus" / "pci" / "devices" / (platform.pci_bdf or "")
    busy = _number(pci_dir / "gpu_busy_percent")
    if busy is not None and 0 <= busy <= 100:
        out["busy"] = int(busy) if busy == int(busy) else busy
    for hwmon in sorted((pci_dir / "hwmon").glob("hwmon*")):
        temp = _number(hwmon / "temp1_input")
        if temp is not None and temp > 0:
            out["temperature"] = temp / 1000.0
        watts = _number(hwmon / "power1_average")
        if watts is not None and watts >= 0:
            out["watts"] = watts / 1_000_000.0
        break
    cap = platform_mod.capacity(platform, sys_root=sys_root)
    out.update(cap)
    return out


def gpu(*, platform=None):
    """Optional first-device readings. Unsupported fields stay unavailable, never zero."""
    if platform is not None and platform.is_amd:
        reads = _amd_gpu(platform)
        # Capacity from the certified GTT pool is a valid AMD reading even when no busy,
        # temperature or power file was available: keep it instead of returning None.
        known = [k for k in ("busy", "temperature", "watts") if k in reads]
        return reads if known or reads.get("capacity_source") else None
    try:
        text = subprocess.check_output(
            ["nvidia-smi", "--id=0", "--query-gpu=utilization.gpu,temperature.gpu,power.draw",
             "--format=csv,noheader,nounits"], timeout=0.8, stderr=subprocess.DEVNULL, text=True)
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return None
    fields = text.strip().split(",")
    if len(fields) != 3:
        return None
    return {name: float(value) for name, value in zip(("busy", "temperature", "watts"), fields)
            if re.fullmatch(r"\d+(?:\.\d+)?", value.strip())} or None


def counters(url, timeout=1.5):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            text = r.read().decode()
    except (OSError, ValueError):
        return None
    out = {}
    for line in text.splitlines():
        m = LINE_RE.match(line)
        if m and m.group(1) in METRIC_NAMES:
            key = METRIC_NAMES[m.group(1)]
            try:
                value = float(m.group(3))
            except ValueError:
                continue
            if not math.isfinite(value) or value < 0:
                continue
            if key == "kv_fraction":
                # Per-engine ratios cannot be summed. Show the busiest cache.
                out[key] = max(out.get(key, 0.0), value)
            else:
                out[key] = out.get(key, 0.0) + value
    return out


def _emit(obj):
    print(json.dumps(obj), flush=True)


def chat(router, request, timeout=600):
    """POST a streamed chat completion to the router; print {"delta"} lines, then {"done", "usage",
    "seconds", "first_token_seconds"} or {"error"}."""
    body = dict(request, stream=True, stream_options={"include_usage": True})
    req = urllib.request.Request(router.rstrip("/") + "/v1/chat/completions", json.dumps(body).encode(),
                                 {"Content-Type": "application/json", "Host": "127.0.0.1"})
    t0 = time.time()
    first, usage = None, None
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            for raw in r:
                line = raw.decode().strip()
                if not line.startswith("data: ") or line == "data: [DONE]":
                    continue
                d = json.loads(line[6:])
                usage = d.get("usage") or usage
                for c in d.get("choices", []):
                    delta = c.get("delta") or {}
                    text = delta.get("content") or ""
                    reasoning = delta.get("reasoning_content") or delta.get("reasoning") or ""
                    if (text or reasoning) and first is None:
                        first = time.time()
                    if reasoning:
                        _emit({"reasoning": reasoning})
                    if text:
                        _emit({"delta": text})
    except urllib.error.HTTPError as e:
        try:
            message = json.loads(e.read()).get("error", {}).get("message", str(e))
        except ValueError:
            message = str(e)
        _emit({"error": message})
        return 1
    except (OSError, ValueError) as e:
        _emit({"error": f"the router did not answer: {e}"})
        return 1
    end = time.time()
    _emit({"done": True, "usage": usage, "seconds": round(end - t0, 3),
           "first_token_seconds": round(first - t0, 3) if first else None})
    return 0


def read_request(stream=sys.stdin):
    return json.loads(stream.read())
