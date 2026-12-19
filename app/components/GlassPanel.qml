import QtQuick
import QtQuick.Effects
import ".."

Rectangle {
    id: panel
    property bool elevated: false
    radius: Theme.radiusCard
    color: elevated ? Theme.glassRaised : Theme.glass
    border.color: Theme.glassEdge
    Behavior on color { ColorAnimation { duration: Theme.feedbackDuration } }
    property RectangularShadow shade: RectangularShadow {
        parent: panel
        anchors.fill: parent
        z: -1
        radius: panel.radius
        offset: Qt.vector2d(0, Theme.dark ? 6 : 10)
        blur: Theme.dark ? 32 : 28
        spread: -8
        color: Theme.dark ? "#36000000" : "#1f000000"
        opacity: panel.elevated ? 1 : 0.7
        Behavior on opacity { NumberAnimation { duration: 165 } }
    }
}
