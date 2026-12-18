import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import ".."

Popup {
    id: history
    required property var archive
    required property string activeKey
    property bool shared: false
    property string confirmKey: ""
    signal resume(string key, bool video)
    signal discard(string key)
    parent: Overlay.overlay
    anchors.centerIn: parent
    width: Math.min(540, parent.width - 40)
    padding: 20
    modal: true
    focus: true
    background: ModalSurface {}
    Overlay.modal: GlassOverlay {}
    enter: ModalEnter {}
    onClosed: { confirmKey = ""; search.clear() }
    contentItem: ColumnLayout {
        spacing: 12
        RowLayout {
            Text { Layout.fillWidth: true; text: I18n.tr("Chat history"); color: Theme.text; font.family: Theme.font; font.pixelSize: 17; font.weight: Font.DemiBold }
            RButton { text: I18n.tr("Close"); dense: true; variant: "plain"; onClicked: history.close() }
        }
        TextField {
            id: search
            Layout.fillWidth: true
            implicitHeight: 36
            leftPadding: 12
            rightPadding: 12
            color: Theme.text
            font.family: Theme.font
            font.pixelSize: Theme.sizeBody
            placeholderText: I18n.tr("Search")
            placeholderTextColor: Theme.muted
            background: Rectangle { color: Theme.glassTrack; radius: 8; border.color: search.activeFocus ? Theme.hoverBorder : "transparent" }
            onTextChanged: history.confirmKey = ""
        }
        ListView {
            id: records
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(history.parent.height * 0.5, Math.max(96, Math.min(336, count * 66)))
            spacing: 6
            clip: true
            model: history.archive.entries.filter(entry => entry.title.toLowerCase().includes(search.text.trim().toLowerCase()))
            ScrollBar.vertical: RScrollBar {}
            Text {
                anchors.centerIn: parent
                visible: !records.count
                text: search.text ? I18n.tr("No matches") : I18n.tr("No conversations yet")
                font.family: Theme.font; color: Theme.muted
            }
            delegate: Rectangle {
                id: row
                required property var modelData
                readonly property bool confirming: history.confirmKey === modelData.id
                width: records.width - 10
                height: 60
                radius: 10
                color: row.modelData.id === history.activeKey ? Theme.selected : openRow.hovered ? Theme.glassTrack : "transparent"
                Behavior on color { ColorAnimation { duration: 150 } }
                RowLayout {
                    anchors.fill: parent
                    anchors.margins: 8
                    spacing: 6
                    RButton {
                        id: openRow
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        Layout.preferredWidth: 1
                        leftPadding: 5
                        Accessible.name: row.modelData.title
                        background: Rectangle { color: "transparent"; radius: 6; border.color: openRow.visualFocus ? Theme.focus : "transparent" }
                        contentItem: Column {
                            spacing: 3
                            Text {
                                width: parent.width; elide: Text.ElideRight; textFormat: Text.PlainText
                                text: row.modelData.title; color: Theme.text; font.family: Theme.font; font.pixelSize: Theme.sizeBody; font.weight: Font.DemiBold
                            }
                            Text {
                                width: parent.width; elide: Text.ElideRight
                                text: (row.modelData.video ? I18n.tr("Video") : I18n.tr("Text")) + (row.modelData.draft ? "   ·   " + I18n.tr("Draft") : "") + "   ·   " + Qt.formatDateTime(new Date(row.modelData.modified), "yyyy-MM-dd  HH:mm")
                                color: Theme.muted; font.family: Theme.font; font.pixelSize: Theme.sizeCaption
                            }
                        }
                        onClicked: history.resume(row.modelData.id, !!row.modelData.video)
                    }
                    RButton { visible: row.confirming; dense: true; text: I18n.tr("Cancel"); onClicked: history.confirmKey = "" }
                    RButton {
                        dense: true
                        text: row.confirming ? I18n.tr("Confirm deletion") : I18n.tr("Delete")
                        variant: row.confirming ? "danger" : "plain"
                        onClicked: {
                            if (row.confirming) history.discard(row.modelData.id)
                            else history.confirmKey = row.modelData.id
                        }
                    }
                }
            }
        }
        Text {
            Layout.fillWidth: true; wrapMode: Text.Wrap
            text: history.shared ? I18n.tr("Shared history. Drafts stay on this device until closed.") : history.archive.failed ? I18n.tr("Cannot access local history") : I18n.tr("Saved locally. Deleting a chat keeps video files.")
            color: history.archive.failed ? Theme.errorText : Theme.muted; font.family: Theme.font; font.pixelSize: Theme.sizeCaption
        }
    }
}
