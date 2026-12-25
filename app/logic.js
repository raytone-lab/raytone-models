.pragma library

// Raytone Models app: pure helpers (tested under node by tests/test_app_logic.py).

var GIB = 1073741824

function gib(bytes) {
    if (bytes === null || bytes === undefined) return "—"
    var g = Number(bytes) / GIB
    return (g === 0 ? "0" : g.toFixed(2)) + " GiB"
}

// Weights plus runtime and a modest KV cache, against the unified pool CPU and GPU share.
function fit(bytes, total) {
    if (!total) return "unknown"
    var needed = Number(bytes) * 1.15 + 6 * GIB
    if (needed <= 0.8 * total) return "fits"
    if (needed <= 0.95 * total) return "tight"
    return "too large"
}

// The usual 4-bit choice when it fits; otherwise the largest variant that leaves room to work.
function recommended(variants, total) {
    var fitting = (variants || []).filter(function (v) { return fit(v.size, total) === "fits" })
    var preferred = ["Q4_K_M", "UD-Q4_K_XL", "Q4_K_XL"]
    for (var i = 0; i < preferred.length; i++)
        for (var j = 0; j < fitting.length; j++)
            if (fitting[j].name === preferred[i]) return fitting[j].name
    var roomy = fitting.filter(function (v) { return v.size <= 0.6 * total && v.name !== "all files" })
    // full precision decodes far slower on a bandwidth-bound machine: only when nothing else fits
    var quantized = roomy.filter(function (v) { return !/^(BF16|F16|F32)$/.test(v.name) })
    var pool = quantized.length ? quantized : roomy
    pool.sort(function (a, b) { return b.size - a.size })
    return pool.length ? pool[0].name : ""
}

// The legacy 8-step LoRA can also run the original 20-step workflow.
function videoSteps(available) {
    if (available[0] === 8) return [8, 20]
    if (available[0] === 2 && available.includes(4)) return [2, 4]
    return available.slice(0, 1)
}

// Local Models starts exactly one model. Use its signed settings when the
// snapshot identifies one recipe unambiguously, never a multi-service stack.
function modelRecipe(recipes, snapshot) {
    if (!snapshot) return null
    const matches = recipes.filter(r => r.components?.length === 1 &&
        r.components[0].snapshot === snapshot && r.state === "ready")
    return matches.length === 1 ? matches[0] : null
}

// Do not guess a recipe for a different revision or bypass a conflict by
// starting a generic vLLM instance. Stop is always scoped to one instance ID.
function localPlan(m, recipes, instances) {
    const same = c => !!m.snapshot && c.snapshot === m.snapshot && (!c.repo || c.repo === m.repo)
    const live = instances.filter(i => m.snapshot && i.snapshot === m.snapshot)
    if (live.length > 1) return {reason:"Manage instances on Running"}
    if (live.length) {
        const group = recipes.find(r => r.running && r.components.length > 1 &&
            r.components.some(c => same(c) && c.served_name === live[0].served_name))
        return group ? {reason:"Manage this group in Quick start"} : {}
    }
    if (m.role === "draft") return {reason:"Used for speculative decoding"}
    const singles = recipes.filter(r => r.components?.length === 1 && same(r.components[0]))
    const recipe = modelRecipe(singles, m.snapshot)
    if (recipe) {
        if (recipe.running || recipe.conflicts?.length) return {reason:"This name is already in use. Check the Running tab."}
        return {recipe}
    }
    if (singles.length) return {reason:"Manage this group in Quick start"}
    if (modelState(m).kind !== "ready") return {reason:"Not downloaded completely"}
    if (m.format === "gguf" && !ggufFiles(m)) return {reason:"No GGUF model file in this download"}
    if (m.format !== "gguf" && m.format !== "safetensors" && !/^iic\/funasr/i.test(m.repo))
        return {reason:"No matching recipe"}
    if (m.repo === "Qwen/Qwen3.6-35B-A3B-FP8" && !m.local_vllm_image)
        return {reason:"Needs a compatible engine"}
    return {}
}

