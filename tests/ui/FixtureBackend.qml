import QtQuick
import Quickshell
import Quickshell.Io

// The app's Backend API over fixture files (design/mockups/data, real output from the Thor), for
// rendering the pages without the CLI.
Item {
    id: root
    property string dataDir: Quickshell.env("RAYTONE_UI_DATA")
    property var recipes: parse(recipesFile.text()).recipes || []
    property var refusedRecipes: []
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
    property bool monitoring: false
    readonly property var statsHistory: [previousStats, stats]
    property var previousStats: ({ time: 100, memory: { total: 130595930112, available: 55000000000 }, instances: [{ id: "qwen3-8-27b", counters: { generation_tokens: 1000 } }] })
    property var stats: ({ time: 102, memory: { total: 130595930112, available: 52000000000 }, instances: [{ id: "qwen3-8-27b", counters: { generation_tokens: 1049 } }] })
    property var searchResults: (parse(discoverFile.text()) || {}).search || []
    property var repoDetail: parse(discoverFile.text())
    property bool searching: false
    property bool loadingRepo: false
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
    property bool automaticUpdates: true
    function setAutomaticUpdates(enabled) { automaticUpdates = enabled }
    function checkUpdate() {}
    function installUpdate(version) {}
    function refresh() {}
    function act(key, args, done) {}
    function fetchRecipe(id) {}
    function search(q, k) {}
    function openRepo(r) {}
    function chat(m, msgs) {}
    function stopChat() {}
    function copy(t) {}
    function launchAgent(c) {}
    function video(prompt, size, seconds, model, steps) {}
    function stopVideo() {}
    function open(p) {}

    FileView { id: recipesFile; path: root.dataDir + "/recipes.json"; blockLoading: true }
    FileView { id: modelsFile; path: root.dataDir + "/models.json"; blockLoading: true }
    FileView { id: instancesFile; path: root.dataDir + "/instances.json"; blockLoading: true }
    FileView { id: agentsFile; path: root.dataDir + "/agents.json"; blockLoading: true }
    FileView { id: discoverFile; path: root.dataDir + "/discover.json"; blockLoading: true }
}
