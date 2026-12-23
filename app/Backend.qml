import QtQuick
import QtCore
import Quickshell
import Quickshell.Io
import "."
import "logic.js" as Logic

// Everything the app knows comes from `raytone-models ... --json`; the app keeps no model state of
// its own. Lists refresh while the window is open; one action runs at a time.
Item {
    id: root
    readonly property string chatToken: Quickshell.env("RAYTONE_CHAT_TOKEN") || ""
    readonly property string chatDirectory: Quickshell.env("RAYTONE_CHAT_DIR") || Quickshell.env("HOME") + "/.local/state/raytone-chat-preview"

    property string cli: "raytone-models"
    property var videoArtifacts: ({})
    function indexVideos(paths) {
        if (!paths.length) return
        if (videoIndexer.running) {
            videoIndexer.queued = paths
            return
        }
        videoIndexer.command = ["python3", decodeURIComponent(Qt.resolvedUrl("video_artifacts.py").toString().replace(/^file:\/\//, "")), ...paths]
        videoIndexer.running = true
    }
    Process {
        id: videoIndexer
        property var queued: []
        onExited: {
            const next = queued
            queued = []
            if (next.length) Qt.callLater(root.indexVideos, next)
        }
        stdout: StdioCollector {
            waitForEnd: true
            onStreamFinished: root.videoArtifacts = Object.assign({}, root.videoArtifacts, root.parse(text, {}))
        }
    }
    property var recipes: []
    property var refusedRecipes: []
    property var sceneProfiles: []
    readonly property var activeProfile: sceneProfiles.find(p => p.registered &&
        p.parts.every(part => instances.some(i => i.ready && i.served_name === part[0]))) || null
    // A successful CLI return can precede readiness by several minutes.
    readonly property var pendingProfile: busy.startsWith("scene:")
        ? sceneProfiles.find(p => p.id === busy.split(":")[2]) || null
        : sceneProfiles.find(p => p.registered && p.parts.length && p.parts.some(part =>
            instances.some(i => i.served_name === part[0] && !i.ready))) || null
    readonly property real profileProgress: pendingProfile && pendingProfile.parts.length
        ? pendingProfile.parts.filter(part => instances.some(i => i.ready && i.served_name === part[0])).length / pendingProfile.parts.length : 0
    property int elapsedSeconds: 0
    onPendingProfileChanged: if (!pendingProfile) elapsedSeconds = 0
    Timer { interval: 1000; running: !!root.pendingProfile; repeat: true; onTriggered: root.elapsedSeconds++ }
    function requestProfile(id, stop) {
        const action = stop ? "stop" : "start"
        act("scene:" + action + ":" + id, ["scene", action, id, "--json"], stop ? "Stopped" : "Ready")
    }
    property var models: []
    property var ollamaModels: []      // Ollama's own library, when its service is up
    property var instances: []
    property var agents: []
    property var downloads: []
    property var engines: []
    property var stats: null
    property var previousStats: null
    readonly property bool openMonitor: Quickshell.env("RAYTONE_MONITOR_OPEN") === "1"
    property bool monitoring: false
    property var statsHistory: []
    property var searchResults: []
    property var repoDetail: null
    property bool searching: false
    property bool loadingRepo: false
    property string busy: ""           // the key of the action in flight
    property string lastError: ""
    property var notice: []            // source text followed by its format arguments
    property var fetching: ({})        // recipe id -> true while `recipe fetch` runs

    signal chatDelta(string text)
    signal chatReasoning(string text)
    signal chatDone(var summary)
    signal chatError(string message)
    signal chatEnded()                 // the chat process exited, finished or stopped
    signal videoDone(string path, real seconds)
    signal videoError(string message)
    signal videoEnded()

    function parse(text, fallback) {
        try { return JSON.parse(String(text || "")) } catch (e) { return fallback }
    }

    property string installedVersion: ""
    Component.onCompleted: refreshInstalledVersion()
    function refreshInstalledVersion() {
        if (!versionProc.running) versionProc.running = true
    }
    Process {
        id: versionProc
        command: [root.cli, "update", "current", "--json"]
        stdout: StdioCollector {
            waitForEnd: true
            onStreamFinished: {
                const result = root.parse(text, {})
                if (result.current) root.installedVersion = result.current
            }
        }
    }

    property var updateInfo: ({})
    property string updateAction: ""
    readonly property bool updating: updateProc.running

    Settings {
        id: updatePrefs
        location: StandardPaths.writableLocation(StandardPaths.GenericConfigLocation) + "/raytone-models/updates.ini"
        property bool automatic: true
        property double nextCheck: 0
        property string pendingVersion: ""
    }
    property alias automaticUpdates: updatePrefs.automatic
    property bool automaticRequest: false
    property string installingVersion: ""
    readonly property double checkInterval: 24 * 60 * 60 * 1000

    function setAutomaticUpdates(enabled) {
        updatePrefs.automatic = enabled
        updatePrefs.pendingVersion = ""
        updatePrefs.sync()
    }

    function checkUpdate(automatic = false) {
        if (updateProc.running) return
        automaticRequest = automatic
        updateAction = "check"
        updateInfo = {}
        updatePrefs.pendingVersion = ""
        updatePrefs.nextCheck = Date.now() + checkInterval
        updatePrefs.sync()
        const args = [cli, "update", "check", "--json"]
        if (automatic) args.push("--automatic")
        updateProc.command = args
        updateProc.running = true
    }

    function installUpdate(version, automatic = false) {
        if (updateProc.running || !version) return
        automaticRequest = automatic
        installingVersion = version
        updateAction = "install"
        updatePrefs.pendingVersion = ""
        updatePrefs.sync()
        // Package replacement can reload this QML. The user service finishes independently.
        const args = ["systemd-run", "--user", "--wait", "--pipe", "--collect", "--quiet",
                      "--", cli, "update", "install", version, "--desktop", "--json"]
        if (automatic) args.push("--automatic")
        updateProc.command = args
        updateProc.running = true
    }

    function runAutomaticUpdate() {
        if (!automaticUpdates || updating || busy || chatProc.running || videoProc.running) return
        if (updatePrefs.pendingVersion) {
            installUpdate(updatePrefs.pendingVersion, true)
        } else if (Date.now() >= updatePrefs.nextCheck) {
            checkUpdate(true)
        }
    }

    Timer {
        interval: 60000; running: true; repeat: true; triggeredOnStart: true
        onTriggered: root.runAutomaticUpdate()
    }

    Process {
        id: updateProc
        stdout: StdioCollector {
            id: updateOutput
            waitForEnd: true
        }
        stderr: StdioCollector { id: updateError; waitForEnd: true }
        onExited: function(code) {
            root.updateInfo = root.parse(updateOutput.text, null) || {
                status: "error", error: String(updateError.text).trim() || I18n.tr("That did not work (exit %1)", code) }
            if (root.updateAction === "install") root.refreshInstalledVersion()
            if (root.automaticRequest && root.automaticUpdates) {
                if (root.updateAction === "check" && root.updateInfo.status === "available") {
                    updatePrefs.pendingVersion = root.updateInfo.version
                    updatePrefs.sync()
                    Qt.callLater(root.runAutomaticUpdate)
                } else if (root.updateAction === "install" && root.updateInfo.status === "busy") {
                    updatePrefs.pendingVersion = root.installingVersion
                    updatePrefs.sync()
                }
            }
        }
    }

    function refresh() {
        if (!recipesProc.running) recipesProc.running = true
        if (!modelsProc.running) modelsProc.running = true
        if (!ollamaProc.running) ollamaProc.running = true
        if (!instancesProc.running) instancesProc.running = true
        if (!agentsProc.running) agentsProc.running = true
        if (!downloadsProc.running) downloadsProc.running = true
        if (!enginesProc.running) enginesProc.running = true
    }

    // One action at a time; the key names it for the button that started it.
    function act(key, args, ...doneNotice) {
        if (busy || actionProc.running) return
        busy = key
        lastError = ""
        actionProc.doneNotice = doneNotice
        actionProc.command = [cli].concat(args)
        actionProc.running = true
    }

    function fetchRecipe(id) {
        var f = Object.assign({}, fetching)
        f[id] = true
        fetching = f
        var p = fetchComponent.createObject(root, { recipeId: id, command: [cli, "recipe", "fetch", id, "--json"] })
        p.running = true
    }

    // Each Hub request is its own process; only the answer to the latest one is kept, so a slow
    // earlier answer never mixes with what is selected now.
    property int searchSeq: 0
    property int repoSeq: 0

    function search(query, kind) {
        searching = true
        searchResults = []
        var args = [cli, "hub", "search", query, "--json"]
        if (kind) args.splice(4, 0, "--kind", kind)
        searchSeq++
        hubComponent.createObject(root, { kind: "search", seq: searchSeq, command: args }).running = true
    }

    function openRepo(repo) {
        loadingRepo = true
        repoDetail = null
        repoSeq++
        hubComponent.createObject(root, { kind: "repo", seq: repoSeq, command: [cli, "hub", "files", repo, "--json"] }).running = true
    }

    function chat(model, messages) {
        if (chatProc.running) return
        chatProc.request = JSON.stringify({ model: model, messages: messages,
                                            chat_template_kwargs: { enable_thinking: false } })
        chatProc.running = true
    }

    function stopChat() {
        if (chatProc.running) chatProc.signal(15)
    }

    function video(prompt, size, seconds, model, steps) {
        if (videoProc.running) return
        var args = [cli, "video", "--prompt", prompt, "--size", size, "--seconds", String(seconds), "--model", model]
        if (steps === 20) args.push("--no-turbo")
        else args.push("--steps", String(steps))
        videoProc.command = args
        videoProc.running = true
    }

    function stopVideo() {
        if (videoProc.running) videoProc.signal(15)
    }

    function open(path) {
        openProc.command = ["xdg-open", path]
        openProc.running = true
    }

    signal copyFinished(string value, bool success)
    function copy(text) {
        if (copyProc.running) {
            copyFinished(text, false)
            return
        }
        copyProc.value = text
        copyProc.command = ["wl-copy", "--", text]
        copyProc.running = true
    }

    // an agent's own web UI (Hermes, OpenClaw): the CLI starts what it needs and opens it
    readonly property bool workspaceStarting: workspaceProc.running && !workspaceProc.stopping
    readonly property bool workspaceStopping: workspaceProc.running && workspaceProc.stopping
    property bool workspaceFailed: false

    readonly property string workspaceTarget: workspaceProc.agentId

    function manageWorkspace(stop, id) {
        if (workspaceProc.running || busy !== "") return
        lastError = ""
        workspaceFailed = false
        workspaceProc.agentId = id
        workspaceProc.stopping = stop
        workspaceProc.running = true
    }

    function launchWeb(id) {
        if (id === "codesphere" || id === "console") {
            manageWorkspace(false, id)
            return
        }
        // Keep stderr for launch failures without blocking unrelated actions.
        lastError = ""
        webProc.command = [root.cli, "agent-web", id]
        webProc.running = true
    }

    function launchAgent(args) {
        launchProc.command = ["omarchy-launch-tui"].concat(args)
        launchProc.running = true
    }

    Timer { interval: 5000; running: true; repeat: true; triggeredOnStart: true; onTriggered: root.refresh() }
    Timer {
        interval: root.monitoring ? 1000 : 2000
        running: true; repeat: true; triggeredOnStart: true
        onTriggered: {
            if (statsProc.running) return
            statsProc.command = [root.cli, "stats", "--json"].concat(root.monitoring ? ["--gpu", "--media"] : [])
            statsProc.running = true
        }
    }
    Timer {
        interval: 2000; running: true; repeat: true; triggeredOnStart: true
        onTriggered: {
            if (!instancesProc.running) instancesProc.running = true
            if (!downloadsProc.running) downloadsProc.running = true
        }
    }

    // A successful start registers the instance before health checks pass.
    // Keep actions disabled until both lists have been polled after the command.
    component RegistryPoll: Process {
        property int remaining: 0
        function afterAction() {
            remaining = running ? 2 : 1
            if (!running) running = true
        }
        onExited: {
            if (!remaining) return
            remaining--
            if (remaining) Qt.callLater(() => running = true)
            else if (!instancesProc.remaining && !recipesProc.remaining) root.busy = ""
        }
    }
    RegistryPoll {
        id: recipesProc
        command: [root.cli, "recipes", "--json"]
        stdout: StdioCollector {
            waitForEnd: true
            onStreamFinished: {
                var d = root.parse(text, null)
                if (d) {
                    root.recipes = d.recipes || []
                    root.refusedRecipes = d.refused || []
                    if (JSON.stringify(root.sceneProfiles) !== JSON.stringify(d.scenes || []))
                        root.sceneProfiles = d.scenes || []
                }
            }
        }
    }
    Process {
        id: ollamaProc
        command: [root.cli, "ollama", "models", "--json"]
        stdout: StdioCollector {
            waitForEnd: true
            onStreamFinished: { var d = root.parse(text, []); root.ollamaModels = Array.isArray(d) ? d : [] }
        }
    }
    Process {
        id: modelsProc
        command: [root.cli, "models", "--json"]
        stdout: StdioCollector { waitForEnd: true; onStreamFinished: root.models = root.parse(text, root.models) }
    }
    RegistryPoll {
        id: instancesProc
        command: [root.cli, "instances", "--json"]
        stdout: StdioCollector {
            property string lastList: ""
            waitForEnd: true
            onStreamFinished: {
                // Preserve the monitor selector and the focused row across unchanged polls.
                if (text === lastList) return
                const items = root.parse(text, null)
                if (Array.isArray(items)) { lastList = text; root.instances = items }
            }
        }
    }
    Process {
        id: agentsProc
        command: [root.cli, "agents", "--json"]
        property string previous: ""
        stdout: StdioCollector {
            waitForEnd: true
            onStreamFinished: {
                if (text === agentsProc.previous) return
                const rows = root.parse(text, null)
                if (!Array.isArray(rows)) return
                agentsProc.previous = text
                root.agents = rows
            }
        }
    }
    Process {
        id: downloadsProc
        command: [root.cli, "downloads", "--json"]
        stdout: StdioCollector { waitForEnd: true; onStreamFinished: root.downloads = root.parse(text, root.downloads) }
    }
    Process {
        id: enginesProc
        command: [root.cli, "engines", "--json"]
        stdout: StdioCollector { waitForEnd: true; onStreamFinished: root.engines = root.parse(text, root.engines) }
    }
    // Keep one event stream per ComfyUI service, shared by both monitor views.
    Instantiator {
        id: streams
        model: root.monitoring ? root.instances.filter(m => m.engine === "comfyui") : []
        delegate: Process {
            id: stream
            required property var modelData
            property var event: null
            command: ["node", decodeURIComponent(Qt.resolvedUrl("comfy-progress.js").toString().replace(/^file:\/\//, "")),
                      String(modelData.port)]
            running: true
            stdout: SplitParser { onRead: line => stream.event = root.parse(line, null) }
            onExited: event = null
        }
    }
    Process {
        id: statsProc
        stdout: StdioCollector {
            waitForEnd: true
            onStreamFinished: {
                var s = root.parse(text, null)
                // Keep other pages' last good memory/size information across transient failures.
                const sample = s || { time: Date.now() / 1000, instances: [] }
                for (let i = 0; i < streams.count; ++i) {
                    const stream = streams.objectAt(i)
                    if (stream) Logic.attachProgress(sample, stream.modelData.id, stream.event)
                }
                root.statsHistory = root.statsHistory.slice(-300).concat([sample])
                root.previousStats = s ? root.stats : null
                if (s) root.stats = s
            }
        }
    }
    Component {
        id: hubComponent
        Process {
            id: hubProc
            property string kind: ""
            property int seq: 0
            readonly property bool latest: seq === (kind === "search" ? root.searchSeq : root.repoSeq)
            stdout: StdioCollector {
                waitForEnd: true
                onStreamFinished: {
                    if (!hubProc.latest) return
                    if (hubProc.kind === "search") root.searchResults = root.parse(text, [])
                    else root.repoDetail = root.parse(text, null)
                }
            }
            stderr: StdioCollector { waitForEnd: true; onStreamFinished: if (hubProc.latest && String(text).trim()) root.lastError = String(text).trim() }
            onExited: {
                if (latest && kind === "search") root.searching = false
                if (latest && kind === "repo") root.loadingRepo = false
                destroy(1000)       // after the collectors have delivered
            }
        }
    }
    Process {
        id: actionProc
        property var doneNotice: []
        // the CLI reports some failures as {"error": ...} on stdout (JSON-lines commands)
        stdout: StdioCollector {
            waitForEnd: true
            onStreamFinished: {
                var d = root.parse(text, null)
                if (d && !Array.isArray(d) && d.error) root.lastError = String(d.error)
            }
        }
        stderr: StdioCollector {
            waitForEnd: true
            onStreamFinished: if (String(text).trim()) root.lastError = String(text).trim().split("\n").pop()
        }
        onExited: function(exitCode) {
            if (exitCode === 0 && (root.busy.startsWith("scene:") || root.busy.startsWith("run:") || root.busy.startsWith("recipe:") || root.busy.startsWith("stop:"))) {
                instancesProc.afterAction()
                recipesProc.afterAction()
            } else {
                root.busy = ""
            }
            if (exitCode !== 0 && !root.lastError) root.lastError = I18n.tr("That did not work (exit %1)", exitCode)
            if (exitCode === 0 && doneNotice.length) root.notice = doneNotice
            root.refresh()
        }
    }
    Process {
        id: chatProc
        property string request: ""
        command: [root.cli, "chat"]
        stdinEnabled: true
        onStarted: { write(request); stdinEnabled = false }
        stdout: SplitParser {
            onRead: function(line) {
                var d = root.parse(line, null)
                if (!d) return
                if (d.delta !== undefined) root.chatDelta(d.delta)
                else if (d.reasoning !== undefined) root.chatReasoning(d.reasoning)
                else if (d.error !== undefined) root.chatError(d.error)
                else if (d.done) root.chatDone(d)
            }
        }
        onExited: { stdinEnabled = true; root.chatEnded() }
    }
    Process {
        id: videoProc
        property bool reported: false
        onStarted: reported = false
        stdout: SplitParser {
            onRead: function(line) {
                var d = root.parse(line, null)
                if (!d) return
                if (d.done !== undefined) { videoProc.reported = true; root.videoDone(d.done, d.seconds || 0) }
                else if (d.error !== undefined) { videoProc.reported = true; root.videoError(d.error) }
            }
        }
        onExited: function(exitCode) {
            if (!reported && exitCode !== 0) root.videoError(I18n.tr("the video command ended without a result (exit %1)", exitCode))
            root.videoEnded()
        }
    }
    Process { id: openProc }
    // A cold cluster start may take a while. Other web launchers remain independent.
    Process {
        id: workspaceProc
        property bool stopping: false
        property string agentId: "codesphere"
        command: stopping ? [root.cli, agentId === "console" ? "console-stop" : "workspace-stop", "--confirm"]
                          : [root.cli, "agent-web", agentId]
        stderr: StdioCollector {
            waitForEnd: true
            onStreamFinished: {
                const message = String(text).trim().split("\n").pop().replace(/^raytone-models: /, "")
                if (message) root.lastError = I18n.tr(message)
            }
        }
        onExited: function(exitCode) {
            root.workspaceFailed = !stopping && exitCode !== 0
            if (!agentsProc.running) agentsProc.running = true
            if (exitCode !== 0 && !root.lastError)
                root.lastError = I18n.tr("That did not work (exit %1)", exitCode)
        }
    }
    Process {
        id: webProc
        stderr: StdioCollector { waitForEnd: true; onStreamFinished: if (String(text).trim()) root.lastError = String(text).trim().split("
").pop() }
        onExited: function(exitCode) { if (exitCode !== 0 && !root.lastError) root.lastError = I18n.tr("That did not work (exit %1)", exitCode) }
    }
    Process {
        id: copyProc
        property string value
        onExited: function(code) { root.copyFinished(value, code === 0) }
    }
    Process { id: launchProc }

    Component {
        id: fetchComponent
        Process {
            property string recipeId: ""
            stderr: StdioCollector { waitForEnd: true; onStreamFinished: if (String(text).trim()) root.lastError = String(text).trim().split("\n").pop() }
            onExited: {
                var f = Object.assign({}, root.fetching)
                delete f[recipeId]
                root.fetching = f
                root.refresh()
                destroy()
            }
        }
    }
}
