# AMD gfx1151 delivery weights (S2 Qwen4, S4 pi-H3)

`models.json` is the checked manifest of the GPU-stage weight snapshots of the AMD delivery:
fixed upstream revisions, full SHA-256 and size for every file, and where each file comes from.
`import_models.py` turns a source directory of downloaded files into HF-cache snapshots
(`blobs/`, `snapshots/<revision>/`, `refs/main`, `trees/<revision>.json`) for
`/var/lib/raytone-models/hf`.

Two records differ from a plain single-repository download:

* **unsloth/Qwen4-35B-A3B-GGUF** (`UD-Q4_K_M`, two split GGUF shards). The recipe's include
  patterns name the Hub paths `UD-Q4_K_M/…-0000N-of-00002.gguf`, while the GPU permit binds a
  root-level model file name (no directory). The manifest's `aliases` lay both shards out again
  at the snapshot root, beside each other, so the permit's `model-file` resolves and llama.cpp
  finds the second shard next to the first.
* **Comfy-Org/MiniMax-H3** (pi-H3). Four files come from Comfy-Org/MiniMax-H3 at revision
  `bf92c409…`; the two pi-H3 2/4-step distilled LoRAs come from Kijai/MiniMax-H3_comfy at
  revision `01187b75…` (their `source`) and are placed flat under `loras/`, where ComfyUI's
  `LoraLoaderModelOnly` addresses them by file name. All six form one snapshot.

## Usage

As the owner of the model store:

1. Download the files listed in `models.json` from ModelScope (the revisions are ModelScope's
   for these repositories; ModelScope's SHA-256 values match the manifest) and arrange them
   under a source directory as `SOURCE/ORG/REPO/PATH` — for a file with a `source`, as
   `SOURCE/<source.repo>/<source.path>`.
2. From this directory run `python3 import_models.py SOURCE /var/lib/raytone-models/hf`.
   Every file is checked for byte count and SHA-256 before any snapshot is published; an
   existing repository is never replaced.
3. Sign the AMD recipe templates (`recipes/amd/*.json`) into
   `/etc/raytone-models/standard-amd-gfx1151` with the delivery's system signer;
   `raytone-models recipes --json` then shows `amd-gfx1151-qwen4-35b-a3b` and
   `amd-gfx1151-pi-h3` as `ready`.
