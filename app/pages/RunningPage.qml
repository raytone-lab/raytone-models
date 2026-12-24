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
    readonly property bool preview: !!backend.previewEnabled
    property bool monitoring: false
    property string selectedId: ""
    readonly property var models: backend.instances
    readonly property var instance: models.find(m => m.id === selectedId) || models.find(m => m.current) || models[0] || null
    readonly property var mem: backend.stats ? backend.stats.memory : null
    readonly property var gpu: backend.stats?.gpu
    spacing: 12

    Binding {
        target: page.backend
        property: "monitoring"
        value: page.visible || detached.active || mini.active
    }

    // Load the layer-shell window only on demand. Other pages and headless
    // rendering do not need a desktop panel backend.
    component FloatingMonitor: Loader {
        id: windowLoader
        property bool resourcesOnly: false
        visible: false
        active: false
        function open() {
            if (resourcesOnly && page.backend.previewEnabled !== undefined)
                sourceComponent = previewWindow
            else
                setSource("../components/MonitorWindow.qml", {backend: page.backend, resourcesOnly})
            active = true
        }
        onLoaded: item.dismiss.connect(() => windowLoader.active = false)
        onStatusChanged: if (status === Loader.Error) active = false
    }
    FloatingMonitor {
        id: detached
        Component.onCompleted: if (page.backend.openMonitor) open()
    }
    FloatingMonitor {
        id: mini
        resourcesOnly: true
    }
    Component {
        id: previewWindow
        Window {
            id: previewMini
            signal dismiss()
            objectName: "resourceMiniWindow"
            flags: Qt.Tool | Qt.WindowStaysOnTopHint | Qt.FramelessWindowHint
            visible: true
            width: card.width
            height: card.height
            color: "transparent"
            onClosing: dismiss()
            ResourceWidget {
                id: card
                backend: page.backend
                onMoveBy: (dx, dy) => { previewMini.x += dx; previewMini.y += dy }
                onDismiss: previewMini.dismiss()
            }
        }
    }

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
                    page.backend.resetScene(index === 1)
                }
            }
            RButton {
                objectName: "miniView"
                text: I18n.tr(mini.active ? "Close mini view" : "Mini view")
                onClicked: {
                    if (mini.active) mini.active = false
                    else mini.open()
                }
            }
            RButton {
                objectName: "monitorWindow"
                visible: !page.preview && (page.monitoring || detached.active)
                text: detached.active ? I18n.tr("Close monitor") : I18n.tr("Open window")
                onClicked: {
                    if (detached.active) detached.active = false
                    else detached.open()
                }
            }
            RButton {
                visible: !!detached.item && !detached.item.aboveWindows
                text: I18n.tr("Bring to front")
                onClicked: detached.item.aboveWindows = true
            }
            Pill { text: I18n.tr("%1 running", page.backend.instances.filter(function (i) { return i.ready }).length); kind: "active"; visible: page.backend.instances.length > 0 }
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
    }
    InferenceMonitor {
        objectName: "inferenceMonitor"
        backend: page.backend
        models: page.models
        instance: page.instance
        onChoose: id => page.selectedId = id
        Layout.fillWidth: true
        visible: page.monitoring
    }

    StartPanel {
        visible: !page.monitoring && !page.backend.instances.length
        icon: "running"
        text: I18n.tr("No models are running. Choose a profile in Quick start or start a local model.")
        primary: I18n.tr("Local models")
        secondary: I18n.tr("Quick start")
        onPrimaryClicked: page.modelsRequested()
        onSecondaryClicked: page.recipesRequested()
    }

    ModelScrollList {
        id: modelScroll
        objectName: "runningModelList"
        visible: !page.monitoring && page.models.length > 0
        Layout.fillWidth: true
        Layout.rightMargin: -12
        rowHeight: 92
        spacing: page.spacing
        model: page.models
        delegate: Card {
            id: inst
            required property var modelData
            width: page.width
            height: modelScroll.rowHeight
            padding: 14
            fillContentHeight: true
            RowLayout {
                Layout.fillWidth: true
                ModelLogo { modelName: inst.modelData.served_name; extent: 30; Layout.rightMargin: 8 }
                ColumnLayout {
                    spacing: 4
                    Layout.fillWidth: true
                    Text { text: I18n.tr(inst.modelData.role || "SERVED MODEL"); color: Theme.muted; font.family: Theme.font; font.pixelSize: Theme.sizeDense; font.letterSpacing: I18n.rightToLeft ? 0 : 1.4; font.weight: Font.Bold }
                    Text {
                        id: modelName
                        Layout.fillWidth: true
                        elide: Text.ElideRight
                        text: inst.modelData.served_name || ""
                        color: Theme.text
                        font.family: Theme.font
                        font.pixelSize: Theme.sizeCard
                        font.weight: Font.Bold
                        HoverHandler { id: nameHover }
                        RTip { visible: modelName.truncated && nameHover.hovered; text: modelName.text }
                    }
                    Text {
                        id: specs
                        Layout.fillWidth: true
                        elide: Text.ElideRight
                        color: Theme.muted
                        font.family: Theme.font
                        font.pixelSize: Theme.sizeControl
                        text: [inst.modelData.engine, I18n.tr("Local port") + "  " + inst.modelData.port,
                            inst.modelData.context ? I18n.tr("Context length") + "\u00a0" + inst.modelData.context : "",
                            Logic.tokenModel(inst.modelData) ? Logic.metric(Logic.tokensPerSecond(page.backend.previousStats, page.backend.stats, inst.modelData.id), 1, " tok/s") : ""].filter(Boolean).join("  ·  ")
                        HoverHandler { id: specsHover }
                        RTip { visible: specs.truncated && specsHover.hovered; text: specs.text }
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
    Card {
        objectName: "runningResources"
        visible: !page.monitoring
        Layout.fillWidth: true
        Text { text: I18n.tr("System resources"); color: Theme.text; font.family: Theme.font; font.pixelSize: Theme.sizeNav; font.weight: Font.DemiBold }
        GridLayout {
            id: resourceGrid
            Layout.fillWidth: true
            columns: page.width < 840 ? 2 : 4
            columnSpacing: 10
            rowSpacing: 10
            uniformCellWidths: true
            property var readings: [ [I18n.tr("GPU load"),Logic.metric(page.gpu?.busy, 0, "%"), (page.gpu?.busy || 0)/100, Theme.dark ? "#84B5FF" : "#3565C9"],
                [I18n.tr("UNIFIED MEMORY"),page.mem ? ((page.mem.total-page.mem.available)/1073741824).toFixed(1) + " / " + (page.mem.total/1073741824).toFixed(1) + " GiB" : "—",page.mem?.total ? 1-page.mem.available/page.mem.total : 0, Theme.dark ? "#55D6BF" : "#087F73"],
                [I18n.tr("GPU temperature"),Logic.metric(page.gpu?.temperature, 1, " °C")],
                [I18n.tr("GPU power"),Logic.metric(page.gpu?.watts, 1, " W")] ]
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
    EndpointPanel {
        objectName: "runningRouter"
        visible: !page.monitoring
        backend: page.backend
        heading: I18n.tr("LOCAL ROUTER · OPENAI- AND ANTHROPIC-COMPATIBLE")
    }
    Item { Layout.fillHeight: true }
}
