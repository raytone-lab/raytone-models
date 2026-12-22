"""One offline CPU model per process. The helper only publishes the port on loopback."""
import hashlib
import io
import json
import sys
import threading
from pathlib import Path

from flask import Flask, Response, abort, request
from waitress import serve


def payload():
    obj = request.get_json()
    if not isinstance(obj, dict):
        abort(400, "expected a JSON object")
    return obj


def text(value, limit):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        abort(400, f"expected 1 to {limit} characters")
    return value.strip()


def sensevoice(app, root):
    import soundfile as sf
    import yaml
    from funasr import AutoModel
    from funasr.utils.postprocess_utils import rich_transcription_postprocess
    from scipy.signal import resample_poly

    # Supply a complete configuration so FunASR never installs a snapshot's requirements.
    cfg = yaml.safe_load((root / "config.yaml").read_text())
    cfg["tokenizer_conf"]["bpemodel"] = str(root / "chn_jpn_yue_eng_ko_spectok.bpe.model")
    cfg["frontend_conf"]["cmvn_file"] = str(root / "am.mvn")
    model = AutoModel(**cfg, init_param=str(root / "model.pt"), device="cpu", ncpu=4,
                      disable_update=True, trust_remote_code=False, check_latest=False)

    @app.post("/asr/v1/audio/transcriptions")
    @app.post("/v1/audio/transcriptions")
    def transcribe():
        language = request.form.get("language", "auto")
        if language not in ("auto", "zh", "en", "ja", "ko", "yue"):
            abort(400, "unsupported language")
        try:
            with sf.SoundFile(request.files["file"].stream) as audio:
                rate = audio.samplerate
                if (not 8000 <= rate <= 96000 or audio.channels > 2
                        or not 0 < audio.frames <= rate * 30):
                    abort(400, "expected up to 30 seconds of mono or stereo audio")
                wave = audio.read(dtype="float32", always_2d=True).mean(axis=1)
        except sf.LibsndfileError:
            abort(400, "invalid audio file")
        if rate != 16000:
            wave = resample_poly(wave, 16000, rate)
        result = model.generate(input=wave, language=language, use_itn=True)
        return {"text": rich_transcription_postprocess(result[0]["text"]) if result else ""}


def kokoro(app, root):
    import numpy as np
    import soundfile as sf
    from kokoro import KModel, KPipeline

    repo = "hexgrad/Kokoro-82M-v1.1-zh"
    model = KModel(repo_id=repo, config=str(root / "config.json"),
                   model=str(root / "kokoro-v1_1-zh.pth")).cpu().eval()
    pipeline = KPipeline(lang_code="z", repo_id=repo, model=model)
    voices = {name: str(root / "voices" / f"{name}.pt")
              for name in ("zf_001", "zf_002", "zm_010", "zm_011")}

    @app.post("/v1/audio/speech")
    def speech():
        body = payload()
        content = text(body.get("input"), 500)
        voice = text(body.get("voice", "zf_001"), 32)
        if voice == "alloy":
            voice = "zf_001"
        if voice not in voices or body.get("response_format", "wav") != "wav":
            abort(400, "expected a supported voice and WAV output")
        speed = body.get("speed", 1)
        if type(speed) not in (int, float) or not 0.5 <= speed <= 2:
            abort(400, "speed must be between 0.5 and 2")
        samples = [part.audio.cpu().numpy().reshape(-1) for i in range(0, len(content), 72)
                   for part in pipeline(content[i:i + 72], voice=voices[voice], speed=speed)
                   if part.audio is not None]
        if not samples:
            abort(400, "no speakable text")
        output = io.BytesIO()
        sf.write(output, np.concatenate(samples), 24000, format="WAV", subtype="PCM_16")
        return Response(output.getvalue(), mimetype="audio/wav")


