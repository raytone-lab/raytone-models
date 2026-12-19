import QtQuick
import ".."

Canvas {
    id: ring
    required property real fraction
    property real displayed: visible ? Math.max(0, Math.min(1, fraction)) : 0
    property color stroke: Theme.dark ? "#b4c5ff" : "#4967b0"
    implicitWidth: 36
    implicitHeight: 36
    Behavior on displayed { NumberAnimation { duration: 520; easing.type: Easing.OutCubic } }
    onDisplayedChanged: requestPaint()
    onStrokeChanged: requestPaint()
    onPaint: {
        const brush = getContext("2d")
        brush.reset()
        brush.lineWidth = 4
        brush.lineCap = "round"
        brush.strokeStyle = Theme.glassTrack
        brush.beginPath()
        brush.arc(18, 18, 15, 0, 2 * Math.PI)
        brush.stroke()
        if (displayed <= 0) return
        brush.strokeStyle = stroke
        brush.beginPath()
        brush.arc(18, 18, 15, -Math.PI / 2, (displayed * 2 - 0.5) * Math.PI)
        brush.stroke()
    }
}
