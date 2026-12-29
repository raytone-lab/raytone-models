# Optional offline wheels for `Dockerfile.amd-gfx1151`

Put the cp313 ROCm 7.2 wheels here (torch, torchvision, torchaudio, triton_rocm) to install
them offline from the build context; with this directory empty the build fetches the same
pinned versions from `TORCH_INDEX` instead. The directory itself is kept in the repository so
the Dockerfile can bind-mount it (`--mount=type=bind,source=wheels,target=/build/wheels`).
