"""Select a signed static release or GitHub Release and install its exact Arch package."""
import hashlib
import http.client
import json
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
from .build_arch import PACKAGE_ARCH

REPO = "https://api.github.com/repos/raytone-lab/raytone-models"
RELEASES = REPO + "/releases"
PAGE_SIZE = 20
SOURCE_FILE = Path("/etc/raytone-models/update-source")
INSTALLER = "/usr/lib/raytone-models/raytone-models-update"
UNIT = "raytone-models-router.service"
MAX_PACKAGE = 64 * 1024 * 1024
NUMBER = r"(?:0|[1-9][0-9]{0,8})"
BASE = rf"{NUMBER}\.{NUMBER}\.{NUMBER}"
VERSION = re.compile(rf"v({BASE})(?:-(alpha|beta|rc)(?:\.([1-9][0-9]{{0,8}}))?)?")
PACKAGE_VERSION = re.compile(rf"({BASE})(?:(alpha|beta|rc)([1-9][0-9]{{0,8}})?)?")
STAGES = {"alpha": 0, "beta": 1, "rc": 2, None: 3}


class UpdateError(RuntimeError):
    pass


class HTTPSRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urllib.parse.urlsplit(newurl).scheme != "https":
            raise UpdateError("The release redirected to an insecure address.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class DirectHTTPS(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise UpdateError("Static updates must use direct HTTPS URLs.")


def _http_error(exc, *, manifest):
    # Never forward the response body or a download URL to the desktop.
    if exc.code == 403:
        if exc.headers.get("x-oss-ec") == "0003-00000801":
            return "The OSS update account is disabled (403 UserDisable). Contact the update administrator."
        if manifest:
            return "Access to the update manifest was denied (403). Check read permissions."
        return "Access to the update package was denied (403). Check read permissions."
    if exc.code == 404:
        if manifest:
            return "Update manifest not found (404). Check the update source."
        return "Update package not found (404). Check for updates again."
    if exc.code == 429 or 500 <= exc.code < 600:
        return "The update service is temporarily unavailable. Try again later."
    return f"Update request failed (HTTP {exc.code})."


def request(url, accept, *, direct=False):
    if urllib.parse.urlsplit(url).scheme != "https":
        raise UpdateError("The update source must use HTTPS.")
    req = urllib.request.Request(url, headers={"Accept": accept, "User-Agent": "raytone-models-updater"})
    context = ssl.create_default_context()
    ca = SOURCE_FILE.with_name("update-ca.pem")
    if SOURCE_FILE.exists() and ca.is_file():
        context.load_verify_locations(cafile=ca)
    redirect = DirectHTTPS if direct else HTTPSRedirect
    opener = urllib.request.build_opener(redirect, urllib.request.HTTPSHandler(context=context))
    try:
        return opener.open(req, timeout=30)
    except urllib.error.HTTPError as exc:
        if not direct:
            raise
        with exc:
            message = _http_error(exc, manifest=accept == "application/json")
        raise UpdateError(message) from None
    except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
        if not direct:
            raise
        if isinstance(getattr(exc, "reason", None), ssl.SSLCertVerificationError):
            raise UpdateError("Cannot verify the update server certificate. Check the system clock and trusted CA.") from None
        raise UpdateError("Cannot reach the update service. Check your network and try again.") from None


def run(args, *, input_text=None):
    proc = subprocess.run(args, input=input_text, capture_output=True, text=True)
    if proc.returncode:
        raise UpdateError(proc.stderr.strip() or proc.stdout.strip() or f"{args[0]} exited with {proc.returncode}")
    return proc.stdout.strip()


def installed():
    name, version = run(["/usr/bin/pacman", "-Q", "raytone-models"]).split()
    if name != "raytone-models":
        raise UpdateError("Unrecognized installed package.")
    return version_tag(version.split("-", 1)[0])


def version_tag(pkgver):
    match = PACKAGE_VERSION.fullmatch(pkgver)
    if not match:
        raise UpdateError("Unrecognized Raytone Models version.")
    base, stage, number = match.groups()
    return "v" + base + (f"-{stage}" if stage else "") + (f".{number}" if number else "")


def package_version(tag):
    return tag[1:].replace("-", "").replace("alpha.", "alpha").replace("beta.", "beta").replace("rc.", "rc")


def version_key(tag):
    base, stage, number = VERSION.fullmatch(tag).groups()
    return tuple(map(int, base.split("."))), STAGES[stage], int(number or 0)


def package_name(tag, arch=None):
    arch = arch or PACKAGE_ARCH
    return f"raytone-models-{package_version(tag)}-1-{arch}.pkg.tar.zst"


def release(data, source):
    tag = data["tag_name"]
    if not VERSION.fullmatch(tag) or data["draft"]:
        raise UpdateError("Expected a published release version.")
    filename = package_name(tag, "any")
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
    if source == RELEASES and not re.fullmatch(re.escape(REPO) + r"/releases/assets/[0-9]+", url):
        raise UpdateError("Unexpected GitHub release asset.")
    return {"version": tag, "filename": filename, "sha256": digest[7:], "size": size,
            "url": url, "notes": str(data.get("body") or "")[:3000]}


def release_items(source):
    page = 1
    while True:
        url = f"{source}?per_page={PAGE_SIZE}&page={page}" if source == RELEASES else source
        with request(url, "application/vnd.github+json") as response:
            raw = response.read(4 * 1024 * 1024 + 1)
        if len(raw) > 4 * 1024 * 1024:
            raise UpdateError("Release metadata exceeds the size limit.")
        data = json.loads(raw)
        # Also accept the single-release JSON used by existing local test feeds.
        items = data if isinstance(data, list) else [data]
        yield from items
        if source != RELEASES or len(items) < PAGE_SIZE:
            return
        page += 1


SIGN_NAMESPACE = "raytone-models-update"
SIGNER = "updates@raytone.ai"
MAX_MANIFEST = 64 * 1024


def manifest_bytes(item):
    return json.dumps(item, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def package_path(item):
    return f"{item['sha256']}/{package_name(item['version'], item['arch'])}"


def signed_release(source):
    """One atomic JSON object. Trust only the local update key, never keys or URLs in the feed."""
    url = urllib.parse.urlsplit(source)
    if (url.scheme != "https" or not url.hostname or url.username is not None
            or url.query or url.fragment or not url.path.endswith("/releases.json")):
        raise UpdateError("Expected a direct HTTPS URL ending in /releases.json.")
    signers = SOURCE_FILE.with_name("update-signers")
    if not signers.is_file():
        raise UpdateError("Missing trusted update-signers file.")
    with request(source, "application/json", direct=True) as response:
        raw = response.read(MAX_MANIFEST + 1)
    if len(raw) > MAX_MANIFEST:
        raise UpdateError("Update manifest exceeds the size limit.")
    try:
        data = json.loads(raw)
    except ValueError:
        raise UpdateError("Expected a signed update manifest.") from None
    if (not isinstance(data, dict) or not isinstance(data.get("release"), dict)
            or not isinstance(data.get("signature"), str)):
        raise UpdateError("Expected a signed update manifest.")
    item = data["release"]
    with tempfile.TemporaryDirectory(prefix="raytone-signature-") as tmp:
        signature = Path(tmp) / "release.sig"
        signature.write_bytes(data["signature"].encode("ascii"))
        result = subprocess.run(
            ["/usr/bin/ssh-keygen", "-Y", "verify", "-f", str(signers), "-I", SIGNER,
             "-n", SIGN_NAMESPACE, "-s", str(signature)],
            input=manifest_bytes(item), capture_output=True)
    if result.returncode:
        raise UpdateError("Invalid update manifest signature.")
    tag, digest, size = item.get("version"), item.get("sha256"), item.get("size")
    if item.get("arch") != PACKAGE_ARCH:
        raise UpdateError("Unexpected release architecture.")
    notes = item.get("notes", "")
    if (not isinstance(tag, str) or not VERSION.fullmatch(tag)
            or not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest)
            or type(size) is not int or not 0 < size <= MAX_PACKAGE or not isinstance(notes, str)):
        raise UpdateError("Invalid signed package metadata.")
    return {"version": tag, "filename": package_name(tag), "sha256": digest, "size": size,
            "url": urllib.parse.urljoin(source, package_path(item)), "notes": notes[:3000],
            "direct": True}


def check(automatic=False, *, require_signed=False):
    current = installed()
    try:
        source = SOURCE_FILE.read_text().strip()
    except FileNotFoundError:
        source = RELEASES
    if source == RELEASES and (require_signed or SOURCE_FILE.with_name("update-signers").exists()):
        raise UpdateError("A signed update source is required.")
    if source != RELEASES:
        info = signed_release(source)
        if automatic and VERSION.fullmatch(info["version"])[2] == "alpha":
            return {"current": current, "status": "unpublished"}
    else:
        info = github_release(automatic)
        if info is None:
            return {"current": current, "status": "unpublished"}
    newer = version_key(info["version"]) > version_key(current)
    return {**info, "current": current, "status": "available" if newer else "current"}


def github_release(automatic):
    best = None
    for item in release_items(RELEASES):
        tag = item["tag_name"]
        match = VERSION.fullmatch(tag)
        if not match or item["draft"]:
            continue
        stage = match[2]
        # The older v0.1.1 preview has a stable-looking tag but predates rc.1.
        if (stage is None and item["prerelease"]) or (automatic and stage == "alpha"):
            continue
        if best is None or version_key(tag) > version_key(best["tag_name"]):
            best = item
    return release(best, RELEASES) if best is not None else None


def download(info, directory, progress=None):
    path = directory / info["filename"]
    digest = hashlib.sha256()
    count = 0
    percent = 0
    if progress:
        progress(0)
    with (request(info["url"], "application/octet-stream", direct=info.get("direct", False)) as response,
          path.open("xb") as out):
        while chunk := response.read(65536):
            count += len(chunk)
            if count > info["size"]:
                raise UpdateError("Downloaded package exceeds the advertised size.")
            digest.update(chunk)
            out.write(chunk)
            if progress:
                current = min(99, count * 100 // info["size"])
                if current != percent:
                    percent = current
                    progress(percent)
    if count != info["size"] or digest.hexdigest() != info["sha256"]:
        raise UpdateError("Package checksum or size mismatch.")
    if progress:
        progress(100)
    return path


def validate_package(info, path):
    expected = f"raytone-models {package_version(info['version'])}-1"
    if run(["/usr/bin/pacman", "-Qp", str(path)]) != expected:
        raise UpdateError("Package name or version does not match the release.")
    if info.get("direct"):
        with subprocess.Popen(["/usr/bin/bsdtar", "-xOf", str(path), ".PKGINFO"],
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:
            metadata = proc.stdout.read(65537)
            proc.stdout.close()
        arches = [row for row in metadata.splitlines() if row.startswith(b"arch = ")]
        if proc.returncode or len(metadata) > 65536 or arches != [f"arch = {PACKAGE_ARCH}".encode("ascii")]:
            raise UpdateError("Package architecture does not match this release.")


def verify():
    """Check the signed feed and its package without installing or restarting anything."""
    info = check(require_signed=True)
    with tempfile.TemporaryDirectory(prefix="raytone-verify-") as directory:
        path = download(info, Path(directory))
        validate_package(info, path)
    return {**info, "verified": True}


def install_package(version=None, *, automatic=False, progress=None):
    """Privileged entry point. Accept only a version, resolve the asset again from system configuration."""
    if not automatic and not VERSION.fullmatch(version or ""):
        raise UpdateError("Invalid version.")
    info = check(automatic=True) if automatic else check(require_signed=True)
    if info["status"] != "available" or (not automatic and info["version"] != version):
        raise UpdateError("Release changed or is already installed. Check for updates again.")
    version = info["version"]
    with tempfile.TemporaryDirectory(prefix="raytone-models-", dir="/var/tmp") as directory:
        path = download(info, Path(directory), progress)
        validate_package(info, path)
        if int(run(["/usr/bin/vercmp", package_version(version), package_version(installed())])) <= 0:
            raise UpdateError("The package is already installed or superseded.")
        run(["/usr/bin/pacman", "-U", "--noconfirm", "--needed", str(path)])
    if installed() != version:
        raise UpdateError("Installed version does not match the release.")


def apply(version, desktop=False, automatic=False):
    if not VERSION.fullmatch(version):
        raise UpdateError("Select a release version.")
    if automatic and VERSION.fullmatch(version)[2] == "alpha":
        raise UpdateError("Alpha releases require manual installation.")
    with activity.acquire(update=True):
        active = subprocess.run(["systemctl", "--user", "is-active", UNIT], capture_output=True, text=True)
        if active.stdout.strip() not in {"active", "inactive", "failed"}:
            raise UpdateError("Cannot determine whether the model router is running.")
        # Keep both sudoers commands fixed. A manual request can only pin the signed version.
        mode = "--automatic" if automatic else "--manual"
        run(["/usr/bin/sudo", "-n", "--", INSTALLER, mode],
            input_text=None if automatic else version + "\n")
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


ERRORS = (UpdateError, activity.BusyError, http.client.HTTPException, OSError, ValueError, KeyError, TypeError, RecursionError)
