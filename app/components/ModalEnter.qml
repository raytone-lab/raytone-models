import QtQuick

Transition {
    NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 180; easing.type: Easing.OutQuad }
    NumberAnimation {
        property: "scale"
        from: 0.94
        to: 1
        duration: 310
        easing.type: Easing.OutBack
        easing.overshoot: 0.65
    }
}
