import QtQuick
import QtQuick.Layouts
import ".."

Card {
    id: panel
    required property var backend
    required property string heading
    readonly property var current: backend.instances.find(instance => instance.current && instance.ready)
    Layout.fillWidth: true
    spacing: 12
    RowLayout {
        Layout.fillWidth: true
        Image { source: Theme.icon("running"); sourceSize: Qt.size(20, 20) }
        Text { Layout.fillWidth: true; text: panel.heading; color: Theme.text; font.family: Theme.font; font.pixelSize: Theme.sizeBody; font.weight: Font.DemiBold; wrapMode: Text.Wrap }
        Pill {
            text: panel.current?.served_name || I18n.tr("no model running yet")
            kind: panel.current ? "assigned" : "neutral"
            Layout.maximumWidth: panel.width * 0.4
            HoverHandler { id: modelHover }
            RTip { visible: modelHover.hovered; text: I18n.tr("model \"local\" is always the current model") + " · " + parent.text }
        }
    }
    component Field: Rectangle {
        id: field
        required property string label
        required property string value
        Layout.fillWidth: true
        implicitHeight: 48
        radius: Theme.radiusOption
        color: Theme.insetSurface
        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: 14
            anchors.rightMargin: 8
            spacing: 12
            Text { text: field.label; color: Theme.insetText; font.family: Theme.font; font.pixelSize: Theme.sizeCaption }
            Text { Layout.fillWidth: true; text: field.value; color: Theme.text; font.family: Theme.mono; font.pixelSize: Theme.sizeControl; elide: Text.ElideMiddle }
            CopyButton {
                objectName: "copy-" + field.value
                backend: panel.backend
                value: field.value
                label: field.label
            }
        }
    }
    GridLayout {
        Layout.fillWidth: true
        columns: panel.width >= 820 ? 2 : 1
        columnSpacing: 12
        rowSpacing: 8
        Field { label: I18n.tr("API address"); value: "http://127.0.0.1:8090/v1"; Layout.preferredWidth: 3 }
        Field { label: I18n.tr("Model alias"); value: "local"; Layout.preferredWidth: 2 }
    }
}
