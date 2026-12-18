import QtQuick
import QtQuick.Layouts
import ".."

RButton {
    id: action
    property bool stopping: false
    variant: stopping ? "stop" : "primary"
    Layout.minimumWidth: 92
    leftPadding: 30
    rightPadding: 14
    contentItem: Text {
        text: action.text
        font: action.font
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
        color: !action.enabled ? Theme.muted : action.filled ? Theme.surface : Theme.text
        Rectangle {
            anchors.verticalCenter: parent.verticalCenter
            x: (parent.width - parent.paintedWidth) / 2 - 17
            width: 9
            height: 9
            radius: 2
            visible: action.stopping
            color: parent.color
        }
        Canvas {
            anchors.verticalCenter: parent.verticalCenter
            x: (parent.width - parent.paintedWidth) / 2 - 17
            visible: !action.stopping
            width: 10
            height: 12
            property color ink: parent.color
            onInkChanged: requestPaint()
            onPaint: {
                const brush = getContext("2d")
                brush.reset()
                brush.fillStyle = ink
                brush.beginPath()
                brush.moveTo(1, 1)
                brush.lineTo(9, 6)
                brush.lineTo(1, 11)
                brush.closePath()
                brush.fill()
            }
        }
    }
}
