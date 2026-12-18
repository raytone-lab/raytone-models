"""Engine adapters: a validated Spec becomes the `docker run` argv the privileged helper executes.

The container gets the GPU through CDI, the model store read-only, a per-instance cache it may
write (compile caches, vLLM's packed tables), its port on loopback only, and no host namespaces.
It runs as the dedicated engine user with no capabilities: nothing it writes to the host cache
can be a root-owned setuid file, and the cache belongs to that user alone.
"""
import json

from . import spec as spec_mod

CONTAINER_PORT = 8000
# where each engine says it is up; the OpenAI-compatible ones answer /v1/models
HEALTH = {"comfyui": "/system_stats", "funasr": "/asr/health", "qwen-tts": "/health", "acestep": "/health"}
# engines that serve no OpenAI API: never listed to agents or routed to by the router
NOT_CHAT = {"comfyui", "funasr", "qwen-tts", "acestep"}


def serves_chat(engine, role=""):
    return engine not in NOT_CHAT and role not in ("asr", "embedding")


def health_path(engine):
    return HEALTH.get(engine, "/v1/models")


def _engine_args(args):
    out = []
    for k in sorted(args):
        v = args[k]
        if v is True:
            out.append(f"--{k}")
        elif isinstance(v, (dict, str)) and k.endswith(("-config", "-per-prompt")):
            obj = json.loads(v) if isinstance(v, str) else v
            out += [f"--{k}", json.dumps(obj, separators=(",", ":"), sort_keys=True)]
        else:
            out += [f"--{k}", str(v)]
    return out


def docker_argv(spec, *, store, cache, user, groups):
    uid, gid = user
    if uid == 0 or gid == 0:
        raise ValueError("the engine never runs as root")
    argv = [
        "docker", "run", "--rm", "--name", f"raytone-{spec.id}",
        f"--user={uid}:{gid}",
        *[f"--group-add={g}" for g in groups],
        "--pull=never",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--device=nvidia.com/gpu=all",
        "--shm-size=16g",
        f"--publish=127.0.0.1:{spec.port}:{CONTAINER_PORT}",
        f"--volume={store}:/hf:ro",
        f"--volume={cache}:/cache",
        "--env=HF_HOME=/hf",
        # Transformers writes dynamic modules even offline. Keep them in the instance cache.
        "--env=HF_MODULES_CACHE=/cache/huggingface/modules",
        "--env=HF_HUB_OFFLINE=1",
        "--env=HOME=/cache",
        "--env=USER=raytone-engine",      # no passwd entry for the uid inside the image
        "--env=LOGNAME=raytone-engine",
        "--env=XDG_CACHE_HOME=/cache",
        "--env=VLLM_CACHE_ROOT=/cache/vllm",
        "--env=TRITON_CACHE_DIR=/cache/triton",
        "--env=TORCHINDUCTOR_CACHE_DIR=/cache/inductor",
        f"--label=org.raytone.models.id={spec.id}",
    ]
    if spec.memory_gib:
        argv += [f"--memory={spec.memory_gib}g", f"--memory-swap={spec.memory_gib}g"]
    argv += [f"--env={k}={v}" for k, v in sorted(spec.env.items())]
    if spec.engine == "funasr":
        # asr_server v4 reads ASR_* env only (no CLI args): port, the model root
        # (the store snapshot keeps the iic/<name> layout), a writable upload dir
        # (the engine user owns /cache), and the engine args as env
        argv += [f"--env=ASR_PORT={CONTAINER_PORT}",
                 f"--env=ASR_MODEL_ROOT=/hf/hub/{spec.model}",
                 "--env=ASR_UPLOAD_DIR=/cache/uploads"]
        if "device" in spec.args:
            argv.append(f"--env=ASR_DEVICE={spec.args['device']}")
        if spec.args.get("preload") is True:
            argv.append("--env=ASR_PRELOAD=1")
    if spec.engine == "qwen-tts":
        # tts_server v4 reads TTS_* env (no CLI args). Defaults are owned here and
        # skipped for any name the instance set: docker takes the last --env= for
        # a name, and spec.env was already appended above, so user values must not
        # be repeated after them.
        defaults = {"TTS_PORT": str(CONTAINER_PORT),
                    "TTS_MODEL_DIR": f"/hf/hub/{spec.model}",
                    "TTS_DEVICE": "cuda:0", "TTS_DTYPE": "bfloat16",
                    "TTS_ATTN_IMPL": "sdpa"}
        argv += [f"--env={k}={v}" for k, v in sorted(defaults.items()) if k not in spec.env]
    if spec.engine == "acestep":
        # ace_server reads ACE_* env (no CLI args); defaults owned here
        defaults = {"ACE_PORT": str(CONTAINER_PORT),
                    "ACE_MODEL_ROOT": f"/hf/hub/{spec.model}",
                    "ACE_DEVICE": "cuda:0"}
        argv += [f"--env={k}={v}" for k, v in sorted(defaults.items()) if k not in spec.env]
    # a locally built image has no registry digest; its image ID pins it
    argv.append(spec.image.split("@", 1)[1] if spec_mod.is_local(spec.image) else spec.image)
    if spec.engine == "vllm":
        argv += [f"/hf/hub/{spec.model}", "--served-model-name", spec.served_name,
                 "--host", "0.0.0.0", "--port", str(CONTAINER_PORT)]
        argv += _engine_args(spec.args)
        return argv
    if spec.engine == "sglang":
        # the module rather than an image's entrypoint script: NGC and LMSYS images both have it
        argv += ["python3", "-m", "sglang.launch_server", "--model-path", f"/hf/hub/{spec.model}",
                 "--served-model-name", spec.served_name, "--host", "0.0.0.0", "--port", str(CONTAINER_PORT),
                 "--enable-metrics"]
        argv += _engine_args(spec.args)
        return argv
    if spec.engine == "llamacpp":
        args = dict(spec.args)
        model = f"/hf/hub/{spec.model}/{args.pop('model-file')}"
        mmproj = args.pop("mmproj-file", None)
        argv += ["llama-server", "-m", model] + (["--mmproj", f"/hf/hub/{spec.model}/{mmproj}"] if mmproj else [])
        argv += ["--alias", spec.served_name, "--host", "0.0.0.0", "--port", str(CONTAINER_PORT), "--metrics"]
        argv += _engine_args(args)
        return argv
    if spec.engine == "comfyui":
        argv += ["raytone-comfyui", "--models", f"/hf/hub/{spec.model}", "--port", str(CONTAINER_PORT)]
        argv += _engine_args(spec.args)
        return argv
    if spec.engine == "funasr":
        # the venv interpreter, not the system python3 (which has no funasr)
        argv += ["/opt/asr/bin/python", "/app/asr_server.py"]
        return argv
    if spec.engine == "qwen-tts":
        # NGC base: system python3 already carries torch; the server module by path
        argv += ["python3", "/app/tts_server.py"]
        return argv
    if spec.engine == "acestep":
        argv += ["python3", "/app/ace_server.py"]
        return argv
    raise ValueError(f"no adapter for engine {spec.engine}")


def health_url(spec):
    return f"http://127.0.0.1:{spec.port}{health_path(spec.engine)}"
