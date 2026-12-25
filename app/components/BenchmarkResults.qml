import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import ".."
import "../benchmark.js" as Benchmark

Column {
    id: board
    required property var rows
    required property string selectedId
    signal picked(string key)
    signal viewAll()
    readonly property bool compact: width < 640
    spacing: 2

    RowLayout {
        width: parent.width - 24
        x: 12
        height: 36
        spacing: 8
        Row {
            spacing: 3
            Repeater {
                model: [5, 9, 14]
                Rectangle {
                    required property int modelData
                    width: 3; height: modelData; y: 14 - height
                    radius: 1.5; color: Theme.availableText
                }
            }
        }
        Text {
            text: "Raytone Benchmark"
            font.family: Theme.font; font.pixelSize: Theme.sizeBody; font.weight: Font.DemiBold
            color: Theme.availableText
            Layout.fillWidth: true
        }
        Button {
            flat: true
            text: I18n.tr("View all") + " ↗"
            onClicked: board.viewAll()
            background: null
            contentItem: Text {
                text: parent.text; color: Theme.availableText
                font.family: Theme.font; font.pixelSize: Theme.sizeControl
                font.underline: parent.hovered || parent.visualFocus
            }
        }
    }
    Repeater {
        model: board.rows
        Button {
            id: result
            required property var modelData
            objectName: "benchmark-" + modelData.id
            width: board.width
            height: board.compact ? 54 : 42
            leftPadding: 12; rightPadding: 16
            Accessible.name: [modelData.name, modelData.spec, Benchmark.hardware(modelData), modelData.metric].join(", ")
            onClicked: board.picked(modelData.id)
            background: Rectangle {
                radius: Theme.radiusOption
                color: board.selectedId === result.modelData.id ? Theme.availableFill
                     : result.hovered ? Theme.glassRaised : "transparent"
                border.width: result.visualFocus ? 1 : 0; border.color: Theme.focus
            }
            contentItem: RowLayout {
                spacing: 12
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 2
                    Text {
                        text: result.modelData.name
                        Layout.fillWidth: true
                        font.family: Theme.font; font.pixelSize: Theme.sizeBody; font.weight: Font.DemiBold
                        color: Theme.text; elide: Text.ElideMiddle; textFormat: Text.PlainText
                    }
                    Text {
                        visible: board.compact
                        text: [result.modelData.quant, Benchmark.hardware(result.modelData)].filter(Boolean).join(" · ")
                        Layout.fillWidth: true
                        font.family: Theme.font; font.pixelSize: Theme.sizeCaption
                        color: Theme.muted; elide: Text.ElideRight; textFormat: Text.PlainText
                    }
                }
                Text {
                    visible: !board.compact
                    Layout.preferredWidth: 112
                    text: result.modelData.quant || result.modelData.engine
                    font.family: Theme.font; font.pixelSize: Theme.sizeControl
                    color: Theme.muted; elide: Text.ElideRight; textFormat: Text.PlainText
                }
                Text {
                    visible: !board.compact
                    Layout.preferredWidth: 150
                    text: Benchmark.hardware(result.modelData)
                    font.family: Theme.font; font.pixelSize: Theme.sizeControl
                    color: Theme.muted; elide: Text.ElideRight; textFormat: Text.PlainText
                }
                Text {
                    Layout.preferredWidth: 104
                    text: result.modelData.metric
                    font.family: Theme.font; font.pixelSize: Theme.sizeBody; font.weight: Font.DemiBold
                    horizontalAlignment: Text.AlignRight
                    color: Theme.availableText; textFormat: Text.PlainText; elide: Text.ElideRight
                }
            }
        }
    }
    Item { width: 1; height: 5 }
    Rectangle { x: 12; width: parent.width - 24; height: 1; color: Theme.border }
    Text {
        x: 12; height: 33
        text: "Hugging Face"
        verticalAlignment: Text.AlignVCenter
        font.family: Theme.font; font.pixelSize: Theme.sizeControl; font.weight: Font.DemiBold
        color: Theme.muted
    }
}
