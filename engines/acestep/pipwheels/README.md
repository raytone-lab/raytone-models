# Optional offline wheels for the adapter stack of `Dockerfile.amd-gfx1151`

Put the cp313 manylinux x86_64 wheel closure of fastapi, uvicorn, soundfile,
transformers==4.57.3 and diffsynth==2.2.4 here (pip download on a host with PyPI access) to
install them offline from the build context; with this directory empty the build fetches the
same requirements from `PYPI_INDEX` instead. The directory itself is kept in the repository so
the Dockerfile can bind-mount it (`--mount=type=bind,source=pipwheels,target=/build/pipwheels`).
