"""Media monitoring only exposes timing, queue counts and sampler identifiers."""
import io
import json
import tempfile
import unittest
from email.message import Message
from pathlib import Path
from unittest.mock import patch

from raytone_models import media


class MediaTests(unittest.TestCase):
    @patch.object(media, "read_json")
    def test_queue_does_not_expose_workflow_or_inputs(self, get):
        workflow = {"11": {"class_type": "SamplerCustomAdvanced"},
                    "12": {"class_type": "VAEDecode", "inputs": {"prompt": "private text"}}}
        get.return_value = {"queue_running": [[2, "job", workflow, {"key": "secret"}]],
                            "queue_pending": [[], []]}
        self.assertEqual(media.video_queue(18001), {"running": 1, "waiting": 2,
                                                  "job": "job", "samplers": ["11"]})
        get.assert_called_once_with(18001, "/queue")

    @patch.object(media, "read_json")
    def test_missing_and_idle_are_distinct(self, get):
        for data in (None, {}, {"queue_running": 1, "queue_pending": []}):
            get.return_value = data
            self.assertIsNone(media.video_queue(18001))
        get.return_value = {"queue_running": [], "queue_pending": []}
        self.assertEqual(media.video_queue(18001), {"running": 0, "waiting": 0})

    @patch.object(media, "read_json", return_value={"ready": True})
    @patch.object(media.http.client, "HTTPConnection")
    def test_music_timer_tracks_only_our_request(self, connect, get):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            output = io.BytesIO()
            response = io.BytesIO(b"RIFF-test-audio")
            response.status = 200
            response.headers = Message()
            response.headers["Content-Type"] = "audio/wav"
            response.length = 0

            def generating():
                now = media.music_status(18002, "ace", path)
                self.assertEqual(now["state"], "running")
                self.assertGreaterEqual(now["seconds"], 0)
                get.assert_not_called()
                with self.assertRaisesRegex(ValueError, "already running"):
                    media.music(18002, "ace", {}, output, path)
                return response

            connect.return_value.getresponse.side_effect = generating
            media.music(18002, "ace", {"prompt": "secret"}, output, path)
            self.assertEqual(output.getvalue(), b"RIFF-test-audio")
            status = media.music_status(18002, "ace", path)
            self.assertTrue(status["ready"])
            self.assertEqual(status["state"], "completed")
            self.assertGreaterEqual(status["seconds"], 0)
            self.assertEqual(media.music_status(18002, "other", path), {"ready": True})
            saved = (path / "18002.json").read_text()
            self.assertNotIn("secret", saved)
            self.assertNotIn("RIFF", saved)

    @patch.object(media, "read_json", return_value=None)
    @patch.object(media.http.client, "HTTPConnection")
    def test_failed_or_interrupted_generation_does_not_keep_ticking(self, connect, get):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            connect.return_value.getresponse.return_value.status = 503
            with self.assertRaisesRegex(ValueError, "503"):
                media.music(18002, "ace", {}, io.BytesIO(), path)
            self.assertEqual(media.music_status(18002, "ace", path)["state"], "failed")
            (path / "18002.json").write_text(json.dumps({"model": "ace", "state": "running", "start": 10}))
            self.assertEqual(media.music_status(18002, "ace", path), {"state": "interrupted"})
