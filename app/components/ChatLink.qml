import QtQuick

Item {
    id: link
    required property string token
    readonly property string base: "http://127.0.0.1:18761/api/chat"
    property var state: null
    property bool pending: false
    readonly property string writer: Date.now() + "-" + Math.random().toString(36).slice(2)
    property int liveOrder: 0
    // A snapshot can arrive before the write acknowledgement. Keep each edit
    // until its own request succeeds, even across offline polls or a tab switch.
    property var edits: ({})
    function editDraft(content) {
        edits[state.current.id] = {content}
        if (!flush.running) flush.start()
    }
    function draftFor(sessionId, remote) {
        return edits[sessionId]?.content ?? remote ?? ""
    }
    Timer {
        id: flush
        interval: 65
        onTriggered: {
            const edit = link.edits[link.state?.current.id]
            if (edit && !link.blocked) link.live("draft", edit)
        }
    }
    property bool offline: false
    property string error: ""
    readonly property bool blocked: pending || offline || !state
    signal snapshot(var value)
    signal accepted(string operation, string sessionId, string content)
    visible: false

    function request(path, data, callback) {
        const xhr = new XMLHttpRequest()
        xhr.open(data ? "POST" : "GET", base + path)
        xhr.setRequestHeader("Authorization", "Bearer " + token)
        if (data) xhr.setRequestHeader("Content-Type", "application/json")
        xhr.onreadystatechange = function() {
            if (xhr.readyState !== XMLHttpRequest.DONE) return
            let result = null
            try { result = JSON.parse(xhr.responseText) } catch (ignored) {}
            callback(xhr.status, result)
        }
        xhr.send(data ? JSON.stringify(data) : null)
    }
    function receive(value) {
        if (state && state.epoch === value.epoch && state.seq >= value.seq) return false
        const changed = state?.current.id !== value.current.id || state?.version !== value.version
        state = value
        snapshot(value)
        if (changed && edits[value.current.id]) flush.restart()
        return true
    }
    function poll() {
        const cursor = state && !offline ? "?after=" + state.epoch + ":" + state.seq : ""
        request("/state" + cursor, null, function(status, result) {
            const reconnect = link.offline
            link.offline = status !== 200 || !result?.current
            if (!link.offline) {
                link.receive(result)
                if (reconnect && link.edits[link.state.current.id]) flush.restart()
            }
            retry.interval = link.offline ? 1600 : 10
            retry.start()
        })
    }
    function live(operation, fields) {
        if (!state || offline) return
        const order = ++liveOrder
        const data = Object.assign({op:operation, epoch:state.epoch, session_id:state.current.id,
            version:state.version, request_id:writer + "-" + order, writer, order}, fields)
        request("/commands", data, function(status, result) {
            if (data.epoch !== link.state.epoch) return
            const latest = operation === "draft" && link.edits[data.session_id] === fields
            if (status === 200 && result?.state) {
                if (latest) delete link.edits[data.session_id]
                // A newer poll might have arrived while this edit was pending.
                if (!link.receive(result.state) && latest && data.session_id === link.state.current.id)
                    link.snapshot(link.state)
            } else if (status !== 409) {
                link.error = result?.error || "connection_error"
            }
        })
    }
    function submit(operation, fields) {
        if (blocked) return false
        const data = Object.assign({op:operation, session_id:state.current.id, version:state.version,
            request_id:Date.now() + "-" + Math.random().toString(36).slice(2)}, fields || {})
        const sent = edits[data.session_id]
        pending = true
        error = ""
        request("/commands", data, function(status, result) {
            link.pending = false
            if (status === 200 && result?.state) {
                if (operation === "delete" || (operation === "send" && link.edits[data.session_id] === sent))
                    delete link.edits[data.session_id]
                link.accepted(operation, data.session_id, data.content || "")
                // A long poll may have already delivered this send while it was pending.
                if (!link.receive(result.state) && operation === "send" && link.state.current.id === data.session_id)
                    link.snapshot(link.state)
                if (link.edits[link.state.current.id]) flush.restart()
            } else {
                link.error = result?.error || "connection_error"
                if (link.state) link.snapshot(link.state)
            }
        })
        return true
    }
    function stop() {
        const rows = state?.current.messages
        if (state?.busy) submit("stop", {task_id:rows[rows.length - 1].task_id})
    }
    Timer { id: retry; onTriggered: link.poll() }
    Component.onCompleted: if (token) Qt.callLater(link.poll)
}
