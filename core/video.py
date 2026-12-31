"""Video generation with MiniMax H3 on a ComfyUI instance.

workflow() builds H3's text-to-video graph in ComfyUI's API format, following Comfy-Org's
template (video_minimax_h3_t2v): the pruned int8 transformer, the NVFP4 text encoder, the video
and audio VAEs, and by default the 8-step turbo LoRA. generate() queues it, polls the history
until it finishes, and fetches the video into the user's folder. Output is JSON lines, like chat.
"""
import hashlib
import json
import pathlib
import time
import urllib.error
import urllib.parse
import urllib.request

FILES = {
    "unet": "minimax_h3_fl2va_pruned_int8_convrot.safetensors",
    "clip": "qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors",
    "vae": "minimax_h3_video_vae_fp16.safetensors",
    "audio_vae": "minimax_h3_audio_vae_fp32.safetensors",
    "lora": "minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors",
    "lora2": "minimax_pi_h3_2step_fl2va_pruned_rank_64_fp16.safetensors",
    "lora4": "minimax_pi_h3_4step_fl2va_pruned_rank_64_fp16.safetensors",
}
# pi-H3 sigma tables. PROVENANCE (do not edit blindly):
# Extracted 2026-11-25 by spark-D/inference lane with extract_pi_sigmas.py using the REAL
# validated classes — comfy.model_sampling.ModelSamplingAV + CONST,
# set_parameters(shift=12.0, audio_shift=3.0) — and piFlow's get_piflow_schedule formula
# (steps, max_raw_t 0.93 for 2 steps / 0.96 for 4 steps, final_step_size_scale 0.6,
# min_raw_t 0.0), on ComfyUI 0.45.3 / torch 2.13.0+cu130, MiniMax-H3 int8 convrot base.
# Validated end-to-end on spark-D (GB10): six-scenario 720p matrix, all assertions green.
# RE-EXTRACT whenever piFlow schedule params, ComfyUI sampling classes, or the base model
# change. Values are fed to the core ManualSigmas node (exists since ComfyUI 0.37).
PI_SIGMAS = {
    2: "0.99376673,0.86533988,0.0",
    4: "0.99653977,0.96445131,0.89929742,0.69565219,0.0",
}
# 16:9 at H3's sizes, multiples of 32 (768p is the model's native short edge)
SIZES = {"480p": (864, 480), "768p": (1344, 768)}
OUT_DIR = pathlib.Path.home() / "Videos" / "Raytone"


class VideoError(RuntimeError):
    pass


def frames(seconds):
    """Frames at 24 fps, snapped up to the model's 17k+5 grid (5 s -> 124)."""
    n = max(5, round(seconds * 24))
    return n + (5 - n % 17) % 17