function localStart(plan, args, instances, image) {
    if (plan.reason) return null
    if (plan.recipe) return ["recipe", "apply", plan.recipe.id, "--json"]
    const name = args[args.indexOf("--name") + 1]
    const id = name.toLowerCase().replace(/[^a-z0-9-]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 64)
    if (instances.some(i => i.served_name === name || i.id === id)) return null
    return image && args[args.indexOf("--engine") + 1] === "vllm" ? args.concat(["--image", image]) : args
}

function recipeAction(r) {
    if (r.running) return "stop"
    if (r.conflicts && r.conflicts.length) return "conflict"
    return r.state === "ready" ? "apply" : "download"
}

function counterDelta(a, b) {
    return Number.isFinite(a) && Number.isFinite(b) && b >= a ? b - a : null
}

function attachProgress(sample, id, event) {
    const row = sample.instances.find(m => m.id === id)
    const video = row && row.media
    // Do not carry a previous job's progress into the next one, or use a
    // decoder/encoder node's progress as if it were the diffusion sampler.
    if (!video || !video.job || !event || event.job !== video.job) return
    if (event.start) video.seconds = Math.max(0, sample.time - event.start / 1000)
    if (Array.isArray(video.samplers) && video.samplers.includes(event.node)) {
        video.step = event.step
        video.steps = event.steps
    }
}

function mediaStatus(sample, id) {
    const row = sample && sample.instances.find(m => m.id === id)
    return row && row.media || {}
}

function tokenModel(m) {
    return m && m.chat !== false && ["vllm", "sglang", "llamacpp"].includes(m.engine)
}

function counters(sample, id) {
    var row = sample && sample.instances.find(x => x.id === id)
    return row && row.counters || {}
}

function tokensPerSecond(prev, cur, id) {
    if (!prev || !cur) return null
    var dt = cur.time - prev.time
    var delta = counterDelta(counters(prev, id).generation_tokens, counters(cur, id).generation_tokens)
    return dt > 0 && dt <= 4 && delta !== null ? delta / dt : null
}

// Keep gaps in the plot. With no samples, zero would falsely indicate an idle engine.
function monitorSeries(history, id, seconds) {
    var points = [], activity = [], peak = null, tokens = 0, elapsed = 0
    var end = history.length ? history[history.length - 1].time : 0
    for (var i = 0; i < history.length; i++) {
        var s = history[i]
        if (s.time < end - seconds) continue
        var prev = history[i - 1], c = counters(s, id), before = counters(prev, id)
        var rate = tokensPerSecond(prev, s, id)
        var point = {
            time: s.time, rate: rate, counters: c, gpu: s.gpu || {}, memory: s.memory,
            ttft: c.ttft_count > 0 ? 1000 * c.ttft_sum / c.ttft_count : null,
            input: rate === null ? null : counterDelta(before.prompt_tokens, c.prompt_tokens),
            output: rate === null ? null : counterDelta(before.generation_tokens, c.generation_tokens)
        }
        points.push(point)
        if (rate === null) continue
        tokens += point.output
        elapsed += s.time - prev.time
        peak = Math.max(peak, rate)
        if (i === history.length - 1 || point.input || point.output || c.running || c.waiting)
            activity.push(point)
    }
    return { points: points, end: end, peak: peak, mean: elapsed ? tokens / elapsed : null,
             activity: activity.slice(-5).reverse() }
}

function metric(value, digits = 0, unit = "") {
    return Number.isFinite(value) ? value.toFixed(digits) + unit : "—"
}

function shortRev(rev) { return String(rev || "").slice(0, 8) }
function repoName(repo) { return String(repo).split("/").pop() }
function repoOrg(repo) { return String(repo).split("/")[0] }

// One repository can contain multiple models. Use the exact signed subset for
// display, even when the running instance has not finished loading.
function localModelName(entry, recipes) {
    if (!entry.repo) return entry.name || ""
    const recipe = modelRecipe(recipes, entry.snapshot)
    if (recipe && ["sensevoice", "kokoro", "ppocr", "bge-reranker"].includes(recipe.components[0].engine))
        return recipe.title || modelName(entry.repo)
    return modelName(entry.repo)
}

