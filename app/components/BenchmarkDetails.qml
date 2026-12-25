import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import ".."
import "../benchmark.js" as Benchmark

ColumnLayout {
    id: panel
    required property var row
    required property bool reference
    signal openReport()
    spacing: 6

    component LabelText: Text {
        font.family: Theme.font
        font.pixelSize: Theme.sizeControl
        color: Theme.muted
        textFormat: Text.PlainText
        elide: Text.ElideRight
    }
    RowLayout {
        Layout.fillWidth: true
        LabelText {
            text: panel.reference ? I18n.tr("Reference benchmark") : "Raytone Benchmark"
            color: Theme.availableText
            font.weight: Font.DemiBold
            Layout.fillWidth: true
        }
        Button {
            objectName: "benchmarkReport"
            text: I18n.tr("Full report") + " ↗"
            flat: true
            background: null
            contentItem: LabelText {
                text: parent.text; color: Theme.availableText
                font.underline: parent.hovered || parent.visualFocus
            }
            onClicked: panel.openReport()
        }
    }
    RowLayout {
        Layout.fillWidth: true
        LabelText {
            text: panel.row.metric || ""; color: Theme.text
            font.pixelSize: Theme.sizeTitle; font.weight: Font.DemiBold
        }
        LabelText {
            Layout.fillWidth: true
            horizontalAlignment: Text.AlignRight
            text: panel.row.task !== "llm" ? I18n.tr("Measured time")
                : panel.row.method === "greedy" ? I18n.tr("Single stream · greedy") : I18n.tr("Single stream")
        }
    }
    LabelText {
        text: [Benchmark.hardware(panel.row), panel.row.engine, panel.row.spec].join(" · ")
        Layout.fillWidth: true; wrapMode: Text.Wrap; maximumLineCount: 2
    }
    LabelText {
        visible: panel.row.method === "caution"
        text: I18n.tr("Quality warning · see report")
        color: Theme.pendingText
    }
    Repeater {
        model: [
            [I18n.tr("Chinese prose"), panel.row.zh],
            [I18n.tr("English prose"), panel.row.en],
            [I18n.tr("Throughput · %1 streams", panel.row.concurrency || ""), panel.row.throughput],
            [I18n.tr("Time to first token"), panel.row.ttft],
            [I18n.tr("Context length"), panel.row.context],
            [I18n.tr("Test date"), panel.row.date]
        ].filter(pair => !!pair[1])
        RowLayout {
            required property var modelData
            Layout.fillWidth: true
            LabelText { Layout.fillWidth: true; text: parent.modelData[0] }
            LabelText { text: parent.modelData[1]; color: Theme.text; font.weight: Font.Medium }
        }
    }
}
