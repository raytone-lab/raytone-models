"""Check the stable GitHub Release and install its exact Arch package."""
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import ssl
import subprocess
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

from . import activity

REPO = "https://api.github.com/repos/raytone-lab/raytone-models"
LATEST = REPO + "/releases/latest"
SOURCE_FILE = Path("/etc/raytone-models/update-source")
INSTALLER = "/usr/lib/raytone-models/raytone-models-update"
UNIT = "raytone-models-router.service"
MAX_PACKAGE = 64 * 1024 * 1024
VERSION = re.compile(r"v0\.1\.(0|[1-9][0-9]{0,8})")


class UpdateError(RuntimeError):
    pass


class HTTPSRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urllib.parse.urlsplit(newurl).scheme != "https":
            raise UpdateError("The release redirected to an insecure address.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def request(url, accept):
    if urllib.parse.urlsplit(url).scheme != "https":
        raise UpdateError("The update source must use HTTPS.")
    req = urllib.request.Request(url, headers={"Accept": accept, "User-Agent": "raytone-models-updater"})
    context = ssl.create_default_context()
    ca = SOURCE_FILE.with_name("update-ca.pem")
    if SOURCE_FILE.exists() and ca.is_file():
        context.load_verify_locations(cafile=ca)
    return urllib.request.build_opener(HTTPSRedirect, urllib.request.HTTPSHandler(context=context)).open(req, timeout=30)


def run(args):
    proc = subprocess.run(args, capture_output=True, text=True)
    if proc.returncode:
        raise UpdateError(proc.stderr.strip() or proc.stdout.strip() or f"{args[0]} exited with {proc.returncode}")
    return proc.stdout.strip()


def installed():
    name, version = run(["/usr/bin/pacman", "-Q", "raytone-models"]).split()
    base, rc, candidate = version.split("-", 1)[0].partition("rc")
    tag = "v" + base
    if (name != "raytone-models" or not VERSION.fullmatch(tag)
            or (rc and not re.fullmatch(r"[1-9][0-9]*", candidate))):
        raise UpdateError("Unrecognized installed Raytone Models version.")
    return f"{tag}-rc.{candidate}" if rc else tag


def release(data, source):
    tag = data["tag_name"]
    if not VERSION.fullmatch(tag) or data["draft"] or data["prerelease"]:
        raise UpdateError("Expected a stable v0.1.x release.")
    filename = f"raytone-models-{tag[1:]}-1-any.pkg.tar.zst"
    assets = [a for a in data["assets"] if a["name"] == filename]
    if len(assets) != 1:
        raise UpdateError(f"Release {tag} is missing its Arch package.")
    asset = assets[0]
    digest = asset.get("digest") or ""
    size = asset["size"]
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest) or type(size) is not int or not 0 < size <= MAX_PACKAGE:
        raise UpdateError("Invalid package checksum or size.")
    url = asset["url"]
    target = urllib.parse.urlsplit(url)
    if target.scheme != "https" or target.netloc != urllib.parse.urlsplit(source).netloc:
        raise UpdateError("Unexpected release asset address.")
    if source == LATEST and not re.fullmatch(re.escape(REPO) + r"/releases/assets/[0-9]+", url):
        raise UpdateError("Unexpected GitHub release asset.")
    return {"version": tag, "filename": filename, "sha256": digest[7:], "size": size,
            "url": url, "notes": str(data.get("body") or "")[:3000]}


def check():
    current = installed()
    try:
        source = SOURCE_FILE.read_text().strip()
    except FileNotFoundError:
        source = LATEST
    try:
        with request(source, "application/vnd.github+json") as response:
            data = response.read(512 * 1024 + 1)
        if len(data) > 512 * 1024:
            raise UpdateError("Release metadata exceeds the size limit.")
        info = release(json.loads(data), source)
    except urllib.error.HTTPError as exc:
        if exc.code == 404 and source == LATEST:
            return {"current": current, "status": "unpublished"}
        raise
    base, rc, _ = current.partition("-rc.")
    newer = (info["version"] == base and bool(rc)
             or int(info["version"].split(".")[-1]) > int(base.split(".")[-1]))
    return {**info, "current": current, "status": "available" if newer else "current"}


