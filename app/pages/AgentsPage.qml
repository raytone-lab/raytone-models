import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import ".."
import "../components"
import "../logic.js" as Logic

ColumnLayout {
    id: page
    property var backend
    readonly property var workspaceRow: backend.agents.find(a => a.id === "codesphere")
    readonly property var consoleRow: backend.agents.find(a => a.id === "console")
    readonly property string workspaceState: consoleRow?.workspace_state || workspaceRow?.workspace_state || ""
    function isOn(row) { return ["active", "residual"].includes(row?.workspace_state) }
    readonly property bool starting: backend.workspaceStarting || ["activating", "reloading"].includes(workspaceState)
    readonly property bool stopping: backend.workspaceStopping || workspaceState === "deactivating"
    readonly property bool changing: starting || stopping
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
    readonly property var connectable: backend.agents.filter(agent => agent.connectable || agent.web_only)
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
        subtitle: I18n.tr("Turn on a coding agent to use the current local model. Turn it off to restore its settings.")
        Pill { text: I18n.plural(page.connectable.length, "%1 coding agent", "%1 coding agents"); kind: "neutral" }
    }

    EndpointPanel { backend: page.backend; heading: I18n.tr("One local endpoint for every agent") }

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
                        Layout.minimumHeight: Math.max(88, availableGrid.tallest)
                        required property var modelData
                        readonly property var command: Logic.launchArgs(modelData.id)
                        readonly property string displayName: modelData.id === "codesphere" ? I18n.tr("Raytone AI") : isConsole ? I18n.tr("Raytone Console") : modelData.name
                        readonly property bool workspaceOnly: modelData.web_only === true
                        readonly property bool isConsole: modelData.id === "console"
                        readonly property bool workspace: isConsole || modelData.id === "codesphere"
                        readonly property bool managed: workspace && !!modelData.workspace_state
                        readonly property bool locked: isConsole && modelData.shared === true
                        readonly property bool targeted: page.backend.workspaceTarget === modelData.id
                        readonly property bool active: page.isOn(modelData)
                        readonly property bool ready: modelData.web_ready === true
                        readonly property bool connected: modelData.connected === true
                        readonly property string actionKey: "agent:" + modelData.id
                        readonly property bool queued: page.pendingActions.some(job => job.key === actionKey)
                        readonly property bool pending: queued || page.backend.busy === actionKey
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
                                    // An already connected agent can be reopened from its name.
                                    readonly property bool launchable: a.managed ? a.ready && !page.changing && !page.backend.busy
                                                                               : !a.workspaceOnly && a.connected && a.canOpen && !a.pending
                                    activeFocusOnTab: launchable
                                    function launch() {
                                        if (!launchable) return
                                        if (a.workspace || a.modelData.web) page.backend.launchWeb(a.modelData.id)
                                        else page.backend.launchAgent(a.command)
                                    }
                                    Keys.onReturnPressed: launch()
                                    Accessible.role: launchable ? Accessible.Link : Accessible.StaticText
                                    Accessible.onPressAction: launch()
                                    HoverHandler { id: nameHover; enabled: parent.launchable; cursorShape: Qt.PointingHandCursor }
                                    TapHandler { enabled: parent.launchable; onTapped: parent.launch() }
                                    font.underline: activeFocus || nameHover.hovered
                                    RTip { visible: nameHover.hovered; text: I18n.tr("Open") }
                                    maximumLineCount: 2; elide: Text.ElideRight
                                    text: a.displayName; color: Theme.text; font.family: Theme.font
                                    font.pixelSize: Theme.sizeCard; font.weight: Font.Bold
                                    Layout.fillWidth: true; wrapMode: Text.Wrap; horizontalAlignment: Text.AlignLeft
                                }
                                Pill {
                                    visible: !a.workspaceOnly
                                    text: a.queued ? I18n.tr("Queued")
                                        : a.pending ? I18n.tr(a.connected ? "Restoring settings…" : "Connecting…")
                                        : I18n.tr(a.connected ? "Connected" : "Not connected")
                                    kind: a.pending ? "pending" : a.connected ? "active" : "neutral"
                                }
                                Text {
                                    visible: a.workspaceOnly
                                    text: !a.workspace ? I18n.tr(a.modelData.note || "")
                                        : page.stopping && (a.targeted || a.active) ? I18n.tr("Stopping…")
                                        : page.starting && a.targeted && !a.ready ? I18n.tr("Starting local services…")
                                        : page.workspaceState === "unknown" ? I18n.tr("Cannot check the local K3s service.")
                                        : page.workspaceState === "residual" ? I18n.tr("Some containers are still running.")
                                        : page.backend.workspaceFailed && a.targeted ? I18n.tr("Retry")
                                        : a.active && !a.ready ? I18n.tr("Starting local services…")
                                        : a.locked ? I18n.tr("Included with Raytone AI")
                                        : a.isConsole ? I18n.tr("RDAI management console")
                                        : I18n.tr("This machine's workspace")
                                    color: Theme.muted; font.family: Theme.font; font.pixelSize: Theme.sizeCaption
                                    wrapMode: Text.Wrap
                                    Layout.fillWidth: true
                                }
                            }
                            // Web-only entries on systems without local K3s still use their URL.
                            AgentButton {
                                visible: a.workspaceOnly && !a.managed
                                objectName: a.isConsole ? "openConsole" : a.workspace ? "openWorkspace" : ""
                                text: page.starting ? I18n.tr("Starting…") : I18n.tr(page.backend.workspaceFailed ? "Retry" : "Open")
                                enabled: !page.changing && !page.backend.busy
                                onClicked: page.backend.launchWeb(a.modelData.id)
                            }
                            RActionSwitch {
                                objectName: "agentSwitch-" + a.modelData.id
                                visible: a.managed || (!a.workspaceOnly && a.modelData.connectable === true)
                                checked: a.managed ? a.active || (page.stopping && a.targeted) : a.connected
                                enabled: a.managed ? !a.locked && !page.backend.busy && !page.changing && (a.active || a.modelData.workspace_state === "inactive")
                                                   : !a.pending && typeof a.modelData.connected === "boolean"
                                label: a.displayName
                                hint: a.locked ? I18n.tr("Included with Raytone AI")
                                                : a.managed ? I18n.tr(checked ? "Stop local K3s services" : "Start")
                                                : I18n.tr(checked ? "Restore settings" : "Connect")
                                onClicked: {
                                    if (!a.managed) page.submitAgent(a.modelData.id, checked ? "revert" : "connect", a.displayName)
                                    else if (checked && !a.locked) { confirmStop.consoleOnly = a.isConsole; confirmStop.open() }
                                    else page.backend.launchWeb(a.modelData.id)
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    Popup {
        id: confirmStop
        property bool consoleOnly: false
        objectName: "confirmWorkspaceStop"
        parent: Overlay.overlay
        anchors.centerIn: parent
        width: Math.min(460, (parent?.width || 500) - 32)
        modal: true
        focus: true
        padding: 22
        enter: ModalEnter {}
        Overlay.modal: GlassOverlay {}
        background: ModalSurface {}
        contentItem: ColumnLayout {
            spacing: 16
            DialogText { heading: true; text: I18n.tr(confirmStop.consoleOnly ? "Stop Raytone Console?" : "Stop all local K3s services?") }
            DialogText { text: I18n.tr(confirmStop.consoleOnly ? "The console and its local services will stop. Save your work first."
                                                : "Raytone AI, Raytone Console, marketing apps, databases and all sandbox containers will stop. Running tasks will be interrupted. Save your work first.") }
            RowLayout {
                Layout.alignment: Qt.AlignRight
                RButton { objectName: "cancelWorkspaceStop"; text: I18n.tr("Cancel"); onClicked: confirmStop.close() }
                RButton {
                    objectName: "stopWorkspace"
                    text: I18n.tr(confirmStop.consoleOnly ? "Stop" : "Stop all")
                    variant: "danger"
                    enabled: !page.changing && page.backend.busy === "" &&
                             (confirmStop.consoleOnly ? page.isOn(page.consoleRow) && !page.consoleRow.shared
                                                      : page.isOn(page.workspaceRow))
                    onClicked: { confirmStop.close(); page.backend.manageWorkspace(true, confirmStop.consoleOnly ? "console" : "codesphere") }
                }
            }
        }
    }
}