def workflow_sha256(wf):
    """The digest a GPU permit binds a ComfyUI task to: sha256 of the workflow as canonical JSON
    (sorted keys, no whitespace, UTF-8).  The engine's admission guard compares the submitted
    workflow's digest with the one the permit names; any change to the graph (prompt, size,
    frames, steps, seed, files) changes the digest."""
    return hashlib.sha256(json.dumps(wf, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
                          .encode("utf-8")).hexdigest()


def workflow(prompt, *, size="480p", seconds=5, seed=0, turbo=None, steps=None, files=FILES):
    if not isinstance(prompt, str) or not prompt.strip():
        raise VideoError("describe the video")
    if size not in SIZES:
        raise VideoError(f"size: one of {', '.join(SIZES)}")
    if not 1 <= seconds <= 15:
        raise VideoError("seconds: 1 to 15 (H3 is trained on about 5 to 15)")
    if turbo is not None and steps is not None:
        raise VideoError("pass either turbo=... (legacy 8-step) or steps=2/4 (pi-H3), not both")
    if turbo is None and steps is None:
        turbo = True
    if steps is not None:
        if steps not in PI_SIGMAS:
            raise VideoError("steps: 2 or 4 (pi-H3)")
        return _workflow_pi(prompt, size=size, seconds=seconds, seed=seed, steps=steps, files=files)
    return _workflow_legacy(prompt, size=size, seconds=seconds, seed=seed, turbo=bool(turbo), files=files)


def _workflow_pi(prompt, *, size, seconds, seed, steps, files):
    width, height = SIZES[size]
    lora = files["lora2"] if steps == 2 else files["lora4"]
    return {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": files["unet"], "weight_dtype": "default"}},
        "2": {"class_type": "MiniMaxH3SigmaShift", "inputs": {"model": ["1", 0], "shift_video": 12.0, "shift_audio": 3.0}},
        "3": {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["2", 0], "lora_name": lora, "strength_model": 1.0}},
        "4": {"class_type": "CLIPLoader", "inputs": {"clip_name": files["clip"], "type": "minimax", "device": "default"}},
        "5": {"class_type": "VAELoader", "inputs": {"vae_name": files["vae"]}},
        "6": {"class_type": "VAELoader", "inputs": {"vae_name": files["audio_vae"]}},
        "7": {"class_type": "MiniMaxH3ImageToVideo", "inputs": {"clip": ["4", 0], "vae": ["5", 0], "prompt": prompt,
                                                                 "width": width, "height": height, "length": frames(seconds)}},
        "8": {"class_type": "KSamplerSelect", "inputs": {"sampler_name": "euler"}},
        "9": {"class_type": "ManualSigmas", "inputs": {"sigmas": PI_SIGMAS[steps]}},
        "10": {"class_type": "BasicGuider", "inputs": {"model": ["3", 0], "conditioning": ["7", 0]}},
        "11": {"class_type": "RandomNoise", "inputs": {"noise_seed": seed}},
        "12": {"class_type": "SamplerCustomAdvanced", "inputs": {"noise": ["11", 0], "guider": ["10", 0],
                                                                  "sampler": ["8", 0], "sigmas": ["9", 0],
                                                                  "latent_image": ["7", 1]}},
        "13": {"class_type": "VAEDecode", "inputs": {"samples": ["12", 0], "vae": ["5", 0]}},
        "14": {"class_type": "VAEDecodeAudio", "inputs": {"samples": ["12", 0], "vae": ["6", 0]}},
        "15": {"class_type": "CreateVideo", "inputs": {"images": ["13", 0], "audio": ["14", 0], "fps": 24}},
        "16": {"class_type": "SaveVideo", "inputs": {"video": ["15", 0], "filename_prefix": "video/pi-H3",
                                                      "format": "auto", "codec": "auto"}},
    }


def _workflow_legacy(prompt, *, size, seconds, seed, turbo, files):
    width, height = SIZES[size]
    model = ["2", 0] if turbo else ["1", 0]
    wf = {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": files["unet"], "weight_dtype": "default"}},
        "3": {"class_type": "CLIPLoader", "inputs": {"clip_name": files["clip"], "type": "minimax", "device": "default"}},
        "4": {"class_type": "VAELoader", "inputs": {"vae_name": files["vae"]}},
        "5": {"class_type": "VAELoader", "inputs": {"vae_name": files["audio_vae"]}},
        "6": {"class_type": "MiniMaxH3ImageToVideo", "inputs": {"clip": ["3", 0], "vae": ["4", 0], "prompt": prompt,
                                                                 "width": width, "height": height, "length": frames(seconds)}},
        "7": {"class_type": "BasicGuider", "inputs": {"model": model, "conditioning": ["6", 0]}},
        "8": {"class_type": "KSamplerSelect", "inputs": {"sampler_name": "res_multistep"}},
        "9": {"class_type": "BasicScheduler", "inputs": {"model": model, "scheduler": "simple", "steps": 8 if turbo else 20,
                                                          "denoise": 1.0}},
        "10": {"class_type": "RandomNoise", "inputs": {"noise_seed": seed}},
        "11": {"class_type": "SamplerCustomAdvanced", "inputs": {"noise": ["10", 0], "guider": ["7", 0], "sampler": ["8", 0],
                                                                  "sigmas": ["9", 0], "latent_image": ["6", 1]}},
        "12": {"class_type": "VAEDecode", "inputs": {"samples": ["11", 0], "vae": ["4", 0]}},
        "13": {"class_type": "VAEDecodeAudio", "inputs": {"samples": ["11", 0], "vae": ["5", 0]}},
        "14": {"class_type": "CreateVideo", "inputs": {"images": ["12", 0], "audio": ["13", 0], "fps": 24}},
        "15": {"class_type": "SaveVideo", "inputs": {"video": ["14", 0], "filename_prefix": "video/MiniMax_H3",
                                                      "format": "auto", "codec": "auto"}},
    }
    if turbo:
        wf["2"] = {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["1", 0], "lora_name": files["lora"],
                                                                   "strength_model": 1.0}}
    return wf