// Match the model family even when a different publisher hosts a quantized variant.
function modelBrand(modelName) {
    const name = repoName(modelName || "").trim().toLowerCase()
    if (/^raytone-studio(?:-|$)/.test(name)) return "raytone"
    if (/^ace-?step/.test(name)) return "acemusic"
    if (/^bge/.test(name)) return "baai"
    if (/^z[-_ ]?image(?:[-_. :]|$)/.test(name)) return "zimage"
    if (/^pp[-_ ]?ocr(?:v?\d|[-_. :]|$)/.test(name)) return "paddle"
    if (/^kokoro(?:[-_. :]|$)/.test(name)) return "hexgrad"
    if (/^sense[-_ ]?voice(?:small|[-_. :]|$)/.test(name)) return "qwen"
    if (/^funasr/.test(name)) return "modelscope"
    if (/^gpt-oss/.test(name)) return "openai"
    if (/^lfm/.test(name)) return "liquid"
    if (/^(embedding|med)gemma/.test(name)) return "gemma"
    if (/^glm/.test(name)) return "zhipu"
    if (/^moss/.test(name)) return "openmoss"
    if (/^inkling/.test(name)) return "inkling"
    if (/^minicpm/.test(name)) return "minicpm"
    if (/^muse[-_. ]glimmer/.test(name)) return "muse"
    if (/^(nvidia-)?nemotron/.test(name)) return "nvidia"
    if (/^(pi-h3|minimax)/.test(name)) return "minimax"
    if (/^qwen/.test(name)) return "qwen"
    if (/^gemma/.test(name)) return "gemma"
    if (/^deepseek/.test(name)) return "deepseek"
    if (/^(mistral|mixtral|nemochonk)/.test(name)) return "mistral"
    if (/^(meta-)?llama/.test(name)) return "meta"
    return ""
}

// The local library uses the publisher's full-color artwork where available.
function modelColorAsset(modelName, brand) {
    if (brand === "qwen" && /^sense/i.test(repoName(modelName).trim())) return "qwenaudio.png"
    if (brand === "acemusic" || brand === "openmoss") return brand + ".png"
    if (["qwen", "gemma", "mistral", "minimax", "muse", "deepseek", "meta",
         "modelscope", "nvidia", "zhipu"].includes(brand)) return brand + "-color.svg"
    return ""
}

// What to show a person. A repo id is not a display name and cannot be turned into one by rule:
// a name with no capital in it is just as likely to be the publisher's deliberate styling
// (openai/gpt-oss-20b is lowercase, BAAI/bge-m3 is written BGE-M3) as it is to be un-styled, and
// guessing invents a name the model is not known by. Comfy-Org/z_image_turbo read like a filename
// next to sixteen properly cased rows, so it gets an entry here. Anything not listed is shown as
// published -- that is the publisher's own casing and it is the name the model goes by.
var DISPLAY_NAMES = {
    "z_image_turbo": "Z-Image-Turbo"
}

function modelName(repo) {
    var n = repoName(repo)
    // hasOwnProperty off the prototype: a repo basename of "constructor" would otherwise find a
    // function on the object and show it as the model's name
    return Object.prototype.hasOwnProperty.call(DISPLAY_NAMES, n) ? DISPLAY_NAMES[n] : n
}

// The served name an instance gets: a slug, so lowercase throughout, and one separator -- an
// underscore in the repo id would otherwise serve the same model under two different names
// depending on whether it was started here or by a recipe (the Studio trio says "z-image-turbo").
// One pass, so a run of separators collapses to one rather than becoming a run of dashes, and the
// edges are trimmed: a leading dash would fail spec.py's NAME_RE, which wants a letter or digit.
function servedName(repo) {
    return repoName(repo).toLowerCase()
        .replace(/[^a-z0-9.:-]+/g, "-")
        .replace(/-{2,}/g, "-")
        .replace(/^-+|-+$/g, "")
}


