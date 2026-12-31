# -*- coding: utf-8 -*-
"""Ace-Step 1.5 (turbo) 音乐生成引擎 — FastAPI 服务
权重经 ModelConfig(path=...) 全本地加载（DIFFSYNTH_SKIP_DOWNLOAD=true 兜底）。
env: ACE_MODEL_ROOT / ACE_DEVICE / ACE_PORT
"""
import io
import os
import threading

import torch
import soundfile as sf
from fastapi import FastAPI, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from typing import Optional
from contextlib import asynccontextmanager
import logging

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("ace-server")

ACE_MODEL_ROOT = os.environ.get("ACE_MODEL_ROOT", "/models")
ACE_DEVICE = os.environ.get("ACE_DEVICE", "cuda:0")
ACE_PORT = int(os.environ.get("ACE_PORT", "8000"))

_pipe = None
_lock = threading.Lock()


def _build_pipeline():
    from diffsynth.pipelines.ace_step import AceStepPipeline
    from diffsynth.core import ModelConfig

    def p(*parts):
        return os.path.join(ACE_MODEL_ROOT, *parts)

    return AceStepPipeline.from_pretrained(
        torch_dtype=torch.bfloat16,
        device=ACE_DEVICE,
        model_configs=[
            ModelConfig(path=p("acestep-v15-turbo", "model.safetensors")),
            ModelConfig(path=p("Qwen3-Embedding-0.6B", "model.safetensors")),
            ModelConfig(path=p("vae", "diffusion_pytorch_model.safetensors")),
        ],
        text_tokenizer_config=ModelConfig(path=p("Qwen3-Embedding-0.6B")),
        silence_latent_config=ModelConfig(path=p("acestep-v15-turbo", "silence_latent.pt")),
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _pipe
    logger.info("Loading Ace-Step pipeline from %s ...", ACE_MODEL_ROOT)
    _pipe = _build_pipeline()
    logger.info("Pipeline ready. device=%s sample_rate=%s", ACE_DEVICE, _pipe.sample_rate)
    yield
    del _pipe
    _pipe = None
    if "cuda" in ACE_DEVICE:
        torch.cuda.empty_cache()


app = FastAPI(title="Ace-Step 1.5 API", lifespan=lifespan)


class MusicRequest(BaseModel):
    prompt: str = Field(..., min_length=1, max_length=3000)
    lyrics: str = Field(default="", max_length=8000)
    duration: float = Field(default=60, ge=2, le=600)
    bpm: int = Field(default=100, ge=40, le=300)
    keyscale: str = Field(default="", max_length=30)
    timesignature: str = Field(default="4", max_length=10)
    vocal_language: str = Field(default="zh", max_length=8)
    seed: int = Field(default=42)


def _to_wav_bytes(audio) -> bytes:
    arr = audio.detach().cpu().float().numpy()
    if arr.ndim == 3:
        arr = arr[0]
    if arr.ndim == 2 and arr.shape[0] < arr.shape[1]:
        arr = arr.T  # (channels, samples) -> (samples, channels)
    buf = io.BytesIO()
    sf.write(buf, arr, int(_pipe.sample_rate), subtype="PCM_16", format="WAV")
    return buf.getvalue()


@app.get("/health")
async def health():
    return {"status": "healthy"}


@app.get("/ready")
async def ready():
    if _pipe is None:
        raise HTTPException(503, "model not loaded yet")
    return {"ready": True}


@app.get("/v1/models")
async def models():
    return {"models": ["ace-step-1.5-turbo"]}


@app.post("/v1/music")
async def music(req: MusicRequest):
    if _pipe is None:
        raise HTTPException(503, "model not loaded")
    try:
        with _lock:
            audio = _pipe(
                prompt=req.prompt,
                lyrics=req.lyrics,
                duration=req.duration,
                bpm=req.bpm,
                keyscale=req.keyscale,
                timesignature=req.timesignature,
                vocal_language=req.vocal_language,
                seed=req.seed,
            )
        data = _to_wav_bytes(audio)
    except HTTPException:
        raise
    except Exception as e:
        logger.exception("generate failed")
        raise HTTPException(500, f"generation failed: {e}")
    return Response(
        content=data,
        media_type="audio/wav",
        headers={"Content-Disposition": 'attachment; filename="acestep.wav"'},
    )


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=ACE_PORT)
