import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import ".."
import "../logic.js" as Logic

ColumnLayout {
    id: panel
    required property var backend
    required property var models
    required property var instance
    signal choose(string id)
    property int seconds: 60
    property var frozen: null
    property var selected: null
    readonly property var history: visible ? frozen || backend.statsHistory : []
    readonly property bool tokens: !!Logic.tokenModel(instance)
    readonly property bool comfy: !!instance && instance.engine === "comfyui"
    readonly property bool music: !!instance && instance.engine === "acestep"
    readonly property var media: Logic.mediaStatus(history[history.length - 1], key)
    readonly property var series: Logic.monitorSeries(history,
                                                      instance ? instance.id : "", seconds)
    readonly property var point: selected || series.points[series.points.length - 1] || {}
    readonly property var counters: point.counters || {}
    readonly property var gpu: point.gpu || {}
    readonly property var mem: point.memory
    readonly property string key: instance ? instance.id : ""
    onKeyChanged: resume()
    function resume() { frozen = selected = null }
    function pick(p) {
        if (!frozen) frozen = backend.statsHistory
        selected = p
    }
    spacing: 16
    component LabelText: Text {
        color: Theme.muted
        font.family: Theme.font
        font.pixelSize: Theme.sizeControl
        textFormat: Text.PlainText
    }
    component Reading: ColumnLayout {
        property string title
        property string value
        property string help
        property bool main: false
        property bool small: false
        property real fraction: -1
        Layout.fillWidth: true
        spacing: 5
        LabelText {
            Layout.fillWidth: true
            text: parent.title
            font.underline: !!parent.help
            activeFocusOnTab: !!parent.help
            Accessible.description: parent.help
            HoverHandler { id: hover }
            ToolTip.visible: !!parent.help && (hover.hovered || activeFocus)
            ToolTip.text: parent.help
        }
        LabelText {
            Layout.fillWidth: true
            text: parent.value
            font.family: Theme.mono
            font.pixelSize: parent.small ? Theme.sizeNav : parent.main ? 30 : 19
            font.weight: Font.DemiBold
            color: parent.main ? Theme.focus : Theme.text
        }
        ProgressLine {
            Layout.fillWidth: true
            visible: parent.fraction >= 0
            value: parent.fraction
        }
    }

    ModelOverview {
        visible: panel.models.length > 0
        Layout.fillWidth: true
        models: panel.models
        history: panel.history
        selectedId: panel.key
        onChoose: id => panel.choose(id)
    }

    Card {
        Layout.fillWidth: true
        padding: 18
        spacing: 14
        RowLayout {
            Layout.fillWidth: true
            spacing: 12
            LabelText {
                Layout.fillWidth: true
                elide: Text.ElideRight
                text: panel.instance ? panel.instance.served_name : I18n.tr("No models running")
                color: Theme.text
                font.pixelSize: Theme.sizeCard
                font.bold: true
            }
            LabelText {
                visible: panel.width >= 630 && !!panel.instance
                text: panel.instance ? panel.instance.engine + "  :" + panel.instance.port : ""
                font.family: Theme.mono
            }
            LabelText {
                visible: panel.width >= 540
                color: panel.frozen ? Theme.focus : hasData ? Theme.readyText : Theme.muted
                readonly property bool hasData: panel.tokens ? Number.isFinite(panel.point.rate)
                    : panel.comfy ? Number.isInteger(panel.media.running)
                    : panel.music ? panel.media.ready !== undefined || panel.media.state === "running"
                    : !!panel.instance
                text: panel.frozen ? I18n.tr("Paused") : hasData ? I18n.tr("Live") : I18n.tr("Waiting for telemetry")
            }
            RButton {
                objectName: "monitorPause"
                dense: true
                text: panel.frozen ? I18n.tr("Resume") : I18n.tr("Pause updates")
                onClicked: panel.frozen ? panel.resume() : panel.pick(null)
            }
        }
        GridLayout {
            visible: !panel.tokens && !!panel.instance
            Layout.fillWidth: true
            columns: panel.width >= 530 ? 3 : 2
            columnSpacing: 16
            uniformCellWidths: true
            Reading {
                title: I18n.tr("Service")
                value: panel.media.ready === true ? I18n.tr("Ready")
                     : panel.media.state === "running" ? I18n.tr("Generating")
                     : panel.media.ready === false ? I18n.tr("Starting")
                     : panel.instance && panel.instance.ready ? I18n.tr("Ready") : I18n.tr("Starting")
            }
            Reading {
                visible: panel.comfy
                title: I18n.tr("Active / queued")
                value: Logic.metric(panel.media.running) + " / " + Logic.metric(panel.media.waiting)
            }
            Reading {
                visible: panel.comfy
                title: I18n.tr("Sampling steps")
                value: panel.media.steps ? panel.media.step + " / " + panel.media.steps : "—"
            }
            Reading {
                visible: panel.music
                title: I18n.tr("Raytone task")
                value: panel.media.state === "running" ? I18n.tr("Generating")
                     : panel.media.state === "completed" ? I18n.tr("Completed")
                     : panel.media.state ? I18n.tr("Failed") : "—"
            }
            Reading {
                visible: panel.music
                title: panel.media.state === "running" ? I18n.tr("Elapsed") : I18n.tr("Last duration")
                value: Logic.metric(panel.media.seconds, 1, " s")
            }
        }
        ProgressLine {
            Layout.fillWidth: true
            visible: panel.comfy && !!panel.media.steps
            value: panel.media.steps ? panel.media.step / panel.media.steps : 0
        }
        LabelText {
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            visible: panel.comfy || panel.music
            text: panel.music ? I18n.tr("Timing covers this test and raytone-models music requests only.")
                : panel.media.running === 0 ? I18n.tr("Waiting for a generation task")
                : !panel.media.steps ? I18n.tr("Waiting for sampler data")
                : I18n.tr("Sampling progress only") + (Number.isFinite(panel.media.seconds)
                    ? "   " + I18n.tr("Elapsed") + " " + Logic.metric(panel.media.seconds, 1, " s") : "")
        }
        RButton {
            objectName: "musicTest"
            visible: panel.music
            dense: true
            enabled: !panel.frozen && panel.media.ready === true && panel.media.state !== "running"
                     && panel.backend.busy === ""
            text: panel.backend.busy === "music:" + panel.key ? I18n.tr("Generating")
                : I18n.tr("Time a 2 s sample (discard audio)")
            onClicked: panel.backend.act("music:" + panel.key, ["music", "--model", panel.instance.served_name, "--test"])
        }
        GridLayout {
            visible: panel.tokens
            Layout.fillWidth: true
            uniformCellWidths: true
            columns: panel.width >= 530 ? 4 : 2
            columnSpacing: 14
            Reading {
                title: I18n.tr("GENERATION SPEED") + "  (tok/s)"
                value: Logic.metric(panel.point.rate, 1)
                main: true
            }
            Reading {
                title: I18n.tr("Mean TTFT")
                value: Logic.metric(panel.point.ttft, 0, " ms")
                help: I18n.tr("Average time to first token since the engine started.")
            }
            Reading {
                title: I18n.tr("KV cache")
                value: Logic.metric(panel.counters.kv_fraction * 100, 2, "%")
            }
            Reading {
                title: I18n.tr("Active / queued")
                value: Logic.metric(panel.counters.running) + " / " + Logic.metric(panel.counters.waiting)
            }
        }
        ThroughputChart {
            visible: panel.tokens
            Layout.fillWidth: true
            Layout.preferredHeight: 175
            series: panel.series
            seconds: panel.seconds
            paused: !!panel.frozen
            selected: panel.selected
            onPicked: point => panel.pick(point)
        }
        RowLayout {
            visible: panel.tokens
            Layout.fillWidth: true
            LabelText {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                text: I18n.tr("Mean %1 · Peak %2 tok/s", Logic.metric(panel.series.mean, 1), Logic.metric(panel.series.peak, 1))
            }
            Repeater {
                model: [60, 300]
                delegate: RButton {
                    required property int modelData
                    dense: true
                    text: I18n.tr("%1 min", modelData / 60)
                    variant: panel.seconds === modelData ? "primary" : "secondary"
                    onClicked: { panel.selected = null; panel.seconds = modelData }
                }
            }
        }
    }

    LabelText {
        text: I18n.tr("System resources")
        font.pixelSize: Theme.sizeNav; font.bold: true; color: Theme.text
    }
    GridLayout {
        objectName: "monitorResources"
        Layout.fillWidth: true
        columns: panel.width >= 575 ? 4 : 2
        columnSpacing: 22
        Reading {
            small: true
            Layout.preferredWidth: 150
            title: I18n.tr("GPU busy")
            help: I18n.tr("Time the GPU was running kernels during the sample, independent of power or compute capacity.")
            value: Logic.metric(panel.gpu.busy, 0, "%")
            fraction: Number.isFinite(panel.gpu.busy) ? panel.gpu.busy / 100 : 0
        }
        Reading {
            small: true
            Layout.preferredWidth: 205
            title: I18n.tr("Unified memory")
            value: panel.mem ? ((panel.mem.total - panel.mem.available) / Logic.GIB).toFixed(1)
                               + " / " + (panel.mem.total / Logic.GIB).toFixed(1) + " GiB" : "—"
            fraction: panel.mem && panel.mem.total ? 1 - panel.mem.available / panel.mem.total : 0
        }
        Reading { small: true; title: I18n.tr("GPU temperature"); value: Logic.metric(panel.gpu.temperature, 1, " °C") }
        Reading { small: true; title: I18n.tr("GPU power"); value: Logic.metric(panel.gpu.watts, 1, " W") }
    }

    Card {
        visible: panel.tokens
        Layout.fillWidth: true
        padding: 14
        RowLayout {
            Layout.fillWidth: true
            LabelText {
                Layout.fillWidth: true
                color: Theme.text; font.bold: true; font.pixelSize: Theme.sizeNav
                text: I18n.tr("Inference activity")
            }
            LabelText { text: I18n.tr("Total input %1 · output %2", Logic.metric(panel.counters.prompt_tokens),
                                      Logic.metric(panel.counters.generation_tokens)) }
        }
        FontMetrics {
            id: timeColumn
            font.family: Theme.mono
            font.pixelSize: Theme.sizeControl
            // Reserve space for the longest label in each window, even between updates.
            readonly property int columnWidth: Math.ceil(Math.max(
                advanceWidth(I18n.monitorTime(0, true)),
                advanceWidth(I18n.monitorTime(panel.seconds, false)),
                advanceWidth(I18n.monitorTime(panel.seconds - 1, false))))
        }
        Repeater {
            model: panel.series.activity
            delegate: ItemDelegate {
                id: eventRow
                required property var modelData
                Layout.fillWidth: true
                implicitHeight: 28
                hoverEnabled: true
                Accessible.name: timeLabel.text + " " + eventDetail.text + " " + eventSpeed.text
                onClicked: panel.pick(modelData)
                highlighted: !!panel.selected && panel.selected.time === modelData.time
                background: Rectangle {
                    color: eventRow.hovered || eventRow.highlighted ? Theme.raised : "transparent"
                    radius: 5
                    border.color: eventRow.visualFocus ? Theme.focus : "transparent"
                }
                contentItem: RowLayout {
                    spacing: 16
                    LabelText {
                        id: timeLabel
                        Layout.preferredWidth: timeColumn.columnWidth
                        text: I18n.monitorTime(panel.series.end - eventRow.modelData.time, !!panel.frozen)
                        font.family: Theme.mono
                    }
                    LabelText {
                        id: eventDetail
                        Layout.fillWidth: true
                        color: Theme.text
                        text: eventRow.modelData.rate || eventRow.modelData.input || eventRow.modelData.counters.running
                              || eventRow.modelData.counters.waiting
                              ? I18n.tr("Tokens in %1 · out %2", Logic.metric(eventRow.modelData.input),
                                        Logic.metric(eventRow.modelData.output)) : I18n.tr("Idle")
                    }
                    LabelText { id: eventSpeed; color: Theme.focus; text: Logic.metric(eventRow.modelData.rate, 1, " tok/s"); font.family: Theme.mono }
                }
            }
        }
    }
}
