import QtQuick
import QtQuick.Templates as T
import QtQuick.Controls
import QtQuick.Layouts
import Quickshell.Io
import ".."

Dialog {
    id: settings
    objectName: "settingsDialog"
    required property var backend
    focus: true
    anchors.centerIn: parent
    width: Math.min(parent.width - 40, 470)
    modal: true
    enter: ModalEnter {}
    exit: Transition { NumberAnimation { property: "opacity"; to: 0; duration: 100 } }
    Overlay.modal: GlassOverlay {}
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
    component SettingIcon: Image {
        required property string symbol
        source: Theme.icon(symbol)
        sourceSize: Qt.size(48, 48)
        Layout.preferredWidth: 21
        Layout.preferredHeight: 21
        mipmap: true
    }
    component SettingsGroup: Pane {
        Layout.fillWidth: true
        horizontalPadding: 14
        verticalPadding: 4
        background: Rectangle {
            color: Theme.dark ? Theme.background : Theme.surface
            border.color: Theme.panelBorder
            radius: Theme.radiusCallout
        }
    }
    readonly property var info: settings.backend.updateInfo || ({})
    readonly property bool installing: backend.updating && backend.updateAction === "install"
    property int downloadPercent: -1
    readonly property bool downloading: installing && downloadPercent >= 0 && downloadPercent < 100
    onInstallingChanged: downloadPercent = -1
    FileView {
        id: progressFile
        path: settings.installing ? "/run/raytone-models-update.progress" : ""
        printErrors: false
        onLoaded: {
            const value = text().trim()
            if (settings.installing && /^([0-9]{1,2}|100)$/.test(value))
                settings.downloadPercent = Number(value)
        }
    }
    Timer {
        interval: 500
        running: settings.visible && settings.installing && settings.downloadPercent < 100
        repeat: true
        onTriggered: progressFile.reload()
    }
    background: ModalSurface {}
    contentItem: ColumnLayout {
        Accessible.role: Accessible.Dialog
        Accessible.name: I18n.tr("Settings")
        spacing: 16
        ColumnLayout {
            spacing: 7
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
            contentItem: ColumnLayout {
                spacing: 0
                RowLayout {
                    Layout.minimumHeight: 52
                    spacing: 12
                    SettingIcon { symbol: "appearance" }
                    SettingLabel { text: I18n.tr("Appearance") }
                    RComboBox {
                        readonly property var modes: ["light", "dark", "system"]
                        model: [I18n.tr("Light"), I18n.tr("Dark"), I18n.tr("System")]
                        currentIndex: modes.indexOf(Theme.preferences.appearance)
                        onActivated: index => Theme.preferences.appearance = modes[index]
                        Layout.preferredWidth: 128
                        Layout.preferredHeight: 30
                        Accessible.name: I18n.tr("Appearance")
                    }
                }
                Rectangle { Layout.fillWidth: true; Layout.leftMargin: 36; implicitHeight: 1; color: Theme.border }
                RowLayout {
                    Layout.minimumHeight: 52
                    spacing: 12
                    SettingIcon { symbol: "language" }
                    SettingLabel { text: I18n.tr("Interface language") }
                    RComboBox {
                        objectName: "languageSelector"
                        model: I18n.languages.map(option => option.label)
                        currentIndex: I18n.languages.findIndex(option => option.code === I18n.language)
                        Layout.preferredWidth: 128
                        Layout.preferredHeight: 30
                        Accessible.name: I18n.tr("Interface language")
                        onActivated: index => I18n.select(I18n.languages[index].code)
                    }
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
                    implicitHeight: 52
                    rightPadding: indicator.implicitWidth + 10
                    text: I18n.tr("Automatic updates")
                    checked: settings.backend.automaticUpdates
                    enabled: !(settings.backend.updating && settings.backend.updateAction === "install")
                    focusPolicy: Qt.StrongFocus
                    Accessible.name: text
                    onToggled: settings.backend.setAutomaticUpdates(checked)
                    ActionHover {}
                    contentItem: RowLayout {
                        spacing: 12
                        SettingIcon { symbol: "lightning" }
                        SettingLabel {
                            text: automaticSwitch.text
                            color: automaticSwitch.enabled ? Theme.text : Theme.muted
                        }
                    }
                    indicator: RSwitchTrack {
                        x: automaticSwitch.width - width
                        y: (automaticSwitch.height - height) / 2
                        checked: automaticSwitch.checked
                        focused: automaticSwitch.visualFocus
                        position: automaticSwitch.visualPosition
                        Behavior on position { enabled: !automaticSwitch.pressed; SpringAnimation { spring: 4.5; damping: 0.36; epsilon: 0.002 } }
                    }
                }
                Rectangle { Layout.fillWidth: true; Layout.leftMargin: 36; implicitHeight: 1; color: Theme.border }
                RowLayout {
                    Layout.fillWidth: true
                    Layout.minimumHeight: 52
                    spacing: 12
                    SettingIcon { symbol: "engines" }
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
                    Layout.leftMargin: 36
                    lineHeight: 1.3
                    font.pixelSize: Theme.sizeControl
                    visible: text.length > 0
                    Layout.bottomMargin: 8
                    color: settings.info.error && !settings.backend.updating ? Theme.errorText : Theme.muted
                    textFormat: Text.PlainText
                    text: {
                        const info = settings.info
                        if (settings.downloading)
                            return I18n.tr("Downloading %1", settings.downloadPercent + "%")
                        if (settings.backend.updating)
                            return settings.installing ? I18n.tr("Installing…") : I18n.tr("Checking…")
                        if (info.status === "available")
                            return I18n.tr("Available: %1 · %2 MiB", info.version, (info.size / 1048576).toFixed(1))
                        if (info.status === "installed") return I18n.tr("Installed %1", info.current)
                        if (info.status === "current") return I18n.tr("Up to date")
                        if (info.status === "unpublished") return I18n.tr("No matching release yet")
                        return info.error ? I18n.tr(info.error) : ""
                    }
                }
                ProgressLine {
                    Layout.leftMargin: 36
                    Layout.fillWidth: true
                    Layout.bottomMargin: 10
                    visible: settings.downloading
                    value: settings.downloadPercent / 100
                }
                ScrollView {
                    ScrollBar.vertical: RScrollBar {}
                    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
                    visible: !settings.installing && settings.info.status === "available" && !!settings.info.notes
                    Layout.leftMargin: 36
                    Layout.fillWidth: true
                    Layout.preferredHeight: Math.min(120, notes.implicitHeight)
                    Layout.bottomMargin: 8
                    contentWidth: availableWidth
                    Text {
                        id: notes
                        lineHeight: 1.35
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
                    visible: !settings.installing && settings.info.status === "available"
                    enabled: !settings.backend.updating
                    variant: "primary"; text: I18n.tr("Install update")
                    onClicked: settings.backend.installUpdate(settings.info.version)
                }
            }
        }
        RButton {
            Layout.alignment: Qt.AlignRight
            Layout.minimumWidth: 88
            text: I18n.tr("Close")
            onClicked: settings.close()
        }
    }
}
