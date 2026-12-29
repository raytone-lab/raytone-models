import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Effects
import "."
import "components"
import "pages"

// The window's content: the navigation rail and the current page.
Rectangle {
    id: view
    property real backgroundBlur: Theme.modalDepth > 0 ? 1 : 0
    Behavior on backgroundBlur { NumberAnimation { duration: Theme.modalDepth ? 240 : 190; easing.type: Easing.OutCubic } }
    layer.enabled: backgroundBlur > 0
    layer.effect: MultiEffect {
        blurEnabled: true
        blurMax: 48
        blur: 0.82 * view.backgroundBlur
        saturation: -0.16 * view.backgroundBlur
        autoPaddingEnabled: false
    }
    Rectangle {
        anchors.fill: parent
        z: 1000
        visible: opacity > 0
        opacity: view.backgroundBlur
        gradient: Gradient {
            GradientStop { position: 0; color: Theme.dark ? "#84060B16" : "#57182945" }
            GradientStop { position: 0.45; color: Theme.dark ? "#680B1120" : "#42203852" }
            GradientStop { position: 1; color: Theme.dark ? "#96030710" : "#74111F36" }
        }
    }
    property var backend
    property int current: 0
    readonly property bool sceneStopping: backend.busy.startsWith("scene:stop:")

    function mobileRequest(request) {
        if (request.op !== "state" && Theme.modalDepth > 0) return {error:"请先关闭桌面弹窗"}
        if (request.op === "chat") {
            if (!request.command) return {error:"无效的对话指令"}
            const error = chatPage.mobileAction(request.command)
            if (error) return {error}
            current = 4
            if (["new", "mode", "select", "send"].includes(request.command.op)) Qt.callLater(chatPage.focusComposer)
        } else if (request.op === "page") {
            if (request.page === "recipes") {
                if (request.scenePreview !== undefined && !backend.sceneProfiles.some(item => item.id === request.scenePreview))
                    return {error:"配方不可用"}
                openRecipes()
                if (request.scenePreview) recipesView.item.inspect(request.scenePreview)
            }
            else if (request.page === "models") current = 1
            else if (request.page === "chat") {
                current = 4
                Qt.callLater(chatPage.focusComposer)
            }
        } else if (request.op === "layout") {
            current = 1
            mobileModels.listMode = request.listMode
        } else if (request.op === "scene") {
            const plan = backend.sceneProfiles.find(item => item.id === request.id)
            if (!plan || backend.busy || backend.pendingProfile || chatPage.busy
                    || JSON.stringify(plan.parts) !== JSON.stringify(request.parts)
                    || (request.stop ? !plan.registered : plan.missing?.length || !!plan.blocked || backend.instances.length))
                return {error:"配方或运行状态已变化，请刷新"}
            openRecipes()
            recipesView.item.selectedId = ""
            backend.requestProfile(plan.id, request.stop)
        }
        return {
            page: ["recipes","models","discover","running","chat","agents","engines"][current],
            scenePreview: recipesView.item?.selection?.id || null,
            sceneLoad: backend.pendingProfile ? {id:backend.pendingProfile.id, progress:backend.profileProgress,
                elapsed:backend.elapsedSeconds, stop:sceneStopping, stopping:sceneStopping} : null,
            listMode: mobileModels.listMode,
            chat: chatPage.mobileSnapshot()
        }
    }

    function openRecipes() {
        view.current = 0
    }
    readonly property bool compact: railWidth < 188
    color: Theme.background
    gradient: Gradient {
        orientation: Gradient.Horizontal
        GradientStop { position: 0; color: Theme.rail }
        GradientStop { position: 0.56; color: Theme.dark ? "#17191e" : "#d2ddf3" }
        GradientStop { position: 1; color: Theme.dark ? "#181b1e" : "#d2e5e6" }
    }
    Item {
        anchors.fill: parent
        anchors.margins: -32
        layer.enabled: true
        layer.effect: MultiEffect {
            blurEnabled: true
            blurMax: 24
            blur: 1
            saturation: 0.6
            autoPaddingEnabled: false
        }
        Rectangle {
            anchors.fill: parent
            gradient: Gradient {
                GradientStop { position: 0; color: Qt.alpha(Theme.background, 0) }
                GradientStop { position: 1; color: Theme.rail }
            }
        }
        Rectangle {
            x: parent.width * 0.55
            y: -height * 0.6
            width: parent.width * 0.65
            height: parent.height
            radius: width / 2
            color: Theme.dark ? "#04188f92" : "#24ffffff"
        }
    }
    // Keep the same control positions in every language. Text items shape their own content.
    LayoutMirroring.enabled: false
    LayoutMirroring.childrenInherit: true
    readonly property var pages: [
        { label: I18n.tr("Quick start"), icon: "recipes" }, { label: I18n.tr("Local models"), icon: "models" }, { label: I18n.tr("Discover"), icon: "discover" },
        { label: I18n.tr("Running"), icon: "running" }, { label: I18n.tr("Chat"), icon: "chat" },
        { label: I18n.tr("Agents"), icon: "agents" }, { label: I18n.tr("Engines"), icon: "engines" }]

    component PageScroll: Flickable {
        contentWidth: width
        contentHeight: contentItem.childrenRect.height
        flickableDirection: Flickable.VerticalFlick
        boundsBehavior: Flickable.StopAtBounds
        clip: true
    }

    property int preferredRailWidth: 0
    readonly property int railLimit: Math.max(76, Math.min(width * 0.42, width - 720))
    readonly property int railWidth: Math.min(preferredRailWidth || (width < 940 ? 76 : 216), railLimit)
    readonly property int inset: compact ? 8 : 12
    Rectangle {
        anchors.fill: parent
        anchors.margins: view.inset
        anchors.leftMargin: view.railWidth
        radius: 16
        color: Theme.canvas
        border.color: Theme.dark ? "transparent" : Theme.glassEdge
        RectangularShadow {
            anchors.fill: parent
            z: -1
            radius: parent.radius
            offset: Qt.vector2d(-2, 2)
            blur: 18
            spread: -4
            color: Theme.dark ? "#30000000" : "#261b2c48"
        }
    }
    RowLayout {
        anchors.fill: parent
        spacing: 0
        Rectangle {
            Layout.preferredWidth: view.railWidth
            Layout.fillHeight: true
            color: "transparent"
            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 14
                anchors.topMargin: 24
                spacing: 7
                Item {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 46
                    Image {
                        anchors.verticalCenter: parent.verticalCenter
                        x: view.compact ? (parent.width - width) / 2 : 16
                        width: view.compact ? 24 : 108
                        height: view.compact ? 24 : 26
                        source: view.compact ? Theme.symbol : Theme.logo
                        sourceSize.width: Math.ceil(width * Screen.devicePixelRatio)
                        fillMode: Image.PreserveAspectFit
                        Accessible.name: "Raytone"
                    }
                }
                Text { visible: !view.compact; text: I18n.tr("AI LAB / MODELS"); color: Theme.muted; font.family: Theme.font; font.pixelSize: Theme.sizeDense; font.letterSpacing: I18n.rightToLeft ? 0 : 2.2; Layout.leftMargin: 16; Layout.topMargin: -10; Layout.bottomMargin: 30 }
                PageScroll {
                    id: navScroll
                    contentHeight: navList.implicitHeight
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    HoverHighlight {
                        id: hoverHighlight
                        objectName: "navHoverHighlight"
                        container: navList
                        width: navScroll.width
                        height: 44
                    }
                    Rectangle {
                        width: navScroll.width
                        height: 44
                        radius: Theme.radiusOption
                        color: Theme.glassRaised
                        border.color: Theme.panelBorder
                        readonly property Item targetEntry: navigation.count ? navigation.itemAt(view.current) : null
                        y: targetEntry ? targetEntry.y + targetEntry.height - height : 0
                        Behavior on y {
                            NumberAnimation {
                                duration: Theme.morphDuration
                                easing.type: Easing.BezierSpline
                                easing.bezierCurve: Theme.easeSpring
                            }
                        }
                    }
                    Column {
                        id: navList
                        width: navScroll.width
                        spacing: 6
                        Repeater {
                            id: navigation
                            model: view.pages
                            delegate: Item {
                                id: entry
                                required property var modelData
                                required property int index
                                width: navScroll.width
                                height: index === 4 || index === 5 ? 64 : 44
                                Rectangle { visible: entry.height > 44; x: 16; y: 7; width: parent.width - 32; height: 1; color: Theme.border }
                                NavItem {
                                    anchors.bottom: parent.bottom
                                    width: entry.width
                                    label: entry.modelData.label
                                    compact: view.compact
                                    current: view.current === entry.index
                                    onHoveredChanged: hoverHighlight.track(this)
                                    icon: Theme.icon(entry.modelData.icon)
                                    onClicked: {
                                        if (entry.index === 0) view.openRecipes()
                                        else view.current = entry.index
                                    }
                                    onActiveFocusChanged: if (activeFocus) {
                                        const bottom = entry.y + entry.height
                                        navScroll.contentY = Math.max(0, Math.min(entry.y, Math.max(navScroll.contentY, bottom - navScroll.height)))
                                    }
                                }
                            }
                        }
                        NavItem {
                            id: settingsGlyph
                            objectName: "settingsGlyph"
                            width: navList.width
                            compact: view.compact
                            label: I18n.tr("Settings")
                            onHoveredChanged: hoverHighlight.track(this)
                            icon: Theme.icon("settings")
                            Accessible.role: Accessible.Button
                            onClicked: settings.open()
                            onActiveFocusChanged: if (activeFocus)
                                navScroll.contentY = Math.max(0, navScroll.contentHeight - navScroll.height)
                        }
                    }
                }
                PhonePairing {
                    compact: view.compact
                    onPaired: view.backend.notice = ["Phone connected"]
                }
                WorkspaceMeter {
                    id: workspaceMeter
                    deviceName: view.backend.stats?.device_name || ""
                    visible: !view.compact
                    memory: view.backend.stats ? view.backend.stats.memory : null
                }
            }
        }
        StackLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            readonly property int gutter: Math.max(16, Math.min(40, (view.width - view.railWidth) * 0.024))
            Layout.leftMargin: gutter
            Layout.rightMargin: gutter + view.inset
            Layout.topMargin: view.inset + (view.compact ? 14 : 20)
            Layout.bottomMargin: view.inset + 16
            currentIndex: view.current
            transform: Translate { id: pageOffset }
            onCurrentIndexChanged: if (visible) pageEntry.restart()
            NumberAnimation {
                id: pageEntry
                target: pageOffset
                property: "y"
                from: 9
                to: 0
                duration: Theme.morphDuration
                easing.type: Easing.BezierSpline
                easing.bezierCurve: Theme.settle
            }
            Loader {
                id: recipesView
                sourceComponent: view.backend?.sceneProfiles?.length ? scenePage : signedPage
                Component {
                    id: scenePage
                    SceneRecipesPage {
                        backend: view.backend
                        stopping: view.sceneStopping
                    }
                }
                Component {
                    id: signedPage
                    RecipesPage { backend: view.backend }
                }
            }
            ModelsPage { id: mobileModels; backend: view.backend; responses: chatPage.responseByModel; onDiscoverRequested: view.current = 2; onRecipesRequested: view.openRecipes() }
            DiscoverPage { backend: view.backend }
            PageScroll {
                id: runningScroll
                ScrollBar.vertical: RScrollBar {}
                RunningPage {
                    onMonitoringChanged: runningScroll.contentY = runningScroll.originY
                    onRecipesRequested: view.openRecipes()
                    onModelsRequested: view.current = 1
                    backend: view.backend
                    width: runningScroll.width - 12
                    height: Math.max(implicitHeight, runningScroll.height)
                }
            }
            ChatPage { id: chatPage; backend: view.backend; onRecipesRequested: view.openRecipes(); onModelsRequested: view.current = 1 }
            AgentsPage { backend: view.backend }
            PageScroll {
                id: enginesScroll
                ScrollBar.vertical: RScrollBar {}
                EnginesPage {
                    backend: view.backend
                    width: enginesScroll.width - 12
                    height: Math.max(implicitHeight, enginesScroll.height)
                }
            }
        }
    }

    MouseArea {
        visible: view.railLimit > 76
        x: view.railWidth - 8
        y: view.inset + 16
        width: 16
        height: view.height - 2 * y
        hoverEnabled: true
        preventStealing: true
        cursorShape: Qt.SplitHCursor
        property real offset
        onPressed: mouse => offset = mouse.x - width / 2
        onPositionChanged: mouse => {
            if (pressed)
                view.preferredRailWidth = Math.round(Math.max(76, Math.min(view.railLimit, mapToItem(view, mouse.x, mouse.y).x - offset)))
        }
        onDoubleClicked: view.preferredRailWidth = 0
        Rectangle {
            anchors.centerIn: parent
            width: 3
            height: parent.pressed ? 64 : 40
            radius: 1.5
            color: Theme.muted
            opacity: parent.pressed ? 0.75 : parent.containsMouse ? 0.5 : 0.18
            Behavior on opacity { NumberAnimation { duration: 140 } }
            Behavior on height { NumberAnimation { duration: 160; easing.type: Easing.OutCubic } }
        }
    }

    Item {
        anchors.fill: parent
        z: 10
        PointHandler {
            enabled: workspaceMeter.pinned
            onActiveChanged: if (active && !workspaceMeter.containsPoint(view, point.scenePosition)) workspaceMeter.dismiss()
        }
    }

    SettingsDialog {
        id: settings
        backend: view.backend
        onClosed: if (settingsGlyph.keyboardFocus) settingsGlyph.forceActiveFocus(Qt.TabFocusReason)
    }

    Toast {
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.margins: 20
        error: !!view.backend.lastError
        message: error ? view.backend.lastError : I18n.tr(...view.backend.notice)
        onDismissed: { view.backend.lastError = ""; view.backend.notice = [] }
    }
}
