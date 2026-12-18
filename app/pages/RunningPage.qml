import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import ".."
import "../components"
import "../logic.js" as Logic

ColumnLayout {
    id: page
    property var backend
    signal recipesRequested()
    signal modelsRequested()
    property bool monitoring: false
    property string selectedId: ""
    property var frozen: null
    property var samples: ({})
    readonly property var stats: monitoring && frozen ? frozen : backend.stats
    readonly property var selected: backend.instances.find(entry => entry.id === selectedId) || backend.instances[0]
    readonly property var mem: stats?.memory
    readonly property var gpu: stats?.gpu
    readonly property bool preview: !!backend.previewEnabled
    spacing: 12
    onMonitoringChanged: frozen = null
    function capture() {
        const now = backend.stats
        if (!now || frozen) return
        const next = {}
        for (const item of backend.instances) {
            const speed = Logic.tokensPerSecond(backend.previousStats, now, item.id)
            if (speed === null) continue
            const series = samples[item.id] || []
            if (!series.length && preview) {
                for (let step = 150; step > 0; step--)
                    series.push({time: now.time - 2*step, speed: Math.round(22 + 7*Math.cos(step/3) + 4*Math.sin(step))})
            }
            next[item.id] = series.filter(point => point.time > now.time - 300).concat([{time:now.time,speed}])
        }
        samples = next
    }
    Connections {
        target: page.backend
        function onStatsChanged() { page.capture() }
    }
    Component.onCompleted: capture()

    StopDialog {
        id: stopDialog
        onConfirmed: (name, key) => {
            if (!page.backend.busy && page.backend.instances.some(entry => entry.id === key && entry.served_name === name))
                page.backend.act("stop:" + key, ["stop", key, "--json"], "Stopped %1", name)
        }
    }

    PageHeader {
        title: I18n.tr("Running")
        RowLayout {
            spacing: 8
            RComboBox {
                objectName: "previewScene"
                visible: page.preview
                Layout.preferredWidth: 148
                model: [I18n.tr("Fresh device"), I18n.tr("Deployed device")]
                currentIndex: page.backend.deployed ? 1 : 0
                onActivated: index => {
                    if (page.backend.deployed === (index === 1)) return
                    page.monitoring = false
                    page.selectedId = ""
                    page.samples = ({})
                    page.backend.resetScene(index === 1)
                }
            }
            RButton {
                text: floating.visible ? I18n.tr("Close mini view") : I18n.tr("Mini view")
                onClicked: floating.visible ? floating.close() : floating.show()
            }
            Pill { text: I18n.tr("%1 running", page.backend.instances.filter(function (i) { return i.ready }).length); kind: "active"; visible: page.backend.instances.length > 0 }
        }
    }

    Window {
        id: floating
        title: I18n.tr("System resources")
        flags: Qt.Tool | Qt.WindowStaysOnTopHint | Qt.WindowCloseButtonHint
        width: 310
        height: 56
        color: Theme.surface
        Text {
            anchors.centerIn: parent
            font.family: Theme.font
            font.pixelSize: Theme.sizeNav
            color: Theme.text
            text: "GPU  " + (page.backend.stats?.gpu?.load ?? "—") + "%     ·     " + (page.backend.stats?.memory ? ((page.backend.stats.memory.total-page.backend.stats.memory.available)/1073741824).toFixed(1) + " GiB" : "—")
        }
    }
    RowLayout {
        Layout.fillWidth: true
        SegmentedControl {
            objectName: "runningTabs"
            cellWidth: 112
            labels: [I18n.tr("Model management"), I18n.tr("Inference monitor")]
            currentIndex: page.monitoring ? 1 : 0
            onSelected: index => page.monitoring = index === 1
        }
        Item { Layout.fillWidth: true }
        RButton {
            visible: page.monitoring
            text: page.frozen ? I18n.tr("Resume updates") : I18n.tr("Pause updates")
            onClicked: {
                page.frozen = page.frozen ? null : page.backend.stats
                if (!page.frozen) page.capture()
            }
        }
    }
    StartPanel {
        visible: page.backend.instances.length === 0
        icon: "running"
        text: I18n.tr("No models running. Apply a recipe, or run a local model.")
        primary: I18n.tr("Local models")
        secondary: I18n.tr("Recipes")
        onPrimaryClicked: page.modelsRequested()
        onSecondaryClicked: page.recipesRequested()
    }

    Repeater {
        model: page.monitoring ? [] : page.backend.instances
        delegate: Card {
            id: inst
            required property var modelData
            padding: 14
            Layout.fillWidth: true
            RowLayout {
                Layout.fillWidth: true
                ModelLogo { modelName: inst.modelData.served_name; extent: 30; Layout.rightMargin: 8 }
                ColumnLayout {
                    spacing: 4
                    Layout.fillWidth: true
                    Text { text: I18n.tr(inst.modelData.role || "SERVED MODEL"); color: Theme.muted; font.family: Theme.font; font.pixelSize: Theme.sizeDense; font.letterSpacing: I18n.rightToLeft ? 0 : 1.4; font.weight: Font.Bold }
                    Text { Layout.fillWidth: true; wrapMode: Text.Wrap; text: inst.modelData.served_name; color: Theme.text; font.family: Theme.font; font.pixelSize: Theme.sizeCard; font.weight: Font.Bold }
                    Text {
                        Layout.fillWidth: true
                        wrapMode: Text.WordWrap
                        color: Theme.muted
                        font.family: Theme.font
                        font.pixelSize: Theme.sizeControl
                        text: [inst.modelData.engine, I18n.tr("Local port") + "  " + inst.modelData.port,
                            inst.modelData.context ? I18n.tr("Context length") + "\u00a0" + inst.modelData.context : "",
                            inst.modelData.chat !== false ? (Logic.tokensPerSecond(page.backend.previousStats,page.backend.stats,inst.modelData.id) ?? "—") + "\u00a0tok/s" : ""].filter(Boolean).join("  ·  ")
                    }
                }
                Pill { text: inst.modelData.ready ? I18n.tr("Ready") : I18n.tr("Starting"); kind: inst.modelData.ready ? "ready" : "pending" }
                Pill { text: I18n.tr("Agents use this"); kind: "assigned"; visible: inst.modelData.current === true }
                RButton {
                    // agents ask for "local"; the router sends it to the current model
                    visible: inst.modelData.chat !== false && inst.modelData.current !== true && inst.modelData.ready
                    Layout.minimumWidth: 92
                    text: I18n.tr("Use for agents")
                    enabled: page.backend.busy === ""
                    onClicked: page.backend.act("use:" + inst.modelData.id, ["use", inst.modelData.served_name, "--json"], "Agents now use %1", inst.modelData.served_name)
                }
                RButton {
                    text: I18n.tr("Monitor")
                    Layout.minimumWidth: 92
                    onClicked: { page.selectedId = inst.modelData.id; page.monitoring = true }
                }
                ModelAction {
                    Layout.minimumWidth: 92
                    stopping: true
                    text: page.backend.busy === "stop:" + inst.modelData.id ? I18n.tr("Stopping…") : I18n.tr("Stop")
                    enabled: page.backend.busy === ""
                    onClicked: stopDialog.ask(inst.modelData.served_name, inst.modelData.id)
                }
            }

        }
    }
    InferencePanel {
        visible: page.monitoring && !!page.selected
        backend: page.backend
        selected: page.selected
        stats: page.stats
        history: page.samples[page.selected?.id] || []
        onPicked: key => page.selectedId = key
    }
    Card {
        Layout.fillWidth: true
        Text { text: I18n.tr("System resources"); color: Theme.text; font.family: Theme.font; font.pixelSize: Theme.sizeNav; font.weight: Font.DemiBold }
        GridLayout {
            id: resourceGrid
            Layout.fillWidth: true
            columns: page.width < 840 ? 2 : 4
            columnSpacing: 10
            rowSpacing: 10
            uniformCellWidths: true
            property var readings: [ [I18n.tr("GPU load"),page.gpu ? page.gpu.load + "%" : "—", (page.gpu?.load || 0)/100, Theme.dark ? "#84B5FF" : "#3565C9"],
                [I18n.tr("UNIFIED MEMORY"),page.mem ? ((page.mem.total-page.mem.available)/1073741824).toFixed(1) + " / " + (page.mem.total/1073741824).toFixed(1) + " GiB" : "—",page.mem?.total ? 1-page.mem.available/page.mem.total : 0, Theme.dark ? "#55D6BF" : "#087F73"],
                [I18n.tr("GPU temperature"),page.gpu ? page.gpu.temperature.toFixed(1) + " °C" : "—"],
                [I18n.tr("GPU power"),page.gpu ? page.gpu.power.toFixed(1) + " W" : "—"] ]
            Repeater {
                model: resourceGrid.readings.length
                Rectangle {
                    id: metric
                    required property int index
                    readonly property var reading: resourceGrid.readings[index]
                    Layout.fillWidth: true
                    Layout.preferredWidth: 1
                    implicitHeight: 72
                    radius: Theme.radiusOption
                    color: Theme.insetSurface
                    RowLayout {
                        anchors.fill: parent
                        anchors.margins: 12
                        spacing: 8
                        ColumnLayout {
                            spacing: 4
                            Text { Layout.fillWidth: true; text: metric.reading[0]; color: Theme.insetText; font.family: Theme.font; font.pixelSize: Theme.sizeCaption; elide: Text.ElideRight }
                            Text {
                                Layout.fillWidth: true
                                text: metric.reading[1]
                                color: Theme.text
                                font.family: Theme.font
                                font.pixelSize: Theme.sizeFeatured
                                font.weight: Font.DemiBold
                                fontSizeMode: Text.HorizontalFit
                                minimumPixelSize: 12
                            }
                        }
                        StatRing {
                            visible: metric.reading.length > 2 && metric.reading[1] !== "—"
                            fraction: metric.reading[2] || 0
                            stroke: metric.reading[3] || "transparent"
                        }
                    }
                }
            }
        }
    }
    EndpointPanel { visible: !page.monitoring; backend: page.backend; heading: I18n.tr("LOCAL ROUTER · OPENAI- AND ANTHROPIC-COMPATIBLE") }
    Item { Layout.fillHeight: true }
}
