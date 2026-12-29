import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from core import activity, updates


def asset():
    return {"tag_name": "v0.1.10", "draft": False, "prerelease": False, "assets": [{
        "name": "raytone-models-0.1.10-1-any.pkg.tar.zst", "size": 4,
        "digest": "sha256:" + hashlib.sha256(b"test").hexdigest(),
        "url": updates.REPO + "/releases/assets/123"}]}


class UpdateTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(updates, "SOURCE_FILE", Path(directory) / "update-source"))

    def test_check_compares_patch_numerically(self):
        with patch.object(updates, "installed", return_value="v0.1.9"), \
             patch.object(updates, "request", return_value=io.BytesIO(json.dumps(asset()).encode())):
            self.assertEqual(updates.check()["status"], "available")

    def test_candidate_finds_stable_release_of_same_or_newer_patch(self):
        for version, status in [("0.1.9rc2", "available"), ("0.1.10rc1", "available"),
                                ("0.1.10", "current"), ("0.1.11rc1", "current")]:
            with self.subTest(version=version), \
                 patch.object(updates, "run", return_value=f"raytone-models {version}-1"), \
                 patch.object(updates, "request", return_value=io.BytesIO(json.dumps(asset()).encode())):
                result = updates.check()
                self.assertEqual(result["current"], "v" + version.replace("rc", "-rc."))
                self.assertEqual(result["status"], status)

    def test_automatic_skips_alpha_and_manual_includes_it(self):
        def entry(tag, prerelease=True, draft=False):
            data = asset()
            data.update(tag_name=tag, prerelease=prerelease, draft=draft)
            data["assets"][0]["name"] = f"raytone-models-{updates.package_version(tag)}-1-any.pkg.tar.zst"
            return data

        releases = [entry("v0.1.7-alpha"), entry("v0.1.8-rc.1", draft=True),
                    entry("v0.1.6-rc.2"), entry("v0.1.6-beta.12"), entry("v0.1.6-rc.10"),
                    entry("v0.1.5", prerelease=False), entry("v0.1.8")]
        for auto, tag in [(True, "v0.1.6-rc.10"), (False, "v0.1.7-alpha")]:
            with self.subTest(auto=auto), patch.object(updates, "installed", return_value="v0.1.6-beta"), \
                 patch.object(updates, "release_items", return_value=releases):
                self.assertEqual(updates.check(automatic=auto)["version"], tag)
        for tag in ["v0.1.6-beta", "v0.1.6-beta.2", "v0.1.6-rc", "v0.1.6"]:
            with self.subTest(tag=tag), patch.object(updates, "installed", return_value="v0.1.5"), \
                 patch.object(updates, "release_items", return_value=[entry(tag, "-" in tag)]):
                self.assertEqual(updates.check(automatic=True)["status"], "available")
        with patch.object(updates, "installed", return_value="v0.1.6"), \
             patch.object(updates, "release_items", return_value=[entry("v0.1.7-alpha.1")]):
            self.assertEqual(updates.check(automatic=True)["status"], "unpublished")

    def test_installed_prerelease_round_trip(self):
        for tag in ["v0.1.2-alpha", "v0.1.2-alpha.3", "v0.1.2-beta", "v0.1.2-beta.10", "v0.1.2-rc.2"]:
            pkg = updates.package_version(tag)
            with self.subTest(tag=tag), patch.object(updates, "run", return_value=f"raytone-models {pkg}-1"):
                self.assertEqual(updates.installed(), tag)

    def test_release_list_pagination(self):
        pages = [io.BytesIO(json.dumps(rows).encode()) for rows in [[1, 2], [3]]]
        with patch.object(updates, "PAGE_SIZE", 2), patch.object(updates, "request", side_effect=pages) as get:
            self.assertEqual(list(updates.release_items(updates.RELEASES)), [1, 2, 3])
            self.assertIn("page=2", get.call_args.args[0])

    def test_accepts_only_expected_release_asset(self):
        for key, value in [("digest", ""), ("url", "https://example.org/package"), ("size", -1),
                           ("name", "something-else.pkg.tar.zst")]:
            with self.subTest(key=key):
                data = asset()
                data["assets"][0][key] = value
                with self.assertRaises(updates.UpdateError):
                    updates.release(data, updates.RELEASES)

    def test_download_progress_reaches_100_only_after_verification(self):
        data = b"x" * 131072
        info = dict(filename="pkg", url="https://example.org/pkg", size=len(data),
                    sha256=hashlib.sha256(data).hexdigest())
        for valid in (True, False):
            progress = []
            content = data if valid else b"y" * len(data)
            with tempfile.TemporaryDirectory() as tmp, patch.object(updates, "request", return_value=io.BytesIO(content)):
                if valid:
                    updates.download(info, Path(tmp), progress.append)
                else:
                    with self.assertRaises(updates.UpdateError):
                        updates.download(info, Path(tmp), progress.append)
            self.assertEqual(progress, [0, 50, 99, 100] if valid else [0, 50, 99])

    def test_modified_truncated_and_oversized_download(self):
        info = updates.release(asset(), updates.RELEASES)
        for content in (b"xxxx", b"tes", b"tests"):
            with self.subTest(content=content), tempfile.TemporaryDirectory() as tmp, \
                 patch.object(updates, "request", return_value=io.BytesIO(content)):
                with self.assertRaises(updates.UpdateError):
                    updates.download(info, Path(tmp))

    def test_request_and_update_are_mutually_exclusive(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, XDG_STATE_HOME=tmp):
            with activity.acquire(), activity.acquire():
                with self.assertRaises(activity.BusyError):
                    activity.acquire(update=True)
            with activity.acquire(update=True):
                with self.assertRaises(activity.BusyError):
                    activity.acquire()

    def test_update_commands_are_noninteractive_and_fixed(self):
        for version, auto, mode in [("v0.2.0-alpha.4", False, "--manual"), ("v0.2.0", True, "--automatic")]:
            with self.subTest(mode=mode), patch.object(activity, "acquire"), \
                 patch.object(updates.subprocess, "run") as proc, patch.object(updates, "run") as run, \
                 patch.object(updates, "installed", return_value=version):
                proc.return_value.stdout = "inactive"
                result = updates.apply(version, desktop=True, automatic=auto)
                self.assertEqual(result, {"status": "installed", "current": version})
                self.assertEqual(proc.call_count, 1)
                self.assertEqual(run.call_args_list[0].args[0], ["/usr/bin/sudo", "-n", "--", updates.INSTALLER, mode])
                self.assertEqual(run.call_args_list[0].kwargs["input_text"], None if auto else version + "\n")

    def test_manual_install_requires_signed_source(self):
        with patch.object(updates, "installed", return_value="v0.1.1"), \
             patch.object(updates, "request") as request, self.assertRaisesRegex(updates.UpdateError, "signed"):
            updates.install_package("v0.2.0-alpha.4")
        request.assert_not_called()

    def test_automatic_install_refuses_alpha_before_authorization(self):
        with patch.object(updates, "run") as run, self.assertRaises(updates.UpdateError):
            updates.apply("v0.1.2-alpha", desktop=True, automatic=True)
        run.assert_not_called()

    def test_delegated_installer_always_checks_automatic_feed(self):
        with patch.object(updates, "check", return_value={"status": "current"}) as check, \
             patch.object(updates, "download") as download:
            with self.assertRaises(updates.UpdateError):
                updates.install_package(automatic=True)
            check.assert_called_once_with(automatic=True)
            download.assert_not_called()

    def test_changed_or_current_release_does_not_install(self):
        with patch.object(updates, "check", return_value={"status": "current"}), \
             patch.object(updates, "download") as download:
            with self.assertRaises(updates.UpdateError):
                updates.install_package("v0.1.10")
            download.assert_not_called()
