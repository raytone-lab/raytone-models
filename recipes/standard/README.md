# Standard Spark catalog

A provisioned Spark reads only the signed files in `/etc/raytone-models/standard/`.
This directory belongs to the device administrator and stays outside the package.
An upgrade may reinstall stock recipes in the shared data directory. They remain
inactive while the standard directory exists. Other installations keep their
stock scene definitions and discovery order.

| Scene | Signed recipe IDs | Planned GiB |
| --- | --- | ---: |
| All-round | qwen38-27b-coder, z-image-turbo, sensevoice-small, kokoro-82m, pp-ocrv6, embeddinggemma-2, bge-reranker-v2-m3, ace-step1-5 | 99 |
| Daily driver | qwen4-35b-a3b | 88.9 |
| Coding | nemochonk-nano-95b-a7b | 88.7 |
| Multimedia creation | z-image-turbo, pi-h3 | 89 |
| Knowledge base | muse-glimmer-15-30b, embeddinggemma-2, bge-reranker-v2-m3, pp-ocrv6 | 60.7 |

The planner sums signed estimates in GiB for one scene at a time. A component's
integer Docker memory limit is a separate ceiling. Actual peak usage depends on
the requests and engine builds. The all-round profile uses RadixArk Qwen3.8 with
32K context, at most two sequences, eager execution and 0.29 GPU utilization.
Muse uses 128K context, eight requests and a static memory fraction of 0.26.

## Provisioning

1. Install the 14 pinned snapshots, including the DFlash draft for Qwen4 and
   the Muse assistant. Register the eight local images in the root-owned engine
   registry. Keep the Qwen4 PLE cache. EmbeddingGemma uses the vllm-inkling2
   image even when Inkling weights are absent.
2. In a staging directory collect the eight JSON templates here and the four
   [CPU templates](../../engines/scene-cpu/recipes). Review the model revisions
   and local image names for the target. Check each template with
   `raytone_models.recipes.load` before signing.
3. Use the device's authorized system recipe key to sign each JSON file with
   namespace `raytone-recipe`. Keep each detached `.json.sig` beside its JSON.
   Place the approved public signer entry for `recipes@raytone.ai` in
   `system_recipe_signers` in the same directory. The private key stays outside
   the catalog. Verify all signatures before installation.
4. Install the completed directory atomically under `/etc/raytone-models/`
   with root ownership, mode 0755 and file mode 0644. The CLI checks the
   standard catalog on startup. Missing or invalid recipes leave the corresponding
   scenes unavailable. Check `raytone-models recipes --json` for 12 ready recipes,
   five scenes without missing members and no refused signatures. Check
   `raytone-models engines --json` for eight configured images and verify each
   image ID in Docker before removing any old weights.
5. To return to stock discovery, move the standard directory outside its active
   path and restore any retired stock catalogs, images and weights from their
   original sources. Switching catalogs alone cannot recover deleted weights.
