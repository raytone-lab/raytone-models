"""Opt-in Spark catalog. Device configuration lives outside the package's stock recipes."""
from pathlib import Path

DIRECTORY = Path("/etc/raytone-models/standard")
SCENES = {
    "all": ("qwen38-27b-coder", "z-image-turbo", "sensevoice-small", "kokoro-82m", "pp-ocrv6",
            "embeddinggemma-2", "bge-reranker-v2-m3", "ace-step1-5"),
    "daily": ("qwen4-35b-a3b",),
    "code": ("nemochonk-nano-95b-a7b",),
    "media": ("z-image-turbo", "pi-h3"),
    "kb": ("muse-glimmer-15-30b", "embeddinggemma-2", "bge-reranker-v2-m3", "pp-ocrv6"),
}
IDS = frozenset(rid for group in SCENES.values() for rid in group)
