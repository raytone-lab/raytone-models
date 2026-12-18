import QtQuick
import QtQuick.Effects
import ".."

Rectangle {
    id: panel
    radius: Theme.radiusCard + 3
    gradient: Gradient {
        GradientStop { position: 0; color: Theme.dark ? "#e0323232" : "#efffffff" }
        GradientStop { position: 1; color: Theme.glassRaised }
    }
    border.color: Theme.glassEdge
    RectangularShadow {
        anchors.fill: parent
        z: -2
        radius: panel.radius
        offset: Qt.vector2d(0, 18)
        blur: 48
        spread: -6
        color: Theme.dark ? "#90000000" : "#45203049"
    }
    RectangularShadow {
        anchors.fill: parent
        z: -1
        radius: panel.radius
        offset: Qt.vector2d(0, 3)
        blur: 10
        color: Theme.dark ? "#60000000" : "#23102036"
    }
}
