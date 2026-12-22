"""Import a verified ModelScope subset into a Raytone HF cache without overwriting a repo."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import tempfile


def stage(repo, record, source, dest):
    root = dest / ("models--" + repo.replace("/", "--"))
    revision = record["revision"]
    for subdir in ("blobs", "trees", "refs"):
        (root / subdir).mkdir(parents=True)
    for name, meta in record["files"].items():
        blob = root / "blobs" / meta["sha256"]
        digest = hashlib.sha256()
        with (source / repo / name).open("rb") as src, blob.open("xb") as out:
            while chunk := src.read(1024 * 1024):
                digest.update(chunk)
                out.write(chunk)
        if blob.stat().st_size != meta["size"] or digest.hexdigest() != blob.name:
            raise ValueError(f"{repo}/{name}: size or SHA-256 mismatch")
        link = root / "snapshots" / revision / name
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(os.path.relpath(blob, link.parent))
    (root / "refs/main").write_text(revision)
    (root / "trees" / f"{revision}.json").write_text(json.dumps({"files": record["files"]}))
    return root


def install(models, source, home):
    hub = home / "hub"
    with tempfile.TemporaryDirectory(dir=hub) as tmp:
        roots = []
        for repo, record in models.items():
            if os.path.lexists(hub / ("models--" + repo.replace("/", "--"))):
                raise FileExistsError(repo)
            roots.append(stage(repo, record, source, Path(tmp)))
        for root in roots:
            root.rename(hub / root.name)
            print(f"Imported {root.name}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="directory containing ORG/REPO/file")
    parser.add_argument("home", type=Path, help="HF_HOME containing hub/")
    args = parser.parse_args()
    install(json.loads(Path(__file__).with_name("models.json").read_text()), args.source, args.home)
