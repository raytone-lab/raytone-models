"""Local scene presets are lists of signed single-model recipe IDs, never launch arguments."""
import json
import time
from pathlib import Path

from . import delivery, engines, recipes

# These combinations target the local kit. Show the installed names and budgets
# before launching. The preview's synthetic engines and memory figures stay in tests.
_STOCK = {
    "all": ("All-round", "#348cf5", ("qwen35-4b", "z-image-turbo", "funasr-zh-stack", "qwen3-tts")),
    "daily": ("Daily driver", "#19b79f", ("qwen4-35b-a3b",)),
    "code": ("Coding", "#9474ee", ("qwen38-27b-coder",)),
    "media": ("Multimedia creation", "#f17b60", ("z-image-turbo", "ace-step1-5", "pi-h3")),
    "kb": ("Knowledge base", "#54b6d8", ("qwen38-27b-nvfp4", "embeddinggemma-2")),
}


def profiles(standard):
    if not standard:
        return _STOCK
    return {key: (title, tint, delivery.SCENES[key]) for key, (title, tint, _) in _STOCK.items()}


PROFILES = profiles(delivery.DIRECTORY.is_dir())


def catalog(signed, rows):
    by_id = {r.id: r for r in signed}
    states = {row["id"]: row for row in rows}
    result = []
    for key, (title, tint, ids) in PROFILES.items():
        parts, missing = [], []
        for rid in ids:
            r = by_id.get(rid)
            if not r or len(r.components) != 1 or r.memory_gib <= 0:
                missing.append(rid)
                continue
            c = r.components[0]
            if states[rid]["state"] != "ready":
                missing.append(rid)
            parts.append([c.served_name, c.role, c.engine, r.memory_gib])
        result.append(dict(id=key, title=title, tint=tint, parts=parts, missing=missing,
                           registered=not missing and all(states[i]["running"] for i in ids)))
    return result


def plan(key, signed, env):
    """Resolve the entire group and check its memory budget before starting anything."""
    used, specs, required = set(), [], 0
    for rid in PROFILES[key][2]:
        r = signed.get(rid)
        if not r or len(r.components) != 1 or r.memory_gib <= 0:
            raise SystemExit(f"Unavailable scene recipe: {rid}")
        required += r.memory_gib
        spec, = recipes.specs(r, env.hf_home, used_ports=used, images=env.engines)
        used.add(spec.port)
        specs.append(spec)
    if len({s.id for s in specs}) != len(specs):
        raise SystemExit("Scene contains conflicting instance names")
    available = env.meminfo()["available"] / (1 << 30)
    if required > available:
        raise SystemExit(f"Scene requires {required} GiB, only {available:.1f} GiB available")
    return specs


def _same_entry(env, spec):
    try:
        return json.loads((Path(env.registry) / (spec.id + ".json")).read_text()) == json.loads(spec.to_json())
    except (ValueError, OSError):
        return False


def start(specs, env, timeout=1200):
    """Never replace another instance. On failure undo only our exact registrations."""
    started = []
    try:
        for s in specs:
            if (Path(env.registry) / (s.id + ".json")).exists():
                raise SystemExit(f"Already registered: {s.id}")
            env.helper(["start"], stdin=s.to_json())
            started.append(s)
            deadline = time.monotonic() + timeout
            while True:
                if not _same_entry(env, s):
                    raise SystemExit(f"Registration changed: {s.id}")
                if env.probe(f"http://127.0.0.1:{s.port}{engines.health_path(s.engine)}"):
                    break
                if time.monotonic() >= deadline:
                    raise SystemExit(f"Not ready: {s.id}")
                time.sleep(2)
    except (Exception, SystemExit, KeyboardInterrupt) as error:
        remaining = []
        for s in reversed(started):
            if _same_entry(env, s):
                try:
                    env.helper(["stop", s.id])
                except (OSError, SystemExit):
                    remaining.append(s.id)
        if remaining:
            raise SystemExit(f"{error}. Check Running: {', '.join(remaining)}") from error
        raise
