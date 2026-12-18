import QtQuick
import QtQuick.Controls
import ".."

ToolTip {
    id: hint
    delay: 380
    padding: 8
    horizontalPadding: 11
    width: Math.min(420, implicitWidth, (parent.Window.width || 480) - 40)
    margins: 12
    enter: Reveal {}
    exit: Transition { NumberAnimation { property: "opacity"; to: 0; duration: Theme.pressDuration } }
    background: Rectangle { radius: Theme.radiusOption; color: Theme.text }
    contentItem: Text {
        text: hint.text
        textFormat: Text.PlainText
        wrapMode: Text.Wrap
        color: Theme.background
        font.family: Theme.font
        font.pixelSize: Theme.sizeControl
    }
}
