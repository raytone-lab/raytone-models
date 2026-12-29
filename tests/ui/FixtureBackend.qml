import QtQuick
import Quickshell
import Quickshell.Io

// The app's Backend API over fixture files (design/mockups/data, real output from the Thor), for
// rendering the pages without the CLI.
Item {
    id: root
    readonly property string chatToken: typeof previewChatToken === "string" ? previewChatToken : ""
    property var videoArtifacts: ({})
    readonly property string chatDirectory: typeof previewChatDirectory === "string" ? previewChatDirectory : ""
    property string dataDir: Quickshell.env("RAYTONE_UI_DATA")
    property var recipes: parse(recipesFile.text()).recipes || []
    property var refusedRecipes: []
    readonly property var kit: [
        ["ace-step1-5", "Ace-Step 1.5 turbo (music)", "AceStep/Ace-Step1.5", "music", "ace-step1.5", "acestep", 16, 12],
        ["bge-m3", "BGE-M3 embeddings", "BAAI/bge-m3", "embedding", "bge-m3", "vllm", 10, 6],
        ["funasr-zh-stack", "FunASR zh stack (paraformer)", "iic/funasr-zh-stack", "asr", "funasr-zh", "funasr", 8, 2],
        ["gemma4-26b", "Gemma-4 26B A4B IT (NVFP4 capyctl r3)", "google/gemma-4-26b-a4b-nvfp4-capyctl-r3", "chat", "gemma-4-26b", "vllm", 46, 20],
        ["gpt-oss-120b", "gpt-oss 120B (MXFP4)", "openai/gpt-oss-120b", "chat", "gpt-oss-120b", "vllm", 116, 64],
        ["lfm25-24b", "LFM 2.5 24B A2B (bf16)", "liquid/LFM2.5-24B-A2B", "chat", "lfm2.5-24b", "vllm", 46, 48],
        ["muse-glimmer", "Muse-Glimmer 30B (NVFP4)", "muse/muse-glimmer-nvfp4", "chat", "muse-glimmer", "vllm", 54, 24],
        ["nemotron-35-bolt", "Nemotron 3.5 Bolt E4B (bf16)", "nvidia/Nemotron-3.5-Bolt-E4B", "chat", "nemotron-3.5-bolt", "vllm", 38, 16],
        ["qwen3-asr-0-6b", "Qwen3-ASR 0.6B", "Qwen/Qwen3-ASR-0.6B", "asr", "qwen3-asr-0.6b", "vllm", 12, 2],
        ["qwen3-embedding", "Qwen3 Embedding 0.6B", "Qwen/Qwen3-Embedding-0.6B", "embedding", "qwen3-embedding-0.6b", "vllm", 14, 4],
        ["qwen3-tts", "Qwen3-TTS 1.7B CustomVoice", "Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice", "tts", "qwen3-tts", "qwen-tts", 12, 6],
        ["qwen35-122b", "Qwen3.5 122B A10B (NVFP4)", "Qwen/Qwen3.5-122B-A10B-NVFP4", "chat", "qwen3.5-122b", "vllm", 116, 76],
        ["qwen35-4b", "Qwen3.5 4B (bf16)", "Qwen/Qwen3.5-4B", "chat", "qwen3.5-4b", "vllm", 24, 10],
        ["qwen36-35b", "Qwen3.6 35B A3B (NVFP4)", "Qwen/Qwen3.6-35B-A3B-NVFP4", "chat", "qwen3.6-35b", "vllm", 56, 28],
        ["qwen38-27b-nvfp4", "Qwen3.8 27B NVFP4", "unsloth/Qwen3.8-27B-NVFP4", "vision", "qwen3.8-27b-nvfp4", "vllm", 64, 23],
    ]
    property var models: parse(modelsFile.text()) || []
    property var ollamaModels: [{ name: "qwen3:1.7b", size: 1359293444, family: "qwen3", parameters: "2.0B", quant: "Q4_K_M", context: 40960, loaded: true },
                                { name: "gemma4:e4b", size: 9608350718, family: "gemma4", parameters: "8.0B", quant: "Q4_K_M", context: 131072, loaded: false }]
    property var instances: parse(instancesFile.text()) || []
    // No default for "connected": Object.assign put it behind the row's own value, so a row that
    // omitted the key kept the default and this fixture answered for the CLI. That is why the
    // Agents page shipped buttons on a card whose row had no "connected" at all and no render here
    // caught it. The dump in RAYTONE_UI_DATA comes from `agents --json`, which now always has it.
    property var agents: parse(agentsFile.text()) || []
    property var downloads: [{ id: "d1", repo: "unsloth/Qwen3.8-27B-GGUF", revision: "4ca72078", state: "running", done: 8.1e9, expected: 19.3e9, progress: 0.42 }]
    property var engines: [
        { engine: "vllm", image: "vllm/vllm-openai@sha256:8a69ffad015f138d7170c4ddc429e230a3bc1c1719f67e14324749df200a4b90", tag: "v0.30.0", checked: "2026-09-27, Jetson AGX Thor: sm_110", configured: true },
        { engine: "sglang", image: null, configured: false }, { engine: "llamacpp", image: null, configured: false },
        { engine: "ollama", image: null, configured: false }, { engine: "comfyui", image: null, configured: false }]
    readonly property bool openMonitor: false
    property bool monitoring: false
    readonly property var statsHistory: [previousStats, stats]
    property var previousStats: ({ time: 100, memory: { total: 130595930112, available: 55000000000 }, instances: [{ id: "qwen3-8-27b", counters: { generation_tokens: 1000 } }] })
    property var stats: ({ time: 102, memory: { total: 130595930112, available: 52000000000 }, instances: [{ id: "qwen3-8-27b", counters: { generation_tokens: 1049 } }] })
    property var searchResults: (parse(discoverFile.text()) || {}).search || []
    property var repoDetail: parse(discoverFile.text())
    property bool searching: false
    property bool loadingRepo: false
    property string workspaceTarget: "codesphere"
    property bool workspaceStopping: false
    property bool workspaceStarting: false
    property bool workspaceFailed: false
    property string busy: ""
    property string lastError: ""
    property var notice: []
    property var fetching: ({})
    signal chatDelta(string text)
    signal chatReasoning(string text)
    signal chatDone(var summary)
    signal chatError(string message)
    signal chatEnded()
    signal videoDone(string path, real seconds)
    signal videoError(string message)
    signal videoEnded()

    function parse(t) { try { return JSON.parse(String(t || "")) } catch (e) { return null } }
    property string installedVersion: "v0.1.1-rc.3"
    function refreshInstalledVersion() {}
    property var updateInfo: ({})
    property string updateAction: ""
    property bool updating: false
    property bool automaticUpdates: false
    function setAutomaticUpdates(enabled) { automaticUpdates = enabled }
    function checkUpdate() {}
    function installUpdate(version) {}
    function refresh() {}
    readonly property bool previewEnabled: dataDir === ""
    readonly property var sceneModels: ({
        qwen: {name:"Qwen3.8-27B", role:"chat", engine:"TensorFold", size:22.2},
        image: {name:"Z-Image-Turbo", role:"image", engine:"ComfyUI", size:9.8},
        voice: {name:"SenseVoice-Small", role:"asr", engine:"FunASR", size:0.9},
        kokoro: {name:"Kokoro-82M", role:"tts", engine:"native", size:0.3},
        ocr: {name:"PP-OCRv6", role:"ocr", engine:"ONNX", size:0.03},
        embedding: {name:"EmbeddingGemma-2", role:"embedding", engine:"transformers", size:1.4, repo:"google/embeddinggemma-2"},
        rerank: {name:"BGE-Reranker-v2-M3", role:"rerank", engine:"vLLM", size:2.2},
        music: {name:"ACE-Step 1.5", role:"music", engine:"acestep", repo:"AceStep/Ace-Step1.5"},
        daily: {name:"Qwen4-35B-A3B · PLE-SSD", role:"chat", engine:"sglang", size:44.5},
        code: {name:"NemoChonk-Nano-95B-A7B", role:"coder"},
        video: {name:"MiniMax-H3", role:"video", engine:"ComfyUI", size:40.6, repo:"Comfy-Org/MiniMax-H3"},
        muse: {name:"Muse-Glimmer 1.5-30B", role:"chat"}
    })
    readonly property var sceneProfiles: [
        {id:"all", title:"All-round", tint:"#348cf5", memory:99.00, disk:115.31,
            parts:[sceneModels.qwen, sceneModels.image, sceneModels.voice, sceneModels.kokoro,
                   sceneModels.ocr, sceneModels.embedding, sceneModels.rerank, sceneModels.music]},
        {id:"daily", title:"Daily driver", tint:"#19b79f", memory:88.90, disk:99.30, parts:[sceneModels.daily]},
        {id:"code", title:"Coding", tint:"#9474ee", memory:88.70, disk:137.40, exclusive:true, parts:[sceneModels.code]},
        {id:"media", title:"Multimedia creation", tint:"#f17b60", memory:89.00, disk:87.50, parts:[sceneModels.image, sceneModels.video]},
        {id:"kb", title:"Knowledge base", tint:"#54b6d8", memory:60.70, disk:83.23,
            parts:[sceneModels.muse, sceneModels.embedding, sceneModels.rerank, sceneModels.ocr]}
    ]
    readonly property var sceneTotals: ({count:Object.keys(sceneModels).length, memory:389.80, disk:472.21})
    readonly property var activeProfile: sceneProfiles.find(profile => profile.parts.every(part =>
        instances.some(item => item.recipeId === profile.id && item.repo === profileRepo(part) && item.ready))) || null
    function profileRepo(part) { return part.repo || "preview/" + part.name.replace(/ /g, "-") }
    property var pendingProfile: null
    property double profileStartedAt: 0
    property int profileElapsedMs: 0
    readonly property int elapsedSeconds: Math.floor(profileElapsedMs / 1000)
    readonly property real profileProgress: Math.min(1, profileElapsedMs / 15000)
    function requestProfile(id, stop) {
        if (!previewEnabled || pendingProfile) return
        const profile = sceneProfiles.find(entry => entry.id === id)
        if (!profile) return
        if (stop) busy = "scene:stop:" + id
        profileElapsedMs = 0
        profileStartedAt = Date.now()
        pendingProfile = profile
    }
    Timer {
        interval: 100
        repeat: true
        running: !!root.pendingProfile
        onTriggered: {
            root.profileElapsedMs = Math.max(root.profileElapsedMs, Date.now() - root.profileStartedAt)
            const stopping = root.busy.startsWith("scene:stop:")
            if (root.profileElapsedMs >= (stopping ? 800 : 15500)) {
                root.selectProfile(stopping ? "" : root.pendingProfile.id)
                root.pendingProfile = null
                if (stopping) root.busy = ""
            }
        }
    }
    function selectProfile(id) {
        if (!previewEnabled) return
        const profile = sceneProfiles.find(entry => entry.id === id)
        const selected = profile ? profile.parts.map(part => inventory.find(item => item.repo === profileRepo(part))) : []
        if (selected.some(item => !item)) return
        const remaining = profile?.exclusive ? [] : instances.filter(item => !sceneProfiles.some(entry => entry.id === item.recipeId)
            && !selected.some(model => model.repo === item.repo))
        const missing = selected.filter(item => !models.some(model => model.repo === item.repo))
        if (missing.length) models = models.concat(missing)
        let port = 18000
        instances = remaining.concat(selected.map((model,index) => {
            while (remaining.some(item => item.port === port)) port++
            return Object.assign({}, model, {id:model.repo, port:port++, recipeId:id, ready:true,
                served_name:profile.parts[index].name, accelerated_steps:[2,4]})
        }))
        syncScene()
    }
    property bool deployed: true
    property var catalog: []
    property var inventory: []
    signal sceneReset()
    property var baseAgents: []
    property var baseEngines: []
    property int tick: 0
    property string benchmark: ""
    property string completedTest: ""
    Component.onCompleted: {
        if (!previewEnabled) return
        baseAgents = agents
        baseEngines = engines
        catalog = kit.map(row => ({id: row[0], title: row[1], memory_gib: row[6], disk_gib: row[7],
            components: [{model: {repo: row[2]}, role: row[3], served_name: row[4], engine: row[5]}]})).concat(recipes)
        resetScene(true)
    }
    function makeModel(part, size) {
        const repo = part.model.repo
        const format = /GGUF/i.test(repo) ? "gguf" : ["video", "image"].includes(part.role) ? "diffusion" : "safetensors"
        const chat = ["chat", "coder", "vision"].includes(part.role)
        return {repo, role: part.role, format, chat, engine: part.engine, served_name: part.served_name,
                snapshot: "preview/" + repo, revision: "fe031ca4", complete: true, size: Math.round(size * 1073741824),
                quant: format === "gguf" ? "Q4_K_M" : /nvfp4/i.test(repo) ? "NVFP4" : /inkling|gpt-oss/i.test(repo) ? "MXFP4" : "BF16",
                context: chat ? (part.args?.["max-model-len"] || 32768) : 0, files: [format === "gguf" ? "model.gguf" : "model.safetensors"]}
    }
    function resetScene(full) {
        pendingProfile = null
        stream.stop()
        chatEnded()
        downloadTimer.stop()
        videoTimer.stop()
        videoEnded()
        sceneReset()
        searchResults = []
        repoDetail = null
        testTimer.stop()
        connectionTimer.stop()
        benchmark = completedTest = busy = ""
        fetching = ({})
        deployed = full
        tick = 0
        downloads = []
        ollamaModels = []
        instances = []
        agents = baseAgents.map(agent => Object.assign({}, agent, {connected: full && ["claude", "codex"].includes(agent.id)}))
        engines = baseEngines.map(engine => Object.assign({}, engine, {configured: full && engine.engine !== "sglang"}))
        const sizes = [9.39,4.27,1.24,16.69,60.79,44.67,18,12,1.2,1.3,4.5,68,8,23,18,18.8,1.45,17,18,40.64,20]
        const library = catalog.filter(recipe => recipe.components.length === 1).map((recipe,index) => makeModel(recipe.components[0], sizes[index]))
        const extras = [["google/embeddinggemma-2",1.42,"embedding"],["mii-ai/GLM-5.3-Flash-EXL3-2.5bpw",96.83],["unsloth/medgemma-2-27b-ab-it-GGUF",16.95,"vision"],["OpenMOSS/MOSS-Image-SFT",25.35,"image"],["Qwen/Qwen3-8B",15.4],["deepseek-ai/DeepSeek-R1-Distill-7B",14.2],["google/Gemma-3-12B",23.1],["meta-llama/Llama-3.2-3B",6.1],["Qwen/Qwen3-Coder-30B-GGUF",18.8],["mistralai/Mistral-7B",13.4],["Qwen/Qwen3-32B",61.4]]
        for (const [repo,size,role] of extras) library.push(makeModel({model:{repo},role:role || "chat",engine:role === "image" ? "comfyui" : repo.endsWith("GGUF") ? "llamacpp" : "vllm",served_name:repo.split("/")[1]},size))
        for (const profile of sceneProfiles) for (const part of profile.parts) {
            const repo = profileRepo(part)
            if (!library.some(item => item.repo === repo))
                library.push(makeModel({model:{repo}, role:part.role, engine:part.engine || "—", served_name:part.name},part.size ?? 0))
        }
        inventory = library.sort((left,right) => left.served_name.localeCompare(right.served_name))
        models = full ? inventory.slice() : []
        selectProfile(full ? "all" : "")
        previousStats = Object.assign({}, stats, {
            time: stats.time - 2,
            instances: stats.instances.map(item => ({id: item.id, counters: item.counters ? {generation_tokens: item.counters.generation_tokens - 48} : null}))
        })
    }
    function startModel(model, recipeId) {
        if (!model || instances.some(item => item.snapshot === model.snapshot)) return
        let port = 18000
        while (instances.some(item => item.port === port)) port++
        instances = instances.concat([Object.assign({},model,{id:model.repo,port,recipeId,ready:true,accelerated_steps:[2,4]})])
    }
    function startRecipe(id) {
        for (const part of catalog.find(recipe => recipe.id === id).components)
            startModel(models.find(model => model.repo === part.model.repo), id)
    }
    function syncScene() {
        const current = instances.find(item => item.current) || instances.find(item => item.chat)
        instances = instances.map(item => Object.assign({},item,{current:item === current}))
        recipes = catalog.map(recipe => {
            const active = instances.filter(item => item.recipeId === recipe.id)
            const conflicts = instances.filter(item => item.recipeId !== recipe.id && recipe.components.some(part => part.model.repo === item.repo))
            const ready = recipe.components.every(part => models.some(model => model.repo === part.model.repo))
            return Object.assign({}, recipe, {state:ready ? "ready" : "missing",running:active.length === recipe.components.length, conflicts:conflicts.map(item => item.served_name)})
        })
        sample()
    }
    Timer {
        id: connectionTimer
        property string agentId
        interval: 1000
        onTriggered: {
            root.agents = root.agents.map(agent => agent.id === agentId ? Object.assign({}, agent, {connected:true}) : agent)
            root.busy = ""
            root.syncScene()
        }
    }
    function act(key, args, done) {
        if (!previewEnabled) return
        const [action, value, id] = args
        if (action === "music") {
            benchmark = key.slice("music:".length)
            testTimer.restart()
            sample()
            return
        }
        if (action === "download") {
            const model = inventory.find(entry => entry.repo === value.split("@")[0])
            if (!model || busy) return
            beginDownload({id:model.repo, components:[{model}]})
            return
        }
        if (action === "recipe" && value === "apply") startRecipe(id)
        if (action === "recipe" && value === "stop") instances = instances.filter(item => item.recipeId !== id)
        if (action === "start") startModel(models.find(model => model.repo === value.split("@")[0]), "")
        if (action === "stop") instances = instances.filter(item => item.id !== value)
        if (action === "use") instances = instances.map(item => Object.assign({},item,{current:item.served_name === value}))
        if (action === "delete") models = models.filter(model => model.repo !== value.split("@")[0])
        if (action === "agent" && value === "connect") {
            if (busy) return
            busy = key
            connectionTimer.agentId = id
            connectionTimer.start()
            return
        }
        if (action === "agent") agents = agents.map(agent => agent.id === id ? Object.assign({},agent,{connected:false}) : agent)
        syncScene()
    }
    function fetchRecipe(id) {
        if (!previewEnabled || fetching[id]) return
        const recipe = catalog.find(entry => entry.id === id)
        if (recipe && beginDownload(recipe)) fetching = Object.assign({}, fetching, {[id]:true})
    }
    function beginDownload(recipe) {
        const missing = inventory.filter(item => recipe.components.some(part => part.model.repo === item.repo)
            && !models.some(entry => entry.repo === item.repo))
        if (!missing.length) return false
        const pending = downloads.filter(item => item.state === "running")
        downloads = pending.concat(missing.filter(item => !pending.some(task => task.repo === item.repo))
            .map(item => ({repo:item.repo,state:"running",progress:0,done:0,expected:item.size})))
        if (!downloadTimer.running) downloadTimer.start()
        return true
    }
    Timer {
        id: downloadTimer
        interval: 200
        repeat: true
        onTriggered: {
            const completed = []
            root.downloads = root.downloads.map(item => {
                if (item.state !== "running") return item
                const progress = Math.min(1,item.progress+0.0625)
                if (progress === 1) completed.push(item.repo)
                return Object.assign({},item,{progress,done:progress*item.expected,state:progress === 1 ? "done" : "running"})
            })
            const pending = root.downloads.filter(item => item.state === "running")
            if (!pending.length) stop()
            if (!completed.length) return
            root.models = root.models.concat(root.inventory.filter(model => completed.includes(model.repo)))
            const active = {}
            for (const recipe of root.catalog)
                if (root.fetching[recipe.id] && recipe.components.some(part => pending.some(task => task.repo === part.model.repo)))
                    active[recipe.id] = true
            root.fetching = active
            root.syncScene()
        }
    }
    function sample() {
        tick++
        const load = instances.length ? Math.round(28 + 18 * Math.sin(tick / 3) + 5 * Math.sin(tick)) : 1
        const other = instances.filter(item => !activeProfile || item.recipeId !== activeProfile.id)
        const used = Math.min(120.22, 8 + (activeProfile?.memory ?? 0) + other.reduce((sum,item) => sum + Math.min(48,item.size / 1073741824 + 1.75),0))
        previousStats = stats
        stats = {time:Date.now()/1000, video_sizes:["480p", "768p"], memory:{total:120.22*1073741824,available:(120.22-used)*1073741824},
            gpu:{busy:load,temperature:37+load/5,watts:8+load/2}, instances:instances.map(item => {
                if (item.engine === "acestep") {
                    const state = benchmark === item.id ? "running" : completedTest === item.id ? "completed" : ""
                    return {id:item.id, media:{ready:item.ready, state, seconds:state === "completed" ? 2 : null}}
                }
                const old = previousStats?.instances?.find(entry => entry.id === item.id)?.counters
                const speed = Math.round(24 + 7*Math.sin(tick/2) + 4*Math.cos(tick))
                return {id:item.id,counters:item.chat ? {generation_tokens:(old?.generation_tokens || 1900)+speed*2,prompt_tokens:276 + tick * 3,
                    running:1,waiting:0,kv_fraction:load/200,ttft_count:1,ttft_sum:(180+load)/1000} : null}
            })}
    }
    Timer { interval: 2000; repeat: true; running: root.previewEnabled; onTriggered: root.sample() }
    Timer { id: testTimer; interval: 2000; onTriggered: { root.completedTest = root.benchmark; root.benchmark = ""; root.sample() } }
    function search(query, kind) {
        searchResults = inventory.filter(item => (kind !== "video" || item.role === "video") &&
            (item.repo + " " + item.served_name).toLowerCase().includes(query.toLowerCase())).map((item,index) =>
            ({id:item.repo,downloads:18320-index*340,gguf:item.format === "gguf",library:item.format,pipeline:item.chat ? "text-generation" : item.role}))
    }
    function openRepo(repo) {
        const item = inventory.find(model => model.repo === repo)
        repoDetail = item ? {revision:item.revision,variants:[{name:item.quant,size:item.size}]} : null
    }
    readonly property var demoChatModels: instances.filter(entry => entry.chat && entry.ready)

    function demoReply(modelName, history) {
        const questions = history.filter(message => message.role === "user").map(message => message.content)
        const prompt = questions.pop()
        const previous = questions[questions.length - 1]
        const topic = (questions[0] || prompt).slice(0, 56)
        if (/我叫什么|我的名字/.test(prompt)) {
            const name = questions.join("\n").match(/(?:我叫|我的名字是)\s*([^，。！？、\s]{1,16})/)
            return name ? "你叫" + name[1] + "。" : "这次对话里你还没告诉我名字。"
        }
        if (/刚才|上一条|上一个问题/.test(prompt))
            return previous ? "你上一条说的是「" + previous.slice(0, 100) + "」。" : "这是本次对话的第一条消息。"
        if (/^(你好|嗨|hello|hi)[！!。 ]*$/i.test(prompt))
            return "你好，我是 " + modelName + "。试试让我写一段 Raytone 的产品介绍，再让我把它精简成一句话。"
        if (/我叫|我的名字是/.test(prompt)) return "记住了，你可以在这次对话里随时问我你的名字。"
        if (history.some(message => message.role === "user" && /raytone|产品介绍/i.test(message.content))) {
            if (/精简|一句话|简短|缩短/.test(prompt)) return "Raytone 让你在本地运行 AI 模型、开展对话，并把模型接入常用智能体。"
            if (/继续|展开|举例/.test(prompt)) return "比如，先用本地模型整理一份会议纪要，再追问「哪些事项还没有负责人？」。模型会结合前面的记录，帮你列出待确认的任务。"
            return "Raytone 是一个本地 AI 工作台。你可以在这里发现、下载和运行模型，直接对话验证效果，再把选好的模型接入常用智能体。\n\n切换模型时，当前对话会保留，方便你比较不同模型的回答。"
        }
        if (previous) return "我们最初讨论的是「" + topic + "」。针对你这次提到的「" + prompt.slice(0, 48) + "」，可以先选一个具体场景，列出目标、执行步骤和验收标准。"
        return "收到「" + topic + "」。我是 " + modelName + "，现在处于演示模式。你可以继续追问，或切换模型后问我刚才说了什么。"
    }

    function chat(modelName, history) {
        stream.reply = demoReply(modelName, history)
        stream.offset = 0
        stream.promptTokens = history.reduce((total, message) => total + Math.ceil(message.content.length / 2) + 4, 0)
        stream.restart()
    }
    function stopChat() {
        stream.stop()
        chatEnded()
    }
    Timer {
        id: stream
        property string reply
        property int offset
        property int promptTokens
        interval: 48
        repeat: true
        onTriggered: {
            const chunk = reply.slice(offset, offset + 2)
            offset += chunk.length
            root.chatDelta(chunk)
            if (offset < reply.length) return
            stop()
            const generated = Math.ceil(offset / 2)
            root.chatDone({ usage: { prompt_tokens: promptTokens, completion_tokens: generated },
                            seconds: generated * interval / 1000, first_token_seconds: interval / 1000 })
            root.chatEnded()
        }
    }
    signal copyFinished(string value, bool success)
    TextEdit { id: clipboardEditor; visible: false }
    function copy(value) {
        clipboardEditor.text = value
        clipboardEditor.selectAll()
        clipboardEditor.copy()
        clipboardEditor.clear()
        clipboardEditor.paste()
        copyFinished(value, clipboardEditor.text === value)
        clipboardEditor.clear()
    }
    function launchAgent(c) {}
    function video(prompt, size, seconds, model, steps) { videoTimer.restart() }
    function stopVideo() { videoTimer.stop(); videoEnded() }
    Timer { id: videoTimer; interval: 3500; onTriggered: { root.videoDone("",3.5); root.videoEnded() } }
    function open(p) {}

    FileView { id: recipesFile; path: root.dataDir + "/recipes.json"; blockLoading: true }
    FileView { id: modelsFile; path: root.dataDir + "/models.json"; blockLoading: true }
    FileView { id: instancesFile; path: root.dataDir + "/instances.json"; blockLoading: true }
    FileView { id: agentsFile; path: root.dataDir + "/agents.json"; blockLoading: true }
    FileView { id: discoverFile; path: root.dataDir + "/discover.json"; blockLoading: true }
}
