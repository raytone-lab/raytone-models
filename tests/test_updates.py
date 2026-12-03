import hashlib
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from raytone_models import activity, updates


def asset():
    return {"tag_name": "v0.1.10", "draft": False, "prerelease": False, "assets": [{
        "name": "raytone-models-0.1.10-1-any.pkg.tar.zst", "size": 4,
        "digest": "sha256:" + hashlib.sha256(b"test").hexdigest(),
        "url": updates.REPO + "/releases/assets/123"}]}


class UpdateTests(unittest.TestCase):
    def test_check_compares_patch_numerically(self):
        import json
        with patch.object(updates, "installed", return_value="v0.1.9"), \
             patch.object(updates, "request", return_value=io.BytesIO(json.dumps(asset()).encode())):
            self.assertEqual(updates.check()["status"], "available")

    def test_candidate_finds_stable_release_of_same_or_newer_patch(self):
        import json
        for version, status in [("0.1.9rc2", "available"), ("0.1.10rc1", "available"),
                                ("0.1.10", "current"), ("0.1.11rc1", "current")]:
            with self.subTest(version=version), \
                 patch.object(updates, "run", return_value=f"raytone-models {version}-1"), \
                 patch.object(updates, "request", return_value=io.BytesIO(json.dumps(asset()).encode())):
                result = updates.check()
                self.assertEqual(result["current"], "v" + version.replace("rc", "-rc."))
                self.assertEqual(result["status"], status)

    def test_accepts_only_expected_release_asset(self):
        for key, value in [("digest", ""), ("url", "https://example.org/package"), ("size", -1),
                           ("name", "something-else.pkg.tar.zst")]:
            with self.subTest(key=key):
                data = asset()
                data["assets"][0][key] = value
                with self.assertRaises(updates.UpdateError):
                    updates.release(data, updates.LATEST)

    def test_modified_truncated_and_oversized_download(self):
        info = updates.release(asset(), updates.LATEST)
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

    def test_changed_or_current_release_does_not_install(self):
        with patch.object(updates, "check", return_value={"status": "current"}), \
             patch.object(updates, "download") as download:
            with self.assertRaises(updates.UpdateError):
                updates.install_package("v0.1.10")
            download.assert_not_called()
