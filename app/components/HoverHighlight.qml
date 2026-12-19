import QtQuick
import ".."

Rectangle {
    id: highlight
    required property Item container
    property Item targetItem
    function track(item) {
        if (item.hovered) {
            leaveDelay.stop()
            targetItem = item
            y = item.mapToItem(container, 0, 0).y
        } else if (targetItem === item) {
            leaveDelay.restart()
        }
    }
    Timer {
        id: leaveDelay
        interval: 55
        onTriggered: highlight.targetItem = null
    }
    radius: Theme.radiusOption
    color: Theme.dark ? "#16FFFFFF" : "#10534537"
    opacity: targetItem && !targetItem.current ? 1 : 0
    Behavior on opacity { NumberAnimation { duration: 145; easing.type: Easing.OutCubic } }
    Behavior on y {
        enabled: highlight.opacity > 0.01
        SmoothedAnimation { duration: 165; velocity: -1; reversingMode: SmoothedAnimation.Immediate }
    }
}
