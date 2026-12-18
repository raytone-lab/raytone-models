import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import ".."
import "../components"
import "../logic.js" as Logic

ColumnLayout {
    id: page
    property var backend
    // A web-only entry (Raytone Codesphere) has no adapter, so it is not "connectable" -- but it
    // belongs in this grid, first and with its one button, not under "Supported later", which is
    // where an agent still waiting for an adapter goes.
    readonly property var connectable: page.backend.agents.filter(function (a) { return a.connectable || a.web_only })
    readonly property var later: page.backend.agents.filter(function (a) { return a.supported && !a.connectable && !a.web_only })
    readonly property var unsupported: page.backend.agents.filter(function (a) { return !a.supported })
    readonly property var chatModels: Logic.chatModels(page.backend.instances)
    readonly property var current: chatModels.filter(function (i) { return i.current === true })[0] || null
    // Page width excludes the rail and window margins.
    readonly property bool compact: width < 1040
    spacing: 14

    component AgentButton: RButton {
        leftPadding: page.compact ? 10 : 16
        rightPadding: leftPadding
        Layout.preferredWidth: page.compact ? Math.ceil(contentItem.implicitWidth) + leftPadding + rightPadding : implicitWidth
        Layout.minimumWidth: Layout.preferredWidth
    }

    PageHeader {
        title: I18n.tr("Agents")
        subtitle: I18n.tr("Connect once: every agent uses whichever model runs. Revert puts their settings back exactly.")
        Pill { text: I18n.plural(page.backend.agents.length, "%1 coding agent", "%1 coding agents"); kind: "neutral" }
    }

    Card {
        Layout.fillWidth: true
        padding: 16
        Text { text: I18n.tr("One local endpoint for every agent"); color: Theme.text; font.family: Theme.font; font.pixelSize: Theme.sizeNav; font.weight: Font.Bold }
        Text {
            text: I18n.tr("%1 · model local → %2", "http://127.0.0.1:8090/v1",
                          page.current ? page.current.served_name : I18n.tr("no model running yet"))
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            color: Theme.muted; font.family: Theme.mono; font.pixelSize: Theme.sizeControl
        }
    }

    Flickable {
        id: agentsScroll
        Layout.fillWidth: true
        Layout.fillHeight: true
        contentWidth: width
        contentHeight: agentsCol.implicitHeight
        flickableDirection: Flickable.VerticalFlick
        boundsBehavior: Flickable.StopAtBounds
        clip: true
        ScrollBar.vertical: RScrollBar {}
        ColumnLayout {
            id: agentsCol
            width: agentsScroll.width
            spacing: 12
            GridLayout {
                uniformCellWidths: true
                columns: 2
                columnSpacing: 14
                rowSpacing: 14
                Layout.fillWidth: true
                Repeater {
                    model: page.connectable
                    delegate: Card {
                        id: a
                        required property var modelData
                        readonly property var command: Logic.launchArgs(modelData.id)
                        readonly property string displayName: modelData.id === "codesphere" ? I18n.tr("Raytone AI") : modelData.name
                        readonly property bool workspaceOnly: modelData.web_only === true
                        readonly property bool workspace: modelData.id === "codesphere"
                        readonly property bool starting: workspace && page.backend.workspaceStarting
                        // === true, like every other bool read off a row in this app: a row the CLI
                        // has no adapter to ask used to omit this key, which reaches QML as
                        // undefined, fails to assign to bool, and leaves a button at its default --
                        // visible. The CLI now always sends it, but the app resolves the CLI through
                        // PATH, so a checkout's QML can still meet an older installed CLI. Reading
                        // it once here makes the destructive button fail closed instead.
                        readonly property bool connected: modelData.connected === true
                        readonly property bool canOpen: modelData.web === true || command !== null
                        Layout.fillWidth: true
                        Layout.preferredWidth: 1
                        Layout.fillHeight: true
                        fillContentHeight: true
                        padding: page.compact ? 12 : 16
                        RowLayout {
                            spacing: page.compact ? 4 : 5
                            Layout.fillWidth: true
                            ColumnLayout {
                                spacing: 6
                                Layout.fillWidth: true
                                Text {
                                    maximumLineCount: 2; elide: Text.ElideRight
                                    text: a.displayName; color: Theme.text; font.family: Theme.font
                                    font.pixelSize: Theme.sizeCard; font.weight: Font.Bold
                                    Layout.fillWidth: true; wrapMode: Text.Wrap; horizontalAlignment: Text.AlignLeft
                                }
                                // Nothing of a web-only entry is configured here, so "Connected"
                                // would be a claim about a state that does not exist: say what it is.
                                Pill {
                                    visible: !a.workspaceOnly
                                    text: a.connected ? I18n.tr("Connected") : I18n.tr("Not connected")
                                    kind: a.connected ? "ready" : "neutral"
                                }
                                Text {
                                    visible: a.workspaceOnly
                                    text: a.starting ? I18n.tr("Starting local services…")
                                          : a.workspace ? I18n.tr("This machine's workspace") : I18n.tr(a.modelData.note || "")
                                    color: Theme.muted; font.family: Theme.font; font.pixelSize: Theme.sizeCaption
                                    wrapMode: Text.Wrap
                                    Layout.fillWidth: true
                                }
                            }
                            AgentButton {
                                visible: a.connected && !a.workspaceOnly
                                text: I18n.tr("Revert")
                                enabled: page.backend.busy === ""
                                onClicked: page.backend.act("agent:" + a.modelData.id, ["agent", "revert", a.modelData.id, "--json"], "%1 settings restored", a.modelData.name)
                            }
                            AgentButton {
                                visible: a.workspaceOnly || (a.connected ? a.canOpen : a.modelData.connectable === true)
                                variant: a.connected ? "secondary" : "primary"
                                objectName: a.workspace ? "openWorkspace" : ""
                                text: a.starting ? I18n.tr("Starting…")
                                      : a.workspace ? (page.backend.workspaceFailed ? I18n.tr("Retry") : I18n.tr("Open"))
                                      : !a.connected && page.backend.busy === "agent:" + a.modelData.id
                                        ? I18n.tr("Connecting…") : I18n.tr("Connect")
                                Accessible.name: a.workspace ? text + " " + a.displayName : I18n.tr("Connect to %1", a.displayName)
                                enabled: !a.starting && page.backend.busy === ""
                                onClicked: {
                                    if (a.workspaceOnly || (a.connected && a.modelData.web === true))
                                        page.backend.launchWeb(a.modelData.id)
                                    else if (a.connected)
                                        page.backend.launchAgent(a.command)
                                    else
                                        page.backend.act("agent:" + a.modelData.id, ["agent", "connect", a.modelData.id, "--json"],
                                                         "%1 connected", a.displayName)
                                }
                            }
                        }
                    }
                }
            }
            Text { text: I18n.tr("Supported later"); color: Theme.text; font.family: Theme.font; font.pixelSize: Theme.sizeNav; font.weight: Font.Bold; topPadding: 6 }
            GridLayout {
                columns: 3
                columnSpacing: 12
                rowSpacing: 12
                Layout.fillWidth: true
                Repeater {
                    model: page.later
                    delegate: Card {
                        required property var modelData
                        Layout.fillWidth: true
                        Layout.preferredWidth: 1
                        padding: 14
                        Text { text: modelData.name; color: Theme.text; font.family: Theme.font; font.pixelSize: Theme.sizeNav; font.weight: Font.Bold }
                        Text { text: I18n.tr(modelData.note || "Connection support planned"); color: Theme.muted; font.family: Theme.font; font.pixelSize: Theme.sizeCaption; wrapMode: Text.Wrap; Layout.fillWidth: true }
                    }
                }
            }
            Text { text: I18n.tr("Unavailable"); color: Theme.text; font.family: Theme.font; font.pixelSize: Theme.sizeNav; font.weight: Font.Bold; topPadding: 6 }
            GridLayout {
                columns: 3
                columnSpacing: 12
                rowSpacing: 12
                Layout.fillWidth: true
                Repeater {
                    model: page.unsupported
                    delegate: Card {
                        required property var modelData
                        Layout.fillWidth: true
                        Layout.preferredWidth: 1
                        padding: 14
                        color: Theme.raised
                        Text { text: modelData.name; color: Theme.text; font.family: Theme.font; font.pixelSize: Theme.sizeNav; font.weight: Font.Bold }
                        Text { text: I18n.tr(modelData.reason || ""); color: Theme.muted; font.family: Theme.font; font.pixelSize: Theme.sizeCaption; wrapMode: Text.Wrap; Layout.fillWidth: true }
                    }
                }
            }
        }
    }
}
