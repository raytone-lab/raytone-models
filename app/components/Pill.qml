import QtQuick
import ".."

Rectangle {
    id: pill
    property string text: ""
    property string kind: "neutral"
    property bool inverse: false
    implicitWidth: label.implicitWidth + (inverse ? 36 : 30)
    implicitHeight: label.implicitHeight + (inverse ? 12 : 8)
    radius: height / 2
    Behavior on implicitWidth { NumberAnimation { duration: 240; easing.type: Easing.BezierSpline; easing.bezierCurve: Theme.settle } }
    onKindChanged: if (visible) statusPop.restart()
    border.width: inverse ? 1 : 0
    border.color: "#32ffffff"
    Behavior on color { ColorAnimation { duration: 170 } }
    readonly property color tone: kind === "active" ? Theme.readyText : kind === "ready" ? Theme.availableText
        : kind === "assigned" ? Theme.assignedText : kind === "pending" ? Theme.pendingText
        : kind === "error" ? Theme.errorText : Theme.insetText
    color: inverse ? "#14ffffff" : kind === "active" ? Theme.readyFill : kind === "ready" ? Theme.availableFill
         : kind === "assigned" ? Theme.assignedFill : kind === "pending" ? Theme.pendingFill
         : kind === "error" ? Theme.errorFill : Theme.insetSurface
    Rectangle {
        anchors.verticalCenter: parent.verticalCenter
        x: label.x - 12
        width: 6
        height: 6
        radius: pill.kind === "assigned" ? 1 : 3
        rotation: pill.kind === "assigned" ? 45 : 0
        NumberAnimation on scale {
            id: statusPop
            running: false
            from: 0.35
            to: 1
            duration: 280
            easing.type: Easing.OutBack
        }
        readonly property color marker: !pill.inverse ? label.color : pill.kind === "active" ? "#63e6b2" : pill.kind === "ready" ? "#a8ccff"
             : pill.kind === "pending" ? "#ffd17b" : pill.kind === "error" ? "#ff948e" : "#adbcd7"
        color: pill.kind === "ready" ? "transparent" : marker
        border.width: pill.kind === "ready" ? 1 : 0
        border.color: marker
    }
    Text {
        id: label
        width: Math.max(0, Math.min(implicitWidth, pill.width - 30))
        elide: Text.ElideRight
        anchors.centerIn: parent
        anchors.horizontalCenterOffset: 6
        text: pill.text
        color: pill.inverse ? "#f4f7ff" : pill.tone
        font.family: Theme.font
        font.pixelSize: Theme.sizeCaption
        font.weight: Font.DemiBold
    }
}
