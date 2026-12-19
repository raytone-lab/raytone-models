import QtQuick
import ".."

RButton {
    id: copyButton
    required property var backend
    required property string value
    property string label: ""
    property string result: ""
    text: result === "pending" ? "…" : result === "success" ? "✓ " + I18n.tr("Copied") : result === "failed" ? I18n.tr("Retry") : I18n.tr("Copy")
    variant: "secondary"
    dense: true
    implicitWidth: 94
    enabled: result !== "pending"
    Accessible.name: text + " " + copyButton.label
    contentItem: Text {
        text: copyButton.text
        font: copyButton.font
        color: copyButton.result === "success" ? Theme.readyText : copyButton.result === "failed" ? Theme.errorText : Theme.text
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
        Behavior on color { ColorAnimation { duration: Theme.feedbackDuration } }
        onTextChanged: if (copyButton.result !== "pending") settle.restart()
        NumberAnimation on scale {
            id: settle
            running: false
            from: 0.8
            to: 1
            duration: 270
            easing.type: Easing.BezierSpline
            easing.bezierCurve: Theme.settle
        }
    }
    onClicked: {
        result = "pending"
        feedback.restart()
        copyButton.backend.copy(copyButton.value)
    }
    Timer {
        id: feedback
        interval: 2000
        onTriggered: copyButton.result = copyButton.result === "pending" ? "failed" : ""
    }
    Connections {
        target: copyButton.backend
        function onCopyFinished(value, success) {
            if (value !== copyButton.value || copyButton.result !== "pending") return
            copyButton.result = success ? "success" : "failed"
            feedback.restart()
        }
    }
}
