import QtQuick
import ".."

Rectangle {
    id: track
    required property bool checked
    required property bool focused
    required property real position
    readonly property int inset: 2
    readonly property real travel: Math.max(0, Math.min(1, position))

    implicitWidth: 38
    implicitHeight: 22
    radius: height / 2
    opacity: enabled ? 1 : 0.55
    color: checked ? Theme.switchOn : Theme.switchOff
    Behavior on color { ColorAnimation { duration: Theme.switchDuration; easing.type: Easing.BezierSpline; easing.bezierCurve: Theme.easeOut } }

    Rectangle {
        height: track.height - 2 * track.inset
        width: height + 4 * Math.sin(Math.PI * track.travel)
        radius: height / 2
        y: track.inset
        x: track.inset + track.travel * (track.width - width - 2 * track.inset)
        gradient: Gradient {
            GradientStop { position: 0; color: "white" }
            GradientStop { position: 1; color: "#eff1f5" }
        }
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
