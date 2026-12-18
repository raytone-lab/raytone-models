import QtQuick
import QtQuick.Controls
import ".."

Button {
    id: control
    property string variant: "secondary"
    property bool dense: false
    property bool inverse: false
    readonly property bool filled: variant === "primary" || variant === "download"
    property bool pressFeedback: true
    scale: pressFeedback && down ? (width > 220 ? 0.985 : width <= 48 ? 0.96 : 0.97) : 1
    Behavior on scale { NumberAnimation { duration: control.down ? 85 : 280; easing.type: Easing.BezierSpline; easing.bezierCurve: control.down ? Theme.easeOut : Theme.settle } }
    implicitHeight: dense ? 28 : 32
    leftPadding: dense ? 10 : 13
    rightPadding: leftPadding
    font.family: Theme.font
    font.pixelSize: Theme.sizeControl
    font.weight: Font.DemiBold
    hoverEnabled: true
    opacity: enabled ? 1 : 0.7
    Behavior on opacity { NumberAnimation { duration: Theme.feedbackDuration; easing.type: Easing.BezierSpline; easing.bezierCurve: Theme.easeOut } }
    Accessible.name: text
    ActionHover {}

    contentItem: Text {
        text: control.text
        Behavior on color { ColorAnimation { duration: Theme.feedbackDuration; easing.type: Easing.BezierSpline; easing.bezierCurve: Theme.easeOut } }
        font: control.font
        color: !control.enabled ? Theme.muted
             : control.inverse ? (control.filled ? "#101828" : "#eef3ff")
             : control.filled ? Theme.surface
             : control.variant === "plain" ? Theme.muted
             : control.variant === "danger" ? Theme.errorText : Theme.text
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
    }
    background: Rectangle {
        radius: Theme.radiusOption
        id: face
        readonly property bool primary: control.enabled && control.filled && !Theme.dark && !control.inverse
        readonly property color fill: !control.enabled ? Theme.raised
             : control.inverse && control.filled ? (control.down ? "#c6d3ed" : control.hovered ? "#e2ebff" : "white")
             : control.inverse ? (control.hovered ? "#20ffffff" : "transparent")
             : control.filled ? (control.down ? Qt.darker(Theme.ink, 1.08) : control.hovered ? Theme.text : Theme.ink)
             : control.variant === "plain" ? (control.hovered ? Theme.raised : "transparent")
             : control.variant === "stop" ? Qt.tint(Theme.dark ? "#3c3d45" : "#dfe5ed", Qt.alpha(Theme.text, control.down ? 0.16 : control.hovered ? 0.08 : 0))
             : control.variant === "danger" ? Qt.tint(Theme.errorFill, Qt.alpha(Theme.errorText, control.down ? 0.2 : control.hovered ? 0.1 : 0))
             : Theme.dark ? (control.down ? "#15ffffff" : control.hovered ? "#30ffffff" : "#1affffff")
             : control.down ? Theme.selected : control.hovered ? "white" : Theme.glassRaised
        gradient: Gradient {
            GradientStop {
                position: 0
                color: !face.primary ? face.fill : control.down ? "#23272F" : control.hovered ? "#353B46" : "#2C313B"
                Behavior on color { ColorAnimation { duration: Theme.feedbackDuration; easing.type: Easing.BezierSpline; easing.bezierCurve: Theme.easeOut } }
            }
            GradientStop {
                position: 1
                color: !face.primary ? face.fill : control.down ? "#101318" : control.hovered ? "#1C2027" : "#14171D"
                Behavior on color { ColorAnimation { duration: Theme.feedbackDuration; easing.type: Easing.BezierSpline; easing.bezierCurve: Theme.easeOut } }
            }
        }
        Behavior on border.color { ColorAnimation { duration: Theme.feedbackDuration } }
        border.width: !control.enabled || control.filled || control.variant === "plain" || control.variant === "stop" ? 0 : 1
        border.color: control.variant === "danger" ? Qt.alpha(Theme.errorText, control.hovered ? 0.4 : 0.15) : Theme.dark ? Theme.glassEdge : Qt.alpha(Theme.text, control.hovered ? 0.16 : 0.08)
        Rectangle {
            anchors.fill: parent
            anchors.margins: -3
            radius: parent.radius + 3
            color: "transparent"
            border.color: Theme.focus
            visible: control.visualFocus
        }
    }
}
