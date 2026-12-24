import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import ".."
import "../logic.js" as Logic

MonitorGlass {
    id: hud
    required property var backend
    required property bool pinned
    required property int mode  // 0 strip, 1 focused, 2 all models
    signal setMode(int value)
    signal togglePin()
    signal dismiss()
    signal moveBy(real dx, real dy)
    signal dropAt()
    readonly property color ink: Theme.text
    readonly property color accent: Theme.dark ? "#84b5ff" : "#3565c9"
    readonly property color dim: Theme.dark ? Theme.muted : "#47566c"
    readonly property color ghost: Theme.glassTrack
    readonly property int margin: 18
    readonly property int rowHeight: 32
    readonly property string face: Theme.font
    property bool menuOpen: false
    property int restoreMode: 2
    width: 344
    height: menuOpen ? 56 + menu.height : strip ? 40 : expanded ? 158 + list.height : 184
    radius: strip && !menuOpen ? 12 : Theme.radiusCard + 5
    clip: true
    Behavior on height { NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }
    readonly property bool strip: mode === 0
    readonly property bool expanded: mode === 2
    readonly property var models: backend.instances.slice().sort((a, b) => Logic.monitorOrder(a) - Logic.monitorOrder(b))
    readonly property var history: backend.statsHistory
    readonly property var latest: history[history.length - 1]
    readonly property var previous: history[history.length - 2]
    readonly property var gpu: latest && latest.gpu || {}
    readonly property var memory: latest && latest.memory
    readonly property var work: Logic.monitorActivity(models, previous, latest)
    property var selection: ({id: "", active: [], since: 0})
    property bool locked: false
    readonly property string key: selection.id
    readonly property var current: models.find(m => m.id === key)
    readonly property var media: Logic.mediaStatus(latest, key)
    readonly property bool activeJob: work.active.includes(key)
    readonly property bool tokens: !!Logic.tokenModel(current)
    readonly property real now: latest ? latest.time : 0
    readonly property string name: current ? current.served_name : I18n.tr("System resources")
    readonly property string gpuValue: Logic.metric(gpu.busy, 0, "%")
    readonly property var memPercent: Logic.memoryPercent(memory)
    readonly property string memValue: memPercent !== null ? Logic.metric((memory.total - memory.available) / Logic.GIB, 1, " GiB") : "—"
    property string lastKey: ""
    property string lastReading: ""
    readonly property bool holding: !!selection.ended && key === lastKey && !activeJob
        && (!!tokens || !!current && current.engine === "comfyui")
    readonly property string reading: holding ? lastReading : !current ? "GPU " + gpuValue
        : tokens ? Logic.metric(Logic.tokensPerSecond(previous, latest, key), 1, " tok/s")
        : media.steps ? I18n.tr("Step %1 / %2", media.step, media.steps)
        : current.engine === "acestep" && Number.isFinite(media.seconds)
          ? Logic.metric(media.seconds, 1, " s") : summary(current)

    function summary(model) {
        const data = Logic.mediaStatus(latest, model.id)
        if (model.engine === "acestep") {
            if (data.state === "running") return I18n.tr("Generating") + " " + Logic.metric(data.seconds, 1, " s")
            if (data.ready === true) return I18n.tr("Idle")
            if (data.ready === false) return I18n.tr("Starting")
            return "—"
        }
        if (!model.ready) return I18n.tr("Starting")
        if (model.engine === "comfyui") {
            if (data.steps) return I18n.tr("%1/%2 Steps", data.step, data.steps)
            if (data.running) return I18n.tr("Generating")
            if (data.waiting) return I18n.tr("Queued")
            return data.running === 0 ? I18n.tr("Idle") : "—"
        }
        if (!Logic.tokenModel(model)) return I18n.tr("Ready")
        const counters = Logic.counters(latest, model.id)
        if (counters.waiting && !counters.running) return I18n.tr("Queued")
        const rate = Logic.tokensPerSecond(previous, latest, model.id)
        return counters.running && !rate ? I18n.tr("Generating") : Logic.metric(rate, 1, " tok/s")
    }
    function collapse() {
        menuOpen = false
        if (!strip) restoreMode = mode
        setMode(strip ? restoreMode : 0)
    }
    function updateFocus() {
        if (key && !current) {
            lastKey = ""
            locked = false
            selection = {id: "", active: [], since: 0}
        }
        const paused = menuOpen || locked || grip.pressed || (hover.hovered && selection.since > 0)
        selection = Logic.followMonitor(selection, work, now, paused)
        if (activeJob) {
            lastKey = key
            lastReading = reading
        }
    }
    // Defer until the bindings derived from the same sample have all updated.
    onLatestChanged: Qt.callLater(updateFocus)
    onModelsChanged: Qt.callLater(updateFocus)
    Component.onCompleted: Qt.callLater(updateFocus)
    function selectModel(id) {
        selection = {id, active: work.active, since: now, manual: true}
    }
    function cycle(direction) {
        if (!models.length) return
        let i = models.findIndex(m => m.id === key)
        if (i < 0 && direction < 0) i = 0
        selectModel(models[(i + direction + models.length) % models.length].id)
    }

    HoverHandler { id: hover }
    MouseArea {
        anchors.fill: parent
        acceptedButtons: Qt.NoButton
        enabled: !hud.expanded && !hud.menuOpen
        property real pending: 0
        onWheel: event => {
            const delta = event.angleDelta.y || event.pixelDelta.y
            if (pending * delta < 0) pending = 0
            pending += delta
            if (Math.abs(pending) >= 120) {
                hud.cycle(pending > 0 ? -1 : 1)
                pending = 0
            }
            event.accepted = true
        }
    }
    component Label: Text {
        color: hud.ink
        font.family: Theme.font
        font.features: ({"tnum":1})
        font.pixelSize: 13
        elide: Text.ElideRight
        textFormat: Text.PlainText
    }
    component Caption: Label {
        color: hud.dim
        font.family: hud.face
        font.pixelSize: 11
        font.weight: Font.DemiBold
        font.letterSpacing: 0.4
    }

    // The entire header remains draggable, including the logo.
    Item {
        id: header
        width: parent.width
        height: monitorHeader.implicitHeight
        RowLayout {
            visible: hud.strip && !hud.menuOpen
            x: 40; width: parent.width - x - 72; height: parent.height
            spacing: 10
            Label { Layout.fillWidth: true; text: hud.name; font.pixelSize: 12 }
            Label { Layout.maximumWidth: 104; text: hud.reading; font.pixelSize: 12 }
            Label { visible: !!hud.current; text: "GPU " + hud.gpuValue; color: hud.dim; font.pixelSize: 11 }
        }
        MouseArea {
            id: grip
            anchors.fill: parent
            cursorShape: pressed ? Qt.ClosedHandCursor : Qt.OpenHandCursor
            property point origin
            onPressed: e => origin = Qt.point(e.x, e.y)
            onPositionChanged: e => {
                if (pressed) hud.moveBy(e.x - origin.x, e.y - origin.y)
            }
            onReleased: hud.dropAt()
            onCanceled: hud.dropAt()
            onDoubleClicked: hud.collapse()
        }
        MonitorHeader {
            id: monitorHeader
            anchors.fill: parent
            compact: hud.strip && !hud.menuOpen
            title: I18n.tr("Inference monitor")
            showOptions: true
            optionsOpen: hud.menuOpen
            onOptionsRequested: hud.menuOpen = !hud.menuOpen
            onDismiss: hud.dismiss()
        }
    }

    Item {
        visible: hud.expanded && !hud.menuOpen
        anchors.fill: parent
        Flickable {
            id: list
            x: 10; y: 46; width: parent.width - 20
            height: Math.min(8 * hud.rowHeight, rows.height)
            contentWidth: width
            contentHeight: rows.height
            boundsBehavior: Flickable.StopAtBounds
            clip: true
            ScrollBar.vertical: ScrollBar {
                width: 3
                policy: list.contentHeight > list.height ? ScrollBar.AsNeeded : ScrollBar.AlwaysOff
                contentItem: Rectangle { color: hud.dim }
                background: null
            }
            Column {
                id: rows
                width: list.width
                Label {
                    visible: hud.models.length === 0
                    height: hud.rowHeight; width: parent.width
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                    text: I18n.tr("No models running")
                    color: hud.dim
                }
                Repeater {
                    model: hud.models
                    delegate: AbstractButton {
                        id: row
                        required property var modelData
                        readonly property bool busy: hud.work.active.includes(modelData.id)
                        width: rows.width; height: hud.rowHeight
                        hoverEnabled: true
                        Accessible.name: nameLabel.text + " " + valueLabel.text
                        onClicked: { hud.selectModel(modelData.id); hud.setMode(1) }
                        ActionHover {}
                        background: Rectangle {
                            radius: 7
                            color: row.down ? Theme.selected : row.hovered ? Theme.raised : "transparent"
                            Behavior on color { ColorAnimation { duration: Theme.feedbackDuration } }
                        }
                        contentItem: RowLayout {
                            spacing: 10
                            Rectangle {
                                Layout.leftMargin: 8
                                width: 6; height: 6; radius: 3
                                color: row.busy ? Theme.readyText : row.modelData.ready ? Qt.alpha(hud.dim, 0.6) : Theme.pendingText
                                Rectangle {
                                    visible: row.busy
                                    anchors.centerIn: parent
                                    width: 12; height: 12; radius: 6
                                    color: Qt.alpha(Theme.readyText, 0.15)
                                }
                            }
                            Label {
                                id: nameLabel
                                Layout.fillWidth: true
                                text: row.modelData.served_name
                                font.family: hud.face
                                font.pixelSize: 14
                                font.weight: Font.Medium
                                color: hud.ink
                            }
                            Label {
                                id: valueLabel
                                Layout.rightMargin: 8
                                Layout.maximumWidth: 144
                                text: hud.summary(row.modelData)
                                color: row.busy ? Theme.readyText : hud.dim
                            }
                        }
                    }
                }
            }
        }
        Column {
            x: 12; y: list.y + list.height + 10
            width: parent.width - 2 * x
            spacing: 5
            ResourceMeters {
                width: parent.width
                gpu: hud.gpu
                memory: hud.memory
                relativeMemory: true
            }
            RowLayout {
                x: 6; width: parent.width - 12; height: 28; spacing: 8
                Caption { text: "TEMP"; Layout.preferredWidth: 36 }
                Label { text: Logic.metric(hud.gpu.temperature, 0, " °C") }
                Item { Layout.fillWidth: true }
                Caption { text: "POWER" }
                Label { text: Logic.metric(hud.gpu.watts, 1, " W") }
            }
        }
    }

    Item {
        visible: hud.mode === 1 && !hud.menuOpen
        x: hud.margin; y: 50; width: parent.width - 2 * x; height: 122
        RowLayout {
            width: parent.width; spacing: 8
            Label { Layout.fillWidth: true; text: hud.name; font.family: hud.face; font.pixelSize: 14; font.weight: Font.DemiBold }
            Label {
                Layout.maximumWidth: 138
                color: hud.dim
                font.pixelSize: 12
                text: !hud.current ? I18n.tr("%1 running", hud.models.filter(m => m.ready).length)
                    : hud.holding ? I18n.tr("Last activity")
                    : hud.media.state === "failed" || hud.media.state === "interrupted" ? I18n.tr("Failed")
                    : hud.media.state === "completed" ? I18n.tr("Completed")
                    : hud.current.engine
            }
        }
        Label {
            y: 28
            width: trace.visible ? parent.width - trace.width - 8 : parent.width
            color: Theme.dark ? hud.accent : hud.ink
            font.pixelSize: hud.reading.length > 17 ? 15 : 22
            font.weight: Font.DemiBold
            text: hud.reading
        }
        Canvas {
            id: trace
            visible: !hud.current || hud.tokens
            width: 112; height: 32
            anchors.right: parent.right
            y: 29
            property var samples: visible ? hud.history.slice(-31) : []
            property string key: hud.key
            property color ink: hud.accent
            onSamplesChanged: requestPaint()
            onKeyChanged: requestPaint()
            onInkChanged: requestPaint()
            onPaint: {
                const ctx = getContext("2d")
                ctx.reset()
                const values = samples.map((s, i) => key ? Logic.tokensPerSecond(samples[i - 1], s, key)
                                                          : s.gpu && s.gpu.busy)
                const peak = key ? Math.max(1, ...values.filter(Number.isFinite)) : 100
                ctx.lineWidth = 2
                ctx.strokeStyle = ink
                ctx.beginPath()
                let gap = true
                for (let i = 0; i < values.length; i++) {
                    if (!Number.isFinite(values[i])) { gap = true; continue }
                    const x = width - (values.length - 1 - i) * width / 30
                    const y = height - 2 - (height - 4) * values[i] / peak
                    if (gap) ctx.moveTo(x, y)
                    else ctx.lineTo(x, y)
                    gap = false
                }
                ctx.stroke()
            }
        }
        Rectangle {
            y: 69; width: parent.width
            color: hud.ghost; height: hud.media.steps ? 3 : 1
            Rectangle {
                height: parent.height
                width: hud.media.steps ? parent.width * hud.media.step / hud.media.steps : 0
                color: hud.accent
            }
        }
        RowLayout {
            width: parent.width; y: 80; spacing: 4
            component Metric: Column {
                required property string label
                required property string value
                Layout.preferredWidth: 1
                Layout.fillWidth: true
                spacing: 4
                Caption { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: parent.label }
                Label {
                    width: parent.width
                    horizontalAlignment: Text.AlignHCenter
                    font.weight: Font.DemiBold
                    fontSizeMode: Text.HorizontalFit
                    minimumPixelSize: 11
                    text: parent.value
                }
            }
            Metric { visible: !!hud.current; label: "GPU"; value: hud.gpuValue }
            Metric { label: "MEM"; value: hud.memValue }
            Metric { label: "TEMP"; value: Logic.metric(hud.gpu.temperature, 0, " °C") }
            Metric { label: "POWER"; value: Logic.metric(hud.gpu.watts, 1, " W") }
        }
        MouseArea {
            anchors.fill: parent
            cursorShape: Qt.PointingHandCursor
            onClicked: hud.setMode(2)
        }
    }
    // An inline menu stays inside the Wayland input region and never takes keyboard focus.
    Column {
        id: menu
        visible: hud.menuOpen
        x: 10; y: 46; width: parent.width - 20
        component Entry: AbstractButton {
            id: entry
            width: menu.width; height: 32
            hoverEnabled: true
            Accessible.name: text
            ActionHover {}
            background: Rectangle {
                color: entry.down ? Theme.selected : entry.hovered ? Theme.raised : "transparent"
                radius: Theme.radiusOption
                Behavior on color { ColorAnimation { duration: Theme.feedbackDuration } }
            }
            contentItem: Label {
                text: entry.text
                font.family: hud.face
                font.weight: Font.Medium
                horizontalAlignment: Text.AlignHCenter
                verticalAlignment: Text.AlignVCenter
            }
        }
        Entry {
            text: hud.pinned ? I18n.tr("Send to desktop") : I18n.tr("Keep on top")
            onClicked: { hud.menuOpen = false; hud.togglePin() }
        }
        Entry {
            text: hud.expanded ? I18n.tr("Single view") : I18n.tr("All models")
            onClicked: { hud.menuOpen = false; hud.setMode(hud.expanded ? 1 : 2) }
        }
        Entry {
            visible: !hud.expanded
            text: hud.locked ? I18n.tr("Follow activity") : I18n.tr("Lock current view")
            onClicked: {
                hud.menuOpen = false
                hud.locked = !hud.locked
                if (!hud.locked) hud.selection = {id: "", active: [], since: 0}
            }
        }
        Entry {
            text: hud.strip ? I18n.tr("Restore") : I18n.tr("Collapse")
            onClicked: hud.collapse()
        }
    }
    MouseArea {
        anchors.fill: parent
        acceptedButtons: Qt.RightButton
        onClicked: hud.menuOpen = !hud.menuOpen
    }
}
