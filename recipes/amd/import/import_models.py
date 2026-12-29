"""Import the AMD gfx1151 delivery's S2/S4 weight snapshots into a Raytone HF cache.

The two models do not map one-to-one onto a single upstream repository, so the delivery ships
this manifest (models.json: fixed revisions, full SHA-256 and size per file) and this importer,
like engines/scene-cpu/import_models.py does for the CPU models:

* Qwen4-35B-A3B (unsloth/Qwen4-35B-A3B-GGUF, UD-Q4_K_M, two split GGUF shards).  The recipe
  includes the shards at their Hub paths UD-Q4_K_M/<name>, while the GPU permit binds one
  root-level model file name (no directory); the record's `aliases` lay out both shards again at
  the snapshot root, next to each other, so llama.cpp finds the second shard beside the first.
* pi-H3 / MiniMax-H3: the four Comfy-Org/MiniMax-H3 files (diffusion model, text encoder, video
  and audio VAE) plus the two pi-H3 2/4-step distilled LoRAs from Kijai/MiniMax-H3_comfy (their
  `source` names that repository, revision and path).  All six land in one snapshot of
  Comfy-Org/MiniMax-H3, the LoRAs flat under loras/ where ComfyUI addresses them by file name.

Usage (as the model-store owner, from this directory):
    python3 import_models.py SOURCE /var/lib/raytone-models/hf

SOURCE holds the ModelScope downloads under ORG/REPO/PATH (for a file whose `source` names
another repository: SOURCE/<source.repo>/<source.path>; otherwise SOURCE/<repo>/<path>).  Every
file is checked for byte count and SHA-256 before any snapshot is published; existing
repositories are never replaced."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile

SHA_RE = re.compile(r"[0-9a-f]{64}")
REVISION_RE = re.compile(r"[0-9a-f]{40}")


def _check_rel(rel):
    parts = rel.split("/")
    if not rel or rel.startswith("/") or any(p in ("", ".", "..") for p in parts):
        raise ValueError(f"bad snapshot path: {rel!r}")
    return rel


def check_record(repo, record):
    """Raise ValueError unless the manifest record is complete and well formed."""
    if not isinstance(record.get("revision"), str) or not REVISION_RE.fullmatch(record["revision"]):
        raise ValueError(f"{repo}: revision must be 40 hex")
    files = record.get("files")
    if not isinstance(files, dict) or not files:
        raise ValueError(f"{repo}: no files")
    for name, meta in files.items():
        _check_rel(name)
        if not isinstance(meta.get("sha256"), str) or not SHA_RE.fullmatch(meta["sha256"]):
            raise ValueError(f"{repo}/{name}: sha256 must be 64 hex")
        if not isinstance(meta.get("size"), int) or isinstance(meta["size"], bool) or meta["size"] <= 0:
            raise ValueError(f"{repo}/{name}: size must be a positive integer")
        origin = meta.get("source")
        if origin is not None:
            if not isinstance(origin, dict) or set(origin) - {"repo", "revision", "path"} or not origin.get("repo"):
                raise ValueError(f"{repo}/{name}: source must name repo, revision, path")
            _check_rel(origin.get("path", name))
            if "revision" in origin and (not isinstance(origin["revision"], str)
                                         or not REVISION_RE.fullmatch(origin["revision"])):
                raise ValueError(f"{repo}/{name}: source revision must be 40 hex")
    for alias, target in (record.get("aliases") or {}).items():
        _check_rel(alias)
        if target not in files:
            raise ValueError(f"{repo}: alias {alias} names {target}, not a file of the record")
        if alias in files:
            raise ValueError(f"{repo}: alias {alias} collides with a file of the record")


def stage(repo, record, source, dest):
    """Lay out one snapshot under dest (a temporary directory) and return its repository root."""
    check_record(repo, record)
    source = Path(source)
    root = Path(dest) / ("models--" + repo.replace("/", "--"))
    revision = record["revision"]
    for subdir in ("blobs", "trees", "refs"):
        (root / subdir).mkdir(parents=True)
    snap = root / "snapshots" / revision
    for name, meta in record["files"].items():
        origin = meta.get("source") or {}
        src_repo = origin.get("repo", repo)
        src_path = origin.get("path", name)
        blob = root / "blobs" / meta["sha256"]
        digest = hashlib.sha256()
        with (source / src_repo / src_path).open("rb") as src, blob.open("xb") as out:
            while chunk := src.read(1024 * 1024):
                digest.update(chunk)
                out.write(chunk)
        if blob.stat().st_size != meta["size"] or digest.hexdigest() != blob.name:
            raise ValueError(f"{repo}/{name}: size or SHA-256 mismatch against {src_repo}/{src_path}")
        link = snap / name
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(os.path.relpath(blob, link.parent))
    for alias, target in (record.get("aliases") or {}).items():
        blob = root / "blobs" / record["files"][target]["sha256"]
        link = snap / alias
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(os.path.relpath(blob, link.parent))
    (root / "refs" / "main").write_text(revision)
    (root / "trees" / f"{revision}.json").write_text(
        json.dumps({"files": {name: {"size": meta["size"]} for name, meta in record["files"].items()}}))
    return root


def install(models, source, home):
    """Stage every record into a temporary directory under home/hub and publish them together."""
    hub = Path(home) / "hub"
    hub.mkdir(parents=True, exist_ok=True)
    for repo, record in models.items():
        check_record(repo, record)
        if os.path.lexists(hub / ("models--" + repo.replace("/", "--"))):
            raise FileExistsError(repo)
    with tempfile.TemporaryDirectory(dir=hub) as tmp:
        roots = [stage(repo, record, source, tmp) for repo, record in models.items()]
        for root in roots:
            root.rename(hub / root.name)
            print(f"Imported {root.name}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="directory containing ORG/REPO/file")
    parser.add_argument("home", type=Path, help="HF_HOME containing hub/")
    args = parser.parse_args()
    install(json.loads(Path(__file__).with_name("models.json").read_text()), args.source, args.home)
