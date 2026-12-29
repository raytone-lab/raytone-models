import hashlib
import io
import json
from pathlib import Path
import ssl
import subprocess
import tempfile
import unittest
import urllib.error
from unittest.mock import patch

from core import updates
from scripts import publish_oss


class StaticUpdates(unittest.TestCase):
    url = "https://updates.example.org/apps/models/releases.json"

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.key = self.root / "key"
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(self.key)], check=True)
        self.signers = self.root / "update-signers"
        self.signers.write_text("updates@raytone.ai " + self.key.with_suffix(".pub").read_text())
        self.source = self.root / "update-source"
        self.source.write_text(self.url + "\n")
        self.enterContext(patch.object(updates, "SOURCE_FILE", self.source))
        self.enterContext(patch.object(updates, "run", return_value="raytone-models 0.1.1-1.2"))
        self.package = self.root / "raytone-models-0.2.0-1-aarch64.pkg.tar.zst"
        self.package.write_bytes(b"test")
        self.item = publish_oss.describe(self.package, "升级监控")

    def check(self, raw, automatic=False):
        with patch.object(updates, "request", return_value=io.BytesIO(raw)) as get:
            result = updates.check(automatic=automatic)
            get.assert_called_once_with(self.url, "application/json", direct=True)
            return result

    def test_oss_account_error_does_not_fall_back_or_leak_server_details(self):
        for auto in (True, False):
            body = io.BytesIO(b"private response")
            error = urllib.error.HTTPError(self.url, 403, "Forbidden", {"x-oss-ec": "0003-00000801"}, body)
            with patch("urllib.request.OpenerDirector.open", side_effect=error) as opened, \
                 self.assertRaisesRegex(updates.UpdateError, "403 UserDisable") as caught:
                updates.check(automatic=auto)
            opened.assert_called_once()
            self.assertTrue(body.closed)
            self.assertNotIn("private", str(caught.exception))
            self.assertNotIn(self.url, str(caught.exception))

    def test_manifest_and_package_errors_are_distinct(self):
        for code, pattern in [(403, "denied"), (404, "not found")]:
            with self.subTest(code=code), patch("urllib.request.OpenerDirector.open") as opened:
                opened.side_effect = urllib.error.HTTPError(self.url, code, "", {}, io.BytesIO())
                with self.assertRaisesRegex(updates.UpdateError, f"manifest.*{pattern}"):
                    updates.check()
                info = self.check(publish_oss.sign(self.item, self.key))
                opened.side_effect = urllib.error.HTTPError(info["url"], code, "", {}, io.BytesIO())
                with self.assertRaisesRegex(updates.UpdateError, f"package.*{pattern}"):
                    updates.download(info, self.root / "out")

    def test_network_certificate_and_temporary_failures(self):
        for exc, message in [(urllib.error.URLError("offline"), "network"),
                             (urllib.error.URLError(ssl.SSLCertVerificationError()), "certificate"),
                             (TimeoutError(), "network"),
                             (urllib.error.HTTPError(self.url, 503, "", {}, io.BytesIO()), "temporarily")]:
            with self.subTest(exc=exc), patch("urllib.request.OpenerDirector.open", side_effect=exc), \
                 self.assertRaisesRegex(updates.UpdateError, message):
                updates.check()

    def test_signed_source_and_package(self):
        folder = self.root / "out"
        publish_oss.publish(self.package, str(folder), self.key, "升级监控")
        raw = (folder / "releases.json").read_bytes()
        digest = hashlib.sha256(b"test").hexdigest()
        path = folder / digest / self.package.name
        self.assertEqual(path.read_bytes(), b"test")
        for auto in (True, False):
            info = self.check(raw, auto)
            self.assertEqual(info["current"], "v0.1.1")
            self.assertEqual(info["status"], "available")
            self.assertEqual(info["notes"], "升级监控")
            self.assertEqual(info["url"], f"https://updates.example.org/apps/models/{digest}/{path.name}")
        with patch.object(updates, "request", return_value=io.BytesIO(b"fake")) as get, \
             self.assertRaisesRegex(updates.UpdateError, "checksum"):
            updates.download(info, folder)
        get.assert_called_once_with(info["url"], "application/octet-stream", direct=True)

    def test_verify_downloads_and_checks_even_an_older_signed_package_without_installing(self):
        raw = publish_oss.sign(self.item, self.key)
        with patch.object(updates, "request", side_effect=[io.BytesIO(raw), io.BytesIO(b"test")]), \
             patch.object(updates, "run", return_value="raytone-models 0.3.0-1") as run, \
             patch.object(updates, "validate_package") as validate:
            result = updates.verify()
        self.assertEqual(result["status"], "current")
        self.assertTrue(result["verified"])
        run.assert_called_once_with(["/usr/bin/pacman", "-Q", "raytone-models"])
        validate.assert_called_once()
        self.assertFalse(validate.call_args.args[1].exists())

    def test_verify_rejects_corrupt_package_and_unsigned_fallback(self):
        raw = publish_oss.sign(self.item, self.key)
        with patch.object(updates, "request", side_effect=[io.BytesIO(raw), io.BytesIO(b"fake")]), \
             self.assertRaisesRegex(updates.UpdateError, "checksum"):
            updates.verify()
        self.source.unlink()
        self.signers.unlink()
        with patch.object(updates, "request") as get, self.assertRaisesRegex(updates.UpdateError, "signed"):
            updates.verify()
        get.assert_not_called()

    def test_x86_package_and_feed_are_isolated(self):
        package = self.package.with_name("raytone-models-0.2.0rc3-1-x86_64.pkg.tar.zst")
        package.write_bytes(b"test")
        item = publish_oss.describe(package, "test")
        self.assertEqual(item["arch"], "x86_64")
        with self.assertRaisesRegex(ValueError, "prefix"):
            publish_oss.publish(package, "oss://raytoneos-ota/alpha", self.key, "")
        raw = publish_oss.sign(item, self.key)
        with self.assertRaisesRegex(updates.UpdateError, "architecture"):
            self.check(raw)
        with patch.object(updates, "PACKAGE_ARCH", "x86_64"):
            info = self.check(raw)
            self.assertEqual(info["filename"], package.name)
            self.assertTrue(info["url"].endswith("/" + package.name))
            with self.assertRaisesRegex(updates.UpdateError, "architecture"):
                self.check(publish_oss.sign(self.item, self.key))

    def test_beta5_client_package_layout(self):
        package = self.package.with_name("raytone-models-0.2.0beta5-1-aarch64.pkg.tar.zst")
        self.package.rename(package)
        item = publish_oss.describe(package, "test")
        self.assertEqual(item["arch"], "aarch64")
        self.assertEqual(item["version"], "v0.2.0-beta.5")
        info = self.check(publish_oss.sign(item, self.key))
        self.assertEqual(info["filename"], package.name)
        self.assertTrue(info["url"].endswith(f"/{item['sha256']}/{package.name}"))
        with self.assertRaises(ValueError):
            publish_oss.describe(package.with_name(package.name.replace("aarch64", "any")), "")

    def test_signature_required_at_install_even_after_successful_check(self):
        raw = publish_oss.sign(self.item, self.key)
        self.assertEqual(self.check(raw)["status"], "available")
        modified = json.loads(raw)
        modified["release"]["sha256"] = "a" * 64
        with patch.object(updates, "request", return_value=io.BytesIO(json.dumps(modified).encode())), \
             patch.object(updates, "download") as download, self.assertRaisesRegex(updates.UpdateError, "signature"):
            updates.install_package(automatic=True)
        download.assert_not_called()
        self.signers.write_text("")
        with self.assertRaisesRegex(updates.UpdateError, "signature"):
            self.check(raw)

    def test_refuses_unsigned_invalid_and_oversized_manifests(self):
        for raw in (b'<html>error</html>', b'{}', b'[]', b'{"tag_name":"v0.2.0"}', b"x" * (updates.MAX_MANIFEST + 1)):
            with self.assertRaises(updates.UpdateError):
                self.check(raw)
        for bad in ({"arch": "any"}, {"arch": "x86_64"}, {"version": None}, {"sha256": None},
                    {"size": True}, {"size": updates.MAX_PACKAGE + 1}, {"version": "v01.2.3"},
                    {"version": "v0.2.0/../file"}, {"sha256": "wrong"}):
            with self.subTest(bad=bad), self.assertRaises(updates.UpdateError):
                self.check(publish_oss.sign({**self.item, **bad}, self.key))

    def test_no_unsigned_fallback_or_redirect(self):
        with patch.object(updates, "request") as get:
            self.source.unlink()
            with self.assertRaises(updates.UpdateError):
                updates.check()
            for url in ("http://public.example/releases.json", self.url + "?x=1", "https://u@host/releases.json"):
                self.source.write_text(url)
                with self.assertRaises(updates.UpdateError):
                    updates.check()
            self.source.write_text(self.url)
            self.signers.unlink()
            with self.assertRaises(updates.UpdateError):
                updates.check()
            get.assert_not_called()
        with self.assertRaises(updates.UpdateError):
            updates.DirectHTTPS().redirect_request(None, None, 302, "", {}, "https://other.example")

    def test_static_prerelease_policy_and_downgrade(self):
        self.item["version"] = "v0.2.0-alpha.1"
        raw = publish_oss.sign(self.item, self.key)
        self.assertEqual(self.check(raw, True)["status"], "unpublished")
        self.assertEqual(self.check(raw)["status"], "available")
        for version in ("v0.1.1", "v0.1.0"):
            self.item["version"] = version
            self.assertEqual(self.check(publish_oss.sign(self.item, self.key), True)["status"], "current")

    def test_manual_alpha_must_match_signed_selection(self):
        self.item["version"] = "v0.2.0-alpha.4"
        raw = publish_oss.sign(self.item, self.key)
        with patch.object(updates, "request", side_effect=lambda *a, **kw: io.BytesIO(raw)), \
             patch.object(updates, "download", side_effect=updates.UpdateError("download started")) as download:
            with self.assertRaisesRegex(updates.UpdateError, "Release changed"):
                updates.install_package("v0.2.0-alpha.3")
            download.assert_not_called()
            with self.assertRaisesRegex(updates.UpdateError, "download started"):
                updates.install_package(self.item["version"])
            download.assert_called_once()

    def test_release_order_and_round_trip(self):
        ordered = ["v0.1.99", "v0.2.0-beta.2", "v0.2.0-rc.10", "v0.2.0", "v0.10.0", "v1.0.0"]
        self.assertEqual(sorted(reversed(ordered), key=updates.version_key), ordered)
        for tag in ordered:
            self.assertEqual(updates.version_tag(updates.package_version(tag)), tag)

    def test_upload_order_and_failure(self):
        prefix = "oss://raytoneos-ota/alpha/"
        with patch.object(publish_oss, "sign", return_value=b"signed"), patch("subprocess.run") as run:
            publish_oss.publish(self.package, prefix, self.key, "")
            self.assertEqual(run.call_count, 2)
            first, last = run.call_args_list
            self.assertEqual(first.args[0][3], prefix + updates.package_path(self.item))
            self.assertEqual(last.args[0][3], prefix + "releases.json")
            self.assertIn("no-cache", last.args[0])
            run.reset_mock()
            run.side_effect = subprocess.CalledProcessError(1, "ossutil")
            with self.assertRaises(subprocess.CalledProcessError):
                publish_oss.publish(self.package, prefix, self.key, "")
            run.assert_called_once()

    def test_refuses_unrelated_prefix_and_unexpected_package(self):
        with patch("subprocess.run") as run:
            for dest in ("oss://raytoneos-ota/foo", "oss://raytoneos-ota", "https://host/", "oss://bucket/../foo"):
                with self.assertRaises(ValueError):
                    publish_oss.publish(self.package, dest, self.key, "")
            with self.assertRaises(ValueError):
                publish_oss.publish(self.source, "oss://app-public", self.key, "")
            run.assert_not_called()
