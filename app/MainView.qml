import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "."
import "components"
import "pages"

// The window's content: the navigation rail and the current page.
Rectangle {
    id: view
    property var backend
    property int current: 0
    color: Theme.background
    // Keep the same control positions in every language. Text items shape their own content.
    LayoutMirroring.enabled: false
    LayoutMirroring.childrenInherit: true
    readonly property var pages: [
        { label: I18n.tr("Recipes"), icon: "recipes" }, { label: I18n.tr("Local models"), icon: "models" }, { label: I18n.tr("Discover"), icon: "discover" },
        { label: I18n.tr("Running"), icon: "running" }, { label: I18n.tr("Chat"), icon: "chat" }, { label: I18n.tr("Video"), icon: "video" },
        { label: I18n.tr("Agents"), icon: "agents" }, { label: I18n.tr("Engines"), icon: "engines" }]

    component PageScroll: Flickable {
        contentWidth: width
        contentHeight: contentItem.childrenRect.height
        flickableDirection: Flickable.VerticalFlick
        boundsBehavior: Flickable.StopAtBounds
        clip: true
    }

    RowLayout {
        anchors.fill: parent
        spacing: 0
        Rectangle {
            Layout.preferredWidth: 196
            Layout.fillHeight: true
            color: Theme.rail
            Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: Theme.border; opacity: 0.6 }
            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 14
                anchors.topMargin: 24
                spacing: 7
                Item {
                    Layout.preferredWidth: 156
                    Layout.preferredHeight: 46
                    Layout.leftMargin: 2
                    Image {
                        anchors.centerIn: parent
                        width: 140
                        height: 34
                        source: Theme.dark ? Theme.logoOnDark : Theme.logoOnLight
                        sourceSize.width: Math.ceil(width * Screen.devicePixelRatio)
                        fillMode: Image.PreserveAspectFit
                        Accessible.name: "Raytone"
                    }
                }
                Text { text: I18n.tr("AI LAB / MODELS"); color: Theme.muted; font.family: Theme.font; font.pixelSize: Theme.sizeDense; font.letterSpacing: I18n.rightToLeft ? 0 : 2.6; Layout.leftMargin: 12; Layout.bottomMargin: 22; Layout.topMargin: 4 }
                PageScroll {
                    id: navScroll
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Column {
                        width: navScroll.width
                        spacing: 7
                        Repeater {
                            model: view.pages
                            delegate: NavItem {
                                required property var modelData
                                required property int index
                                width: navScroll.width
                                label: modelData.label
                                current: view.current === index
                                icon: Qt.resolvedUrl("icons/" + modelData.icon + "-" + (current ? "active" : (Theme.dark ? "dark" : "light")) + ".svg")
                                onClicked: view.current = index
                            }
                        }
                    }
                }
                Rectangle { Layout.fillWidth: true; height: 1; color: Theme.border; opacity: 0.6 }
                RowLayout {
                    Layout.fillWidth: true
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 2
                        Text {
                            text: I18n.tr("LOCAL WORKSPACE")
                            color: Theme.muted; font.family: Theme.font; font.pixelSize: Theme.sizeDense
                            font.letterSpacing: I18n.rightToLeft ? 0 : 1.2
                        }
                        Text {
                            Layout.fillWidth: true
                            text: view.backend.stats ? I18n.tr("%1 GiB unified memory", Math.round(view.backend.stats.memory.total / 1073741824))
                                                     : I18n.tr("Unified memory")
                            color: Theme.muted; font.family: Theme.font; font.pixelSize: Theme.sizeCaption
                            wrapMode: Text.Wrap
                        }
                    }
                    ToolButton {
                        id: settingsButton
                        objectName: "settingsButton"
                        text: I18n.tr("Settings")
                        display: AbstractButton.IconOnly
                        icon.source: "icons/settings.svg"
                        icon.width: 20; icon.height: 20
                        icon.color: hovered || visualFocus ? Theme.text : Theme.muted
                        Layout.preferredWidth: 40; Layout.preferredHeight: 40
                        Accessible.name: text
                        hoverEnabled: true
                        ToolTip.text: text
                        ToolTip.delay: 500
                        ToolTip.visible: hovered || visualFocus
                        background: Rectangle {
                            radius: Theme.radiusOption
                            color: settingsButton.hovered || settingsButton.down ? Theme.raised : "transparent"
                            border.width: settingsButton.visualFocus ? 2 : 0
                            border.color: Theme.focus
                        }
                        ActionHover {}
                        onClicked: settings.open()
                    }
                }
            }
        }
        StackLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.margins: 28
            Layout.topMargin: 26
            currentIndex: view.current
            RecipesPage { backend: view.backend }
            ModelsPage { backend: view.backend }
            DiscoverPage { backend: view.backend }
            PageScroll {
                id: runningScroll
                ScrollBar.vertical: RScrollBar {}
                RunningPage {
                    backend: view.backend
                    width: runningScroll.width
                    height: Math.max(implicitHeight, runningScroll.height)
                }
            }
            ChatPage { backend: view.backend }
            PageScroll {
                id: videoScroll
                ScrollBar.vertical: RScrollBar {}
                VideoPage {
                    backend: view.backend
                    width: videoScroll.width
                    height: Math.max(implicitHeight, videoScroll.height)
                }
            }
            AgentsPage { backend: view.backend }
            PageScroll {
                id: enginesScroll
                ScrollBar.vertical: RScrollBar {}
                EnginesPage {
                    backend: view.backend
                    width: enginesScroll.width
                    height: Math.max(implicitHeight, enginesScroll.height)
                }
            }
        }
    }

    SettingsDialog {
        id: settings
        backend: view.backend
        onClosed: settingsButton.forceActiveFocus()
    }

    Toast {
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.margins: 20
        message: I18n.tr(...view.backend.notice)
        onDismissed: view.backend.notice = []
    }
}
