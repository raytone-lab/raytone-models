FROM raytone/funasr:local
ENV PATH="/opt/asr/bin:$PATH" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    HF_HUB_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1 TOKENIZERS_PARALLELISM=false \
    OMP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=1 NUMBA_CACHE_DIR=/tmp/numba \
    TORCH_FORCE_WEIGHTS_ONLY_LOAD=1 PIP_DISABLE_PIP_VERSION_CHECK=1
# A prepared wheels/ directory enables a fully offline build without baking archives into layers.
RUN --mount=type=bind,source=.,target=/build \
    set -eu; \
    if [ -d /build/wheels ]; then export PIP_NO_INDEX=1 PIP_FIND_LINKS=/build/wheels; fi; \
    python -m pip install --no-cache-dir --no-build-isolation --no-deps -r /build/requirements.txt; \
    python -m pip check
COPY scene_server.py models.json /app/
RUN --network=none cd /app && python -c "import scene_server, soundfile, yaml, torch, onnxruntime; from funasr import AutoModel; from funasr.utils.postprocess_utils import rich_transcription_postprocess; from kokoro import KModel, KPipeline; from misaki.zh_frontend import ZHFrontend; from rapidocr import RapidOCR; from transformers import XLMRobertaForSequenceClassification, AutoTokenizer"
RUN --network=none --mount=type=bind,source=test_server.py,target=/app/test_server.py \
    cd /app && python -m unittest -v test_server
CMD ["/opt/asr/bin/python", "/app/scene_server.py"]
