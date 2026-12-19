import QtQuick
import QtQuick.Layouts
import ".."

GlassPanel {
    id: card
    default property alias content: column.data
    property alias spacing: column.spacing
    property int padding: 16
    property bool fillContentHeight: false
    property bool highlighted: false
    radius: Theme.radiusCard
    elevated: pointer.hovered || highlighted
    property HoverHandler pointer: HoverHandler { parent: card }
    implicitHeight: column.implicitHeight + 2 * padding
    ColumnLayout {
        id: column
        z: 1
        spacing: 8
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: card.fillContentHeight ? parent.bottom : undefined
        anchors.top: parent.top
        anchors.margins: card.padding
    }
}
