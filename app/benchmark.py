"""Discover's read-only benchmark feed. No queries or Hub credentials leave the device."""
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time


SNAPSHOT = Path(__file__).with_suffix(".json")
CACHE = Path(os.getenv("XDG_CACHE_HOME") or Path.home() / ".cache") / "raytone-models/benchmark-v2.json"
DAY = 86400
FIELDS = ("name", "platform", "hardware", "engine", "spec", "metric", "date", "task")
OPTIONAL = ("context", "ttft", "zh", "en", "concurrency", "throughput", "quant", "method")


def fetch(name):
    # Treat the site's JS as a fixed JSON assignment. Never evaluate it or render HTML.
    url = f"https://benchmark.raytone.com/js/data/{name}.js"
    data = subprocess.run(["curl", "-q", "-fsS", "--max-time", "6", "--max-filesize", "1048576", url],
                          capture_output=True, timeout=8, check=True).stdout.decode()
    _, marker, body = data.partition(f"window.RZ_DATA.{name} = ")
    if not marker:
        raise ValueError("Unknown benchmark feed")
    return json.loads(body.strip().removesuffix(";"))


def validate(rows):
    if not isinstance(rows, list) or not 0 < len(rows) <= 1000:
        raise ValueError("Invalid benchmark list")
    ids = set()
    for row in rows:
        key = row["id"]
        if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,95}", key) or key in ids:
            raise ValueError("Invalid benchmark ID")
        ids.add(key)
        if type(row["devices"]) is not int or not 1 <= row["devices"] <= 64:
            raise ValueError("Invalid device count")
        for field in (*FIELDS, *OPTIONAL):
            if field in OPTIONAL and field not in row:
                continue
            value = row[field]
            if not isinstance(value, str) or len(value) > 128 or not value.isprintable():
                raise ValueError("Invalid benchmark field")
    return rows


def measurements(item):
    # Only accept explicit measurements for this setup. The site also lists
    # other engines and third-party results in free text, which are not comparable.
    extra = {}
    quant = re.search(r"\b(?:NVFP4|MXFP4|MXFP8|BF16|FP(?:8|16|32)|INT[48]|IQ2|Q[48](?:_K_\w+)?|EXL3(?:-EAQv1)?[- ]?[0-9.]*bpw|vq8sh14)\b", item["sub"])
    if quant:
        extra["quant"] = quant[0]
    if item["task"] != "llm":
        return extra
    detail = (item.get("config") or {}).get("detail_html") or ""
    if "不推荐档" in detail:
        extra["method"] = "caution"
    elif "贪心" in item.get("caption", ""):
        extra["method"] = "greedy"
    ttft = (item.get("index") or {}).get("ttft_html") or ""
    if re.fullmatch(r"\d+(?:\.\d+)?ms", ttft):
        extra["ttft"] = ttft[:-2] + " ms"
    context = next((f["v_html"] for f in item.get("facts", []) if f["k"] == "上下文"), "")
    size = re.match(r"^([\d,]+[KM]?)(?:$|[（( 窗])", context)
    if size:
        extra["context"] = size[1].replace(",", "")
    prose = re.search(r"默认采样中文散文 (\d+–\d+) / 英文散文 (\d+–\d+)", detail)
    if prose:
        extra.update(zh=prose[1] + " tok/s", en=prose[2] + " tok/s")
    for section in detail.split("·"):
        if "并发聚合" in section or " agg" in section:
            rates = re.findall(r"\b[Cc](\d+) (\d+(?:\.\d+)?)(?=\s|$)", section)
            if rates:
                count, rate = max(rates, key=lambda pair: int(pair[0]))
                extra.update(concurrency=count, throughput=rate + " tok/s")
    return extra


def snapshot(meta, recipes):
    if meta["schema"] != 1 or not isinstance(recipes, list):
        raise ValueError("Invalid benchmark schema")
    rows = []
    for item in recipes:
        platform = item["hardware"]
        engine = item["engine"]
        headline = item["headline"]
        rows.append(dict(id=item["id"], name=item["name"], platform=platform,
                         hardware=meta["hardware"][platform]["label"], engine=meta["engines"].get(engine, engine),
                         spec=item["sub"], metric=headline["text"] + " " + headline["unit"],
                         date=item["date"] or "", devices=item["sparks"], task=item["task"],
                         **measurements(item)))
    return validate(rows)


def local_platform():
    for path in Path("/proc/driver/nvidia/gpus").glob("*/information"):
        try:
            name = path.read_text().splitlines()[0].upper()
        except (OSError, IndexError):
            continue
        for token, code in (("N1X", "n1x"), ("GB10", "spark"), ("THOR", "thor")):
            if token in name:
                return code
    return ""


def load(path):
    try:
        return validate(json.loads(path.read_bytes()))
    except (OSError, ValueError, TypeError, KeyError):
        return None


def main():
    cached = load(CACHE)
    rows = cached or load(SNAPSHOT)
    gpu = local_platform()

    def emit(items):
        print(json.dumps({"gpu": gpu, "rows": items}, ensure_ascii=False), flush=True)

    if rows:
        emit(rows)
    try:
        if cached and 0 <= time.time() - CACHE.stat().st_mtime < DAY:
            return
        fresh = snapshot(fetch("meta"), fetch("recipes"))
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=CACHE.parent) as tmp:
            path = Path(tmp) / "data"
            path.write_text(json.dumps(fresh, ensure_ascii=False, separators=(",", ":")))
            path.replace(CACHE)
        if fresh != rows:
            emit(fresh)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError):
        pass  # A failed refresh must not interrupt Hub search or discard the last good data.


if __name__ == "__main__":
    main()
