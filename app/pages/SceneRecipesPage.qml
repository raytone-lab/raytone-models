import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Shapes
import ".."
import "../components"

ColumnLayout {
    id: page
    required property var backend
    required property bool stopping
    readonly property bool preview: !!backend.previewEnabled
    property string selectedId: ""
    readonly property var selection: backend.sceneProfiles.find(p => p.id === selectedId) || profile
    readonly property real selectedMemory: !selection ? 0 : preview ? selection.memory
        : selection.parts.reduce((sum, part) => sum + part[3], 0)
    readonly property real selectedTotal: selectedMemory + (selection?.os || 0)
    function inspect(id) {
        selectedId = id
        Qt.callLater(function() {
            const target = Math.min(details.y - 12, details.y + Math.min(details.height, 176) - scroll.height + 12)
            if (target > scroll.contentY) {
                reveal.to = Math.min(target, Math.max(0, scroll.contentHeight - scroll.height))
                reveal.restart()
            }
        })
    }
    function toggleProfile(id) {
        if (loading || backend.busy) return
        const stop = backend.activeProfile?.id === id
        if (preview) {
            selectedId = ""
            backend.requestProfile(id, stop)
        } else {
            confirmScene.profileId = id
            confirmScene.stopping = stop
            confirmScene.open()
        }
    }
    readonly property bool loading: !!backend.pendingProfile
    readonly property var profile: backend.pendingProfile || backend.activeProfile
    readonly property string typeface: Qt.platform.os === "osx" && !I18n.rightToLeft ? "PingFang SC" : Theme.font
    readonly property real available: (backend.stats?.memory?.available || 0) / 1073741824
    readonly property real total: (backend.stats?.memory?.total || 0) / 1073741824
    readonly property real planned: !profile ? 0 : preview ? profile.memory
        : profile.parts.reduce((sum, part) => sum + part[3], profile.os || 0)
    spacing: 16

    component LabelText: Text {
        font.family: page.typeface
        font.pixelSize: Theme.sizeBody
        color: Theme.text
        elide: Text.ElideRight
    }
    component StoppingLabel: LabelText {
        text: I18n.tr("Stopping")
        font.pixelSize: 14
        font.weight: Font.DemiBold
        verticalAlignment: Text.AlignVCenter
        height: 22
    }
    component RollingDigits: Row {
        id: digits
        required property string timeText
        property int rollDuration: 380
        property int pixelSize: 16
        property int weight: Font.DemiBold
        property var rollCurve: [0.22, 0.72, 0.22, 1, 1, 1]
        property color ink: Theme.text
        Accessible.role: Accessible.StaticText
        Accessible.name: timeText
        LayoutMirroring.enabled: false
        Repeater {
            model: digits.timeText.length
            Item {
                id: digit
                required property int index
                readonly property string glyph: digits.timeText.charAt(index)
                property string current: ""
                property string previous: ""
                property real progress: 1
                width: glyph === ":" ? 5 : 10
                height: 22
                clip: true
                onGlyphChanged: {
                    previous = current
                    current = glyph
                    if (previous && digits.visible) roll.restart()
                }
                NumberAnimation {
                    id: roll
                    target: digit; property: "progress"
                    from: 0; to: 1; duration: digits.rollDuration
                    easing.type: Easing.BezierSpline
                    easing.bezierCurve: digits.rollCurve
                }
                Repeater {
                    model: 2
                    LabelText {
                        required property int index
                        Accessible.ignored: true
                        text: index ? digit.current : digit.previous
                        width: digit.width; height: digit.height
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                        elide: Text.ElideNone
                        font.features: ({"tnum": 1})
                        font.weight: digits.weight
                        font.pixelSize: digits.pixelSize
                        color: digits.ink
                        y: (index - digit.progress) * height
                        opacity: index ? digit.progress : 1 - digit.progress
                    }
                }
            }
        }
    }
    component Flare: Shape {
        id: flare
        required property color light
        required property real span
        required property real spread
        anchors.centerIn: parent
        width: 100
        height: 100
        transform: Scale { origin.x: 50; origin.y: 50; xScale: flare.span / 100; yScale: flare.spread / 100 }
        ShapePath {
            strokeWidth: -1
            fillGradient: RadialGradient {
                centerX: 50; centerY: 50; focalX: 50; focalY: 50; centerRadius: 50
                GradientStop { position: 0; color: light }
                GradientStop { position: 0.36; color: Qt.alpha(light, light.a * 0.4) }
                GradientStop { position: 1; color: Qt.alpha(light, 0) }
            }
            PathRectangle { width: 100; height: 100 }
        }
    }
    component SceneIcon: Shape {
        required property int sceneIndex
        property color ink: Theme.dark ? "#e5ebfc" : "#172b52"
        property color accent: "#e5ac2c"
        preferredRendererType: Shape.CurveRenderer
        Layout.preferredWidth: 28
        Layout.preferredHeight: 28
        ShapePath {
            strokeWidth: 1.75
            strokeColor: ink
            fillColor: "transparent"
            capStyle: ShapePath.RoundCap
            joinStyle: ShapePath.RoundJoin
            PathSvg { path: [
                "M5 3H9Q11 3 11 5V9Q11 11 9 11H5Q3 11 3 9V5Q3 3 5 3Z M5 17H9Q11 17 11 19V23Q11 25 9 25H5Q3 25 3 23V19Q3 17 5 17Z M19 17H23Q25 17 25 19V23Q25 25 23 25H19Q17 25 17 23V19Q17 17 19 17Z",
                "M8 4H20Q25 4 25 9V16Q25 21 20 21H12L6 25V20.6Q3 19.5 3 16V9Q3 4 8 4Z",
                "M8 7.5L2 14L8 20.5 M20 7.5L26 14L20 20.5",
                "M8 5H20Q26 5 26 11V17Q26 23 20 23H8Q2 23 2 17V11Q2 5 8 5Z",
                "M4 4H7Q8 4 8 5V23Q8 24 7 24H4Q3 24 3 23V5Q3 4 4 4Z M12 4H15Q16 4 16 5V23Q16 24 15 24H12Q11 24 11 23V5Q11 4 12 4Z M3 19H8 M11 19H16"
            ][sceneIndex] }
        }
        ShapePath {
            strokeWidth: 1.75
            strokeColor: accent
            capStyle: ShapePath.RoundCap
            joinStyle: ShapePath.RoundJoin
            fillColor: "transparent"
            PathSvg { path: ["M25 7A4 4 0 1 1 17 7A4 4 0 1 1 25 7Z", "M9 10H19 M9 15H15", "M17 4L11 24", "M11.5 10.5Q11.5 9.5 12.4 10L18.2 13.4Q19.2 14 18.2 14.6L12.4 18Q11.5 18.5 11.5 17.5Z", "M18 5L22 4L26 23L22 24Z"][sceneIndex] }
        }
    }
    component Metric: ColumnLayout {
        id: metric
        required property string label
        required property string value
        required property string suffix
        property bool transitioning: page.loading
        onTransitioningChanged: reveal.restart()
        NumberAnimation { id: reveal; target: metric; property: "opacity"; from: 0.45; to: 1; duration: 280; easing.type: Easing.OutCubic }
        spacing: 3
        Layout.fillWidth: true
        Layout.preferredWidth: 1
        LabelText { text: metric.label; color: "#d5deed"; font.pixelSize: 13 }
        RowLayout {
            Layout.fillWidth: true
            spacing: 5
            LabelText {
                Layout.alignment: Qt.AlignBaseline
                text: metric.value
                font.family: Theme.displayFont
                font.features: ({"tnum": 1})
                font.pixelSize: page.width < 580 ? 18 : 21
                font.weight: Font.Medium
                color: "white"
            }
            LabelText {
                Layout.alignment: Qt.AlignBaseline
                Layout.fillWidth: true
                text: metric.suffix
                font.pixelSize: page.width < 580 ? 13 : 14
                color: "#e0e7f3"
            }
        }
    }
    PageHeader {
        Layout.rightMargin: scroll.width - body.width
        title: I18n.tr("Quick start")
        BenchmarkButton { backend: page.backend }
    }
    Popup {
        id: confirmScene
        objectName: "confirmScene"
        parent: Overlay.overlay
        anchors.centerIn: parent
        width: Math.min(490, (parent?.width || 540) - 32)
        padding: 22
        modal: true
        focus: true
        property bool stopping: false
        property string profileId: ""
        readonly property var choice: page.backend.sceneProfiles.find(p => p.id === profileId)
        readonly property real requiredGiB: choice?.parts.reduce((sum, part) => sum + part[3], 0) || 0
        readonly property string problem: {
            if (!choice || page.loading || page.backend.busy) return I18n.tr("Please wait…")
            if (stopping) return page.backend.activeProfile?.id === choice.id ? "" : I18n.tr("Check which models are active in Running.")
            if (choice.blocked) return I18n.tr(choice.blocked)
            if (choice.missing?.length) return I18n.tr("Missing recipes or model files (%1)", choice.missing.join(", "))
            if (page.backend.instances.some(i => i.engine !== "ollama")) return I18n.tr("Stop the current models in Running before switching profiles.")
            return requiredGiB > page.available ? I18n.tr("Free up some memory before starting this profile.") : ""
        }
        enter: ModalEnter {}
        Overlay.modal: GlassOverlay {}
        background: ModalSurface {}
        contentItem: ColumnLayout {
            spacing: 14
            DialogText {
                heading: true
                text: I18n.tr(confirmScene.choice?.title || "")
                font.pixelSize: Theme.sizeFeatured
            }
            DialogText {
                visible: !page.preview && confirmScene.profileId === "kb" && !!confirmScene.choice
                    && !confirmScene.choice.parts.some(part => part[1] === "ocr" || part[1] === "rerank")
                text: I18n.tr("This profile supports chat and embeddings. OCR and reranking are unavailable.")
            }
            DialogText {
                text: confirmScene.stopping ? I18n.tr("Active requests may be interrupted. Model files will stay on disk.")
                    : I18n.tr("Memory needed") + "  " + Number(confirmScene.requiredGiB.toFixed(1)) + " GiB    ·    " +
                      I18n.tr("Available memory") + "  " + page.available.toFixed(1) + " GiB"
            }
            DialogText { visible: !!text; text: confirmScene.problem; color: Theme.errorText }
            RowLayout {
                Layout.alignment: Qt.AlignRight
                RButton { objectName: "cancelScene"; text: I18n.tr("Cancel"); onClicked: confirmScene.close() }
                RButton {
                    objectName: "applyScene"
                    text: I18n.tr(confirmScene.stopping ? "Stop" : "Start")
                    variant: confirmScene.stopping ? "danger" : "primary"
                    enabled: !confirmScene.problem
                    onClicked: {
                        confirmScene.close()
                        page.selectedId = ""
                        page.backend.requestProfile(confirmScene.profileId, confirmScene.stopping)
                    }
                }
            }
        }
    }
    Flickable {
        id: scroll
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        contentWidth: width
        contentHeight: body.implicitHeight + 22
        boundsBehavior: Flickable.StopAtBounds
        onMovementStarted: reveal.stop()
        NumberAnimation {
            id: reveal
            target: scroll
            property: "contentY"
            duration: 240
            easing.type: Easing.OutCubic
        }
        ScrollBar.vertical: RScrollBar {}
        ColumnLayout {
            id: body
            readonly property int cardColumns: scroll.width >= 802 ? 4 : 2
            width: Math.floor(scroll.width / cardColumns) * cardColumns - 12
            spacing: 16
            StudioCover {
                id: banner
                objectName: "quickStartBanner"
                Layout.fillWidth: true
                Layout.preferredHeight: 180
                radius: 22
                tint: page.profile?.tint || "#738299"
                inView: scroll.contentY < height
                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: 24
                    spacing: 6
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 6
                        SceneIcon {
                            id: headingIcon
                            visible: !!page.profile
                            sceneIndex: Math.max(0, page.backend.sceneProfiles.findIndex(entry => entry.id === page.profile?.id))
                            ink: "white"
                            accent: Qt.tint(banner.tint, "#66ffffff")
                            Layout.rightMargin: 2
                        }
                        LabelText {
                            objectName: "sceneTitle"
                            layer.enabled: page.loading && banner.animate
                            layer.effect: ShaderEffect {
                                property real phase: 0
                                fragmentShader: "../components/title-wave.frag.qsb"
                                NumberAnimation on phase {
                                    from: 0; to: 1; duration: 3000
                                    loops: Animation.Infinite
                                }
                            }
                            Layout.maximumWidth: banner.width - (page.loading ? 96 : 48) - (headingIcon.visible ? 36 : 0)
                            text: I18n.tr(page.profile?.title || "No active profile")
                            font.pixelSize: page.width < 580 ? 21 : 25
                            font.weight: Font.Medium
                            color: "white"
                        }
                        Item {
                            visible: page.loading
                            implicitWidth: 36
                            implicitHeight: 30
                            Repeater {
                                model: page.loading ? 3 : 0
                                Item {
                                    id: star
                                    required property int index
                                    readonly property int side: [0, -1, 1][index]
                                    property real phase: 0
                                    readonly property real sizeFactor: Math.min(1, 0.5 + phase * (side ? 2 : 1), 2 - 2 * phase)
                                    readonly property real drift: phase < 0.25 ? 1 - phase * 2 : 0.75 - phase
                                    width: 100; height: 100
                                    x: parent.width / 2 - 50 + side * drift * sizeFactor * 19
                                    y: parent.height / 2 - 46 + (phase - 0.5) * (phase < 0.5 ? 60 : 30) * sizeFactor
                                    scale: 0.19 * sizeFactor
                                    rotation: side * (10 - 20 * phase)
                                    opacity: Math.min(1, phase * 4, (1 - phase) * 4)
                                    SequentialAnimation on phase {
                                        paused: !banner.animate
                                        PauseAnimation { duration: star.index * 300 }
                                        NumberAnimation { from: 0; to: 1; duration: 1000; loops: Animation.Infinite }
                                    }
                                    Flare { light: Qt.alpha(banner.tint, 0.68); span: 158; spread: 158 }
                                    Shape {
                                        anchors.fill: parent
                                        preferredRendererType: Shape.CurveRenderer
                                        ShapePath {
                                            strokeColor: "#7affffff"
                                            strokeWidth: 2
                                            fillGradient: LinearGradient {
                                                x1: 50; y1: 10; x2: 50; y2: 90
                                                GradientStop { position: 0; color: Qt.tint(banner.tint, "#aaffffff") }
                                                GradientStop { position: 0.48; color: banner.tint }
                                                GradientStop { position: 0.6; color: Qt.tint(banner.tint, "#60ffffff") }
                                                GradientStop { position: 1; color: Qt.darker(banner.tint, 1.25) }
                                            }
                                            PathSvg { path: "M63,37c-6.7-4-4-27-13-27s-6.3,23-13,27-27,4-27,13,20.3,9,27,13,4,27,13,27,6.3-23,13-27,27-4,27-13-20.3-9-27-13Z" }
                                        }
                                    }
                                }
                            }
                        }
                        Item { Layout.fillWidth: true }
                    }
                    Item { Layout.fillHeight: true }
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 22
                        Metric {
                            label: I18n.tr(page.loading ? "Models in this profile" : "Model status")
                            value: String(page.backend.pendingProfile?.parts.length ?? page.backend.instances.filter(item => item.ready).length)
                            suffix: I18n.tr(page.loading ? (value === "1" ? "%1 model" : "%1 models") : (value === "1" ? "%1 model running" : "%1 models running"), "").trim()
                        }
                        Rectangle { implicitWidth: 1; implicitHeight: 42; color: "#38ffffff" }
                        Metric {
                            label: I18n.tr(page.loading ? (page.preview ? "Total memory" : "Memory needed") : "Available memory")
                            value: page.loading ? page.planned.toFixed(page.preview ? 2 : 1) : page.available.toFixed(1)
                            suffix: page.loading ? (page.preview ? "G" : "GiB") : "/ " + page.total.toFixed(1) + " GiB"
                        }
                    }
                    Rectangle {
                        Layout.fillWidth: true
                        Layout.topMargin: 7
                        implicitHeight: 4
                        radius: 2
                        color: page.loading ? "transparent" : "#32ffffff"
                        Item {
                            visible: page.loading
                            anchors.fill: parent
                            StoppingLabel {
                                id: stopLabel
                                visible: page.stopping
                                anchors.left: progressTrack.right
                                anchors.leftMargin: 10
                                anchors.verticalCenter: parent.verticalCenter
                                color: "white"
                            }
                            RollingDigits {
                                id: percent
                                objectName: "sceneProgress"
                                visible: !page.stopping
                                anchors.left: progressTrack.right
                                anchors.leftMargin: 10 - leadingSpace
                                property real leadingSpace: (3 - numberText.length) * 10
                                Behavior on leadingSpace { NumberAnimation { duration: 145; easing.type: Easing.OutCubic } }
                                anchors.verticalCenter: parent.verticalCenter
                                readonly property string numberText: String(Math.floor(sweep.progress * 100))
                                timeText: page.loading && !page.stopping ? numberText.padStart(3, " ") : ""
                                rollDuration: 145
                                rollCurve: [0.3, 0.15, 0.3, 1, 1, 1]
                                pixelSize: 15
                                weight: Font.Bold
                                ink: "white"
                            }
                            LabelText {
                                id: percentSign
                                visible: !page.stopping
                                anchors.left: percent.right
                                anchors.leftMargin: 1
                                anchors.verticalCenter: parent.verticalCenter
                                text: "%"
                                font.pixelSize: 14
                                font.weight: Font.DemiBold
                                color: "white"
                            }
                            Rectangle {
                                id: progressTrack
                                anchors.verticalCenter: parent.verticalCenter
                                width: parent.width - (page.stopping ? 10 + stopLabel.implicitWidth : 41 + percentSign.implicitWidth)
                                height: 3
                                radius: 1.5
                                color: "#36ffffff"
                                Rectangle {
                                    x: page.stopping ? parent.width * Math.max(0, sweep.phase - 0.26) : 0
                                    width: parent.width * (page.stopping ? Math.min(sweep.phase, 0.26) : sweep.progress)
                                    height: parent.height
                                    radius: parent.radius
                                    color: banner.tint
                                }
                            }
                            Item {
                                id: sweep
                                anchors.verticalCenter: parent.verticalCenter
                                readonly property color glow: Qt.hsva(banner.tint.hsvHue, 0.85, 1, 1)
                                readonly property color highlight: Qt.hsva(banner.tint.hsvHue, 0.43, 1, 1)
                                property real progress: page.loading ? page.backend.profileProgress : 0
                                Behavior on progress { enabled: page.loading; NumberAnimation { duration: 180 } }
                                property real travel: 0
                                readonly property bool timedPreview: page.preview && !page.stopping
                                readonly property real phase: timedPreview ? progress : travel
                                NumberAnimation on travel {
                                    running: !sweep.timedPreview && page.loading && page.visible
                                    from: 0; to: 1; duration: 1850; loops: Animation.Infinite
                                    easing.type: Easing.InOutSine
                                }
                                readonly property real speed: Math.sin(phase * Math.PI)
                                width: progressTrack.width * 0.24 * speed
                                x: progressTrack.width * phase - width / 2
                                opacity: Math.min(1, speed * 8)
                                Flare { light: Qt.alpha(sweep.glow, 0.72); span: sweep.width; spread: 46 }
                                Flare {
                                    anchors.horizontalCenterOffset: -sweep.width * 0.48
                                    light: Qt.alpha(sweep.glow, 0.92)
                                    span: sweep.width * (0.68 + sweep.speed * 0.94); spread: 14
                                }
                                Flare { light: sweep.highlight; span: 48; spread: 19 - sweep.speed * 5 }
                                Rectangle {
                                    anchors.centerIn: parent
                                    width: parent.width; height: 2
                                    gradient: Gradient {
                                        orientation: Gradient.Horizontal
                                        GradientStop { position: 0; color: Qt.alpha(sweep.glow, 0) }
                                        GradientStop { position: 0.32; color: sweep.highlight }
                                        GradientStop { position: 0.5; color: "#ffffff" }
                                        GradientStop { position: 0.68; color: sweep.highlight }
                                        GradientStop { position: 1; color: Qt.alpha(sweep.glow, 0) }
                                    }
                                }
                                Flare { light: "white"; span: 36 + 50 * sweep.speed; spread: 7 }
                                Flare { light: "white"; span: 12; spread: 16 }
                                Flare { light: Qt.alpha(sweep.highlight, 0.65); span: 4; spread: 32; rotation: 22 }
                                Repeater {
                                    model: page.loading ? 16 : 0
                                    Rectangle {
                                        required property int index
                                        readonly property real age: (sweep.phase * 18 + index * 0.618) % 1
                                        width: index % 4 === 0 ? 6 : 2
                                        height: 1.5
                                        radius: 1
                                        x: sweep.width * (0.5 - age * (0.55 + 0.12 * (index % 5)))
                                        y: Math.sin(index * 8) * (2 + age * 13)
                                        opacity: Math.sin(age * Math.PI) * (1 - age)
                                        color: index % 3 ? sweep.highlight : "white"
                                    }
                                }
                            }
                        }
                        Rectangle {
                            visible: !page.loading
                            height: parent.height
                            radius: 2
                            color: "#edb635"
                            width: parent.width * Math.min(1, Math.max(0, page.available / Math.max(1, page.total)))
                            Behavior on width { NumberAnimation { duration: 340; easing.type: Easing.OutCubic } }
                        }
                    }
                }
            }
            GridLayout {
                Layout.fillWidth: true
                columns: body.cardColumns
                uniformCellWidths: true
                columnSpacing: 12
                rowSpacing: 12
                Repeater {
                    model: page.backend.sceneProfiles
                    delegate: AbstractButton {
                        id: tile
                        required property var modelData
                        required property int index
                        objectName: "scene-" + modelData.id
                        // Keep the full scene list for icon indices and mobile control.
                        visible: modelData.id !== "all"
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        Layout.preferredWidth: 1
                        Layout.preferredHeight: 118
                        padding: 16
                        hoverEnabled: true
                        text: I18n.tr(modelData.title)
                        readonly property bool pending: page.backend.pendingProfile?.id === modelData.id
                        readonly property bool inspecting: page.selection?.id === modelData.id
                        opacity: page.loading && !pending ? 0.44 : 1
                        Behavior on opacity { NumberAnimation { duration: 240 } }
                        Accessible.name: text + " · " + I18n.tr("Details")
                        Accessible.selected: inspecting
                        onClicked: page.inspect(modelData.id)
                        scale: down ? 0.983 : 1
                        Behavior on scale { NumberAnimation { duration: 155; easing.type: Easing.OutCubic } }
                        background: GlassPanel {
                            elevated: tile.hovered || tile.inspecting || tile.pending
                            color: tile.inspecting ? (Theme.dark ? "#41444e" : "#e2e8f2") : elevated ? Theme.glassRaised : Theme.glass
                            border.color: tile.visualFocus ? Theme.focus : "transparent"
                            Image {
                                source: "../icons/chevron.svg"
                                anchors.right: parent.right
                                anchors.top: parent.top
                                anchors.margins: 16
                                opacity: tile.inspecting ? 1 : 0
                                rotation: tile.inspecting ? 0 : -90
                                Behavior on opacity { NumberAnimation { duration: 180 } }
                                Behavior on rotation { NumberAnimation { duration: 260; easing.type: Easing.OutCubic } }
                            }
                        }
                        contentItem: ColumnLayout {
                            LabelText {
                                Layout.fillWidth: true
                                Layout.rightMargin: 18
                                text: tile.text
                                font.pixelSize: 16
                                font.weight: Font.DemiBold
                                maximumLineCount: 2
                                wrapMode: Text.Wrap
                            }
                            LabelText {
                                visible: !page.preview
                                Layout.fillWidth: true
                                font.pixelSize: Theme.sizeCaption
                                color: Theme.muted
                                text: page.preview ? "" : tile.modelData.missing?.length ? I18n.tr("Missing files")
                                    : tile.modelData.blocked ? I18n.tr("Unavailable")
                                    : Number(tile.modelData.parts.reduce((sum, part) => sum + part[3], 0).toFixed(1)) + " GiB"
                            }
                            Item { Layout.fillHeight: true }
                            RowLayout {
                                SceneIcon { sceneIndex: tile.index }
                                Item { Layout.fillWidth: true }
                                StoppingLabel {
                                    id: tileStopLabel
                                    visible: tile.pending && page.stopping
                                    Layout.preferredHeight: 22
                                }
                                RollingDigits {
                                    visible: tile.pending && !page.stopping
                                    readonly property int seconds: visible ? page.backend.elapsedSeconds : 0
                                    timeText: visible ? String(Math.floor(seconds / 60)).padStart(2, "0") + ":" + String(seconds % 60).padStart(2, "0") : ""
                                }
                                AbstractButton {
                                    id: toggle
                                    objectName: "sceneSwitch-" + tile.modelData.id
                                    visible: !tile.pending
                                    enabled: !page.loading && !page.backend.busy
                                    checked: page.backend.activeProfile?.id === tile.modelData.id
                                    checkable: false
                                    Accessible.role: Accessible.CheckBox
                                    Accessible.name: I18n.tr(checked ? "Stop" : "Start") + " · " + tile.text
                                    onClicked: page.toggleProfile(tile.modelData.id)
                                    implicitWidth: 46
                                    implicitHeight: 30
                                    Layout.rightMargin: -4
                                    contentItem: Item {
                                        RSwitchTrack {
                                            anchors.centerIn: parent
                                            checked: toggle.checked
                                            focused: toggle.visualFocus
                                            position: checked !== toggle.mirrored ? 1 : 0
                                            scale: toggle.down ? 0.95 : 1
                                            Behavior on scale { NumberAnimation { duration: 120 } }
                                            Behavior on position { SpringAnimation { spring: 4.5; damping: 0.38; epsilon: 0.002 } }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
            LabelText {
                visible: !page.selection
                color: Theme.muted
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                text: I18n.tr("Select a card to view details. Use its switch to start or stop the profile.")
            }
            Card {
                id: details
                objectName: "sceneDetails"
                Layout.fillWidth: true
                visible: !!page.selection
                padding: 22
                spacing: 6
                readonly property string sceneId: page.selection?.id || ""
                readonly property var tones: ({
                    chat: "#789cf5", coder: "#789cf5", vision: "#789cf5", image: "#a68be8", video: "#ef997b",
                    asr: "#58bfa8", tts: "#65b9d8", ocr: "#ddb568", embedding: "#8889da", rerank: "#8889da", music: "#d989a9"
                })
                property real meterTime: 700
                onSceneIdChanged: if (sceneId) entrance.restart()
                transform: Translate { id: rise }
                ParallelAnimation {
                    id: entrance
                    NumberAnimation { target: rise; property: "y"; from: 12; to: 0; duration: 340; easing.type: Easing.OutCubic }
                    NumberAnimation { target: details; property: "opacity"; from: 0.24; to: 1; duration: 260; easing.type: Easing.OutCubic }
                    NumberAnimation { target: details; property: "meterTime"; from: 0; to: 700; duration: 700 }
                }
                RowLayout {
                    Layout.fillWidth: true
                    Layout.bottomMargin: 10
                    spacing: 10
                    SceneIcon {
                        sceneIndex: Math.max(0, page.backend.sceneProfiles.findIndex(entry => entry.id === details.sceneId))
                        scale: 0.84
                    }
                    LabelText {
                        Layout.fillWidth: true
                        font.pixelSize: 19
                        font.weight: Font.DemiBold
                        text: I18n.tr(page.selection?.title || "")
                    }
                    LabelText {
                        visible: !page.preview
                        color: Theme.muted
                        font.pixelSize: 13
                        text: I18n.tr(page.selection?.parts.length === 1 ? "%1 model" : "%1 models", page.selection?.parts.length || 0)
                    }
                    LabelText {
                        visible: !page.preview
                        font.pixelSize: 18
                        font.weight: Font.DemiBold
                        font.features: ({"tnum":1})
                        text: page.selectedMemory.toFixed(1) + " GiB"
                    }
                }
                LabelText {
                    Layout.fillWidth: true
                    visible: !page.preview && !!text
                    wrapMode: Text.Wrap
                    font.pixelSize: 13
                    color: Theme.muted
                    text: page.selection?.exclusive ? I18n.tr("Runs on its own · %1 GiB including system memory", page.selectedTotal.toFixed(1))
                        : page.selection?.limit && page.selectedTotal > page.selection.limit ? I18n.tr("Estimated usage of %1 GiB exceeds the %3 GiB limit by %2 GiB.", page.selectedTotal.toFixed(1),
                            (page.selectedTotal - page.selection.limit).toFixed(1), page.selection.limit) : ""
                }
                LabelText {
                    Layout.fillWidth: true
                    visible: !!page.selection?.missing?.length || !!page.selection?.blocked
                    wrapMode: Text.Wrap
                    color: Theme.errorText
                    text: page.selection?.blocked ? I18n.tr(page.selection.blocked)
                        : visible ? I18n.tr("Missing recipes or model files (%1)", page.selection.missing.join(", ")) : ""
                }
                Repeater {
                    model: !page.preview && page.selection ? [[I18n.tr("Model"), "", I18n.tr("Engine"), I18n.tr("Memory needed")]].concat(page.selection.parts) : []
                    delegate: RowLayout {
                        id: line
                        required property int index
                        required property var modelData
                        Layout.fillWidth: true
                        Layout.preferredHeight: index ? 36 : 26
                        spacing: 12
                        readonly property real share: index && page.selectedMemory > 0 ? Math.min(1, modelData[3] / page.selectedMemory) : 0
                        HoverHandler { id: rowHover }
                        LabelText {
                            Layout.fillWidth: true
                            text: line.modelData[0]
                            color: line.index ? Theme.text : Theme.muted
                            font.pixelSize: line.index ? 15 : 13
                            font.weight: Font.Medium
                        }
                        LabelText {
                            Layout.preferredWidth: details.width * 0.24
                            text: line.modelData[2]
                            font.pixelSize: line.index ? 14 : 13
                            color: Theme.muted
                        }
                        LabelText {
                            visible: meter.visible
                            Layout.preferredWidth: 60
                            horizontalAlignment: Text.AlignRight
                            font.pixelSize: 13
                            font.features: ({"tnum":1})
                            color: Theme.muted
                            text: (line.share * 100).toFixed(1) + "%"
                            opacity: line.index && rowHover.hovered ? 1 : 0
                            Behavior on opacity { NumberAnimation { duration: 150 } }
                        }
                        Rectangle {
                            id: meter
                            visible: details.width >= 680
                            Layout.preferredWidth: Math.min(220, details.width * 0.17)
                            implicitHeight: 6
                            radius: 3
                            opacity: line.index ? 1 : 0
                            color: Theme.dark ? "#1e2025" : "#e0e5ec"
                            readonly property color tone: details.tones[line.modelData[1]] || "#8799b5"
                            readonly property color ink: Theme.dark ? tone : Qt.darker(tone, 1.23)
                            readonly property real phase: Math.max(0, Math.min(1, (details.meterTime - 32 * (line.index - 1)) / 460))
                            Rectangle {
                                height: parent.height
                                radius: parent.radius
                                width: meter.width * line.share * (1 - Math.pow(1 - meter.phase, 3))
                                gradient: Gradient {
                                    orientation: Gradient.Horizontal
                                    GradientStop { position: 0; color: Qt.darker(meter.ink, 1.12) }
                                    GradientStop { position: 1; color: Qt.tint(meter.ink, "#22ffffff") }
                                }
                                Rectangle {
                                    anchors.fill: parent
                                    radius: parent.radius
                                    gradient: Gradient {
                                        GradientStop { position: 0; color: "#33ffffff" }
                                        GradientStop { position: 0.48; color: "transparent" }
                                    }
                                }
                            }
                        }
                        LabelText {
                            Layout.preferredWidth: 106
                            font.features: ({"tnum":1})
                            font.pixelSize: line.index ? 14 : 13
                            font.weight: Font.Medium
                            horizontalAlignment: Text.AlignRight
                            text: line.index ? line.modelData[3].toFixed(1) + " GiB" : line.modelData[3]
                            color: line.index ? Theme.text : Theme.muted
                        }
                    }
                }
                GridLayout {
                    visible: page.preview
                    Layout.fillWidth: true
                    columns: body.width < 520 ? 1 : 3
                    columnSpacing: 16
                    Repeater {
                        model: page.preview && page.selection ? [
                            [I18n.tr("Models in this profile"), I18n.tr(page.selection.parts.length === 1 ? "%1 model" : "%1 models", page.selection.parts.length)],
                            [I18n.tr("Total memory"), page.selection.memory.toFixed(2) + " G"],
                            [I18n.tr("Storage incl. engines"), page.selection.disk.toFixed(2) + " G"]
                        ] : []
                        ColumnLayout {
                            id: summary
                            required property var modelData
                            Layout.fillWidth: true
                            Layout.preferredWidth: 1
                            spacing: 3
                            LabelText { Layout.fillWidth: true; text: summary.modelData[0]; color: Theme.muted; font.pixelSize: 13 }
                            LabelText { Layout.fillWidth: true; text: summary.modelData[1]; font.weight: Font.Medium; font.pixelSize: 17 }
                        }
                    }
                }
                Repeater {
                    model: page.preview && page.selection ? page.selection.parts : []
                    delegate: RowLayout {
                        id: line
                        required property int index
                        required property var modelData
                        Layout.fillWidth: true
                        Layout.preferredHeight: 30
                        spacing: 12
                        LabelText { text: String(line.index + 1).padStart(2, "0"); color: Theme.muted; font.pixelSize: 12 }
                        LabelText { Layout.fillWidth: true; text: line.modelData.name; font.weight: Font.Medium }
                        LabelText {
                            visible: !!line.modelData.engine
                            horizontalAlignment: Text.AlignRight
                            text: line.modelData.engine || ""
                            color: Theme.muted
                        }
                    }
                }
                LabelText {
                    Layout.fillWidth: true
                    wrapMode: Text.Wrap
                    color: Theme.muted
                    font.pixelSize: 13
                    readonly property var totals: page.preview ? page.backend.sceneTotals : null
                    visible: !!totals
                    text: !totals ? "" : I18n.tr("All profiles · shared models counted once") + "   " + I18n.tr("%1 models", totals.count)
                        + "   ·   " + I18n.tr("Total memory") + " " + totals.memory.toFixed(2) + " G"
                        + "   ·   " + I18n.tr("Storage incl. engines") + " " + totals.disk.toFixed(2) + " G"
                }
            }
        }
    }
}
