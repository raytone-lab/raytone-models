import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import ".."
import "../components"
import "../logic.js" as Logic

ColumnLayout {
    id: page
    property var backend
    property var pendingActions: []

    function submitAgent(id, operation, name) {
        const key = "agent:" + id
        if (backend.busy === key || pendingActions.some(job => job.key === key)) return
        pendingActions = pendingActions.concat([{key, id, operation, name}])
        runNextAgent()
    }

    function runNextAgent() {
        if (backend.busy || !pendingActions.length) return
        const job = pendingActions[0]
        pendingActions = pendingActions.slice(1)
        backend.act(job.key, ["agent", job.operation, job.id, "--json"],
                    job.operation === "connect" ? "%1 connected" : "%1 settings restored", job.name)
        if (!backend.busy && pendingActions.length) Qt.callLater(page.runNextAgent)
    }

    Connections {
        target: page.backend
        ignoreUnknownSignals: true
        function onBusyChanged() {
            if (!page.backend.busy) Qt.callLater(page.runNextAgent)
        }
        function onSceneReset() { page.pendingActions = [] }
    }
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

    EndpointPanel { backend: page.backend; heading: I18n.tr("One local endpoint for every agent") }

    component InactiveAgent: Card {
        required property var modelData
        Layout.fillHeight: true
        Layout.fillWidth: true
        Layout.preferredWidth: 1
        Layout.minimumHeight: Math.max(88, availableGrid.tallest, laterGrid.tallest, unsupportedGrid.tallest)
        fillContentHeight: true
        padding: page.compact ? 12 : 16
        RowLayout {
            spacing: 12
            Layout.fillWidth: true
            BrandMark { brand: modelData.id; bare: true }
            ColumnLayout {
                spacing: 6
                Layout.fillWidth: true
                Text { Layout.fillWidth: true; text: modelData.name; elide: Text.ElideRight; color: Theme.text; font.family: Theme.font; font.pixelSize: Theme.sizeNav; font.weight: Font.DemiBold }
                Text {
                    text: I18n.tr(modelData.supported ? modelData.note || "Connection support planned" : modelData.reason || "")
                    color: Theme.muted; font.family: Theme.font; font.pixelSize: Theme.sizeCaption
                    wrapMode: Text.Wrap
                    Layout.fillWidth: true
                }
            }
            Pill {
                Layout.alignment: Qt.AlignVCenter
                Layout.minimumWidth: 82
                text: I18n.tr(modelData.supported ? "Supported later" : "Unavailable")
                kind: modelData.supported ? "pending" : "neutral"
            }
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
            width: agentsScroll.width - 12
            spacing: 12
            readonly property int gridColumns: width >= 1280 ? 3 : width >= 840 ? 2 : 1
            function sectionWidth(count) {
                return (width + 14) * Math.min(gridColumns, count) / gridColumns - 14
            }
            CardGrid {
                id: availableGrid
                columns: agentsCol.gridColumns
                Layout.maximumWidth: agentsCol.sectionWidth(page.connectable.length)
                Layout.alignment: Qt.AlignLeft
                columnSpacing: 14
                rowSpacing: 14
                Layout.fillWidth: true
                Repeater {
                    model: page.connectable
                    delegate: Card {
                        id: a
                        Layout.minimumHeight: Math.max(88, availableGrid.tallest, laterGrid.tallest, unsupportedGrid.tallest)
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
                        readonly property string actionKey: "agent:" + modelData.id
                        readonly property bool queued: page.pendingActions.some(job => job.key === actionKey)
                        readonly property bool pending: queued || page.backend.busy === actionKey
                        readonly property bool connecting: !connected && !workspaceOnly && pending
                        readonly property bool canOpen: modelData.web === true || command !== null
                        Layout.fillWidth: true
                        Layout.preferredWidth: 1
                        Layout.fillHeight: true
                        fillContentHeight: true
                        padding: page.compact ? 12 : 16
                        RowLayout {
                            spacing: 10
                            BrandMark { brand: a.modelData.id; bare: true }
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
                                    text: a.queued ? I18n.tr("Queued") : a.connecting ? I18n.tr("Connecting…") : a.connected ? I18n.tr("Connected") : I18n.tr("Not connected")
                                    kind: a.pending ? "pending" : a.connected ? "active" : "neutral"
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
                                variant: "plain"
                                text: I18n.tr("Revert")
                                enabled: !a.pending
                                onClicked: page.submitAgent(a.modelData.id, "revert", a.modelData.name)
                            }
                            AgentButton {
                                visible: a.workspaceOnly || (a.connected ? a.canOpen : a.modelData.connectable === true)
                                variant: a.connected || a.workspaceOnly ? "secondary" : "primary"
                                objectName: a.workspace ? "openWorkspace" : ""
                                text: a.starting ? I18n.tr("Starting…")
                                    : a.workspace && page.backend.workspaceFailed ? I18n.tr("Retry")
                                    : a.workspaceOnly || a.connected ? I18n.tr("Open") : I18n.tr("Connect")
                                Accessible.name: a.queued ? I18n.tr("Queued") + " " + a.displayName
                                    : a.connecting ? I18n.tr("Connecting…") + " " + a.displayName
                                    : a.workspaceOnly || a.connected ? text + " " + a.displayName : I18n.tr("Connect to %1", a.displayName)
                                contentItem.visible: !a.connecting
                                WaitingDots {
                                    anchors.centerIn: parent
                                    visible: a.connecting
                                }
                                enabled: !a.pending && !a.starting
                                onClicked: {
                                    if (a.workspaceOnly || (a.connected && a.modelData.web === true))
                                        page.backend.launchWeb(a.modelData.id)
                                    else if (a.connected)
                                        page.backend.launchAgent(a.command)
                                    else
                                        page.submitAgent(a.modelData.id, "connect", a.displayName)
                                }
                            }
                        }
                    }
                }
            }
            Text { visible: page.later.length > 0; text: I18n.tr("Supported later"); color: Theme.text; font.family: Theme.font; font.pixelSize: Theme.sizeNav; font.weight: Font.Bold; topPadding: 12 }
            CardGrid {
                id: laterGrid
                columns: agentsCol.gridColumns
                Layout.maximumWidth: agentsCol.sectionWidth(page.later.length)
                Layout.alignment: Qt.AlignLeft
                columnSpacing: 14
                rowSpacing: 14
                Layout.fillWidth: true
                Repeater {
                    model: page.later
                    delegate: InactiveAgent {}
                }
            }
            Text { visible: page.unsupported.length > 0; text: I18n.tr("Unavailable"); color: Theme.text; font.family: Theme.font; font.pixelSize: Theme.sizeNav; font.weight: Font.Bold; topPadding: 12 }
            CardGrid {
                id: unsupportedGrid
                columns: agentsCol.gridColumns
                Layout.maximumWidth: agentsCol.sectionWidth(page.unsupported.length)
                Layout.alignment: Qt.AlignLeft
                columnSpacing: 14
                rowSpacing: 14
                Layout.fillWidth: true
                Repeater {
                    model: page.unsupported
                    delegate: InactiveAgent {}
                }
            }
        }
    }
}