function modelState(m) {
    if (m.complete === true) return { kind: "ready" }
    // a variant download: what was asked for is what counts, not the revision's full manifest
    if (m.download && m.download.state === "running")
        return { kind: "downloading", percent: Math.floor(100 * Number(m.download.progress || 0)) }
    if (m.download && m.download.state === "done" && (!m.incomplete || m.download.recipe))
        return { kind: "ready" }
    if (m.complete === false) return { kind: "incomplete", percent: Math.floor(100 * Number(m.progress || 0)) }
    if (m.incomplete) return { kind: "downloading" }
    return { kind: "unverified" }
}

// What omarchy-launch-tui gets for an agent: its command, or for an agent that reads its endpoint
// from the environment, raytone-models starting it with the variables connect wrote.
function launchArgs(id) {
    if (id === "copilot") return ["--app-id=org.omarchy.copilot", "raytone-models", "agent-exec", "copilot"]
    if (id === "openclaw") return ["omarchy-launch-openclaw", "--tui"]
    // Pi and Oh My Pi keep a saved default model (maybe a cloud one): name ours
    if (id === "pi" || id === "omp") return [id, "--model", "raytone/local"]
    var c = agentCommand(id)
    return c ? [c] : null
}

// The command each connectable agent starts with (in a terminal, from the Agents page).
function agentCommand(id) {
    var commands = { "opencode": "opencode", "claude": "claude", "crush": "crush", "pi": "pi", "omp": "omp", "codex": "codex", "hermes": "hermes", "copilot": "copilot" }
    return commands[id] || null
}

// Elapsed time as m:ss (video generation takes minutes).
function clock(seconds) {
    var s = Math.floor(Number(seconds) || 0)
    return Math.floor(s / 60) + ":" + ("0" + (s % 60)).slice(-2)
}

// Instances an agent or the Chat page can talk to: ready, and not a video engine.
function responseMetrics(summary, context) {
    const usage = summary.usage || {}
    const first = summary.first_token_seconds
    const elapsed = summary.seconds - first
    const validFirst = typeof first === "number" && first >= 0
    const total = usage.total_tokens ?? (usage.prompt_tokens != null && usage.completion_tokens != null
                                        ? usage.prompt_tokens + usage.completion_tokens : null)
    return {
        first: validFirst ? first : null,
        speed: validFirst && elapsed > 0 && usage.completion_tokens > 0 ? usage.completion_tokens / elapsed : null,
        tokens: total,
        capacity: Number(context) > 0 ? Number(context) : null
    }
}

function chatModels(instances) {
    return (instances || []).filter(function (i) { return i.ready && i.chat !== false })
}

// The GGUF files llama.cpp runs for a model: the main file (a split model's first part) and the
// vision projector if there is one; the downloaded variant first, else the usual 4-bit one.
// Include patterns match as the downloader's do: fnmatch, * crosses directories, "dir/" is all below.
function includeMatch(path, pattern) {
    var p = /\/$/.test(pattern) ? pattern + "*" : pattern
    // A port of Python's fnmatch.translate (the downloader's rule), with "]" escaped in sets for JS
    var esc = function (t) { return t.replace(/[.*+?^${}()|[\]\\\/-]/g, "\\$&") }
    var re = "", i = 0, n = p.length
    while (i < n) {
        var c = p[i++]
        if (c === "*") { re += "[\\s\\S]*"; continue }
        if (c === "?") { re += "[\\s\\S]"; continue }
        if (c !== "[") { re += esc(c); continue }
        var j = i
        if (j < n && p[j] === "!") j++
        if (j < n && p[j] === "]") j++
        while (j < n && p[j] !== "]") j++
        if (j >= n) { re += "\\["; continue }
        var stuff
        if (p.slice(i, j).indexOf("-") < 0) {
            stuff = p.slice(i, j).replace(/\\/g, "\\\\")
        } else {
            var chunks = [], k = p[i] === "!" ? i + 2 : i + 1
            while (true) {
                k = p.indexOf("-", k)
                if (k < 0 || k >= j) break
                chunks.push(p.slice(i, k))
                i = k + 1
                k = k + 3
            }
            var chunk = p.slice(i, j)
            if (chunk) chunks.push(chunk)
            else chunks[chunks.length - 1] += "-"
            for (var m = chunks.length - 1; m > 0; m--) {      // drop empty (reversed) ranges
                if (chunks[m - 1][chunks[m - 1].length - 1] > chunks[m][0]) {
                    chunks[m - 1] = chunks[m - 1].slice(0, -1) + chunks[m].slice(1)
                    chunks.splice(m, 1)
                }
            }
            stuff = chunks.map(function (t) { return t.replace(/\\/g, "\\\\").replace(/-/g, "\\-") }).join("-")
        }
        stuff = stuff.replace(/([&~|])/g, "\\$1")
        i = j + 1
        if (!stuff) re += "(?!)"                     // an empty set never matches
        else if (stuff === "!") re += "[\\s\\S]"   // a negated empty set matches any character
        else {
            if (stuff[0] === "!") stuff = "^" + stuff.slice(1)
            else if (stuff[0] === "^" || stuff[0] === "[") stuff = "\\" + stuff
            re += "[" + stuff.replace(/\]/g, "\\]") + "]"
        }
    }
    // no "s" flag: QML's JavaScript engine does not have it, so any character is [\s\S]
    return new RegExp("^(?:" + re + ")$").test(path)
}

