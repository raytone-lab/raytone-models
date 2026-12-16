import QtQuick
import ".."

Rectangle {
    id: track
    required property bool checked
    required property bool focused
    required property real position

    implicitWidth: 38
    implicitHeight: 22
    radius: height / 2
    opacity: enabled ? 1 : 0.55
    color: checked ? Theme.switchOn : Theme.switchOff

    Rectangle {
        width: 16
        height: 16
        radius: width / 2
        anchors.verticalCenter: parent.verticalCenter
        x: 3 + track.position * (track.width - width - 6)
        color: "white"
    }
    Rectangle {
        anchors.fill: parent
        anchors.margins: -3
        radius: height / 2
        color: "transparent"
        border.color: Theme.focus
        visible: track.focused
    }
}
