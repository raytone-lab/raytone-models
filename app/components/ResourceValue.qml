import QtQuick
import QtQuick.Layouts
import ".."

ColumnLayout {
    id: metric
    required property string label
    required property var amount
    property bool featured: false
    property color caption: featured ? "#bcc6d8" : Theme.muted
    spacing: featured ? 5 : 2
    Text { text: metric.label; font.family: Theme.font; font.pixelSize: Theme.sizeCaption; color: metric.caption }
    RowLayout {
        spacing: 5
        Text {
            text: metric.amount ?? "—"
            font.family: Theme.font
            font.pixelSize: metric.featured ? 27 : Theme.sizeCard
            font.weight: metric.featured ? Font.Bold : Font.DemiBold
            color: metric.featured ? "white" : Theme.text
            Layout.alignment: Qt.AlignBaseline
        }
        Text { text: "GiB"; font.family: Theme.font; font.pixelSize: Theme.sizeControl; color: metric.caption; Layout.alignment: Qt.AlignBaseline }
    }
}
