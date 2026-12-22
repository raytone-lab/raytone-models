"""Run in the engine build with mocked backends. No weights, network, listeners or inference."""
import io
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image
import soundfile as sf
import torch

from scene_server import create_app


class CpuHandlers(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.enterContext(patch("scene_server.verify_files"))

    def client(self, engine):
        app = create_app(engine, self.root)
        app.testing = True
        return app.test_client()

    def test_asr_uses_local_config_and_resamples(self):
        (self.root / "config.yaml").write_text("model: SenseVoiceSmall\nmodel_conf: {}\n"
                                               "tokenizer_conf: {}\nfrontend_conf: {}\n")
        with patch("funasr.AutoModel") as init:
            client = self.client("sensevoice")
        self.assertFalse(init.call_args.kwargs["trust_remote_code"])
        generate = init.return_value.generate
        generate.return_value = [{"text": "你好"}]
        audio = io.BytesIO()
        sf.write(audio, np.zeros((8000, 2)), 8000, format="WAV")
        audio.seek(0)
        result = client.post("/v1/audio/transcriptions", data={"file": (audio, "a.wav")})
        self.assertIn("你好", result.json["text"])
        self.assertEqual(generate.call_args.kwargs["input"].shape, (16000,))

    def test_speech_allows_only_installed_voices(self):
        with patch("kokoro.KModel"), patch("kokoro.KPipeline") as init:
            client = self.client("kokoro")
        pipeline = init.return_value
        pipeline.return_value = [SimpleNamespace(audio=torch.zeros(1200))]
        url = "/v1/audio/speech"
        self.assertEqual(client.post(url, json={"input": "好", "voice": "../a.pt"}).status_code, 400)
        pipeline.assert_not_called()
        response = client.post(url, json={"input": "好", "voice": "zm_011"})
        self.assertEqual(response.data[:4], b"RIFF")
        self.assertEqual(pipeline.call_args.kwargs["voice"], str(self.root / "voices/zm_011.pt"))

    def test_ocr_loads_both_sessions_before_readiness(self):
        with patch("rapidocr.RapidOCR") as init:
            client = self.client("ppocr")
        model = init.return_value
        model._load_det_model.assert_called_once()
        model._load_rec_model.assert_called_once()
        self.assertFalse(init.call_args.kwargs["params"]["Global.use_cls"])
        self.assertEqual(client.get("/health").json["engine"], "ppocr")
        model.return_value = SimpleNamespace(txts=["文本"], scores=[0.9], boxes=np.zeros((1, 4, 2)))
        img = io.BytesIO()
        Image.new("RGB", (30, 30)).save(img, "PNG")
        img.seek(0)
        result = client.post("/v1/ocr", data={"file": (img, "a.png")})
        self.assertEqual(result.json["text"], "文本")
        self.assertEqual(len(result.json["lines"]), 1)

    def test_rerank_orders_documents_and_checks_top_n(self):
        with patch("transformers.AutoTokenizer.from_pretrained") as tokenizer, \
                patch("transformers.AutoModelForSequenceClassification.from_pretrained") as init:
            client = self.client("bge-reranker")
        self.assertTrue(init.call_args.kwargs["use_safetensors"])
        self.assertTrue(tokenizer.call_args.kwargs["local_files_only"])
        tokenizer.return_value.return_value = {}
        init.return_value.eval.return_value.return_value = SimpleNamespace(logits=torch.tensor([[-1.], [2.]]))
        data = {"query": "q", "documents": ["a", "b"], "top_n": 1}
        result = client.post("/v1/rerank", json=data)
        self.assertEqual([r["index"] for r in result.json["results"]], [1])
        self.assertEqual(client.post("/rerank", json={**data, "top_n": -1}).status_code, 400)
