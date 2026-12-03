import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import ".."
import "../components"
import "../logic.js" as Logic

ColumnLayout {
    id: page
    property var backend
    property var history: []          // recent tokens/s samples of the first instance
    readonly property var first: page.backend.instances.length ? page.backend.instances[0] : null
    readonly property var rate: first ? Logic.tokensPerSecond(page.backend.previousStats, page.backend.stats, first.id) : null
    readonly property var mem: page.backend.stats ? page.backend.stats.memory : null
    spacing: 16

    Connections {
        target: page.backend
        function onStatsChanged() {
            if (page.rate === null) return
            var h = page.history.slice(-29)
            h.push(page.rate)
            page.history = h
        }
    }

    PageHeader {
        title: I18n.tr("Running")
        subtitle: I18n.tr("Local inference, visible and under your control.")
        Pill { text: I18n.tr("%1 running", page.backend.instances.filter(function (i) { return i.ready }).length); kind: "ready"; visible: page.backend.instances.length > 0 }
    }

    Text {
        visible: page.backend.instances.length === 0
        text: I18n.tr("No models running. Apply a recipe, or run a local model.")
        color: Theme.muted; font.family: Theme.font; font.pixelSize: Theme.sizeBody
    }

    Repeater {
        model: page.backend.instances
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
                    Text { text: inst.modelData.served_name; color: Theme.text; font.family: Theme.font; font.pixelSize: Theme.sizeFeatured; font.weight: Font.Bold }
                }
                Item { Layout.fillWidth: true }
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
                    variant: "danger"
                    text: page.backend.busy === "stop:" + inst.modelData.id ? I18n.tr("Stopping…") : I18n.tr("Stop")
                    enabled: page.backend.busy === ""
                    onClicked: page.backend.act("stop:" + inst.modelData.id, ["stop", inst.modelData.id, "--json"], "Stopped %1", inst.modelData.served_name)
                }
            }
            RowLayout {
                spacing: 60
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
            }
        }
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: 16
        visible: page.backend.instances.length > 0 || page.mem !== null
        Card {
            Layout.fillWidth: true
            Layout.preferredWidth: 1
            Text { text: I18n.tr("GENERATION SPEED"); color: Theme.muted; font.family: Theme.font; font.pixelSize: Theme.sizeCaption; font.weight: Font.Bold }
            RowLayout {
                Text { text: page.rate === null ? "—" : String(page.rate); color: Theme.text; font.family: Theme.font; font.pixelSize: Theme.sizeTelemetry; font.weight: Font.DemiBold }
                Text { text: page.rate === null ? I18n.tr("Waiting for telemetry") : I18n.tr("tokens/s"); color: Theme.muted; font.family: Theme.font; font.pixelSize: Theme.sizeBody; Layout.alignment: Qt.AlignBottom; bottomPadding: 8 }
            }
            Row {
                spacing: 6
                height: 48
                Repeater {
                    model: page.history
                    delegate: Rectangle {
                        required property var modelData
                        readonly property real peak: Math.max(1, Math.max.apply(null, page.history))
                        width: 9
                        height: Math.max(3, 48 * modelData / peak)
                        anchors.bottom: parent.bottom
                        radius: 4
                        color: Theme.accent
                    }
                }
            }
            Text { text: I18n.tr("Last minute, sampled every 2 s"); color: Theme.muted; font.family: Theme.font; font.pixelSize: Theme.sizeCaption }
        }
        Card {
            id: memCard
            Layout.fillWidth: true
            Layout.preferredWidth: 1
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
            Text { text: I18n.tr("CPU and GPU share this memory on the Jetson AGX Thor."); color: Theme.muted; font.family: Theme.font; font.pixelSize: Theme.sizeCaption }
        }
    }

    Card {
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
