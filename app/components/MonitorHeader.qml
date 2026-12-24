import QtQuick
import QtQuick.Controls
import ".."

Item {
    id: header
    required property string title
    property bool compact: false
    property bool showOptions: false
    property bool optionsOpen: false
    signal optionsRequested()
    signal dismiss()
    implicitHeight: compact ? 40 : 46
    Image {
        id: mark
        anchors.left: parent.left
        anchors.leftMargin: header.compact ? 12 : 16
        anchors.verticalCenter: parent.verticalCenter
        width: header.compact ? 20 : 84
        height: 20
        source: header.compact ? Theme.symbol : Theme.logo
        sourceSize.width: Math.ceil(width * Screen.devicePixelRatio)
        fillMode: Image.PreserveAspectFit
        Accessible.name: "Raytone"
    }
    Text {
        visible: !header.compact
        anchors.left: mark.right
        anchors.leftMargin: 12
        anchors.right: controls.left
        anchors.rightMargin: 6
        anchors.verticalCenter: parent.verticalCenter
        text: header.title
        color: Theme.dark ? Theme.muted : "#47566c"
        font.family: Theme.font
        font.pixelSize: Theme.sizeCaption
        font.weight: Font.Medium
        elide: Text.ElideRight
    }
    component HeaderAction: AbstractButton {
        id: action
        width: 28
        height: 28
        hoverEnabled: true
        Accessible.name: text
        ActionHover {}
        scale: down ? 0.9 : 1
        Behavior on scale { NumberAnimation { duration: 160; easing.type: Easing.OutCubic } }
        background: Rectangle {
            radius: Theme.radiusOption
            color: action.hovered || action.visualFocus || action.highlight ? Theme.selected : "transparent"
            Behavior on color { ColorAnimation { duration: Theme.feedbackDuration } }
        }
        property bool highlight: false
    }
    Row {
        id: controls
        spacing: 2
        anchors.right: parent.right
        anchors.rightMargin: 8
        anchors.verticalCenter: parent.verticalCenter
        HeaderAction {
            visible: header.showOptions
            text: I18n.tr("Monitor options")
            highlight: header.optionsOpen
            onClicked: header.optionsRequested()
            Row {
                anchors.centerIn: parent
                spacing: 3
                Repeater {
                    model: 3
                    Rectangle { width: 3; height: 3; radius: 2; color: Theme.muted }
                }
            }
        }
        HeaderAction {
            objectName: "closeMonitor"
            text: I18n.tr("Close")
            onClicked: header.dismiss()
            Image { anchors.centerIn: parent; source: "../icons/close.svg"; sourceSize: Qt.size(16, 16) }
        }
    }
}