def download(info, directory):
    path = directory / info["filename"]
    digest = hashlib.sha256()
    count = 0
    with request(info["url"], "application/octet-stream") as response, path.open("xb") as out:
        while chunk := response.read(65536):
            count += len(chunk)
            if count > info["size"]:
                raise UpdateError("Downloaded package exceeds the advertised size.")
            digest.update(chunk)
            out.write(chunk)
    if count != info["size"] or digest.hexdigest() != info["sha256"]:
        raise UpdateError("Package checksum or size mismatch.")
    return path


def install_package(version):
    """Privileged entry point. Accept only a version, resolve the asset again from system configuration."""
    if not VERSION.fullmatch(version):
        raise UpdateError("Invalid version.")
    info = check()
    if info["status"] != "available" or info["version"] != version:
        raise UpdateError("Release changed or is already installed. Check for updates again.")
    with tempfile.TemporaryDirectory(prefix="raytone-models-", dir="/var/tmp") as directory:
        path = download(info, Path(directory))
        expected = f"raytone-models {version[1:]}-1"
        if run(["/usr/bin/pacman", "-Qp", str(path)]) != expected:
            raise UpdateError("Package name or version does not match the release.")
        run(["/usr/bin/pacman", "-U", "--noconfirm", "--needed", str(path)])
    if installed() != version:
        raise UpdateError("Installed version does not match the release.")


def authorize(version, desktop):
    if desktop:
        # foot returns the child exit status. sudo reads its password directly from
        # the terminal. Keep diagnostics for the dialog even after the terminal closes.
        with tempfile.TemporaryDirectory(prefix="raytone-update-") as directory:
            error = Path(directory) / "error"
            script = 'exec /usr/bin/sudo -- "$1" "$2" 2>"$3"'
            try:
                run(["/usr/bin/foot", "--app-id=org.raytone.models.update", "--title=Raytone Models Update",
                     "--", "/bin/sh", "-c", script, "update", INSTALLER, version, str(error)])
            except UpdateError as exc:
                detail = error.read_text().strip() if error.is_file() else ""
                raise UpdateError(detail or str(exc)) from None
        return
    elevation = os.environ.get("RAYTONE_MODELS_ELEVATE", "sudo" if os.isatty(0) else "pkexec")
    if elevation not in ("pkexec", "sudo"):
        raise UpdateError("Unsupported authorization method.")
    run(["/usr/bin/" + elevation, INSTALLER, version])


def apply(version, desktop=False):
    if not VERSION.fullmatch(version):
        raise UpdateError("Select a v0.1.x release.")
    with activity.acquire(update=True):
        active = subprocess.run(["systemctl", "--user", "is-active", UNIT], capture_output=True, text=True)
        if active.stdout.strip() not in {"active", "inactive", "failed"}:
            raise UpdateError("Cannot determine whether the model router is running.")
        authorize(version, desktop)
        # try-restart preserves an inactive router.
        run(["systemctl", "--user", "daemon-reload"])
        run(["systemctl", "--user", "try-restart", UNIT])
        if active.stdout.strip() == "active":
            for _ in range(15):
                try:
                    with urllib.request.urlopen("http://127.0.0.1:8090/v1/models", timeout=2) as response:
                        if isinstance(json.load(response).get("data"), list):
                            break
                except (OSError, ValueError):
                    pass
                time.sleep(0.3)
            else:
                raise UpdateError(f"{version} installed, but the model router did not pass its health check.")
        return {"status": "installed", "current": installed()}


ERRORS = (UpdateError, activity.BusyError, http.client.HTTPException, OSError, ValueError, KeyError, TypeError)