function ggufFiles(m) {
    var files = (m.files || []).filter(function (f) { return /\.gguf$/i.test(f) })
    var asked = m.download && m.download.include && m.download.include.length ? m.download.include : null
    var picked = asked ? files.filter(function (f) { return asked.some(function (p) { return includeMatch(f, p) }) }) : []
    function projectors(list) { return list.filter(function (f) { return /mmproj/i.test(f) }) }
    function models(list) {
        return list.filter(function (f) { return !/mmproj/i.test(f) && !/-0000[2-9]-of-|-000[1-9][0-9]-of-/.test(f) }).sort()
    }
    var candidates = models(picked).length ? models(picked) : models(files)
    if (!candidates.length) return null
    var preferred = candidates.filter(function (f) { return /Q4_K_M/.test(f) })[0]
    return { model: preferred || candidates[0], mmproj: projectors(picked)[0] || projectors(files)[0] || null }
}

// The floating monitor follows observed work, never shared GPU utilization.
function monitorActivity(models, previous, latest) {
    const active = []
    let finished = ""
    for (const model of models) {
        const id = model.id
        const data = mediaStatus(latest, id)
        const c = counters(latest, id)
        if (data.running > 0 || data.waiting > 0 || data.state === "running" ||
            c.running > 0 || c.waiting > 0 || tokensPerSecond(previous, latest, id) > 0)
            active.push(id)
        // A short music request can start and finish between two polls.
        const before = mediaStatus(previous, id)
        if (data.task && before.ready !== undefined && before.task !== data.task)
            finished = id
    }
    return {active, finished}
}

// All deadlines use the sample clock in seconds. Hover and lock freeze selection only.
function followMonitor(state, work, now, paused) {
    if (paused) return state
    const {id, active, since} = state
    const ids = work.active
    const started = ids.find(key => !active.includes(key))
    if (started && (!id || now - since >= 0.8))
        return {id: started, active: ids, since: now}
    if (work.finished && !ids.length)
        return {id: work.finished, active: ids, since: now, ended: true}
    if (id && active.includes(id) && !ids.includes(id))
        return {id, active: ids, since: now, ended: true}
    if (state.ended && now - since < 3 || state.manual && now - since < 5) return state
    const i = ids.indexOf(id)
    if (i >= 0 && (ids.length === 1 || now - since < 5))
        return {id, active: ids, since, ended: false}
    return {id: ids.length ? ids[(i + 1) % ids.length] : "", active: ids, since: now}
}

function snapFraction(offset, span) {
    if (span <= 0 || offset < 16) return 0
    if (span - offset < 16) return 1
    return offset / span
}


// Keep each model in a stable place while activity changes.
function monitorOrder(model) {
    if (tokenModel(model)) return 0
    if (model.engine === "comfyui") return 1
    if (model.engine === "acestep") return 2
    return 3
}

function memoryPercent(memory) {
    if (!memory || !Number.isFinite(memory.total) || memory.total <= 0 ||
        !Number.isFinite(memory.available) || memory.available < 0 || memory.available > memory.total)
        return null
    return 100 * (1 - memory.available / memory.total)
}
