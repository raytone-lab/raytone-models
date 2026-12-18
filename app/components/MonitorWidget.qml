import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Effects
import ".."
import "../logic.js" as Logic

Rectangle {
    id: hud
    required property var backend
    required property bool pinned
    required property int mode  // 0 strip, 1 focused, 2 all models
    signal setMode(int value)
    signal togglePin()
    signal dismiss()
    signal moveBy(real dx, real dy)
    signal dropAt()
    // Keep a readable dark substrate even when the compositor disables blur.
    readonly property color ink: "#DCFAEE"
    readonly property color mint: "#86F5C5"
    readonly property color dim: "#A0BDB4"
    readonly property color ghost: Qt.alpha(ink, 0.13)
    readonly property int margin: 18
    readonly property int rowHeight: 30
    readonly property string face: Qt.fontFamilies().includes("Adwaita Sans") ? "Adwaita Sans" : Theme.font
    property bool menuOpen: false
    property int restoreMode: 2
    width: 328
    height: menuOpen ? 52 + menu.height : strip ? 40 : expanded ? 142 + list.height : 156
    radius: strip && !menuOpen ? 12 : 16
    gradient: Gradient {
        GradientStop { position: 0; color: "#C61A2A28" }
        GradientStop { position: 1; color: "#D5091414" }
    }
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
        font.family: Theme.mono
        font.pixelSize: 13
        elide: Text.ElideRight
        textFormat: Text.PlainText
    }
    component Caption: Label {
        color: hud.dim
        font.family: hud.face
        font.pixelSize: 11
        font.weight: Font.DemiBold
        font.letterSpacing: 0.9
    }
    component Meter: RowLayout {
        id: meter
        required property string title
        required property var percent
        property string details: ""
        spacing: 8
        height: 24
        Accessible.role: Accessible.ProgressBar
        Accessible.name: details + " " + readout.text
        Caption { text: meter.title; Layout.preferredWidth: 36 }
        Item {
            id: track
            Layout.fillWidth: true
            implicitHeight: 8
            // A partially filled tick shows small changes without rounding a
            // non-zero sample down to an empty bar.
            readonly property int ticks: 40
            readonly property real filled: Number.isFinite(meter.percent) ? meter.percent * ticks / 100 : 0
            Repeater {
                model: track.ticks
                Rectangle {
                    required property int index
                    x: Math.round(index * (track.width + 2) / track.ticks)
                    width: Math.round((index + 1) * (track.width + 2) / track.ticks) - x - 2
                    height: track.height
                    radius: 1
                    color: hud.ghost
                    Rectangle {
                        height: parent.height
                        width: parent.width * Math.min(1, Math.max(0, track.filled - parent.index))
                        radius: 1
                        color: hud.mint
                    }
                }
            }
        }
        Label {
            id: readout
            Layout.preferredWidth: 42
            horizontalAlignment: Text.AlignRight
            text: Logic.metric(meter.percent, 0, "%")
        }
        HoverHandler { id: meterHover }
        ToolTip.visible: meterHover.hovered && !!details
        ToolTip.delay: 550
        ToolTip.text: details
    }

    // The entire header remains draggable, including the logo.
    Item {
        id: header
        width: parent.width
        height: hud.strip && !hud.menuOpen ? 40 : 44
        Image {
            x: hud.strip && !hud.menuOpen ? 12 : (parent.width - width) / 2
            anchors.verticalCenter: parent.verticalCenter
            source: "../brand/raytone-symbol-color.svg"
            sourceSize: Qt.size(26, 24)
            layer.enabled: GraphicsInfo.api !== GraphicsInfo.Software
            layer.effect: MultiEffect { colorization: 1; colorizationColor: hud.mint }
        }
        RowLayout {
            visible: hud.strip && !hud.menuOpen
            x: 46; width: parent.width - x - 40; height: parent.height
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
        AbstractButton {
            anchors.right: parent.right
            width: 40; height: 40
            visible: hover.hovered || hud.menuOpen
            hoverEnabled: true
            Accessible.name: I18n.tr("Monitor options")
            ActionHover {}
            onClicked: hud.menuOpen = !hud.menuOpen
            Row {
                anchors.centerIn: parent
                spacing: 4
                Repeater {
                    model: 3
                    Rectangle { width: 3; height: 3; radius: 2; color: hud.ink }
                }
            }
        }
    }

    Item {
        visible: hud.expanded && !hud.menuOpen
        anchors.fill: parent
        Flickable {
            id: list
            x: 10; y: 44; width: parent.width - 20
            height: Math.min(6 * hud.rowHeight, rows.height)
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
                            color: row.hovered ? Qt.alpha(hud.ink, 0.08) : "transparent"
                        }
                        contentItem: RowLayout {
                            spacing: 10
                            Rectangle {
                                Layout.leftMargin: 8
                                width: 6; height: 6; radius: 3
                                color: row.busy ? hud.mint : "transparent"
                                border.color: row.busy ? hud.mint : Qt.alpha(hud.dim, 0.62)
                                Rectangle {
                                    visible: row.busy
                                    anchors.centerIn: parent
                                    width: 12; height: 12; radius: 6
                                    color: Qt.alpha(hud.mint, 0.13)
                                }
                            }
                            Label {
                                id: nameLabel
                                Layout.fillWidth: true
                                text: row.modelData.served_name
                                font.family: hud.face
                                font.pixelSize: 14
                                font.weight: Font.Medium
                                color: row.busy ? hud.mint : hud.ink
                            }
                            Label {
                                id: valueLabel
                                Layout.rightMargin: 8
                                Layout.maximumWidth: 144
                                text: hud.summary(row.modelData)
                                color: row.busy ? hud.mint : hud.dim
                            }
                        }
                    }
                }
            }
        }
        Rectangle {
            x: hud.margin; y: list.y + list.height + 8
            width: parent.width - 2 * x; height: 1; color: hud.ghost
        }
        Column {
            x: hud.margin; y: list.y + list.height + 16
            width: parent.width - 2 * x
            Meter {
                width: parent.width
                title: "GPU"; percent: hud.gpu.busy
                details: I18n.tr("GPU busy")
            }
            Meter {
                width: parent.width
                title: "MEM"; percent: hud.memPercent
                details: I18n.tr("Unified memory") + "  " + hud.memValue
            }
            RowLayout {
                width: parent.width; height: 28; spacing: 8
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
        x: hud.margin; y: 42; width: parent.width - 2 * x; height: 104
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
            color: hud.mint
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
            property color ink: hud.mint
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
                color: hud.mint
            }
        }
        RowLayout {
            width: parent.width; y: 81
            Label { text: "GPU " + hud.gpuValue }
            Item { Layout.fillWidth: true }
            Label { text: hud.memValue }
            Item { Layout.fillWidth: true }
            Label { text: Logic.metric(hud.gpu.temperature, 0, "°C") }
            Item { Layout.fillWidth: true }
            Label { text: Logic.metric(hud.gpu.watts, 1, " W") }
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
        x: 10; y: 44; width: parent.width - 20
        component Entry: AbstractButton {
            id: entry
            width: menu.width; height: 28
            hoverEnabled: true
            Accessible.name: text
            ActionHover {}
            background: Rectangle { color: entry.hovered ? hud.ghost : "transparent"; radius: 7 }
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
        Entry { text: I18n.tr("Close window"); onClicked: hud.dismiss() }
    }
    MouseArea {
        anchors.fill: parent
        acceptedButtons: Qt.RightButton
        onClicked: hud.menuOpen = !hud.menuOpen
    }
}
