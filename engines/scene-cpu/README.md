# Offline CPU adapters for Spark

Each recipe starts one process. The four processes share one image built on
`raytone/funasr:local` (ARM64, Python 3.12, CPU Torch 2.6.0, FunASR 1.2.6).
The tested base image ID is
`sha256:b9c084fa86cc5d09133a9c381db88c250cb2c50c16d67cec3827a9901f1f5ba1`.
The helper pins the locally built image ID and binds each instance to its own
loopback port. Each container has a four-CPU quota and an 8 GiB memory limit.
Recipe memory estimates are for planning. They have not been benchmarked.

## Installation

1. Use the ModelScope repositories, revisions and paths listed in `models.json`.
   Arrange the files under `SOURCE/ORG/REPO/`. As the model-store owner run
   `python3 import_models.py SOURCE /var/lib/raytone-models/hf` from this directory.
   The importer checks byte counts and SHA-256 before publishing any snapshot.
   It refuses to replace existing repositories. These are ModelScope revisions,
   so the generic Hugging Face download command cannot restore them.
2. From the project root, run `scripts/build-engine scene-cpu` with the base
   image already available. For an offline build, supply the ARM64 packages
   from `requirements.txt` inside `engines/scene-cpu/wheels/` first. The lock
   lists packages added to the base, including the Chinese extras for Misaki.
   The build checks imports and runs mocked unit tests without downloading
   or loading model weights.
3. Use the normal system signing process for the four templates in
   `engines/scene-cpu/recipes/`. Install the signed JSON and detached signatures
   into `/usr/share/raytone-models/recipes/`. Check `raytone-models recipes --json`
   for `ready` and no conflicts. This does not apply a scene or enable autostart.

## Direct instance API

The chat router excludes these services. Each exposes `GET /health` and
accepts one inference request at a time. Concurrent requests receive HTTP 503.

| Recipe | POST path | Input | Result |
| --- | --- | --- | --- |
| sensevoice-small | `/v1/audio/transcriptions` | Multipart `file`, up to 30 seconds, optional `language` | JSON text |
| kokoro-82m | `/v1/audio/speech` | JSON `input` in Chinese, optional `voice` and `speed` | 24 kHz mono WAV |
| pp-ocrv6 | `/v1/ocr` | Multipart `file` in PNG, JPEG or WebP | Text, scores and boxes |
| bge-reranker-v2-m3 | `/v1/rerank` | JSON `query`, 1–32 strings in `documents`, optional `top_n` | Indices and sigmoid scores in descending order |

Kokoro v1.1 zh includes `zf_001`, `zf_002`, `zm_010` and `zm_011`. The Chinese
frontend may skip English words. PP-OCRv6 Small uses detection and recognition
without an angle classifier. Ranking truncates each query-document pair to
512 tokens.
