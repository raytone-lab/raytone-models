import QtQuick
import ".."

Rectangle {
    id: track
    property real value: 0
    readonly property real fraction: Math.min(1, Math.max(0, value))
    implicitHeight: 5
    radius: height / 2
    color: Theme.glassTrack
    Accessible.role: Accessible.ProgressBar
    Accessible.name: Math.round(fraction * 100) + "%"
    Rectangle {
        anchors.left: parent.left
        property real displayed: track.fraction
        Behavior on displayed { NumberAnimation { duration: Theme.morphDuration; easing.type: Easing.BezierSpline; easing.bezierCurve: Theme.easeSpring } }
        width: Math.min(track.width, Math.max(height, track.width * displayed))
        height: parent.height
        radius: height / 2
        color: Theme.accent
        visible: displayed > 0
    }
}
