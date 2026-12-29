"""Opt-in device catalogs. Device configuration lives outside the package's stock recipes.

The Spark delivery keeps its historical directory and IDs. The AMD gfx1151 delivery has its
own directory, its own ID prefix and its own signer file: enabling AMD never falls back to the
Spark catalog, and the two trust roots cannot sign for each other.
"""
import dataclasses
from pathlib import Path

PROFILE_SPARK = "spark-n1x"
PROFILE_AMD = "amd-gfx1151"

DIRECTORY = Path("/etc/raytone-models/standard")
AMD_DIRECTORY = Path("/etc/raytone-models/standard-amd-gfx1151")
SCENES = {
    "all": ("qwen38-27b-coder", "z-image-turbo", "sensevoice-small", "kokoro-82m", "pp-ocrv6",
            "embeddinggemma-2", "bge-reranker-v2-m3", "ace-step1-5"),
    "daily": ("qwen4-35b-a3b",),
    "code": ("nemochonk-nano-95b-a7b",),
    "media": ("z-image-turbo", "pi-h3"),
    "kb": ("muse-glimmer-15-30b", "embeddinggemma-2", "bge-reranker-v2-m3", "pp-ocrv6"),
}
# Frozen Spark delivery IDs (12), listed explicitly rather than derived from the scene presets:
# a scene edit must never silently change the delivery contract.
IDS = frozenset({
    "qwen38-27b-coder", "z-image-turbo", "sensevoice-small", "kokoro-82m", "pp-ocrv6",
    "embeddinggemma-2", "bge-reranker-v2-m3", "ace-step1-5",
    "qwen4-35b-a3b", "nemochonk-nano-95b-a7b", "pi-h3", "muse-glimmer-15-30b",
})
# The AMD acceptance set is the 12 Spark delivery IDs plus qwen36-35b, spelled out here rather
# than derived from scenes. Stage deliveries are subsets of this list; coverage is always
# reported against all 13.
AMD_TARGETS = frozenset(IDS | {"qwen36-35b"})
AMD_IDS = frozenset(f"{PROFILE_AMD}-{rid}" for rid in AMD_TARGETS)
# Expected deliveries per stage (codex ruling of 2026-12-28): S0 CPU, S2 five LLMs, S3 embedding,
# S4 media. S1 (small GGUF probe) is a technical probe and not part of the 13.
STAGES = {
    "s0": frozenset({"bge-reranker-v2-m3", "kokoro-82m", "pp-ocrv6", "sensevoice-small"}),
    "s2": frozenset({"qwen4-35b-a3b", "qwen38-27b-coder", "qwen36-35b",
                     "muse-glimmer-15-30b", "nemochonk-nano-95b-a7b"}),
    "s3": frozenset({"embeddinggemma-2"}),
    "s4": frozenset({"z-image-turbo", "pi-h3", "ace-step1-5"}),
}


@dataclasses.dataclass(frozen=True)
class Catalog:
    profile: str
    directory: Path
    ids: frozenset
    signer_path: Path

    def recipe_id(self, base_id):
        """The catalog's ID for a base (Spark) delivery ID."""
        if self.profile == PROFILE_AMD:
            return f"{PROFILE_AMD}-{base_id}"
        return base_id

    def launch_problem(self, specs, platform):
        """Read-only preview. The privileged helper rechecks at launch."""
        if self.profile != PROFILE_AMD:
            return ""
        from . import helper
        if not platform.is_amd:
            return "Check the model and engine configuration."
        gpu = [s for s in specs if helper._amd_gpu_engine(s, platform)]
        if len(gpu) > 1:
            return "The current GPU configuration allows only one model at a time."
        if gpu:
            try:
                helper._check_gpu_permit(platform, gpu[0])
            except (helper.HelperError, ValueError, OSError):
                return "A valid GPU permit for this model is required."
        return ""

    def base_id(self, recipe_id):
        """The base delivery ID a catalog recipe belongs to, or None if it is not in this catalog."""
        if recipe_id not in self.ids:
            return None
        prefix = f"{PROFILE_AMD}-"
        return recipe_id[len(prefix):] if self.profile == PROFILE_AMD else recipe_id


def catalog(profile=PROFILE_SPARK):
    if profile == PROFILE_AMD:
        return Catalog(PROFILE_AMD, AMD_DIRECTORY, AMD_IDS, AMD_DIRECTORY / "system_recipe_signers")
    return Catalog(PROFILE_SPARK, DIRECTORY, IDS, DIRECTORY / "system_recipe_signers")
