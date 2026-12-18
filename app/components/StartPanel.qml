import QtQuick
import QtQuick.Layouts
import ".."

Rectangle {
    id: panel
    required property string icon
    required property string text
    required property string primary
    property string secondary: ""
    signal primaryClicked()
    signal secondaryClicked()
    color: Theme.glass
    radius: Theme.radiusCard
    border.color: Theme.glassEdge
    Layout.fillWidth: true
    implicitHeight: content.implicitHeight + 36
    GridLayout {
        id: content
        anchors.centerIn: parent
        width: panel.width - 40
        columns: width > 690 ? 3 : 1
        columnSpacing: 16
        rowSpacing: 12
        Rectangle {
            Layout.alignment: Qt.AlignHCenter
            implicitWidth: 44
            implicitHeight: 44
            color: Theme.raised
            radius: 12
            Image { anchors.centerIn: parent; sourceSize: Qt.size(24, 24); source: Theme.icon(panel.icon) }
        }
        Text {
            Layout.fillWidth: true
            horizontalAlignment: content.columns === 1 ? Text.AlignHCenter : Text.AlignLeft
            text: panel.text
            wrapMode: Text.Wrap
            color: Theme.text
            font.family: Theme.font
            font.pixelSize: Theme.sizeBody
            lineHeight: 1.2
        }
        RowLayout {
            Layout.alignment: Qt.AlignHCenter
            spacing: 10
            uniformCellSizes: true
            RButton { Layout.minimumWidth: 104; visible: panel.secondary !== ""; text: panel.secondary; onClicked: panel.secondaryClicked() }
            RButton { Layout.minimumWidth: 104; text: panel.primary; variant: "primary"; onClicked: panel.primaryClicked() }
        }
    }
}
