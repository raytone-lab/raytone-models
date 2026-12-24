import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Effects
import ".."
import "../components"
import "../logic.js" as Logic

ColumnLayout {
    id: page
    objectName: "chatPage"
    property var backend
    signal recipesRequested()
    signal modelsRequested()
    property bool streaming: false
    property bool videoMode: false
    property int videoIndex: -1
    property int textTurns: 0
    property string textKey: ""
    property string videoKey: ""
    readonly property string activeKey: videoMode ? videoKey : textKey
    readonly property bool shared: !!backend?.chatToken
    readonly property bool locked: shared && link.blocked
    readonly property bool busy: streaming || video.generating || locked
    property string playbackEvent: ""
    property var sharedModels: []
    ChatLink {
        id: link
        token: page.backend?.chatToken || ""
        onSnapshot: value => page.applyShared(value)
        onAccepted: (operation, key, content) => {
            if (operation === "edit") editor.close()
        }
    }
    readonly property string mobileEpoch: Date.now().toString() + Math.random()
    property int mobileVersion: 0
    property int mobileSeq: 0
    property var mobileOrders: ({})
    onVideoModeChanged: { mobileVersion++; nativePlayback = null }
    onActiveKeyChanged: { mobileVersion++; nativePlayback = null }
    onBusyChanged: mobileVersion++
    function focusComposer() {
        if (!page.visible || !input.enabled || Theme.modalDepth > 0 || editor.opened || input.inputMethodComposing) return
        if (!input.activeFocus) {
            input.forceActiveFocus()
        }
    }
    property bool mobileConnected: false
    onVisibleChanged: if (visible && mobileConnected) Qt.callLater(page.focusComposer)
    property bool applyingDraft: false
    function applyDraft(content, fields, reset = false) {
        const previous = input.text
        const cursor = fields.cursor_position ?? fields.cursorPosition ?? fields.cursor
        const start = fields.selection_start ?? fields.selectionStart ?? cursor
        const end = fields.selection_end ?? fields.selectionEnd ?? start
        const positioned = Number.isInteger(start) && Number.isInteger(end)
        if (!reset && previous === content && !positioned) return
        applyingDraft = true
        try {
            let caret = content.length
            if (reset) {
                if (previous !== content) input.text = content
            } else if (previous !== content) {
                let prefix = 0
                while (prefix < previous.length && previous[prefix] === content[prefix]) prefix++
                let tail = previous.length
                while (tail > prefix && caret > prefix && previous[tail - 1] === content[caret - 1]) {
                    tail--
                    caret--
                }
                if (prefix && /[\uD800-\uDBFF]/.test(content[prefix - 1])) prefix--
                if (/[\uDC00-\uDFFF]/.test(content[caret])) { tail++; caret++ }
                if (tail > prefix) input.remove(prefix, tail)
                if (caret > prefix) input.insert(prefix, content.slice(prefix, caret))
            }
            const clamp = offset => Math.min(input.length, Math.max(0, offset))
            const backward = (fields.selection_direction ?? fields.selectionDirection) === "backward"
            const anchor = clamp(positioned ? (backward ? end : start) : caret)
            const position = clamp(positioned ? (backward ? start : end) : caret)
            if (input.cursorPosition !== position || input.selectionStart !== Math.min(anchor, position)
                    || input.selectionEnd !== Math.max(anchor, position)) input.select(anchor, position)
        } finally {
            applyingDraft = false
        }
    }
    function syncDraft(state, changed) {
        const key = state.current.id
        const pending = link.edits[key]
        if (!changed && (pending || input.inputMethodComposing)) return
        applyDraft(link.draftFor(key, state.draft), pending ? {} : state, changed)
    }
    property var nativePlayback: null
    property int desktopOrder: 0
    function indexVideos() {
        if (shared || !backend?.indexVideos) return
        const paths = []
        for (let index = 0; index < messages.count; index++) {
            const row = messages.get(index)
            if (row.role === "video" && row.filePath && !backend.videoArtifacts[row.filePath]) paths.push(row.filePath)
        }
        backend.indexVideos(paths)
    }
    function acceptOrder(command) {
        if (!command.writer || !Number.isSafeInteger(command.order) || command.order < 1) return false
        const key = command.op + ":" + command.writer
        if (command.order <= (mobileOrders[key] || 0)) return false
        mobileOrders[key] = command.order
        return true
    }
    function applyPlayback(command) {
        if (!command.request_id || typeof command.playing !== "boolean" || !command.artifact_id
                || !Number.isSafeInteger(command.position_ms) || command.position_ms < 0) return "播放参数无效"
        for (let index = 0; index < messages.count; index++) {
            const row = messages.get(index)
            if (row.role !== "video" || backend.videoArtifacts?.[row.filePath] !== command.artifact_id) continue
            if (!acceptOrder(command)) return ""
            nativePlayback = {artifact_id:command.artifact_id, playing:command.playing,
                position_ms:command.position_ms, writer:command.writer, request_id:command.request_id, at_ms:Date.now()}
            const event = nativePlayback
            Qt.callLater(function() {
                if (page.nativePlayback === event) list.showVideo(index)
            })
            return ""
        }
        return "当前会话中没有对应的视频"
    }
    function publishPlayback(artifact, playing, position) {
        if (!artifact) return
        const fields = {artifact_id:artifact, playing, position_ms:Math.round(position)}
        if (shared) link.live("playback", fields)
        else nativePlayback = Object.assign(fields, {writer:link.writer, request_id:link.writer + "-" + (++desktopOrder), at_ms:Date.now()})
    }
    function mobileSnapshot() {
        if (shared) return null
        mobileConnected = true
        const rows = []
        const opts = video.options()
        const options = {size:opts.size, seconds:opts.duration === 1 ? 10 : 5}
        for (let i=0; i<messages.count; ++i) {
            const m = messages.get(i)
            rows.push({id:String(i),role:m.role === "prompt" ? "user" : m.role,localVideo:m.role === "video" ? m.filePath : "",content:m.content,model:m.author,options,
                status:busy && i===messages.count-1 ? "running" : "completed"})
        }
        return {native:true,epoch:mobileEpoch,seq:++mobileSeq,version:mobileVersion,busy,draft:input.text,composerFocused:input.activeFocus,playback:nativePlayback,
            sessions:archive.entries.map(e=>({id:e.id,title:e.title,mode:e.video?"video":"text"})),
            models:{text:ready.map(r=>r.served_name),video:[]},options:{seconds:[5,10],size:JSON.parse(video.sizes)},
            current:{id:activeKey || "new",mode:videoMode?"video":"text",messages:rows,options,
                model:videoMode ? video.modelName : (model.currentText || "请先启动对话模型")}}
    }
    function mobileAction(c) {
        if (shared || c.epoch !== mobileEpoch || c.version !== mobileVersion) return "会话已变化"
        if (c.op !== "select" && c.session_id !== (activeKey || "new")) return "会话已变化"
        if (c.op === "playback") return applyPlayback(c)
        if (c.op === "stop" && busy) {
            if (videoMode) video.stop(); else backend.stopChat()
            return ""
        }
        if (busy) return "正在生成"
        if (c.op === "draft" || c.op === "send") {
            if (typeof c.content !== "string" || c.content.length > 12000) return "输入无效"
            if (input.inputMethodComposing) return "桌面正在输入"
            if (c.op === "draft" && !acceptOrder(c)) return "会话已变化"
            applyDraft(c.content, c)
            if (c.op === "send") {
                if (!input.text.trim() || !(videoMode ? video.ready : ready[model.currentIndex])) return "请先启动对应模型"
                send()
            }
        } else if (c.op === "new" || c.op === "mode") {
            const movie = c.mode === "video"
            if (!navigate(movie,c.op === "new" ? "" : (movie ? videoKey : textKey))) return "切换失败"
            mobileVersion++
        } else if (c.op === "select") {
            const e = archive.entries.find(row=>row.id===c.session_id)
            if (!e || !navigate(e.video,e.id)) return "历史会话不可用"
        } else if (c.op === "configure" && !videoMode && model.find(c.model)>=0) {
            model.currentIndex = model.find(c.model)
            scheduleSave()
            mobileVersion++
        } else if (c.op === "configure" && videoMode && [5,10].includes(c.options?.seconds)) {
            const selection = video.options()
            if (c.options.size !== undefined) {
                if (!JSON.parse(video.sizes).includes(c.options.size)) return "当前设备不支持该分辨率"
                selection.size = c.options.size
            }
            selection.duration = c.options.seconds === 10 ? 1 : 0
            video.restore(selection)
            scheduleSave()
            mobileVersion++
        } else return "不支持此操作"
        return ""
    }
    function applyShared(state) {
        const session = state.current
        const changed = activeKey !== session.id
        const newTurn = changed || session.messages.length > messages.count
        restoring = true
        if (changed) {
            editor.close()
            messages.clear()
            replyStats = ({})
            videoMode = session.mode === "video"
            setKey(session.id)
        }
        syncDraft(state, changed)
        if (JSON.stringify(sharedModels.map(entry => entry.served_name)) !== JSON.stringify(state.models.text))
            sharedModels = state.models.text.map(name => ({served_name:name}))
        if (!videoMode) model.currentIndex = state.models.text.indexOf(session.model)
        else video.restore({size:session.options.size, duration:state.options.seconds.indexOf(session.options.seconds), steps:session.options.steps})
        streaming = state.busy && !videoMode
        video.generating = state.busy && videoMode
        videoIndex = videoMode ? session.messages.length - 1 : -1
        archive.entries = state.sessions.map(row => ({id:row.id, title:row.title, video:row.mode === "video", modified:row.modified}))
        if (state.busy) library.close()
        for (let index = 0; index < session.messages.length; index++) {
            const item = session.messages[index]
            const user = item.role === "user"
            const role = videoMode ? (user ? "prompt" : "video") : ["failed", "cancelled", "interrupted"].includes(item.status) ? "interrupted" : item.role
            const author = videoMode && !user ? [item.model, item.options.size, I18n.tr("%1 s", item.options.seconds)].join("  ·  ") : item.model || ""
            const row = {role, author, content:item.content, edited:!!item.edited, filePath:item.artifact_id || ""}
            if (index >= messages.count) messages.append(row)
            else messages.set(index, row)
        }
        restoring = false
        const event = state.playback
        if (event && playbackEvent !== event.request_id && event.writer !== link.writer) {
            playbackEvent = event.request_id
            const index = session.messages.findIndex(row => row.artifact_id === event.artifact_id)
            if (index >= 0) Qt.callLater(() => list.showVideo(index))
        } else if (newTurn) list.resumeFollowing()
    }
    property bool restoring: false
    property bool dirty: false
    property bool completed: false
    property var offsets: ({})
    ChatArchive { id: archive; preview: page.backend?.previewEnabled !== undefined }
    Timer { id: autosave; interval: 500; onTriggered: if (!page.busy) page.persist() }
    Connections {
        target: Qt.application
        function onAboutToQuit() { page.persist() }
    }
    function setKey(key) {
        if (videoMode) videoKey = key
        else textKey = key
    }
    function scheduleSave() {
        if (restoring || shared) return
        dirty = true
        autosave.restart()
    }
    function persist() {
        if (shared) return true
        autosave.stop()
        if (!dirty || restoring) return true
        if (!messages.count && !input.text.trim()) {
            if (activeKey && !archive.remove(activeKey)) return false
            setKey("")
            dirty = false
            return true
        }
        const rows = []
        for (let index = 0; index < messages.count; index++) {
            const item = messages.get(index)
            rows.push({role:item.role, content:item.content, edited:item.edited, author:item.author, filePath:item.filePath})
        }
        const key = activeKey || Date.now() + "-" + Math.random().toString(36).slice(2)
        const title = (rows.length ? rows[0].content : input.text).trim().replace(/\s+/g, " ").slice(0, 100)
        if (!archive.write(key, videoMode, title, {rows, draft:input.text, stats:replyStats, turns:textTurns,
            modelName:model.currentText, options:video.options(), unfinished:busy && !(videoMode ? video.reported : completed)})) return false
        setKey(key)
        dirty = false
        return true
    }
    function navigate(toVideo, key) {
        if (shared) return key ? link.submit("select", {session_id:key}) : link.submit("new", {mode:toVideo ? "video" : "text"})
        if (busy || !persist()) return false
        if (activeKey) offsets[activeKey] = list.following ? -1 : list.contentY - list.originY
        const saved = key ? archive.read(key) : null
        if (key && !saved) return false
        restoring = true
        resetChat()
        videoMode = toVideo
        setKey(key)
        list.following = !(key && offsets[key] >= 0)
        if (saved) {
            if (saved.unfinished && saved.rows.length) {
                const last = saved.rows[saved.rows.length - 1]
                last.content = I18n.tr("Stopped")
                if (!toVideo) last.role = "interrupted"
            }
            for (const entry of saved.rows) messages.append(entry)
            input.text = saved.draft
            replyStats = saved.stats
            textTurns = saved.turns
            if (!toVideo) model.currentIndex = Math.max(0, model.find(saved.modelName))
        }
        if (toVideo) video.restore(saved?.options)
        restoring = false
        dirty = false
        Qt.callLater(function() {
            if (page.activeKey !== key || !messages.count) return
            list.forceLayout()
            if (page.offsets[key] >= 0) list.contentY = list.originY + page.offsets[key]
            else list.positionViewAtEnd()
        })
        return true
    }
    ChatHistory {
        id: library
        shared: page.shared
        archive: archive
        activeKey: page.activeKey
        onResume: (key, isVideo) => {
            if (key === page.activeKey || page.navigate(isVideo, key)) library.close()
        }
        onDiscard: key => {
            if (page.shared) {
                link.submit("delete", {session_id:key})
                library.confirmKey = ""
                return
            }
            if (!archive.remove(key)) return
            if (page.activeKey === key) page.navigate(page.videoMode, "")
            if (page.textKey === key) page.textKey = ""
            if (page.videoKey === key) page.videoKey = ""
            library.confirmKey = ""
            archive.refresh()
        }
    }
    function resetChat() {
        list.resumeFollowing()
        videoIndex = -1
        textTurns = 0
        messages.clear()
        input.clear()
        replyStats = ({})
    }
    property var replyStats: ({})
    property var responseByModel: ({})
    property var requestModel: null
    readonly property bool demo: !!page.backend?.demoChatModels?.length
    readonly property var ready: shared ? sharedModels : demo ? page.backend.demoChatModels : Logic.chatModels(page.backend.instances)
    spacing: 14

    ListModel {
        id: messages
        onCountChanged: if (!page.shared && count) Qt.callLater(page.indexVideos)
    }
    Connections {
        target: page.backend
        ignoreUnknownSignals: true
        function onSceneReset() {
            if (page.shared) return
            editor.close()
            library.close()
            if (!page.persist()) return
            page.textKey = page.videoKey = ""
            page.resetChat()
            page.videoMode = false
            page.responseByModel = ({})
            page.requestModel = null
        }
    }

    function send() {
        if (busy) return
        var text = input.text.trim()
        if (shared) {
            if (text) link.submit("send", {content:text})
            return
        }
        if (videoMode) {
            video.generate(text)
            return
        }
        if (!text || streaming || !page.ready[model.currentIndex]) return
        list.resumeFollowing()
        messages.append({ role: "user", content: text, edited: false, author: "", filePath: "" })
        var history = []
        for (let index = 0; index < messages.count; index++) {
            const entry = messages.get(index)
            if (entry.role === "user" && index + 1 < messages.count && messages.get(index + 1).role === "interrupted") continue
            if (entry.role === "user" || entry.role === "assistant") history.push({role: entry.role, content: entry.content})
        }
        textTurns = (history.length + 1) / 2
        messages.append({ role: "assistant", content: "", edited: false, author: page.ready[model.currentIndex].served_name, filePath: "" })
        input.text = ""
        streaming = true
        completed = false
        requestModel = page.ready[model.currentIndex]
        dirty = true
        persist()
        page.backend.chat(requestModel.served_name, history)
    }

    Connections {
        target: page.shared ? null : page.backend
        function onChatDelta(text) {
            if (!page.streaming || page.completed) return
            var last = messages.count - 1
            if (last < 0) return
            messages.setProperty(last, "content", messages.get(last).content + text)
        }
        function onChatDone(summary) {
            if (!page.streaming) return
            page.completed = true
            const instance = page.requestModel
            if (instance) {
                const key = instance.engine === "ollama" ? "ollama:" + instance.served_name : instance.snapshot
                if (key) {
                    const updated = Object.assign({}, page.responseByModel)
                    updated[key] = Logic.responseMetrics(summary, instance.context)
                    page.responseByModel = updated
                }
                page.requestModel = null
            }
            var u = summary.usage || {}
            var gen = summary.seconds - (summary.first_token_seconds || 0)
            if (!instance || !messages.count) return
            const stats = page.demo
                ? ["Demo · %1 turns · Context ≈ %2 / %3 tokens", page.textTurns,
                   u.prompt_tokens + u.completion_tokens, instance.context]
                : ["%1 tokens · first token %2 s · %3 tokens/s", u.completion_tokens || 0,
                   (summary.first_token_seconds || 0).toFixed(2),
                   gen > 0 ? (u.completion_tokens / gen).toFixed(1) : "—"]
            page.replyStats = Object.assign({}, page.replyStats, { [messages.count - 1]: stats })
        }
        function onChatEnded() {
            if (!page.streaming) return
            const last = messages.count - 1
            if (!page.completed && last >= 0) {
                messages.setProperty(last, "role", "interrupted")
                if (!messages.get(last).content) messages.setProperty(last, "content", I18n.tr("Stopped"))
            }
            page.requestModel = null
            page.streaming = false
            page.dirty = true
            page.persist()
        }
        function onChatError(message) {
            if (!page.streaming) return
            var last = messages.count - 1
            if (last < 0) return
            messages.setProperty(last, "content", "! " + message)
        }
    }

    Popup {
        id: editor
        property string originalId: ""
        property int originalVersion: 0
        property int messageIndex: -1
        parent: Overlay.overlay
        anchors.centerIn: parent
        width: Math.min(560, page.width)
        padding: 20
        modal: true
        focus: true
        closePolicy: Popup.CloseOnEscape
        background: ModalSurface {}
        Overlay.modal: GlassOverlay {}
        enter: ModalEnter {}
        onOpened: draft.forceActiveFocus()
        onClosed: draft.clear()
        contentItem: ColumnLayout {
            spacing: 14
            Text { text: I18n.tr("Edit"); color: Theme.text; font.family: Theme.font; font.pixelSize: 16; font.weight: Font.DemiBold }
            ScrollView {
                Layout.fillWidth: true
                Layout.preferredHeight: Math.min(page.height * 0.5, Math.max(120, draft.contentHeight + 28))
                ScrollBar.vertical: RScrollBar {}
                TextArea {
                    id: draft
                    objectName: "messageDraft"
                    padding: 12
                    color: Theme.text
                    font.family: Theme.font
                    font.pixelSize: Theme.sizeNav
                    textFormat: TextEdit.PlainText
                    wrapMode: TextEdit.Wrap
                    background: Rectangle { radius: 10; color: Theme.glassTrack }
                }
            }
            RowLayout {
                Layout.alignment: Qt.AlignRight
                spacing: 8
                RButton { implicitWidth: 76; text: I18n.tr("Cancel"); onClicked: editor.close() }
                RButton {
                    objectName: "saveMessage"
                    implicitWidth: 76
                    text: I18n.tr("Save")
                    variant: "primary"
                    enabled: !!draft.text.trim() && !page.busy
                    onClicked: {
                        const index = editor.messageIndex
                        if (page.shared) {
                            link.submit("edit", {message_id:editor.originalId, version:editor.originalVersion, content:draft.text})
                            return
                        }
                        if (messages.get(index).content !== draft.text) {
                            messages.setProperty(index, "content", draft.text)
                            messages.setProperty(index, "edited", true)
                            page.dirty = true
                            page.persist()
                        }
                        editor.close()
                    }
                }
            }
        }
    }

    component ActionGlyph: Canvas {
        required property string glyph
        property color ink: Theme.muted
        onGlyphChanged: requestPaint()
        onInkChanged: requestPaint()
        onPaint: {
            const ctx = getContext("2d")
            ctx.reset()
            ctx.translate((width - 16) / 2, (height - 16) / 2)
            ctx.strokeStyle = ink
            ctx.lineWidth = 1.35
            ctx.lineJoin = "round"
            ctx.lineCap = "round"
            ctx.beginPath()
            if (glyph === "edit") {
                ctx.moveTo(2,14); ctx.lineTo(2.7,10.7); ctx.lineTo(11,2.4)
                ctx.bezierCurveTo(12.6,0.8,15.2,3.4,13.6,5)
                ctx.lineTo(5.3,13.3); ctx.closePath()
                ctx.moveTo(9.6,3.8); ctx.lineTo(12.2,6.4)
            } else if (glyph === "success") {
                ctx.moveTo(2,8); ctx.lineTo(6,12); ctx.lineTo(14,4)
            } else if (glyph === "failed") {
                ctx.moveTo(4,4); ctx.lineTo(12,12); ctx.moveTo(12,4); ctx.lineTo(4,12)
            } else {
                ctx.roundedRect(5.5,5.5,9,9,2,2)
                ctx.moveTo(2.5,10); ctx.quadraticCurveTo(1.5,10,1.5,8.5)
                ctx.lineTo(1.5,3.5); ctx.quadraticCurveTo(1.5,1.5,3.5,1.5)
                ctx.lineTo(8.5,1.5); ctx.quadraticCurveTo(10,1.5,10,2.5)
            }
            ctx.stroke()
        }
    }

    PageHeader {
        title: I18n.tr("Chat")
        subtitle: page.shared ? (link.offline ? I18n.tr("Chat sync offline. Reconnecting…") : link.error) : archive.failed ? I18n.tr("Cannot access local history") : ""
        RButton { visible: page.videoMode; text: I18n.tr("RECENT VIDEOS"); variant: "plain"; onClicked: video.showRecent() }
        RButton {
            text: I18n.tr("Chat history")
            variant: "plain"
            enabled: !page.busy
            onClicked: if (page.shared || (page.persist() && archive.refresh())) library.open()
        }
        RButton {
            text: "+  " + I18n.tr("New chat")
            enabled: !page.busy && (messages.count > 0 || input.text.length > 0)
            onClicked: {
                if (page.navigate(page.videoMode, "")) input.forceActiveFocus()
            }
        }
    }

    Item {
        id: stage
        Layout.fillWidth: true
        Layout.fillHeight: true
        readonly property bool empty: messages.count === 0
        property real progress: empty ? 0 : 1
        Behavior on progress { NumberAnimation { duration: 330; easing.type: Easing.InOutCubic } }

        Row {
            anchors.horizontalCenter: parent.horizontalCenter
            y: composer.y - height - 26 - (launch.visible ? launch.height + 14 : 0)
            opacity: 1 - stage.progress
            visible: opacity > 0 && y >= 0
            spacing: 12
            Image { source: Theme.symbol; width: 32; height: 32; sourceSize.width: 96; fillMode: Image.PreserveAspectFit }
            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: page.videoMode ? I18n.tr("Describe the video you want to create") : I18n.tr("How can I help today?")
                font.family: Theme.displayFont
                font.pixelSize: 24
                font.weight: Font.DemiBold
                color: Theme.text
            }
        }
        component LaunchChip: RButton {
            id: chip
            required property string symbolName
            width: launch.chipWidth
            height: 32
            contentItem: Item {
                implicitWidth: caption.implicitWidth
                Row {
                    id: caption
                    anchors.centerIn: parent
                    spacing: 6
                    Image { anchors.verticalCenter: parent.verticalCenter; source: Theme.icon(chip.symbolName); sourceSize: Qt.size(15, 15) }
                    Text { text: chip.text; font: chip.font; color: Theme.text }
                }
            }
            background: Rectangle {
                radius: height / 2
                color: chip.down ? Theme.selected : chip.hovered ? Theme.glassRaised : Theme.glass
                border.color: chip.visualFocus ? Theme.focus : chip.hovered ? Theme.hoverBorder : Theme.border
                Behavior on color { ColorAnimation { duration: 150 } }
                Behavior on border.color { ColorAnimation { duration: 150 } }
            }
        }
        Row {
            id: launch
            readonly property int chipWidth: Math.ceil(Math.max(104, localChip.implicitWidth, recipeChip.implicitWidth))
            anchors.horizontalCenter: parent.horizontalCenter
            y: composer.y - height - 22
            visible: !page.videoMode && !page.ready.length && !page.streaming
            spacing: 10
            LaunchChip { id: localChip; symbolName: "models"; text: I18n.tr("Local models"); onClicked: page.modelsRequested() }
            LaunchChip { id: recipeChip; symbolName: "recipes"; text: I18n.tr("Quick start"); onClicked: page.recipesRequested() }
        }
        ListView {
            id: list
            visible: messages.count > 0
            add: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 160 } }
            width: composer.width
            anchors.horizontalCenter: parent.horizontalCenter
            height: Math.max(0, (launch.visible ? launch.y : composer.y) - 16)
            opacity: stage.progress
            property bool following: true
            function resumeFollowing() {
                tailSlide.stop()
                cancelFlick()
                following = true
                Qt.callLater(followTail)
            }
            function showVideo(index) {
                tailSlide.stop()
                following = index === count - 1
                positionViewAtIndex(index, ListView.Contain)
            }
            function followTail() {
                if (!following || !visible || !count || moving || scrollHandle.pressed || page.restoring || height <= 0) return
                forceLayout()
                const last = itemAtIndex(count - 1)
                const target = last ? last.y + last.height - height : 0
                const distance = target - contentY
                if (last && distance > 1 && distance < height / 2) {
                    if (tailSlide.running && tailSlide.to === target) return
                    tailSlide.to = target
                    tailSlide.restart()
                } else {
                    tailSlide.stop()
                    if (!atYEnd) positionViewAtEnd()
                }
            }
            NumberAnimation {
                id: tailSlide
                target: list
                property: "contentY"
                duration: 110
                easing.type: Easing.OutCubic
            }
            onMovementStarted: { tailSlide.stop(); following = false }
            onMovementEnded: following = atYEnd
            onContentHeightChanged: if (following) Qt.callLater(followTail)
            onHeightChanged: if (following) Qt.callLater(followTail)
            onVisibleChanged: if (visible && following) Qt.callLater(followTail)
            onCountChanged: if (count && following) Qt.callLater(followTail)
            clip: true
            spacing: 22
            model: messages
            ScrollBar.vertical: RScrollBar {
                id: scrollHandle
                onPressedChanged: {
                    if (pressed) tailSlide.stop()
                    list.following = !pressed && list.atYEnd
                }
            }
            delegate: Item {
                id: msg
                onHeightChanged: if (list.following && index === list.count - 1) Qt.callLater(list.followTail)
                required property string role
                required property int index
                readonly property var stats: page.replyStats[index]
                required property string content
                width: list.width
                required property string author
                required property string filePath
                required property bool edited
                readonly property bool mine: role === "user" || role === "prompt"
                readonly property bool resultCard: role === "video"
                readonly property bool inProgress: resultCard && video.generating && index === page.videoIndex
                readonly property bool playable: resultCard && !!filePath
                implicitHeight: bubble.y + bubble.height + playerSlot.height + (actions.visible ? 34 : 0)
                Loader {
                    id: playerSlot
                    y: bubble.y + bubble.height
                    width: Math.min(bubble.width, Math.max(300, Math.min(bubble.width / 2, (list.height - 92) * 8 / 9)))
                    readonly property bool unavailable: status === Loader.Error || !!item?.failed
                    height: active && !unavailable ? width * 9 / 16 : 0
                    active: msg.playable && page.visible
                    readonly property var remotePlayback: page.shared ? link.state?.playback : page.nativePlayback
                    readonly property string artifact: page.shared ? msg.filePath : page.backend.videoArtifacts?.[msg.filePath] || ""
                    readonly property string writer: link.writer
                    function broadcast(playing, position) {
                        page.publishPlayback(artifact, playing, position)
                    }
                    readonly property url mediaUrl: !active ? "" : page.shared ? video.artifactUrl(msg.filePath)
                        : msg.filePath.startsWith("/") ? "file://" + msg.filePath : msg.filePath
                    source: active ? "../components/ChatVideo.qml" : ""
                }
                RowLayout {
                    id: header
                    visible: !msg.mine
                    width: parent.width - 12
                    spacing: 8
                    Image { source: msg.resultCard ? Theme.icon("video") : Theme.symbol; Layout.preferredWidth: 20; Layout.preferredHeight: 20; sourceSize.width: 60; fillMode: Image.PreserveAspectFit }
                    Text {
                        text: msg.author
                        textFormat: Text.PlainText
                        Layout.maximumWidth: header.width * (msg.resultCard ? 0.9 : 0.45)
                        elide: Text.ElideRight
                        font.family: Theme.font
                        font.weight: Font.DemiBold
                        font.pixelSize: Theme.sizeBody
                        color: Theme.text
                    }
                    Text {
                        Layout.fillWidth: true
                        text: msg.stats ? I18n.tr(...msg.stats) : ""
                        font.family: Theme.font
                        font.pixelSize: Theme.sizeCaption
                        color: Theme.muted
                        wrapMode: Text.Wrap
                    }
                }
                Rectangle {
                    id: bubble
                    y: msg.mine ? 0 : header.height + 10
                    x: msg.mine ? list.width - width - 12 : 0
                    width: msg.mine ? Math.min(list.width * 0.78, body.implicitWidth + 32) : list.width - 12
                    height: msg.playable ? Math.max(44, videoStatus.implicitHeight + 10) : msg.resultCard ? Math.max(58, videoStatus.implicitHeight + 22) : body.implicitHeight + (msg.mine ? 22 : 0)
                    radius: 16
                    color: msg.resultCard && !msg.playable ? Theme.glassTrack : msg.mine ? Qt.alpha(Theme.text, Theme.dark ? 0.10 : 0.06) : "transparent"
                    RowLayout {
                        anchors.fill: parent
                        anchors.margins: msg.playable ? 0 : 12
                        anchors.rightMargin: msg.playable ? bubble.width - playerSlot.width : 12
                        visible: msg.resultCard
                        spacing: 10
                        WaitingDots { visible: msg.inProgress }
                        Text {
                            id: videoStatus
                            Layout.fillWidth: true
                            wrapMode: Text.Wrap
                            textFormat: Text.PlainText
                            text: msg.resultCard ? msg.content : ""
                            color: msg.content.startsWith("! ") ? Theme.errorText : Theme.text
                            font.family: Theme.font
                            font.pixelSize: Theme.sizeBody
                        }
                        RButton {
                            visible: !msg.inProgress
                            text: I18n.tr("Reuse prompt")
                            enabled: !input.text && !page.streaming && !video.generating
                            variant: "plain"
                            onClicked: {
                                page.videoMode = true
                                input.text = messages.get(msg.index - 1).content
                                input.forceActiveFocus()
                            }
                        }
                        RButton {
                            visible: msg.playable && playerSlot.unavailable
                            text: I18n.tr("Open")
                            onClicked: page.shared ? video.openArtifact(msg.filePath) : page.backend.open(msg.filePath)
                        }
                    }
                    WaitingDots {
                        x: 14
                        anchors.verticalCenter: parent.verticalCenter
                        visible: msg.role === "assistant" && !msg.content && page.streaming && msg.index === messages.count - 1
                    }
                    TextEdit {
                        id: body
                        visible: !msg.resultCard
                        anchors.fill: parent
                        anchors.margins: msg.mine ? 11 : 0
                        anchors.leftMargin: msg.mine ? 16 : 0
                        anchors.rightMargin: anchors.leftMargin
                        text: msg.content
                        color: msg.content.indexOf("! ") === 0 ? Theme.errorText : Theme.text
                        font.family: Theme.font
                        font.pixelSize: Theme.sizeNav
                        wrapMode: TextEdit.Wrap
                        readOnly: true
                        selectByMouse: true
                        textFormat: TextEdit.PlainText
                    }
                }
                Row {
                    id: actions
                    visible: !msg.resultCard && !!msg.content && !(page.streaming && msg.index === messages.count - 1)
                    x: msg.mine ? bubble.x + bubble.width - width : 0
                    y: bubble.y + bubble.height + 4
                    spacing: 2
                    Text {
                        visible: msg.edited
                        height: 30
                        verticalAlignment: Text.AlignVCenter
                        text: I18n.tr("Edited")
                        font.family: Theme.font
                        font.pixelSize: Theme.sizeCaption
                        color: Theme.muted
                    }
                    CopyButton {
                        id: copyAction
                        objectName: "copyMessage" + msg.index
                        width: 30; height: 30; padding: 0; leftPadding: 0
                        backend: page.backend
                        value: msg.content
                        variant: "plain"
                        contentItem: ActionGlyph {
                            glyph: copyAction.result
                            ink: glyph === "success" ? Theme.readyText : glyph === "failed" ? Theme.errorText : copyAction.hovered ? Theme.text : Theme.muted
                        }
                        RTip { visible: copyAction.hovered; text: copyAction.text }
                    }
                    RButton {
                        id: editAction
                        visible: msg.role !== "prompt" && msg.role !== "interrupted"
                        objectName: "editMessage" + msg.index
                        width: 30; height: 30; padding: 0; leftPadding: 0
                        variant: "plain"
                        text: I18n.tr("Edit")
                        enabled: !page.streaming
                        contentItem: ActionGlyph { glyph: "edit"; ink: editAction.hovered ? Theme.text : Theme.muted }
                        RTip { visible: editAction.hovered; text: editAction.text }
                        onClicked: {
                            editor.messageIndex = msg.index
                            if (page.shared) {
                                editor.originalVersion = link.state.version
                                editor.originalId = link.state.current.messages[msg.index].id
                            }
                            draft.text = msg.content
                            editor.open()
                        }
                    }
                }
            }
        }
        Rectangle {
            id: composer
            anchors.horizontalCenter: parent.horizontalCenter
            width: Math.min(760, stage.width)
            property real reveal: page.videoMode ? 1 : 0
            Behavior on reveal { NumberAnimation { duration: 240; easing.type: Easing.InOutCubic } }
            readonly property bool inlineOptions: video.autoSteps > 0 && width >= video.implicitWidth + 400
            readonly property real extra: inlineOptions || !video.autoSteps ? 0 : reveal * (video.implicitHeight + 10)
            height: Math.max(44, Math.min(136, input.implicitHeight + 8)) + 68 + extra
            y: (stage.height - height) * (0.46 + 0.54 * stage.progress)
            radius: 16
            color: Theme.glassRaised
            border.color: input.activeFocus ? Theme.hoverBorder : Theme.border
            Behavior on border.color { ColorAnimation { duration: 150 } }
            RectangularShadow {
                anchors.fill: parent
                z: -1
                radius: parent.radius
                blur: 24
                offset: Qt.vector2d(0, 6)
                color: Theme.dark ? "#33000000" : "#17334666"
            }
            ScrollView {
                anchors.fill: parent
                anchors.leftMargin: 18
                anchors.rightMargin: 18
                anchors.topMargin: 12
                anchors.bottomMargin: 54 + composer.extra
                contentWidth: availableWidth
                ScrollBar.vertical.policy: ScrollBar.AlwaysOff
                ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
                TextArea {
                    id: input
                    enabled: !page.shared || !!link.state
                    objectName: "chatInput"
                    textFormat: TextEdit.PlainText
                    onInputMethodComposingChanged: if (!inputMethodComposing && page.shared) Qt.callLater(function() {
                        if (link.state && !page.restoring) page.syncDraft(link.state, false)
                    })
                    onTextChanged: {
                        if (!page.shared) {
                            if (!page.restoring && !page.applyingDraft) page.mobileVersion++
                            page.scheduleSave()
                        } else if (!page.restoring && !page.applyingDraft && link.state) link.editDraft(text)
                    }
                    selectionColor: Theme.accent
                    selectedTextColor: Theme.accentText
                    placeholderText: page.videoMode ? I18n.tr("The scene, the shots and the camera, then the sound: dialogue, effects, music.") : I18n.tr("Ask a question or describe a task")
                    placeholderTextColor: Theme.muted
                    color: Theme.text
                    font.family: Theme.font
                    font.pixelSize: Theme.sizeNav
                    wrapMode: TextArea.Wrap
                    background: null
                    Keys.onReturnPressed: function(event) {
                        if (input.inputMethodComposing || (event.modifiers & Qt.ShiftModifier))
                            event.accepted = false
                        else
                            page.send()
                    }
                }
            }
            VideoPage {
                id: video
                shared: page.shared
                capabilities: link.state
                backend: page.backend
                openAbove: !stage.empty
                x: composer.inlineOptions ? toolbar.x + optionsSlot.x : 12
                width: composer.inlineOptions ? implicitWidth : parent.width - 24
                y: composer.inlineOptions ? toolbar.y + (toolbar.height - height) / 2 : parent.height - 50 - composer.extra
                opacity: composer.inlineOptions ? composer.reveal : Math.max(0, (composer.reveal - 0.7) / 0.3)
                visible: page.videoMode && autoSteps > 0 && opacity > 0
                enabled: page.videoMode && !page.locked
                onOptionsEdited: {
                    if (!page.shared) return page.scheduleSave()
                    const selection = video.options()
                    link.submit("configure", {options:{size:selection.size, seconds:link.state.options.seconds[selection.duration],
                        steps:selection.steps}})
                }
                onGeneratingChanged: if (!page.shared && !generating && page.videoIndex >= 0) {
                    page.dirty = true
                    page.persist()
                }
                onSubmitted: (prompt, summary) => {
                    list.resumeFollowing()
                    messages.append({role: "prompt", content: prompt, edited: false, author: "", filePath: ""})
                    page.videoIndex = messages.count
                    messages.append({role: "video", content: I18n.tr("Queued"), edited: false, author: summary, filePath: ""})
                    input.clear()
                    page.dirty = true
                    page.persist()
                }
                onUpdated: (status, path, failed) => {
                    if (page.videoIndex < 0) return
                    messages.setProperty(page.videoIndex, "content", (failed ? "! " : "") + status)
                    messages.setProperty(page.videoIndex, "filePath", path)
                    if (path) Qt.callLater(page.indexVideos)
                }
            }
            RowLayout {
                id: toolbar
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                anchors.margins: 12
                spacing: 8
                SegmentedControl {
                    labels: [I18n.tr("Text"), I18n.tr("Video")]
                    cellWidth: composer.width < 480 ? 50 : 64
                    currentIndex: page.videoMode ? 1 : 0
                    enabled: !page.busy
                    onSelected: index => {
                        if (page.shared) link.submit("mode", {mode:index === 1 ? "video" : "text"})
                        else page.navigate(index === 1, index === 1 ? page.videoKey : page.textKey)
                        input.forceActiveFocus()
                    }
                }
                Text {
                    visible: page.videoMode
                    text: video.modelName || I18n.tr("No model running")
                    color: Theme.muted
                    font.family: Theme.font
                    font.pixelSize: Theme.sizeControl
                    elide: Text.ElideRight
                    Layout.maximumWidth: 108
                    leftPadding: 6
                }
                Rectangle {
                    visible: page.videoMode && composer.inlineOptions
                    implicitWidth: 1
                    implicitHeight: 16
                    color: Theme.border
                }
                Item { id: optionsSlot; visible: page.videoMode; Layout.fillWidth: true }
                RComboBox {
                    id: model
                    objectName: "chatModel"
                    onActivated: page.shared ? link.submit("configure", {model:currentText}) : page.scheduleSave()
                    visible: !page.videoMode
                    enabled: page.ready.length > 0 && !page.busy
                    displayText: page.ready.length ? currentText : I18n.tr("No model running")
                    openAbove: !stage.empty
                    model: page.ready.map(instance => instance.served_name)
                    Layout.preferredWidth: 156
                    Layout.maximumWidth: 156
                    RTip { visible: model.hovered && !model.popup.visible && model.contentItem.truncated; text: model.displayText }
                }
                Item { visible: !page.videoMode; Layout.fillWidth: true }
                Text {
                    visible: !page.videoMode && composer.width > 620
                    text: page.ready.length ? I18n.tr("Shift+Enter for a new line") : I18n.tr("Start a model to send")
                    color: Theme.muted
                    font.family: Theme.font
                    font.pixelSize: Theme.sizeCaption
                }
                RButton {
                    visible: page.videoMode
                    objectName: "generateVideo"
                    Layout.preferredWidth: 92
                    Layout.preferredHeight: 36
                    variant: video.generating ? "stop" : "primary"
                    text: video.generating ? I18n.tr("Stop") : I18n.tr("Generate")
                    enabled: !page.locked && (video.generating ? !video.stopping : video.ready && !!input.text.trim())
                    onClicked: video.generating ? (page.shared ? link.stop() : video.stop()) : page.send()
                }
                RButton {
                    visible: !page.videoMode
                    Layout.preferredWidth: 36
                    Layout.preferredHeight: 36
                    leftPadding: 0
                    rightPadding: 0
                    variant: page.streaming ? "stop" : "primary"
                    text: page.streaming ? "■" : "↑"
                    font.pixelSize: page.streaming ? 14 : 21
                    Accessible.name: page.streaming ? I18n.tr("Stop") : I18n.tr("Send")
                    RTip { visible: parent.hovered; text: page.streaming ? I18n.tr("Stop") : I18n.tr("Send") }
                    enabled: !page.locked && (page.streaming || (input.text.trim() !== "" && !!page.ready[model.currentIndex]))
                    onClicked: page.streaming ? (page.shared ? link.stop() : page.backend.stopChat()) : page.send()
                }
            }
        }
    }
}
