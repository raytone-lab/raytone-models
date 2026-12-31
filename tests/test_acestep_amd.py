"""The AMD gfx1151 ACE-Step 1.5 music engine image: engines/acestep/Dockerfile.amd-gfx1151.

The image runs the kit-v4 raytone/acestep-local FastAPI adapter (ace_server.py: POST /v1/music
-> WAV, GET /health, GET /ready) with DiffSynth-Studio 2.2.4 on Python 3.13 and the PyTorch
2.13.0 ROCm 7.2 wheels, HSA_USE_SVM=0. The kit image of the same adapter is an arm64 NGC CUDA
image; this is the gfx1151 build."""
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
AMD = ROOT / "engines/acestep/Dockerfile.amd-gfx1151"
SERVER = ROOT / "engines/acestep/ace_server.py"


def live_lines(path):
    return [l for l in path.read_text(encoding="utf-8").splitlines() if not l.strip().startswith("#")]


class AcestepAmdDockerfileTests(unittest.TestCase):
    def setUp(self):
        self.live = "\n".join(live_lines(AMD))

    def test_python_base_is_pinned_and_may_be_overridden_by_a_mirror(self):
        self.assertRegex(self.live, r"ARG ENGINE_BASE=python:3\.13-slim-bookworm@sha256:[0-9a-f]{64}")
        self.assertIn("FROM ${ENGINE_BASE}", self.live)
        self.assertNotIn("nvcr.io", self.live)

    def test_apt_mirror_override_must_match_or_the_build_fails(self):
        self.assertIn("ARG APT_MIRROR=http://deb.debian.org/debian", self.live)
        self.assertIn('grep -qF "$APT_MIRROR" /etc/apt/sources.list.d/debian.sources', self.live)
        self.assertIn("APT_MIRROR did not replace", self.live)

    def test_torch_comes_from_the_rocm_wheels_or_the_torch_index(self):
        self.assertIn("ARG TORCH_INDEX=https://download.pytorch.org/whl/rocm7.2", self.live)
        self.assertIn("ARG TORCH_VERSION=2.13.0+rocm7.2", self.live)
        self.assertIn("ARG TORCHVISION_VERSION=0.28.0+rocm7.2", self.live)
        self.assertIn("ARG TORCHAUDIO_VERSION=2.11.0+rocm7.2", self.live)
        self.assertIn("RUN --mount=type=bind,source=wheels,target=/build/wheels", self.live)
        self.assertNotIn("source=.,target=/build", self.live)
        self.assertTrue((ROOT / "engines/acestep/wheels").is_dir())
        self.assertIn('if ls /build/wheels/torch-*.whl >/dev/null 2>&1; then', self.live)
        self.assertIn('--find-links /build/wheels --index-url "$PYPI_INDEX"', self.live)

    def test_the_adapter_stack_is_pinned_to_the_kit_image_versions(self):
        self.assertIn("ARG DIFFSYNTH_VERSION=2.2.4", self.live)
        self.assertIn("ARG TRANSFORMERS_VERSION=4.57.3", self.live)
        for dep in ("fastapi>=0.110", "uvicorn>=0.29", "soundfile>=0.12"):
            self.assertIn(f'"{dep}"', self.live)
        self.assertIn('"transformers==${TRANSFORMERS_VERSION}"', self.live)
        self.assertIn('"diffsynth==${DIFFSYNTH_VERSION}"', self.live)
        self.assertIn("pip check", self.live)
        self.assertIn("DIFFSYNTH_SKIP_DOWNLOAD=true", self.live)
        self.assertIn("HSA_USE_SVM=0", self.live)

    def test_the_adapter_stack_installs_from_pipwheels_or_the_pypi_index(self):
        self.assertIn("RUN --mount=type=bind,source=pipwheels,target=/build/pipwheels", self.live)
        self.assertTrue((ROOT / "engines/acestep/pipwheels").is_dir())
        self.assertIn("if ls /build/pipwheels/*.whl >/dev/null 2>&1; then", self.live)
        self.assertIn("--no-index --find-links /build/pipwheels", self.live)
        self.assertIn('--index-url "$PYPI_INDEX"', self.live)
        self.assertIn("pip check", self.live)

    def test_the_hip_build_and_the_pipeline_import_are_asserted_offline(self):
        self.assertIn("--network=none /usr/local/bin/python3 -c", self.live)
        self.assertIn("assert torch.version.hip", self.live)
        self.assertIn("from diffsynth.pipelines.ace_step import AceStepPipeline", self.live)
        self.assertIn("libsndfile1", self.live)
        self.assertIn("libgomp1 libatomic1", self.live)

    def test_the_adapter_is_the_kit_server_and_the_platform_label(self):
        self.assertIn("COPY ace_server.py /app/ace_server.py", self.live)
        self.assertIn("ENV ACE_PORT=8000 ACE_DEVICE=cuda:0 ACE_MODEL_ROOT=/models", self.live)
        self.assertIn("org.raytone.models.engine=acestep", self.live)
        self.assertIn("org.raytone.models.platform=amd-gfx1151", self.live)
        self.assertIn("ENTRYPOINT []", self.live)
        src = SERVER.read_text(encoding="utf-8")
        # the adapter contract the media client and CLI rely on
        for marker in ('@app.get("/health")', '@app.get("/ready")', '@app.post("/v1/music")',
                       "AceStepPipeline.from_pretrained", 'media_type="audio/wav"', "uvicorn.run(app",
                       'os.environ.get("ACE_MODEL_ROOT"', 'os.environ.get("ACE_DEVICE"'):
            self.assertIn(marker, src)


if __name__ == "__main__":
    unittest.main()
