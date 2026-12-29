# Raytone Models

`app/` 为桌面端，`mobile/` 为移动端 H5 和网关，`core/` 为 Python 业务包。外部 CLI 仍为 `raytone-models`。

[真机同屏协议](docs/SYNC-PROTOCOL.md) · [部署与回滚](docs/DEPLOYMENT.md) · [离线原型](RAYTONE-CHAT-HANDOFF.md)

A local model manager for [Omarchy](https://github.com/basecamp/omarchy): pick an inference engine,
download models from Hugging Face, run them, point Omarchy's coding agents at them, generate
video, and apply Raytone AI Lab's recipes (models, engines and parameters checked together on a
given machine).

First target: the NVIDIA Jetson AGX Thor ([Omarchy Thor T5000](https://github.com/raytone-lab/Omarchy-Thor-T5000)).
What ran there, with its numbers, is in [`docs/evidence/`](docs/evidence). The app's pages were
rendered there offscreen (Video with fixture data, the others from the live backend); clicking
through them in a desktop session is still to do.

## What it has

- **The app** (`raytone-models-app`) has seven pages including Quick start, Local models, Discover,
  Running, Chat, Agents and Engines. Switch between text and video in Chat. The app starts in
  dark mode by default. Settings lets you choose light, dark or system appearance and switch
  between English and 简体中文.
- **Quick start** shows the local combinations and their memory estimates. Review the
  installed models before starting. Stop the current group before choosing another one.
  **Benchmark** opens [model performance results](https://benchmark.raytone.com/) in your
  default browser. Devices without scene profiles show individual signed recipes in Quick start.
  The local presets are documented
  in [the desktop handoff](RAYTONE-CHAT-HANDOFF.md). Spark devices can opt into the
  [five standard scenes](recipes/standard/README.md) using a persistent signed catalog.
- **Agents** uses a switch for each connection. Click the name to open a connected agent.
  On RaytoneOS, turning on Raytone AI starts K3s and opens the workspace. Confirming shutdown
  stops the whole local K3s cluster including marketing applications, databases and sandboxes.
- **Running → Mini view** shows GPU activity and unified memory in a small window.
- **Chat history** stores local messages, drafts and video file paths in Qt Local Storage
  on this device. Delete entries from Chat history. This leaves generated video files on disk.
  Setting `RAYTONE_CHAT_TOKEN` selects the separate [offline sharing prototype](RAYTONE-CHAT-HANDOFF.md).
  Paired screens can see shared drafts before you send them.
- **Running → Inference monitor** lists registered instances. Select a row for details, pause on
  a sample or open a compact window. Both views share five minutes of in-memory samples.
  - The desktop launcher opens the inference monitor by default. Run
    `RAYTONE_MONITOR_OPEN=0 raytone-models-app` to start with it closed.
  - **Open window** starts with a borderless list of models and GPU and memory meters.
    Filled dots mark active or queued work. Drag the logo area to move and snap to an edge.
    Double-click to collapse or restore. The position and size mode are remembered.
    Click a row to focus on one model, scroll to browse or click the readout to return.
    Right-click anywhere or use the hover menu for pin, lock, collapse and close controls.
    The pin sends the monitor behind apps, recoverable via **Bring to front**.
    In single view, hover to pause rotation or use the lock to keep a view.
    Automatic mode follows new activity, rotates busy models every five seconds and holds the
    last view for three seconds before returning to system readings when idle.
  - Chat shows output tokens/s across requests, queue depth, KV cache and mean time to first
    token where supported. ComfyUI shows queue counts across clients. With Node.js 22+ it
    also shows the current sampler step for Raytone video requests. Decoding can take more time.
  - ACE-Step shows readiness and elapsed time for requests made with the sample button or
    `raytone-models music [--model NAME] < request.json > song.wav`. For example, use
    `{"prompt":"soft piano","duration":2}`. Direct engine requests have no task telemetry.
    The timer measures the request through audio delivery. Only the latest timing metadata is kept.
  - `raytone-models stats --gpu --media --json` includes media status and NVIDIA device 0
    busy time, temperature and power. These GPU readings are shared across models.
    Missing metrics appear as a dash.
- **The CLI** (`raytone-models`): everything the app does; listings take `--json`, chat and video
  stream JSON lines. The CLI supplies the desktop with model and engine state.
- **Engines**: vLLM, SGLang, llama.cpp and ComfyUI each run in a container as an unprivileged user
  with no capabilities, the model store read-only and the port on loopback only; their images are
  pinned by digest (or, when built on the device, by image ID) and never pulled at start. Ollama is
  the system's own service, used as it is:

  | Engine | Image | On the Thor |
  |---|---|---|
  | vLLM | `vllm/vllm-openai` v0.30.0 (and v0.25.1) | Qwen3.8 27B, Muse Glimmer 30B |
  | SGLang | NVIDIA's 26.05, or LMSYS's model images | Nemotron 3.5 Lightning (LMSYS image) |
  | llama.cpp | built on the device, CUDA 13.0 for sm_110 | GGUF (checked with Qwen3-0.6B Q4_K_M, 185-190 tokens/s) |
  | ComfyUI | built on the device on NVIDIA PyTorch 26.05 | MiniMax H3 text to video |
  | Ollama | the system's own service (its own library) | qwen3:1.7b, about 100 tokens/s |

- **A router** on `http://127.0.0.1:8090/v1`, OpenAI- and Anthropic-compatible (chat, completions,
  embeddings, messages, responses), that sends each request to the instance serving its model. The
  model name `local` is always the current model: the one started last (a model, a recipe, or
  `ollama run`), or the one chosen with `raytone-models use NAME` (Running's "Use for agents").
- **Agents → Raytone Console** opens the RDAI control panel at `https://raytone.lan/console`.
  Standalone mode keeps RDAI, PostgreSQL, Redis and required cluster services running.
  **Raytone AI** restores the full workspace and locks the Console switch until shutdown.
  Select either ready entry by name to reopen it. Closing a browser leaves K3s running.
  Neither switch enables K3s at boot or starts a model recipe.
- **First use on an existing RaytoneOS node** requires one full AI startup and a confirmed
  shutdown through Agents. Save work first. Shutdown records the node's optional workload
  UIDs and counts in `/var/lib/raytone-models/workspace-replicas.json` and scales those
  services to zero before stopping K3s. Managed sandbox pods stop, while claims and volumes
  remain. Keep this root-only file on its original node. Before downgrading to an older
  launcher, start AI to restore the replicas. Direct K3s starts reuse the last replica counts.
- **Agents** are connected once and never tied to a model: they get the router's address and the
  name `local`, so switching models needs no change to them. The context length is the engine's,
  set when the model starts; vLLM and SGLang refuse a longer request with an error the agent can act
  on (Ollama instead drops the start of it). OpenCode, Claude Code, Crush, Pi, Oh My Pi, Hermes,
  OpenClaw and Codex connect in one click (their own config files, restored byte for byte when switched off,
  OpenClaw once its own onboarding has installed its gateway, which stays in place); GitHub
  Copilot CLI, which reads its
  endpoint from the environment only, starts on them with `raytone-models agent-exec copilot` (the
  agent name on the Agents page). Gemini, Cursor and Muse Code cannot use a local endpoint, nor could Grok's
  CLI as installed.
- **Recipes**, signed by Raytone AI Lab (`ssh-keygen -Y`, verified offline):

  | Recipe | What | Checked on the Thor |
  |---|---|---|
  | `nemotron-35-lightning` | Nemotron 3.5 Lightning 30B-A3B NVFP4, DSpark, SGLang | about 130 tokens/s |
  | `raytone-studio` | Nemotron 3.5 Lightning + MiniMax H3 video | 480p 5 s video in 209 s while chat answers at 50-58 tokens/s |
  | `muse-glimmer-30b` | Muse Glimmer 30B NVFP4, DFlash, vLLM | about 32 tokens/s |
  | `qwen38-27b-coder` | Qwen3.8 27B NVFP4, MTP, 256K context, vLLM | 17-28 tokens/s on short prompts, 13 at a 170K prompt; needle recall to 170K |

  The language models' choices and parameters follow [Mia's AI Lab](https://mia-ai.net)'s single DGX
  Spark recipes, on engines that support the Thor's sm_110 (each recipe's `source` says what changed);
  MiniMax H3's files and graph follow Comfy-Org's text-to-video template.

## Install (Arch / Omarchy)

On the stock Omarchy 4.6.2 menu shipped with Raytone Thor, the package uses the
white and gold Raytone symbol for the **Super + Space** Raytone Models action.
It adapts the matching `Menu.qml` in place, so a package integrity check may flag
that file. Removal restores the original if the menu still matches. Other versions
and locally edited menus are left alone. The Dock and desktop icon are unchanged.

The package enables an [open Wi-Fi hotspot](hotspot/README.md) named after the device at
the next boot. Installation leaves the current network connected. You can turn off the
hotspot or join another network in the system Wi-Fi menu until the next reboot.

```
sudo pacman -S --needed python-huggingface-hub python-hf-xet    # hf, which downloads the models
cd packaging && makepkg -si
# once: the store's hub/ and xet/ belong to the user who downloads models
sudo install -d -o "$USER" -g "$USER" /var/lib/raytone-models/hf/hub /var/lib/raytone-models/hf/xet
systemctl --user enable --now raytone-models-router
# engines built on the device (each takes a while the first time)
raytone-models-build-engine comfyui
raytone-models-build-engine llamacpp
# the images the signed recipes pin (engines never pull at start: fetch them while online)
sudo docker pull vllm/vllm-openai@sha256:8a69ffad015f138d7170c4ddc429e230a3bc1c1719f67e14324749df200a4b90
sudo docker pull lmsysorg/sglang@sha256:a04d9a1a7ffe371b05230aecab001d4ba2bfa0e5c137bc56409ecc4cbc3ac864
# and a recipe's models
raytone-models recipe fetch raytone-studio
```

Models live in `/var/lib/raytone-models/hf`, a Hugging Face cache. Engines start through a small
privileged helper (polkit: local, active, wheel) that runs only what its checks accept. Over SSH,
where polkit does not let a remote session in, use `RAYTONE_MODELS_ELEVATE=sudo raytone-models ...`.

Hub searches, file listings and downloads use `https://hf-mirror.com` first. On a timeout,
connection failure, HTTP 408, 429 or 5xx, Raytone retries once on `https://huggingface.co`.
The transfer uses the same commit and file selection. The external `hf` client must report
a recognizable network or HTTP error for a transfer to switch. Authentication errors and
missing repositories do not trigger a retry. Set `HF_ENDPOINT=https://huggingface.co` to
use only the official Hub, or choose a custom endpoint to stay on that server. A configured
Hugging Face token can be sent to both hosts when using the default pair.

For the Spark N1x offline kit, import its weight snapshots and trees, verify the image archives
against their SHA-256 manifests, then load them with `docker load`. Record each local image's
actual ID in `/etc/raytone-models/engines.json` (for example, the `funasr` entry's `image`
is `raytone/funasr@sha256:…`). A recipe pinned to an image ID needs that exact build.
Run `raytone-models recipes --json` to check signatures and model availability. The package
installs its kit recipes under `recipes/kit/` so an upgrade can coexist with ISO-installed copies.

### Application updates

Devices can install from a [signed static OSS feed](docs/oss-updates.md). The first upgrade
from a v0.1.x client is manual. Both builds include the public verification key. ARM64 and x86_64 use separate feed URLs.
Pacman preserves locally modified feed settings during upgrades.

Settings (⚙) shows the locally installed version even when offline. **Automatic updates** is off
by default. If you enable it, the app checks once per launch and installs an eligible beta, RC or stable release
when idle. After a successful automatic install the interface reloads. There are no periodic checks
or automatic retries. If offline, check manually or reopen the app later.
The package lets local wheel members install updates without a password through two fixed
updater commands. Manual installation requires a signed feed and rechecks the selected version
before downloading. If the feed changes to a different version, check for updates again.
**Check for updates** always allows alpha versions
and lets you review the package before selecting **Install update**.
Use `raytone-models update verify --json` to test a signed feed without installing anything.
It downloads the package to a temporary directory even if the local version is current or newer.
A successful check returns `"verified": true` and removes the temporary download.
Terminal equivalents are `raytone-models update check --json` (or add `--automatic` to exclude
alpha) and `raytone-models update install TAG`.

Tag releases as `vMAJOR.MINOR.PATCH`, optionally followed by `-alpha`, `-beta` or `-rc` and a sequence
such as `.2`. For `v0.2.0-rc.3`, the package names end in `0.2.0rc3-1-aarch64.pkg.tar.zst` and
`0.2.0rc3-1-x86_64.pkg.tar.zst`.
Build from the tagged source with `cd packaging && PKGEXT=.pkg.tar.zst makepkg`.
The installer verifies the package SHA-256 and size, installs via pacman, then
health-checks the running router. Retain the previous package for recovery with `sudo pacman -U`.
Custom sources now require a signed `releases.json` and a trusted `update-signers` file.
An internal CA can be installed at `/etc/raytone-models/update-ca.pem`.

Tests: `python3 -m unittest discover -s tests`. On a machine with Quickshell,
`tests/ui/render DATA_DIR SHOTS_DIR` renders every page offscreen (fixture data from `DATA_DIR`, or
the machine's own with `RAYTONE_UI_REAL=1`), and `tests/ui/probe` and `tests/ui/logic-probe` check the
backend and `logic.js` in Quickshell's own engine.

## Known limits on the Thor

- **768p video** needs the Thor edition's fan curve (raytone-thor-omarchy 0.1.0-11): with JetPack's the
  SoC peaked at 96 C, where the thermal guard (95 C) reboots; with it, 86 C (711 s for 5 s of video).
- **Codex** runs commands in its sandbox only with the Thor edition's user-namespace setting
  (raytone-thor-omarchy 0.1.0-11); the L4T kernel refuses unprivileged user namespaces otherwise.
- **Laguna S 2.1** (95.6 GiB of weights) failed with Mia's settings and started once on vLLM v0.25.1
  with 90% of memory, a 64K context and an FP8 KV cache (21 minutes the first time, 24-38 tokens/s),
  leaving about 6 GiB free, its reasoning in the answer text: an unsigned draft with those settings.
- **Qwen3.8 Flash Next** was tested with a vLLM image built on the Thor with Mia's AI Lab's AGPL patches
  (not part of this repository, never published) and a Thor-local recipe ([details](docs/evidence/p2-vllm-models.md)).
  **Ling 3.0 Flash** loads but writes stray tokens into code on sm_110.

## Models' own terms

Each model keeps its own licence: read its model card before you use it beyond a demo. The Video
page names MiniMax H3 as the model; the video files themselves carry no attribution.

MIT, © Raytone AI Lab and contributors.
