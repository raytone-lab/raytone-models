"""Engine adapters: a validated Spec becomes the `docker run` argv the privileged helper executes.

The container gets the GPU through CDI when needed, the model store read-only, and a cache it may
write (compile caches, vLLM's packed tables), its port on loopback only, and no host namespaces.
It runs as the dedicated engine user with no capabilities: nothing it writes to the host cache
can be a root-owned setuid file, and the cache belongs to that user alone.
"""
import json

from . import spec as spec_mod

CONTAINER_PORT = 8000
# where each engine says it is up; the OpenAI-compatible ones answer /v1/models
HEALTH = {"comfyui": "/system_stats", "funasr": "/asr/health", "qwen-tts": "/health", "acestep": "/health",
          "tensorfold": "/health", "qwenimage": "/health", "moss": "/health", "yue2": "/health"}
HEALTH.update(dict.fromkeys(spec_mod.SCENE_CPU, "/health"))
# engines that serve no chat API: never listed to agents or routed to by the router
NOT_CHAT = {"comfyui", "funasr", "qwen-tts", "acestep", "qwenimage", "moss", "yue2"} | spec_mod.SCENE_CPU


def serves_chat(engine, role=""):
    return engine not in NOT_CHAT and role not in ("asr", "embedding", "ocr", "rerank")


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


def _gpu_args(spec, platform):
    """The device line of `docker run`: CPU engines get no device; an AMD gfx1151 host gets the
    KFD node and the one render node certified for its PCI function; everything else keeps the
    historical NVIDIA CDI device."""
    if spec.engine in spec_mod.SCENE_CPU:
        return ["--cpus=4"]
    if platform is not None and platform.is_amd:
        if spec.engine not in AMD_ENGINES:
            raise ValueError(f"engine {spec.engine} has no AMD gfx1151 profile")
        return ["--device=/dev/kfd", f"--device={platform.render_node}"]
    return ["--device=nvidia.com/gpu=all"]


# Engines with an AMD gfx1151 (ROCm/HIP) image path. Anything else on an AMD host is refused
# rather than falling through to the NVIDIA defaults below (CUDA flags, CDI, NGC base images).
AMD_ENGINES = frozenset(spec_mod.SCENE_CPU | {"llamacpp", "comfyui"})


