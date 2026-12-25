.pragma library

// Only strip known packaging suffixes. Fine-tunes, adapters and other sizes
// must not inherit a base model's score through a prefix match.
const aliases = {
    "radixark/qwen3.8-27b-nvfp4-bf16-lmhead": "Qwen3.8-27B",
    "comfy-org/minimax-h3": "MiniMax-H3 / pi-H3"
}

function normalize(name) {
    return name.toLowerCase().replace(/[-_\s]/g, "")
}

function hardware(row) {
    return (row.devices > 1 ? row.devices + " × " : "") + (row.hardware || "")
}

function modelName(repo) {
    return aliases[repo.toLowerCase()] || repo.split("/").pop()
        .replace(/[-_]gguf$/i, "")
        .replace(/[-_](nvfp4|mxfp4|bf16|fp16|fp8|q4_k_m|q8_0)$/i, "")
        .replace(/^NemoChonk-Nano-95B-A7B-Preview$/i, "NemoChonk-Nano-95B-A7B")
}

// Search our own measurements independently of the Hub's first page. Prefer
// different models before filling any spare slots with alternate configurations.
function featured(feed, query, kind) {
    if (!feed || !query) return []
    const key = normalize(modelName(query.trim()))
    if (key.length < 2) return []
    const rank = r => (normalize(r.name) === key ? 8 : 0)
        + (r.platform === feed.gpu ? 4 : 0) + (r.devices === 1 ? 2 : 0)
        + (r.task === "llm" ? 1 : 0)
    const rows = feed.rows.filter(r => (kind === "all" || kind === r.task)
        && r.method !== "caution"
        && (normalize(r.name).includes(key) || normalize(r.id).includes(key)
            || normalize(r.name + (r.quant || "")).includes(key)))
    rows.sort((a, b) => rank(b) - rank(a))
    const seen = new Set(), first = [], rest = []
    for (const row of rows) {
        const name = normalize(row.name)
        if (seen.has(name)) rest.push(row)
        else { seen.add(name); first.push(row) }
    }
    return first.concat(rest).slice(0, 3)
}

function match(feed, repo, variant) {
    if (!repo || !feed) return null
    const base = repo.split("/").pop()
    const name = normalize(modelName(repo))
    const rows = feed.rows.filter(r => normalize(r.name) === name)
    if (!rows.length) return null
    const format = (variant && variant !== "all files" ? variant : base).match(/(?:^|[-_])(nvfp4|mxfp4|bf16|fp16|fp8|q4_k_m|q8_0)(?:$|[-_])/i)
    const quant = format ? format[1].toUpperCase().replace(/^Q8_0$/, "Q8")
        : repo.toLowerCase() === "mistralai/nemochonk-nano-95b-a7b-preview" ? "MXFP4" : ""
    const sameDevice = r => r.platform === feed.gpu && r.devices === 1
    const sameQuant = r => quant && r.spec.toUpperCase().split(" ").includes(quant)
    const score = r => (sameDevice(r) ? 4 : 0) + (sameQuant(r) ? 2 : 0) + (r.devices === 1 ? 1 : 0)
        - (r.method === "caution" && !sameQuant(r) ? 8 : 0)
    const row = rows.sort((a, b) => score(b) - score(a))[0]
    return {row, hardware: hardware(row), matched: sameDevice(row) && !!sameQuant(row)}
}
