import QtQuick

Item {
    id: link
    required property string token
    readonly property string base: "http://127.0.0.1:18761/api/chat"
    property var state: null
    property bool pending: false
    readonly property string writer: Date.now() + "-" + Math.random().toString(36).slice(2)
    property int liveOrder: 0
    property int draftPending: 0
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
        if (state && state.epoch === value.epoch && state.seq >= value.seq) return
        state = value
        snapshot(value)
    }
    function poll() {
        const cursor = state && !offline ? "?after=" + state.epoch + ":" + state.seq : ""
        request("/state" + cursor, null, function(status, result) {
            link.offline = status !== 200 || !result?.current
            if (!link.offline) link.receive(result)
            retry.interval = link.offline ? 1600 : 10
            retry.start()
        })
    }
    function live(operation, fields) {
        if (!state || offline) return
        const order = ++liveOrder
        if (operation === "draft") draftPending = order
        const data = Object.assign({op:operation, epoch:state.epoch, session_id:state.current.id,
            version:state.version, request_id:writer + "-" + order, writer, order}, fields)
        request("/commands", data, function(status, result) {
            if (link.draftPending === order) link.draftPending = 0
            if (status === 200 && result?.state) link.receive(result.state)
            else if (status !== 409) link.error = "connection_error"
        })
    }
    function submit(operation, fields) {
        if (blocked) return false
        const data = Object.assign({op:operation, session_id:state.current.id, version:state.version,
            request_id:Date.now() + "-" + Math.random().toString(36).slice(2)}, fields || {})
        pending = true
        error = ""
        request("/commands", data, function(status, result) {
            link.pending = false
            if (status === 200 && result?.state) {
                link.accepted(operation, data.session_id, data.content || "")
                link.receive(result.state)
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
