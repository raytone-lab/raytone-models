#!/usr/bin/env python3
"""Publish an existing Arch package and a signed releases.json to a static OSS prefix."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core import updates


def describe(package, notes):
    match = re.fullmatch(r"raytone-models-(.+)-1-(aarch64|x86_64)\.pkg\.tar\.zst", package.name)
    if not match:
        raise ValueError("Expected raytone-models-PKGVER-1-ARCH.pkg.tar.zst")
    tag = updates.version_tag(match[1])
    size = package.stat().st_size
    if not 0 < size <= updates.MAX_PACKAGE or len(notes) > 3000:
        raise ValueError("Expected a nonempty package up to 64 MiB and notes up to 3000 characters.")
    with package.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    return {"arch": match[2], "version": tag, "sha256": digest, "size": size, "notes": notes}


def sign(item, key):
    signature = subprocess.run(
        ["ssh-keygen", "-q", "-Y", "sign", "-f", str(key), "-n", updates.SIGN_NAMESPACE, "-"],
        input=updates.manifest_bytes(item), stdout=subprocess.PIPE, check=True).stdout
    return json.dumps({"release": item, "signature": signature.decode("ascii")},
                      ensure_ascii=False, indent=2).encode() + b"\n"


def publish(package, destination, key, notes):
    remote = destination.startswith("oss://")
    if remote:
        if not re.fullmatch(r"oss://[a-z0-9][a-z0-9-]{1,61}[a-z0-9](/[A-Za-z0-9_-]+)*/?", destination):
            raise ValueError("Expected oss://bucket[/prefix]")
        if destination.split("/")[2] == "raytoneos-ota":
            arch = describe(package, notes)["arch"]
            feed = "update-source" if arch == "aarch64" else "update-source.x86_64"
            source = (Path(__file__).resolve().parents[1] / "packaging" / feed).read_text().strip()
            path = source.removeprefix("https://raytoneos-ota.oss-cn-beijing.aliyuncs.com/").removesuffix("/releases.json")
            if destination.rstrip("/") != "oss://raytoneos-ota/" + path:
                raise ValueError("Use the configured application prefix for this architecture.")
    elif "://" in destination:
        raise ValueError("Expected an OSS prefix or a local directory.")
    # Use the same snapshot for hashing and upload, even if the build is replaced.
    folder = None if remote else Path(destination)
    if folder is not None:
        folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        copy = Path(tmp) / package.name
        shutil.copyfile(package, copy)
        item = describe(copy, notes)
        manifest = Path(tmp) / "releases.json"
        manifest.write_bytes(sign(item, key))
        relative = updates.package_path(item)
        # Publish the manifest last so a failed package upload leaves the old release intact.
        if remote:
            prefix = destination.rstrip("/") + "/"
            subprocess.run(["ossutil", "cp", str(copy), prefix + relative, "--force"], check=True)
            subprocess.run(["ossutil", "cp", str(manifest), prefix + "releases.json", "--force",
                            "--cache-control", "no-cache", "--content-type", "application/json"], check=True)
        else:
            target = folder / relative
            target.parent.mkdir(exist_ok=True)
            copy.replace(target)
            manifest.replace(folder / "releases.json")
    return item["version"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path)
    parser.add_argument("destination", help="oss://bucket/prefix or a local staging directory")
    parser.add_argument("--key", type=Path, default=Path.home() / ".config/raytone/update-signing/alpha/id_ed25519")
    parser.add_argument("--notes", default="")
    args = parser.parse_args()
    try:
        print(publish(args.package.resolve(), args.destination, args.key, args.notes), args.destination)
    except (OSError, ValueError, updates.UpdateError, subprocess.CalledProcessError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
