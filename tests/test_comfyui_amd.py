"""The AMD gfx1151 ComfyUI engine image: engines/comfyui/Dockerfile.amd-gfx1151.

The image is the measured gfx1151 stack (ComfyUI v0.37.0 native MiniMax H3 nodes, Python 3.13,
PyTorch 2.13.0 ROCm 7.2 wheels, HSA_USE_SVM=0); the adapter raytone-comfyui is shared with the
Spark image unchanged."""
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
AMD = ROOT / "engines/comfyui/Dockerfile.amd-gfx1151"
SPARK = ROOT / "engines/comfyui/Dockerfile"


def live_lines(path):
    return [l for l in path.read_text(encoding="utf-8").splitlines() if not l.strip().startswith("#")]


class ComfyuiAmdDockerfileTests(unittest.TestCase):
    def setUp(self):
        self.live = "\n".join(live_lines(AMD))
        self.text = AMD.read_text(encoding="utf-8")

    def test_python_base_is_pinned_and_may_be_overridden_by_a_mirror(self):
        self.assertIn("ARG ENGINE_BASE=python:3.13-slim-bookworm@sha256:", self.live)
        self.assertRegex(self.live, r"ARG ENGINE_BASE=python:3\.13-slim-bookworm@sha256:[0-9a-f]{64}")
        self.assertIn("FROM ${ENGINE_BASE}", self.live)
        self.assertNotIn("nvcr.io", self.live)
        self.assertNotIn("FROM raytone/", self.live)

    def test_the_apt_mirror_override_must_match_or_the_build_fails(self):
        self.assertIn("ARG APT_MIRROR=http://deb.debian.org/debian", self.live)
        self.assertIn('grep -qF "$APT_MIRROR" /etc/apt/sources.list.d/debian.sources', self.live)
        self.assertIn("APT_MIRROR did not replace", self.live)

    def test_comfyui_is_the_same_pinned_commit_as_the_spark_image(self):
        commit = re.search(r"^ARG COMFYUI_COMMIT=([0-9a-f]{40})$", self.live, re.M)
        spark = re.search(r"^ARG COMFYUI_COMMIT=([0-9a-f]{40})$", "\n".join(live_lines(SPARK)), re.M)
        self.assertIsNotNone(commit)
        self.assertIsNotNone(spark)
        self.assertEqual(commit.group(1), spark.group(1))
        self.assertIn("git -C /opt/ComfyUI checkout --detach \"$COMFYUI_COMMIT\"", self.live)
        # a mirror (GitHub proxy) may replace github.com; the commit check stays
        self.assertIn("ARG COMFYUI_URL=https://github.com/Comfy-Org/ComfyUI.git", self.live)
        self.assertIn('git clone "$COMFYUI_URL" /opt/ComfyUI', self.live)
        self.assertIn('test "$(git -C /opt/ComfyUI rev-parse HEAD)" = "$COMFYUI_COMMIT"', self.live)

    def test_torch_comes_from_the_rocm_wheels_not_the_requirements_pins(self):
        self.assertIn("ARG TORCH_INDEX=https://download.pytorch.org/whl/rocm7.2", self.live)
        self.assertIn("ARG TORCH_VERSION=2.13.0+rocm7.2", self.live)
        self.assertIn("ARG TORCHVISION_VERSION=0.28.0+rocm7.2", self.live)
        self.assertIn("ARG TORCHAUDIO_VERSION=2.11.0+rocm7.2", self.live)
        self.assertIn("grep -vE '^(torch|torchvision|torchaudio)([^a-z_-]|$)' /opt/ComfyUI/requirements.txt > /tmp/requirements.txt", self.live)
        # wheels/ in the build context makes the torch install local; otherwise TORCH_INDEX
        self.assertIn("RUN --mount=type=bind,source=wheels,target=/build/wheels", self.live)
        self.assertNotIn("source=.,target=/build", self.live)   # adapter edits must not rebuild the pip layer
        self.assertTrue((ROOT / "engines/comfyui/wheels").is_dir())   # the mount source exists in a clean checkout
        self.assertIn('if ls /build/wheels/torch-*.whl >/dev/null 2>&1; then', self.live)
        self.assertIn("--find-links /build/wheels --index-url \"$PYPI_INDEX\"", self.live)
        self.assertIn('--index-url "$TORCH_INDEX" --extra-index-url "$PYPI_INDEX"', self.live)
        self.assertIn('"torch==${TORCH_VERSION}" "torchvision==${TORCHVISION_VERSION}" "torchaudio==${TORCHAUDIO_VERSION}"', self.live)

    def test_the_gfx1151_runtime_setting_is_in_the_image_and_the_hip_build_is_asserted(self):
        self.assertIn("HSA_USE_SVM=0", self.live)
        self.assertIn("assert torch.version.hip", self.live)
        self.assertIn("import comfy_kitchen", self.live)
        self.assertIn("--network=none /usr/local/bin/python3 -c", self.live)
        self.assertIn("pip check", self.live)
        # the ROCm torch libraries need libatomic (import torch fails on the slim base without it)
        self.assertIn("libgomp1 libatomic1", self.live)

    def test_the_shared_adapter_and_platform_label(self):
        self.assertIn("COPY raytone-comfyui /usr/local/bin/raytone-comfyui", self.live)
        self.assertIn("chmod 0755 /usr/local/bin/raytone-comfyui", self.live)
        self.assertIn("org.raytone.models.engine=comfyui", self.live)
        self.assertIn("org.raytone.models.platform=amd-gfx1151", self.live)
        self.assertIn("ENTRYPOINT []", self.live)


if __name__ == "__main__":
    unittest.main()