def ppocr(app, root):
    from PIL import Image, ImageOps
    from rapidocr import RapidOCR

    base = root / "onnx/PP-OCRv6"
    model = RapidOCR(params={
        "Global.use_cls": False,
        "EngineConfig.onnxruntime.intra_op_num_threads": 4,
        "EngineConfig.onnxruntime.inter_op_num_threads": 1,
        "Det.model_path": str(base / "det/PP-OCRv6_det_small.onnx"),
        "Rec.model_path": str(base / "rec/PP-OCRv6_rec_small.onnx"),
        "Rec.rec_keys_path": str(root / "paddle/PP-OCRv6/rec/PP-OCRv6_rec_small/ppocrv6_dict.txt"),
    })
    # RapidOCR 3.10 initializes lazily. Fail before advertising readiness.
    model._load_det_model()
    model._load_rec_model()

    @app.post("/v1/ocr")
    def ocr():
        try:
            with Image.open(request.files["file"].stream, formats=("PNG", "JPEG", "WEBP")) as image:
                if image.width * image.height > 16_000_000 or max(image.size) > 8192:
                    abort(413, "image is too large")
                rgb = ImageOps.exif_transpose(image).convert("RGB")
        except (OSError, Image.DecompressionBombError):
            abort(400, "invalid image")
        result = model(rgb)
        if not getattr(result, "txts", None) or getattr(result, "boxes", None) is None:
            return {"text": "", "lines": []}
        lines = [{"text": line, "score": float(score), "box": box.tolist()}
                 for line, score, box in zip(result.txts, result.scores, result.boxes)]
        return {"text": "\n".join(line["text"] for line in lines), "lines": lines}


def reranker(app, root):
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(root, local_files_only=True, trust_remote_code=False)
    model = AutoModelForSequenceClassification.from_pretrained(
        root, local_files_only=True, trust_remote_code=False, use_safetensors=True).eval()

    @app.post("/v1/rerank")
    @app.post("/rerank")
    def rerank():
        body = payload()
        query = text(body.get("query"), 2048)
        docs = body.get("documents")
        if not isinstance(docs, list) or not 1 <= len(docs) <= 32:
            abort(400, "expected 1 to 32 documents")
        docs = [text(doc, 8192) for doc in docs]
        top = body.get("top_n", len(docs))
        if type(top) is not int or not 1 <= top <= len(docs):
            abort(400, "invalid top_n")
        scores = []
        with torch.inference_mode():
            for i in range(0, len(docs), 4):
                batch = docs[i:i + 4]
                inputs = tokenizer([query] * len(batch), batch, truncation=True,
                                   padding=True, max_length=512, return_tensors="pt")
                scores.extend(model(**inputs).logits.flatten().sigmoid().tolist())
        order = sorted(range(len(scores)), key=scores.__getitem__, reverse=True)
        return {"results": [{"index": idx, "relevance_score": scores[idx]} for idx in order[:top]]}


ADAPTERS = {"sensevoice": sensevoice, "kokoro": kokoro, "ppocr": ppocr, "bge-reranker": reranker}


REPOS = {"sensevoice": "iic/SenseVoiceSmall", "kokoro": "hexgrad/Kokoro-82M-v1.1-zh",
         "ppocr": "RapidAI/RapidOCR", "bge-reranker": "BAAI/bge-reranker-v2-m3"}


def verify_files(engine, root):
    # The store is writable by the desktop user. Only load the files pinned in the image.
    models = json.loads(Path(__file__).with_name("models.json").read_text())
    record = models[REPOS[engine]]
    for name, meta in record["files"].items():
        with (root / name).open("rb") as file:
            if hashlib.file_digest(file, "sha256").hexdigest() != meta["sha256"]:
                raise ValueError(f"Unexpected model file: {name}")


def create_app(engine, root):
    verify_files(engine, root)
    app = Flask(__name__, static_folder=None)
    app.config.update(MAX_CONTENT_LENGTH=16 << 20, MAX_FORM_PARTS=8)
    ADAPTERS[engine](app, root)
    slot = threading.Lock()

    @app.get("/health")
    def health():
        return {"status": "ok", "engine": engine}

    # Keep the health probe responsive during inference.
    @app.before_request
    def acquire():
        if request.method == "POST":
            if not slot.acquire(blocking=False):
                abort(503, "busy")
            request.environ["raytone.slot"] = True

    @app.teardown_request
    def release(_error):
        if request.environ.pop("raytone.slot", False):
            slot.release()

    return app


if __name__ == "__main__":
    serve(create_app(sys.argv[1], Path(sys.argv[2])), host="0.0.0.0", port=8000,
          threads=2, connection_limit=16, max_request_body_size=16 << 20)
