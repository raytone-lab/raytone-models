import QtQuick
import ".."

Rectangle {
    id: group
    required property var labels
    required property int currentIndex
    signal selected(int index)
    property int cellWidth: 80
    implicitWidth: labels.length * (cellWidth + 2) + 4
    implicitHeight: 36
    radius: Theme.radiusCallout
    color: Theme.glassTrack
    border.color: Theme.panelBorder

    Rectangle {
        y: 3
        x: 3 + (group.cellWidth + 2) * group.currentIndex
        width: group.cellWidth
        height: group.height - 6
        radius: 6
        color: Theme.dark ? Theme.selected : Theme.glassRaised
        border.color: Theme.panelBorder
        Behavior on x {
            NumberAnimation { duration: Theme.morphDuration; easing.type: Easing.BezierSpline; easing.bezierCurve: Theme.settle }
        }
    }
    Repeater {
        id: options
        model: group.labels
        RButton {
            id: tab
            required property int index
            required property string modelData
            readonly property bool chosen: index === group.currentIndex
            x: 3 + index * (group.cellWidth + 2)
            y: 3
            width: group.cellWidth
            height: group.height - 6
            leftPadding: 4
            dense: true
            pressFeedback: false
            text: modelData
            opacity: chosen || hovered || visualFocus ? 1 : 0.68
            Accessible.role: Accessible.PageTab
            Accessible.selected: chosen
            background: Rectangle {
                radius: 6
                color: Qt.alpha(Theme.surface, tab.hovered && !tab.chosen ? 0.46 : 0)
                border.color: tab.visualFocus ? Theme.focus : "transparent"
                Behavior on color { ColorAnimation { duration: Theme.feedbackDuration } }
            }
            onClicked: if (!chosen) group.selected(index)
            function move(step) {
                const next = (index + step + options.count) % options.count
                options.itemAt(next).forceActiveFocus(Qt.TabFocusReason)
                group.selected(next)
            }
            Keys.onLeftPressed: move(mirrored ? 1 : -1)
            Keys.onRightPressed: move(mirrored ? -1 : 1)
        }
    }
}
