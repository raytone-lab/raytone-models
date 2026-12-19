import QtQuick
import ".."

Transition {
    NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Theme.pressDuration }
    NumberAnimation { property: "scale"; from: 0.96; to: 1; duration: 260; easing.type: Easing.BezierSpline; easing.bezierCurve: Theme.settle }
}
