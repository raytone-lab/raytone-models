import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import ".."

Dialog {
    id: settings
    objectName: "settingsDialog"
    required property var backend
    focus: true
    anchors.centerIn: parent
    width: Math.min(parent.width - 40, 440)
    modal: true
    padding: 20
    readonly property var info: settings.backend.updateInfo || ({})
    background: Rectangle { color: Theme.surface; radius: Theme.radiusCard; border.color: Theme.border }
    contentItem: ColumnLayout {
        Accessible.role: Accessible.Dialog
        Accessible.name: I18n.tr("Settings")
        spacing: 12
        Text {
            text: I18n.tr("Settings")
            color: Theme.text; font.family: Theme.font; font.pixelSize: 22; font.bold: true
        }
        RowLayout {
            Layout.fillWidth: true
            Text {
                Layout.fillWidth: true
                text: I18n.tr("Interface language"); color: Theme.text; font.family: Theme.font
            }
            RComboBox {
                objectName: "languageSelector"
                model: I18n.languages.map(option => option.label)
                currentIndex: I18n.languages.findIndex(option => option.code === I18n.language)
                Layout.preferredWidth: 144
                Accessible.name: I18n.tr("Interface language")
                onActivated: index => I18n.select(I18n.languages[index].code)
            }
        }
        Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Theme.border }
        RowLayout {
            Layout.fillWidth: true
            Text {
                Layout.fillWidth: true
                text: I18n.tr("Automatic updates"); color: Theme.text; font.family: Theme.font
            }
            Switch {
                objectName: "automaticUpdatesSwitch"
                checked: settings.backend.automaticUpdates
                enabled: !(settings.backend.updating && settings.backend.updateAction === "install")
                Accessible.name: I18n.tr("Automatic updates")
                onToggled: settings.backend.setAutomaticUpdates(checked)
                ActionHover {}
            }
        }
        RowLayout {
            Layout.fillWidth: true
            Text {
                Layout.fillWidth: true
                text: I18n.tr("Software update"); color: Theme.text; font.family: Theme.font
            }
            RButton {
                objectName: "checkUpdates"
                text: I18n.tr("Check for updates")
                enabled: !settings.backend.updating
                onClicked: settings.backend.checkUpdate()
            }
        }
        Text {
            objectName: "updateSummary"
            visible: text.length > 0
            Layout.fillWidth: true
            color: Theme.text; font.family: Theme.font; wrapMode: Text.Wrap; textFormat: Text.PlainText
            text: {
                const info = settings.info
                if (settings.backend.updating)
                    return settings.backend.updateAction === "install" ? I18n.tr("Installing…") : I18n.tr("Checking…")
                if (info.status === "available")
                    return I18n.tr("%1 → %2 · %3 MiB", info.current, info.version, (info.size / 1048576).toFixed(1))
                if (info.status === "installed") return I18n.tr("Installed %1", info.current)
                if (info.status === "current") return I18n.tr("Up to date · %1", info.current)
                if (info.status === "unpublished") return I18n.tr("Installed %1 · No matching release yet", info.current)
                return info.error || ""
            }
        }
        ScrollView {
            visible: settings.info.status === "available" && !!settings.info.notes
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(150, notes.implicitHeight)
            contentWidth: availableWidth
            Text {
                id: notes
                width: parent.width
                text: settings.info.notes || ""; textFormat: Text.PlainText
                color: Theme.muted; font.family: Theme.font; wrapMode: Text.Wrap
            }
        }
        RowLayout {
            Layout.alignment: Qt.AlignRight
            RButton { text: I18n.tr("Close"); onClicked: settings.close() }
            RButton {
                objectName: "installUpdate"
                visible: settings.info.status === "available"
                enabled: !settings.backend.updating
                variant: "primary"; text: I18n.tr("Install update")
                onClicked: settings.backend.installUpdate(settings.info.version)
            }
        }
    }
}
