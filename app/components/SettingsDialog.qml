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
        horizontalAlignment: Text.AlignLeft
        wrapMode: Text.Wrap
    }
    component SettingsGroup: Pane {
        Layout.fillWidth: true
        horizontalPadding: 14
        verticalPadding: 4
        background: Rectangle {
            color: Theme.raised
            radius: Theme.radiusCallout
        }
    }
    readonly property var info: settings.backend.updateInfo || ({})
    background: Rectangle { color: Theme.surface; radius: Theme.radiusCard; border.color: Theme.border }
    contentItem: ColumnLayout {
        Accessible.role: Accessible.Dialog
        Accessible.name: I18n.tr("Settings")
        spacing: 14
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
        SettingsGroup {
            verticalPadding: 7
            contentItem: RowLayout {
                spacing: 12
                SettingLabel { text: I18n.tr("Interface language") }
                RComboBox {
                    objectName: "languageSelector"
                    readonly property var choices: I18n.languages.filter(option => option.code === "en" || option.code === "zh-CN")
                    model: choices.map(option => option.label)
                    currentIndex: choices.findIndex(option => option.code === I18n.language)
                    // Keep the active language visible even if it isn't offered in the menu.
                    displayText: I18n.languages.find(option => option.code === I18n.language).label
                    Layout.preferredWidth: 128
                    Layout.preferredHeight: 30
                    Accessible.name: I18n.tr("Interface language")
                    onActivated: index => I18n.select(choices[index].code)
                }
            }
        }
        SettingsGroup {
            contentItem: ColumnLayout {
                spacing: 0
                T.Switch {
                    id: automaticSwitch
                    objectName: "automaticUpdatesSwitch"
                    Layout.fillWidth: true
                    implicitHeight: 44
                    rightPadding: indicator.implicitWidth + 10
                    text: I18n.tr("Automatic updates")
                    checked: settings.backend.automaticUpdates
                    enabled: !(settings.backend.updating && settings.backend.updateAction === "install")
                    focusPolicy: Qt.StrongFocus
                    Accessible.name: text
                    onToggled: settings.backend.setAutomaticUpdates(checked)
                    ActionHover {}
                    contentItem: SettingLabel {
                        text: automaticSwitch.text
                        color: automaticSwitch.enabled ? Theme.text : Theme.muted
                        verticalAlignment: Text.AlignVCenter
                    }
                    indicator: RSwitchTrack {
                        x: automaticSwitch.width - width
                        y: (automaticSwitch.height - height) / 2
                        checked: automaticSwitch.checked
                        focused: automaticSwitch.visualFocus
                        position: automaticSwitch.visualPosition
                    }
                }
                Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Theme.border; opacity: 0.55 }
                RowLayout {
                    Layout.fillWidth: true
                    Layout.minimumHeight: 44
                    spacing: 12
                    SettingLabel { text: I18n.tr("Software update") }
                    RButton {
                        objectName: "checkUpdates"
                        dense: true
                        text: I18n.tr("Check for updates")
                        enabled: !settings.backend.updating
                        onClicked: settings.backend.checkUpdate()
                    }
                }
                SettingLabel {
                    objectName: "updateSummary"
                    visible: text.length > 0
                    Layout.bottomMargin: 8
                    color: settings.info.error && !settings.backend.updating ? Theme.errorText : Theme.muted
                    textFormat: Text.PlainText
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
                    Layout.preferredHeight: Math.min(120, notes.implicitHeight)
                    Layout.bottomMargin: 8
                    contentWidth: availableWidth
                    Text {
                        id: notes
                        width: parent.width
                        text: settings.info.notes || ""; textFormat: Text.PlainText
                        color: Theme.muted; font.family: Theme.font; font.pixelSize: Theme.sizeControl
                        wrapMode: Text.Wrap
                    }
                }
                RButton {
                    objectName: "installUpdate"
                    Layout.alignment: Qt.AlignRight
                    Layout.bottomMargin: 6
                    dense: true
                    visible: settings.info.status === "available"
                    enabled: !settings.backend.updating
                    variant: "primary"; text: I18n.tr("Install update")
                    onClicked: settings.backend.installUpdate(settings.info.version)
                }
            }
        }
        RButton {
            Layout.alignment: Qt.AlignRight
            dense: true
            text: I18n.tr("Close")
            onClicked: settings.close()
        }
    }
}