def docker_argv(spec, *, store, cache, user, groups, platform=None):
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
        *_gpu_args(spec, platform),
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
    # The amd64 CPU image runs the Python server as PID 1. It handles SIGINT,
    # while the default SIGTERM leaves Docker waiting until its kill timeout.
    if spec.engine in spec_mod.SCENE_CPU and spec.image.startswith("raytone/scene-cpu-amd64@"):
        argv.append("--stop-signal=SIGINT")
    if spec.memory_gib:
        argv += [f"--memory={spec.memory_gib}g", f"--memory-swap={spec.memory_gib}g"]
    argv += [f"--env={k}={v}" for k, v in sorted(spec.env.items())]
    if spec.engine == "ds4":
        # the patched ds4-server keeps weights fully resident: pinned staging + 4 GB memory floor
        defaults = {"DS4_VQ_PINNED": "1", "DS4_AVAIL_FLOOR_GB": "4"}
        argv += [f"--env={k}={v}" for k, v in sorted(defaults.items()) if k not in spec.env]
    if spec.engine == "qwenimage":
        defaults = {"QWENIMG_PORT": str(CONTAINER_PORT), "QWENIMG_MODEL": f"/hf/hub/{spec.model}"}
        argv += [f"--env={k}={v}" for k, v in sorted(defaults.items()) if k not in spec.env]
    if spec.engine == "tensorfold":
        # TensorFold reads TF_* switches; these are the TP1 startup set measured on 77.35.
        defaults = {"TENSORFOLD_NO_UPDATE_CHECK": "1", "TENSORFOLD_NO_LIVE": "1",
                    "CUDA_DEVICE_ORDER": "PCI_BUS_ID", "TF_BIN": "/usr/local/bin/tensorfold-native",
                    "TF_GLM_RANK": "0", "TF_GLM_WORLD": "1", "TF_CUDA_DEVICE": "0",
                    "TF_KV_PAGES": "on", "TF_KV_SHARE": "2", "TF_GLM_L2PF": "1", "TF_GLM_L2PF_SITES": "f",
                    "TF_GLM_ABSORB_MMA": "1", "TF_GLM_DENSE_BITS": "8", "TF_GLM_HEAD_BITS": "8",
                    "TF_GLM_CLEAR_THINKING": "1", "TF_GLM_CE_EXCHANGE": "0", "TF_GLM_W8A8": "0",
                    "TENSORFOLD_MEMORY_RESERVE_GIB": "2.0", "TENSORFOLD_PREFILL_SHARE": "0.68",
                    "TF_ROCE": "0", "TF_GLM_HOST_CACHE_GIB": "0"}
        argv += [f"--env={k}={v}" for k, v in sorted(defaults.items()) if k not in spec.env]
        argv += ["--entrypoint", "/usr/local/bin/tensorfold-native"]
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
    if spec.engine in ("yue2", "moss"):
        # the media server reads MEDIA_* env; the model root is the store snapshot
        defaults = {"MEDIA_PORT": str(CONTAINER_PORT),
                    "MEDIA_MODEL_ROOT": f"/hf/hub/{spec.model}",
                    "MEDIA_OUT": "/cache/out"}
        argv += [f"--env={k}={v}" for k, v in sorted(defaults.items()) if k not in spec.env]
    if spec.engine == "tensorfold-dsv41":
        # Mia-AiLab DeepSeek-V4.1-Flash-1214 (TensorFold native, 1.55bpw EXL3 mul1): the env the
        # validated start.sh passes (dsv41_engine_env, TP=1 defaults); prepared/sessions live under
        # the instance cache; the snapshot also carries engram/ and tf-assets/ next to the weights.
        snap = f"{store}/hub/{spec.model}"
        defaults = {
                    'TENSORFOLD_TOOL_GRAMMAR': '0',
                    'TF_DRAIN_S': '20',
                    'TF_DSV41_ADAPT_BYPASS': '0',
                    'TF_DSV41_ARENA': 'pack',
                    'TF_DSV41_ASSETS': '/assets',
                    'TF_DSV41_ATTN_SPLIT_P2': '1',
                    'TF_DSV41_BIAS_VL': '1',
                    'TF_DSV41_BOOT_TRACE': '1',
                    'TF_DSV41_BRANCHES': '1',
                    'TF_DSV41_BRANCHES_PRIO': 'side',
                    'TF_DSV41_BUCKET_VERIFY': '1',
                    'TF_DSV41_CALIB': 'zig',
                    'TF_DSV41_CALIB_DIR': '/cache/calib',
                    'TF_DSV41_COEF_LATE': '0',
                    'TF_DSV41_CONTEXT': '1048576',
                    'TF_DSV41_COPY_DRAFTER': '1',
                    'TF_DSV41_COPY_FIRST': '1',
                    'TF_DSV41_DENSE_GB10': '1',
                    'TF_DSV41_DEPTH_FAIR': '0.0',
                    'TF_DSV41_DEPTH_HOST_MS': '0.5',
                    'TF_DSV41_DEPTH_JOINT': '2',
                    'TF_DSV41_DRAFTS': '1',
                    'TF_DSV41_DRAFT_BATCH_PROJ': '1',
                    'TF_DSV41_DRAFT_CAPTURE': '1',
                    'TF_DSV41_DRAFT_CHAIN': '1',
                    'TF_DSV41_DRAFT_CHAIN_CUDA': '1',
                    'TF_DSV41_DRAFT_GRAPHS': '1',
                    'TF_DSV41_DRAFT_GRAPHS_MAX': '4',
                    'TF_DSV41_DRAFT_OVERLAP': '1',
                    'TF_DSV41_DRAFT_TEMP_ADAPT': '0',
                    'TF_DSV41_DSPARK_NARROW': '3',
                    'TF_DSV41_DSPARK_W2': '0',
                    'TF_DSV41_DSPARK_WIDTH': '5',
                    'TF_DSV41_DS_COMPACT': '1',
                    'TF_DSV41_DS_DRAFT_NUC': '1',
                    'TF_DSV41_DS_L2PF_MASK': '15',
                    'TF_DSV41_DS_NUC_GAMMA': '0.5',
                    'TF_DSV41_EMC': '0',
                    'TF_DSV41_ENGRAM_CACHE': '65536',
                    'TF_DSV41_ENGRAM_DIR': '/engram',
                    'TF_DSV41_ENGRAM_GATE': '1',
                    'TF_DSV41_ENGRAM_KEEPALIVE_MS': '25',
                    'TF_DSV41_ENGRAM_REAP_BATCH': '1',
                    'TF_DSV41_ENGRAM_WARM': '1',
                    'TF_DSV41_ENGRAM_WKV_SHARD': '1',
                    'TF_DSV41_EXPERT_TOPP': '0.85',
                    'TF_DSV41_EX_STACKS': '1',
                    'TF_DSV41_FLOAT_LINEAR': '1',
                    'TF_DSV41_FLOOR_GIB': '3.5',
                    'TF_DSV41_FLOOR_HARD_GIB': '1.5',
                    'TF_DSV41_FORMS_INPLACE': '1',
                    'TF_DSV41_GM_FP8': '1',
                    'TF_DSV41_GM_V2': '1',
                    'TF_DSV41_GM_V3': '1',
                    'TF_DSV41_GRAMMAR': '1',
                    'TF_DSV41_GRAPHS': '1',
                    'TF_DSV41_GRAPHS_MAX': '6',
                    'TF_DSV41_GRAPH_FLOOR_GIB': '2.0',
                    'TF_DSV41_GREEDY_GPU': '1',
                    'TF_DSV41_HYBRID_SPARK': '0',
                    'TF_DSV41_IMAGES': 'native',
                    'TF_DSV41_INDEX_BOUND': '1',
                    'TF_DSV41_INDEX_BUDGET_MIB': '64',
                    'TF_DSV41_KV_NORM_STORE': '1',
                    'TF_DSV41_KV_SKIP_CLEAN_SYNC': '1',
                    'TF_DSV41_KV_SPLIT': '0',
                    'TF_DSV41_KV_SPLIT_COMPACT': '1',
                    'TF_DSV41_KV_SPLIT_DEDUP': '1',
                    'TF_DSV41_KV_SPLIT_EARLY': '1',
                    'TF_DSV41_KV_SPLIT_HISTORY': '1',
                    'TF_DSV41_L2PF': '0',
                    'TF_DSV41_L2PF_ENGRAM_LATE': '1',
                    'TF_DSV41_L2PF_F2': '1',
                    'TF_DSV41_L2PF_F_MB': '11',
                    'TF_DSV41_L2PF_HEAD_MB': '16',
                    'TF_DSV41_L2PF_MB': '12',
                    'TF_DSV41_L2PF_O_MB': '16',
                    'TF_DSV41_L2PF_PACE_GBPS': '150',
                    'TF_DSV41_L2PF_X_MB': '16',
                    'TF_DSV41_LIN2': '1',
                    'TF_DSV41_LIN2_CLUSTER': '0',
                    'TF_DSV41_LOOKUP': '1',
                    'TF_DSV41_LOOKUP_MIN': '4',
                    'TF_DSV41_MARGIN_CAL': '1',
                    'TF_DSV41_MARKOV_FP8': '1',
                    'TF_DSV41_MARKOV_FULL': '2',
                    'TF_DSV41_MEMORY_GUARD': '1',
                    'TF_DSV41_MHC_DEFER': '1',
                    'TF_DSV41_MHC_PFDEC': '0',
                    'TF_DSV41_MHC_PROJ_DEFER': '14',
                    'TF_DSV41_MHC_PROJ_MIN_ROWS': '1',
                    'TF_DSV41_MHC_SITE_ROWS': '512',
                    'TF_DSV41_NUCLEUS': '64',
                    'TF_DSV41_OWN_PREFILL': '1',
                    'TF_DSV41_PAGED_ROPE': '1',
                    'TF_DSV41_PAGED_ROPE_MIB': '64',
                    'TF_DSV41_PF_DENSE': 'fused',
                    'TF_DSV41_PF_DENSE_FP8': '1',
                    'TF_DSV41_PF_OVERLAP': '0',
                    'TF_DSV41_PF_OVERLAP_SITE': '0',
                    'TF_DSV41_POOL_TOKENS': '1048576',
                    'TF_DSV41_PREDICTION': '1',
                    'TF_DSV41_PREDICTION_MAX': '65536',
                    'TF_DSV41_PREFETCH_AHEAD': '1',
                    'TF_DSV41_PREFILL': 'replay',
                    'TF_DSV41_PREFILL_DECODE_ROWS': '512',
                    'TF_DSV41_PREFILL_PIECES': '1',
                    'TF_DSV41_PREFILL_ROWS': '1024',
                    'TF_DSV41_PREPARED': '/cache/prepared',
                    'TF_DSV41_PREPARED_WRITE': '1',
                    'TF_DSV41_PROGRAMS_MAX': '24',
                    'TF_DSV41_R1': '1',
                    'TF_DSV41_RG_NARROW4': '15',
                    'TF_DSV41_ROUND_GRAPH': '1',
                    'TF_DSV41_ROUTER_GROUP_ROT': '1',
                    'TF_DSV41_ROWS_CAP': '24',
                    'TF_DSV41_SAMPLED_CAL': '1',
                    'TF_DSV41_SAMPLING': '1',
                    'TF_DSV41_SAMP_BATCH': '1',
                    'TF_DSV41_SCHEMA_PROMPT': '1',
                    'TF_DSV41_SERVE_DIP_GIB': '1.0',
                    'TF_DSV41_SESSIONS': '1',
                    'TF_DSV41_SESSION_DISK': '/cache/sessions',
                    'TF_DSV41_SESSION_DISK_GIB': '64',
                    'TF_DSV41_SESSION_DISK_MIN': '1024',
                    'TF_DSV41_SESSION_RAM_MIB': '32',
                    'TF_DSV41_SESSION_SLOTS': '1',
                    'TF_DSV41_SESSION_STAGING_MIB': '16',
                    'TF_DSV41_SHORT_IDX_SKIP': '1',
                    'TF_DSV41_SLOTS': '4',
                    'TF_DSV41_SLOT_DRAFTS': '1',
                    'TF_DSV41_SPEC_DRAFT': '1',
                    'TF_DSV41_SPEC_NUCLEUS': '1',
                    'TF_DSV41_STALL_EXIT_S': '300',
                    'TF_DSV41_STREAM_BUDGET_MIB': '64',
                    'TF_DSV41_STREAM_RB': '2',
                    'TF_DSV41_VISION_MAX_IMAGES': '50',
                    'TF_DSV41_VISION_MAX_ROWS': '40000',
                    'TF_DSV41_VISION_NATIVE': '1',
                    'TF_DSV41_X3LD_EPI': '1',
                    'TF_EXPERIMENTAL': 'deepseek',
                    'TF_SSE_KEEPALIVE_S': '15',
                    'TF_SSE_PACE': '1',
                    'TF_TP_DEVICE': '0',
                    'TF_TP_RANK': '0',
                    'TF_TP_WORLD': '1',
                }
        if "context" in spec.args:
            defaults["TF_DSV41_CONTEXT"] = str(spec.args["context"])
        if "parallel" in spec.args:
            defaults["TF_DSV41_SLOTS"] = str(spec.args["parallel"])
        argv += [f"--volume={snap}:/model:ro", f"--volume={snap}/engram:/engram:ro",
                 f"--volume={snap}/tf-assets:/assets:ro"]
        argv += [f"--env={k}={v}" for k, v in sorted(defaults.items()) if k not in spec.env]
    # a locally built image has no registry digest; its image ID pins it
    argv.append(spec.image.split("@", 1)[1] if spec_mod.is_local(spec.image) else spec.image)
    if spec.engine in spec_mod.SCENE_CPU:
        return argv + ["/opt/asr/bin/python", "/app/scene_server.py", spec.engine, f"/hf/hub/{spec.model}"]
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
        # the AMD gfx1151 image runs llama-server behind llama-server-guard, which hard-clamps
        # the generation length of every request to the permit's --n-predict value
        entry = "llama-server-guard" if spec.image.startswith("raytone/llamacpp-amd-gfx1151@") else "llama-server"
        argv += [entry, "-m", model] + (["--mmproj", f"/hf/hub/{spec.model}/{mmproj}"] if mmproj else [])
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
    if spec.engine == "tensorfold":
        args = dict(spec.args)
        drafter = args.pop("drafter", None)
        argv += ["serve", f"/hf/hub/{spec.model}", "--name", spec.served_name,
                 "--host", "0.0.0.0", "--port", str(CONTAINER_PORT),
                 "--no-update-check", "--chat-template", f"/hf/hub/{spec.model}/chat_template.jinja"]
        if drafter:
            argv += ["--drafter", drafter]
        argv += _engine_args(args)
        return argv
    if spec.engine == "qwenimage":
        argv += ["/opt/qwenimg/venv/bin/python", "/app/server.py"]
        return argv
    if spec.engine == "yue2":
        argv += ["python3", "/app/yue2_server.py"]
        return argv
    if spec.engine == "moss":
        argv += ["python3", "/app/moss_server.py"]
        return argv
    if spec.engine == "ds4":
        args = dict(spec.args)
        base = f"/hf/hub/{spec.model}"
        argv += ["/usr/local/bin/ds4-server", "--cuda",
                 "-m", f"{base}/{args.pop('model-file')}",
                 "--zchain", f"{base}/{args.pop('zchain')}",
                 "--engram-dir", f"{base}/{args.pop('engram-dir')}",
                 "--posttrain", f"{base}/{args.pop('posttrain')}",
                 "--vision-gguf", f"{base}/{args.pop('vision-gguf')}",
                 "--mem-budget-mb", str(args.pop("mem-budget-mb", 110000)),
                 "--host", "0.0.0.0", "--port", str(CONTAINER_PORT)]
        argv += _engine_args(args)
        return argv
    if spec.engine == "tensorfold-dsv41":
        argv += ["tensorfold-dsv41", "serve", "/model", "--host", "0.0.0.0",
                 "--port", str(CONTAINER_PORT), "--name", spec.served_name]
        argv += _engine_args(spec.args)
        return argv
    raise ValueError(f"no adapter for engine {spec.engine}")


def health_url(spec):
    return f"http://127.0.0.1:{spec.port}{health_path(spec.engine)}"