def _call(base, path, body=None, timeout=30):
    req = urllib.request.Request(base.rstrip("/") + path, json.dumps(body).encode() if body is not None else None,
                                 {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def accelerated_steps(base):
    """Accelerated H3 workflows supported by this instance, fastest first."""
    loader = "LoraLoaderModelOnly"
    try:
        info = json.loads(_call(base, "/object_info/" + loader, timeout=2))
        names = info[loader]["input"]["required"]["lora_name"][0]
        if not isinstance(names, list):
            raise ValueError("invalid LoRA list")
        pi_steps = [steps for steps in PI_SIGMAS if FILES[f"lora{steps}"] in names]
        if pi_steps:
            for node in ("MiniMaxH3SigmaShift", "ManualSigmas"):
                if node not in json.loads(_call(base, "/object_info/" + node, timeout=2)):
                    pi_steps = []
                    break
        return pi_steps + ([8] if FILES["lora"] in names else [])
    except (OSError, KeyError, IndexError, TypeError, ValueError) as exc:
        raise VideoError("Could not read the video model’s generation modes.") from exc


def _refusal(e):
    try:
        d = json.loads(e.read())
    except ValueError:
        return str(e)
    details = [f"{err.get('message')}: {err.get('details')}" for n in (d.get("node_errors") or {}).values()
               for err in n.get("errors", [])]
    return "; ".join(details) or (d.get("error") or {}).get("message") or str(e)


def cancel(base, pid):
    """Take a job off ComfyUI: out of the queue if it waits, interrupted if it runs."""
    for path, body in (("/queue", {"delete": [pid]}), ("/interrupt", {"prompt_id": pid})):
        try:
            _call(base, path, body, timeout=10)
        except (OSError, ValueError):
            pass


def generate(base, wf, out_dir=OUT_DIR, *, poll=1.0, timeout=3600, emit=print, stop=None):
    """stop() is asked between polls; when it answers true the job is cancelled on ComfyUI too."""
    t0 = time.time()
    try:
        pid = json.loads(_call(base, "/prompt", {"prompt": wf, "client_id": "raytone-models"}))["prompt_id"]
    except urllib.error.HTTPError as e:
        raise VideoError(f"ComfyUI refused the workflow: {_refusal(e)}") from None
    except (OSError, ValueError, KeyError) as e:
        raise VideoError(f"ComfyUI did not answer: {e}") from None
    emit({"state": "queued", "prompt_id": pid})
    while True:
        if stop and stop():
            cancel(base, pid)
            raise VideoError("stopped")
        if time.time() - t0 > timeout:
            cancel(base, pid)
            raise VideoError(f"no video after {timeout} s")
        try:
            h = json.loads(_call(base, f"/history/{urllib.parse.quote(pid)}")).get(pid)
        except (TimeoutError, urllib.error.URLError) as e:
            # Loading weights on a busy machine can stall the status endpoint.
            # The queued prompt still belongs to us. Poll the same ID up to the job deadline.
            if isinstance(e, TimeoutError) or isinstance(getattr(e, "reason", None), TimeoutError):
                h = None
            else:
                raise VideoError(f"ComfyUI did not answer: {e}") from None
        except (OSError, ValueError) as e:
            raise VideoError(f"ComfyUI did not answer: {e}") from None
        if h:
            break
        emit({"state": "running", "elapsed": round(time.time() - t0, 1)})
        time.sleep(poll)
    status = h.get("status") or {}
    if status.get("status_str") == "error":
        msg = next((m[1].get("exception_message") for m in status.get("messages", [])
                    if m and m[0] == "execution_error"), "generation failed")
        raise VideoError(str(msg).strip())
    files = [f for out in h.get("outputs", {}).values() for f in out.get("images", []) + out.get("videos", [])
             if isinstance(f, dict) and f.get("type") == "output"]
    if not files:
        raise VideoError("ComfyUI finished without a video")
    f = files[0]
    q = urllib.parse.urlencode({"filename": f["filename"], "subfolder": f.get("subfolder", ""), "type": "output"})
    try:
        data = _call(base, f"/view?{q}", timeout=120)
        out_dir = pathlib.Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / (time.strftime("%Y%m%d-%H%M%S-") + pathlib.Path(f["filename"]).name)
        path.write_bytes(data)
    except (OSError, ValueError) as e:
        raise VideoError(f"the video was made but could not be saved: {e}") from None
    emit({"done": str(path), "seconds": round(time.time() - t0, 1)})
    return path
