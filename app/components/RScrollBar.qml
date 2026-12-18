import QtQuick
import QtQuick.Controls
import ".."

ScrollBar {
    id: bar
    implicitWidth: 10
    padding: 2
    minimumSize: 0.06
    hoverEnabled: true
    visible: size > 0 && size < 0.999
    background: null
    contentItem: Rectangle {
        radius: width / 2
        color: bar.hovered || bar.pressed ? Theme.muted : Theme.hoverBorder
        opacity: bar.active || bar.hovered ? 1 : 0.32
        Behavior on opacity { NumberAnimation { duration: 180 } }
        Behavior on color { ColorAnimation { duration: 120 } }
    }
}
