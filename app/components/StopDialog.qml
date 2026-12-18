import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import ".."

Popup {
    id: dialog
    property string modelName
    property string modelKey
    signal confirmed(string name, string key)
    function ask(name, key) {
        modelName = name
        modelKey = key
        open()
    }
    parent: Overlay.overlay
    anchors.centerIn: parent
    width: Math.min(400, parent.width - 32)
    padding: 22
    modal: true
    focus: true
    enter: ModalEnter {}
    Overlay.modal: GlassOverlay {}
    background: ModalSurface {}
    exit: Transition { NumberAnimation { property: "opacity"; to: 0; duration: 110 } }
    contentItem: ColumnLayout {
        spacing: 14
        DialogText { heading: true; font.pixelSize: Theme.sizeFeatured; text: I18n.tr("Stop %1?", dialog.modelName) }
        DialogText { text: I18n.tr("Active requests may be interrupted. Model files will stay on disk.") }
        RowLayout {
            Layout.alignment: Qt.AlignRight
            spacing: 10
            RButton { Layout.minimumWidth: 92; text: I18n.tr("Cancel"); onClicked: dialog.close() }
            ModelAction {
                stopping: true
                variant: "primary"
                text: I18n.tr("Stop")
                onClicked: { dialog.close(); dialog.confirmed(dialog.modelName, dialog.modelKey) }
            }
        }
    }
}
