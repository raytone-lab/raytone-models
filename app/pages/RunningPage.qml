import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Quickshell
import ".."
import "../components"
import "../logic.js" as Logic

ColumnLayout {
    id: page
    property var backend
    property bool monitorOpen: true
    property string selectedId: ""
    readonly property var models: backend.instances
    readonly property var instance: models.find(m => m.id === selectedId) || models.find(m => m.current) || models[0] || null
    readonly property var mem: backend.stats ? backend.stats.memory : null
    spacing: 16

    Binding {
        target: page.backend
        property: "monitoring"
        value: (page.visible && page.monitorOpen) || detached.active
    }

    // Load the layer-shell window only on demand. Other pages and headless
    // rendering do not need a desktop panel backend.
    Loader {
        id: detached
        Component.onCompleted: if (Quickshell.env("RAYTONE_MONITOR_OPEN") === "1") open()
        visible: false
        active: false
        function open() {
            setSource("../components/MonitorWindow.qml", {backend: page.backend})
            active = true
        }
        onLoaded: item.dismiss.connect(() => detached.active = false)
        onStatusChanged: if (status === Loader.Error) active = false
    }

    PageHeader {
        title: I18n.tr("Running")
        RButton {
            objectName: "monitorWindow"
            visible: page.monitorOpen || detached.active
            text: detached.active ? I18n.tr("Close window") : I18n.tr("Open window")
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
        Pill { text: I18n.tr("%1 running", page.backend.instances.filter(function (i) { return i.ready }).length); kind: "ready"; visible: page.backend.instances.length > 0 }
    }

    RowLayout {
        RButton {
            dense: true
            text: I18n.tr("Manage models")
            variant: page.monitorOpen ? "secondary" : "primary"
            onClicked: page.monitorOpen = false
        }
        RButton {
            objectName: "monitorTab"
            dense: true
            text: I18n.tr("Inference monitor")
            variant: page.monitorOpen ? "primary" : "secondary"
            onClicked: page.monitorOpen = true
        }
    }
    InferenceMonitor {
        backend: page.backend
        models: page.models
        instance: page.instance
        onChoose: id => page.selectedId = id
        Layout.fillWidth: true
        visible: page.monitorOpen
    }

    Text {
        visible: !page.monitorOpen && page.backend.instances.length === 0
        text: I18n.tr("No models running. Apply a recipe, or run a local model.")
        color: Theme.muted; font.family: Theme.font; font.pixelSize: Theme.sizeBody
    }

    Repeater {
        model: page.monitorOpen ? [] : page.backend.instances
        delegate: Card {
            id: inst
            required property var modelData
            Layout.fillWidth: true
            RowLayout {
                Layout.fillWidth: true
                ColumnLayout {
                    spacing: 4
                    Layout.fillWidth: true
                    Text { text: I18n.tr("SERVED MODEL"); color: Theme.muted; font.family: Theme.font; font.pixelSize: Theme.sizeDense; font.letterSpacing: I18n.rightToLeft ? 0 : 1.4; font.weight: Font.Bold }
                    Text { Layout.fillWidth: true; elide: Text.ElideRight; text: inst.modelData.served_name; color: Theme.text; font.family: Theme.font; font.pixelSize: Theme.sizeFeatured; font.weight: Font.Bold }
                }
                Pill { text: inst.modelData.ready ? I18n.tr("Ready") : I18n.tr("Starting"); kind: inst.modelData.ready ? "ready" : "pending" }
                Pill { text: I18n.tr("Agents use this"); kind: "ready"; visible: inst.modelData.current === true }
                RButton {
                    // agents ask for "local"; the router sends it to the current model
                    visible: inst.modelData.chat !== false && inst.modelData.current !== true && inst.modelData.ready
                    text: I18n.tr("Use for agents")
                    enabled: page.backend.busy === ""
                    onClicked: page.backend.act("use:" + inst.modelData.id, ["use", inst.modelData.served_name, "--json"], "Agents now use %1", inst.modelData.served_name)
                }
                RButton {
                    text: I18n.tr("Monitor")
                    onClicked: { page.selectedId = inst.modelData.id; page.monitorOpen = true }
                }
                RButton {
                    variant: "danger"
                    text: page.backend.busy === "stop:" + inst.modelData.id ? I18n.tr("Stopping…") : I18n.tr("Stop")
                    enabled: page.backend.busy === ""
                    onClicked: page.backend.act("stop:" + inst.modelData.id, ["stop", inst.modelData.id, "--json"], "Stopped %1", inst.modelData.served_name)
                }
            }
            RowLayout {
                spacing: 28
                Repeater {
                    model: [[I18n.tr("Engine"), inst.modelData.engine === "vllm" ? "vLLM" : inst.modelData.engine],
                            [I18n.tr("Local port"), String(inst.modelData.port)],
                            [I18n.tr("Context length"), inst.modelData.context
                                ? I18n.tr("%1 tokens", Number(inst.modelData.context).toLocaleString(I18n.locale, "f", 0)) : "—"]]
                    delegate: ColumnLayout {
                        required property var modelData
                        spacing: 2
                        Text { text: parent.modelData[0]; color: Theme.muted; font.family: Theme.font; font.pixelSize: Theme.sizeControl }
                        Text { text: parent.modelData[1]; color: Theme.text; font.family: Theme.mono; font.pixelSize: Theme.sizeNav; font.weight: Font.Bold }
                    }
                }
                Text {
                    Layout.fillWidth: true
                    horizontalAlignment: Text.AlignRight
                    visible: Logic.tokenModel(inst.modelData)
                    text: Logic.metric(Logic.tokensPerSecond(page.backend.previousStats, page.backend.stats,
                                                             inst.modelData.id), 1, " tok/s")
                    color: Theme.focus; font.family: Theme.mono; font.pixelSize: Theme.sizeNav
                }
            }
        }
    }

    Card {
        id: memCard
        Layout.fillWidth: true
        visible: !page.monitorOpen && !!page.mem
        readonly property real used: page.mem ? page.mem.total - page.mem.available : 0
        Text { text: I18n.tr("UNIFIED MEMORY"); color: Theme.muted; font.family: Theme.font; font.pixelSize: Theme.sizeCaption; font.weight: Font.Bold }
        RowLayout {
            Text { text: page.mem ? (memCard.used / 1073741824).toFixed(1) : "—"; color: Theme.text; font.family: Theme.font; font.pixelSize: Theme.sizeTelemetry; font.weight: Font.DemiBold }
            Text { text: page.mem ? "/ " + (page.mem.total / 1073741824).toFixed(0) + " GiB" : ""; color: Theme.muted; font.family: Theme.font; font.pixelSize: Theme.sizeBody; Layout.alignment: Qt.AlignBottom; bottomPadding: 8 }
        }
        ProgressLine { Layout.fillWidth: true; value: page.mem ? memCard.used / page.mem.total : 0 }
        Text {
            text: page.mem ? I18n.tr("%1% in use · %2 GiB available", Math.round(100 * memCard.used / page.mem.total),
                                      (page.mem.available / 1073741824).toFixed(1)) : ""
            color: Theme.muted; font.family: Theme.font; font.pixelSize: Theme.sizeCaption
        }
    }

    Card {
        visible: !page.monitorOpen
        Layout.fillWidth: true
        RowLayout {
            Layout.fillWidth: true
            ColumnLayout {
                spacing: 4
                Layout.fillWidth: true
                Text { text: I18n.tr("LOCAL ROUTER · OPENAI- AND ANTHROPIC-COMPATIBLE"); color: Theme.muted; font.family: Theme.font; font.pixelSize: Theme.sizeDense; font.letterSpacing: I18n.rightToLeft ? 0 : 1.4; font.weight: Font.Bold }
                Text { text: "http://127.0.0.1:8090/v1"; color: Theme.text; font.family: Theme.mono; font.pixelSize: Theme.sizeCard; font.weight: Font.DemiBold }
                Text { text: I18n.tr("model \"local\" is always the current model"); color: Theme.muted; font.family: Theme.mono; font.pixelSize: Theme.sizeControl }
            }
            Item { Layout.fillWidth: true }
            RButton { text: I18n.tr("Copy"); onClicked: page.backend.copy("http://127.0.0.1:8090/v1") }
        }
    }

    Item { Layout.fillHeight: true }
}
