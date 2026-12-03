import QtQuick
import QtQuick.Templates as T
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
    padding: 24
    onAboutToShow: backend.refreshInstalledVersion()

    component SettingLabel: Text {
        Layout.fillWidth: true
        color: Theme.text
        font.family: Theme.font
        font.pixelSize: Theme.sizeBody
    }
    readonly property var info: settings.backend.updateInfo || ({})
    background: Rectangle { color: Theme.surface; radius: Theme.radiusCard; border.color: Theme.border }
    contentItem: ColumnLayout {
        Accessible.role: Accessible.Dialog
        Accessible.name: I18n.tr("Settings")
        spacing: 10
        ColumnLayout {
            spacing: 4
            Text {
                text: I18n.tr("Settings")
                color: Theme.text; font.family: Theme.font; font.pixelSize: Theme.sizeFeatured; font.bold: true
            }
            RowLayout {
                spacing: 8
                Text {
                    text: I18n.tr("Current version")
                    color: Theme.muted; font.family: Theme.font; font.pixelSize: Theme.sizeControl
                }
                Text {
                    objectName: "installedVersion"
                    text: settings.backend.installedVersion || I18n.tr("Unavailable")
                    color: Theme.text; font.family: Theme.mono; font.pixelSize: Theme.sizeControl
                }
            }
        }
        Rectangle {
            Layout.fillWidth: true; Layout.topMargin: 4; Layout.bottomMargin: 4
            implicitHeight: 1; color: Theme.border
        }
        RowLayout {
            Layout.fillWidth: true
            SettingLabel { text: I18n.tr("Interface language") }
            RComboBox {
                objectName: "languageSelector"
                model: I18n.languages.map(option => option.label)
                currentIndex: I18n.languages.findIndex(option => option.code === I18n.language)
                Layout.preferredWidth: 144
                Accessible.name: I18n.tr("Interface language")
                onActivated: index => I18n.select(I18n.languages[index].code)
            }
        }
        T.Switch {
            id: automaticSwitch
            objectName: "automaticUpdatesSwitch"
            Layout.fillWidth: true
            implicitHeight: 36
            rightPadding: 50
            text: I18n.tr("Automatic updates")
            checked: settings.backend.automaticUpdates
            enabled: !(settings.backend.updating && settings.backend.updateAction === "install")
            opacity: enabled ? 1 : 0.6
            focusPolicy: Qt.StrongFocus
            Accessible.name: text
            onToggled: settings.backend.setAutomaticUpdates(checked)
            ActionHover {}
            contentItem: Text {
                text: automaticSwitch.text
                color: Theme.text; font.family: Theme.font; font.pixelSize: Theme.sizeBody
                verticalAlignment: Text.AlignVCenter
            }
            indicator: Rectangle {
                x: automaticSwitch.width - width
                y: (automaticSwitch.height - height) / 2
                implicitWidth: 38; implicitHeight: 22
                radius: height / 2
                color: automaticSwitch.checked ? Theme.accent : Theme.raised
                border.color: automaticSwitch.checked ? Theme.accent : Theme.border
                Rectangle {
                    width: 14; height: 14; radius: width / 2
                    x: 4 + automaticSwitch.visualPosition * (parent.width - width - 8)
                    anchors.verticalCenter: parent.verticalCenter
                    color: automaticSwitch.checked ? Theme.accentText : Theme.muted
                }
                Rectangle {
                    anchors.fill: parent; anchors.margins: -3
                    radius: height / 2; color: "transparent"
                    border.color: Theme.focus
                    visible: automaticSwitch.visualFocus
                }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            SettingLabel { text: I18n.tr("Software update") }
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
                    return I18n.tr("Available: %1 · %2 MiB", info.version, (info.size / 1048576).toFixed(1))
                if (info.status === "installed") return I18n.tr("Installed %1", info.current)
                if (info.status === "current") return I18n.tr("Up to date")
                if (info.status === "unpublished") return I18n.tr("No matching release yet")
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
