import QtQuick
import QtQuick.Layouts
import ".."

Text {
    property bool heading: false
    Layout.fillWidth: true
    textFormat: Text.PlainText
    wrapMode: Text.Wrap
    font.family: Theme.font
    font.pixelSize: Theme.sizeBody
    font.weight: heading ? Font.DemiBold : Font.Normal
    color: heading ? Theme.text : Theme.muted
    lineHeight: heading ? 1.1 : 1.32
}
