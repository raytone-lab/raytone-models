import QtQuick
import QtQuick.Layouts
import QtQuick.Controls
import ".."

Rectangle {
    id: item
    property string label: ""
    property string icon: ""
    property bool current: false
    signal clicked()
    Layout.fillWidth: true
    property bool compact: false
    implicitHeight: 44
    radius: Theme.radiusOption
    activeFocusOnTab: true
    property bool keyboardFocus: false
    onActiveFocusChanged: if (activeFocus) keyboardFocus = true
    border.color: activeFocus && keyboardFocus ? Theme.focus : "transparent"
    readonly property bool hovered: mouse.containsMouse
    color: "transparent"
    Keys.onSpacePressed: clicked()
    Keys.onReturnPressed: clicked()
    Keys.onEnterPressed: clicked()
    Accessible.onPressAction: clicked()
    Accessible.selected: current
    RTip { visible: item.compact && mouse.containsMouse; text: item.label }
    Accessible.role: Accessible.PageTab
    Accessible.name: label
    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: item.compact ? 0 : 16
        spacing: 12
        Image {
            source: item.icon
            sourceSize: Qt.size(40, 40)
            Layout.preferredWidth: 20
            Layout.preferredHeight: 20
            mipmap: true
            Layout.alignment: Qt.AlignCenter
        }
        Text {
            text: item.label
            visible: !item.compact
            color: Theme.text
            Behavior on color { ColorAnimation { duration: 120 } }
            font.family: Theme.font
            font.pixelSize: Theme.sizeNav
            font.weight: Font.Medium
            horizontalAlignment: Text.AlignLeft
            Layout.fillWidth: true
        }
    }
    MouseArea {
        id: mouse
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: item.current ? Qt.ArrowCursor : Qt.PointingHandCursor
        onClicked: { item.keyboardFocus = false; item.clicked() }
    }
}
