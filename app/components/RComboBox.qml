import QtQuick
import QtQuick.Controls
import ".."

ComboBox {
    id: box
    property bool openAbove: false
    implicitHeight: 32
    hoverEnabled: true
    padding: 0
    font.family: Theme.font
    font.pixelSize: Theme.sizeControl
    ActionHover {}
    contentItem: Text {
        leftPadding: 16
        rightPadding: 30
        text: box.displayText
        color: box.enabled ? Theme.text : Theme.muted
        font: box.font
        horizontalAlignment: Text.AlignLeft
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
    }
    indicator: Image {
        x: box.width - width - 14
        y: (box.height - height) / 2
        source: "../icons/chevron.svg"
        sourceSize: Qt.size(14, 14)
        rotation: box.popup.visible !== box.openAbove ? 180 : 0
        Behavior on rotation { NumberAnimation { duration: 160; easing.type: Easing.OutCubic } }
    }
    background: Rectangle {
        radius: Theme.radiusOption
        Behavior on color { ColorAnimation { duration: 140 } }
        color: box.hovered ? Theme.glassRaised : Theme.glass
        border.color: box.visualFocus ? Theme.focus : box.popup.visible || box.hovered ? Theme.hoverBorder : Theme.border
        Behavior on border.color { ColorAnimation { duration: 130 } }
        border.width: box.visualFocus ? 2 : 1
    }
    delegate: ItemDelegate {
        required property var modelData
        required property int index
        horizontalPadding: 10
        RTip { visible: parent.hovered && parent.contentItem.truncated; text: parent.modelData }
        ActionHover {}
        width: ListView.view ? ListView.view.width : box.width
        contentItem: Text {
            text: modelData
            color: Theme.text
            font: box.font
            rightPadding: 22
            horizontalAlignment: Text.AlignLeft
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
            Text {
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                text: "✓"
                color: Theme.text
                opacity: index === box.currentIndex ? 1 : 0
                Behavior on opacity { NumberAnimation { duration: Theme.pressDuration } }
            }
        }
        implicitHeight: 34
        background: Rectangle {
            color: highlighted ? Theme.raised : index === box.currentIndex ? Theme.selected : Theme.surface
            radius: Theme.radiusOption
            Behavior on color { ColorAnimation { duration: 100 } }
        }
        highlighted: box.highlightedIndex === index
    }
    popup: Popup {
        transformOrigin: box.openAbove ? Item.Bottom : Item.Top
        enter: Reveal {}
        exit: Transition { NumberAnimation { property: "opacity"; to: 0; duration: 100 } }
        margins: 10
        y: box.openAbove ? -height - 8 : box.height + 8
        width: box.width
        padding: 6
        contentItem: ListView {
            spacing: 4
            implicitHeight: Math.min(contentHeight, 262)
            currentIndex: box.highlightedIndex
            ScrollBar.vertical: RScrollBar {}
            model: box.popup.visible ? box.delegateModel : null
            clip: true
        }
        background: Rectangle { radius: Theme.radiusCallout; color: Theme.surface; border.color: Theme.border }
    }
}
