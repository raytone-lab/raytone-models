import QtQuick
import ".."

// Bottom-right, nonmodal; notices fade after 4 s, errors stay until dismissed.
Rectangle {
    id: toast
    property string message: ""
    property bool error: false
    signal dismissed()
    visible: message !== ""
    onMessageChanged: if (message) appear.restart()
    ParallelAnimation {
        id: appear
        NumberAnimation { target: toast; property: "opacity"; from: 0; to: 1; duration: Theme.pressDuration }
        NumberAnimation { target: rise; property: "y"; from: 10; to: 0; duration: Theme.switchDuration; easing.type: Easing.BezierSpline; easing.bezierCurve: Theme.easeEnter }
    }
    transform: Translate { id: rise }
    width: Math.min(360, label.implicitWidth + 48)
    height: label.implicitHeight + 28
    radius: Theme.radiusCallout
    color: error ? Theme.errorFill : Theme.surface
    border.color: error ? Theme.errorText : Theme.border
    Text {
        id: label
        anchors.fill: parent
        anchors.margins: 14
        anchors.rightMargin: 30
        textFormat: Text.PlainText
        text: toast.message
        color: toast.error ? Theme.errorText : Theme.text
        wrapMode: Text.Wrap
        font.family: Theme.font
        font.pixelSize: Theme.sizeBody
    }
    Image {
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.margins: 10
        source: "../icons/close.svg"
        scale: closeMouse.pressed ? 0.92 : 1
        opacity: closeMouse.containsMouse || activeFocus ? 1 : 0.65
        Behavior on scale { NumberAnimation { duration: Theme.pressDuration } }
        Behavior on opacity { NumberAnimation { duration: Theme.feedbackDuration } }
        Accessible.name: I18n.tr("Close")
        Accessible.role: Accessible.Button
        Accessible.onPressAction: toast.dismissed()
        activeFocusOnTab: true
        Keys.onReturnPressed: toast.dismissed()
        MouseArea {
            id: closeMouse
            hoverEnabled: true
            anchors.fill: parent
            anchors.margins: -6
            cursorShape: Qt.PointingHandCursor
            onClicked: toast.dismissed()
        }
    }
    Timer { running: toast.visible && !toast.error; interval: 4000; onTriggered: toast.dismissed() }
}
