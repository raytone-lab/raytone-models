import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import ".."
import "../components"
import "../logic.js" as Logic

ColumnLayout {
    id: page
    readonly property string readingFont: I18n.language.startsWith("zh") && Qt.platform.os === "osx" ? "PingFang SC" : Theme.font
    component SectionHeading: DialogText {
        heading: true
        font.family: page.readingFont
        font.pixelSize: 16
        font.weight: Font.DemiBold
        Layout.topMargin: 12
        Layout.bottomMargin: 4
    }
    component ReadingRows: Repeater {
        required property string copyText
        model: copyText.trim().split(/\n\s*\n/).filter(Boolean)
        delegate: GridLayout {
            id: entry
            required property string modelData
            readonly property int separator: modelData.indexOf("\t")
            readonly property string value: modelData.slice(separator + 1)
            readonly property bool command: value.startsWith("raytone-models ")
            Layout.fillWidth: true
            Layout.bottomMargin: 4
            columns: parent.width < 420 ? 1 : 2
            columnSpacing: 16
            rowSpacing: 2
            DialogText {
                visible: entry.separator > 0
                Layout.alignment: Qt.AlignTop
                Layout.preferredWidth: 96
                Layout.fillWidth: false
                text: entry.modelData.slice(0, entry.separator)
                font.family: page.readingFont
                font.pixelSize: 13
                font.weight: Font.Medium
                lineHeightMode: Text.FixedHeight
                lineHeight: 21
            }
            DialogText {
                text: entry.command ? entry.value : entry.value.replace(/(\d) (GiB|MiB|GB|MB)\b/g, "$1\u00a0$2")
                font.family: entry.command ? Theme.mono : page.readingFont
                font.pixelSize: entry.command ? 12 : 13
                color: Theme.dark ? "#d3d9e4" : "#364153"
                lineHeightMode: Text.FixedHeight
                lineHeight: 21
            }
        }
    }
    property var backend
    readonly property string featuredRecipeId: "raytone-studio"
    readonly property var displayedRecipes: {
        var recipes = backend.recipes.filter(function (recipe) { return recipe.id !== "qwen38-27b-coder" })
        var index = recipes.findIndex(function (recipe) { return recipe.id === page.featuredRecipeId })
        return index > 0 ? [recipes[index]].concat(recipes.slice(0, index), recipes.slice(index + 1)) : recipes
    }
    readonly property var summaries: ({
        "raytone-studio": I18n.tr("Run Inkling-2 Mini and pi-H3 together for chat and video with sound."),
        "inkling2-mini": I18n.tr("A 256K context window for long conversations and agent tasks."),
        "minicpm5-2b": I18n.tr("Lightweight chat and short tool calls, with thinking disabled."),
        "muse-glimmer-30b": I18n.tr("Long conversations with a 128K context window and DFlash decoding."),
        "nemotron-35-lightning": I18n.tr("Reasoning and tool calls with 3B active parameters."),
        "pi-h3": I18n.tr("Generate video with sound from text using two or four sampling steps.")
    })
    readonly property var shortTitles: ({
        "inkling2-mini": "Inkling-2 Mini",
        "minicpm5-2b": "MiniCPM5-2B",
        "muse-glimmer-30b": "Muse Glimmer 30B",
        "nemotron-35-lightning": "Nemotron 3.5 Lightning",
        "pi-h3": "MiniMax H3"
    })
    spacing: 16

    PageHeader {
        title: I18n.tr("Recipes")
        subtitle: I18n.tr("Curated by Raytone AI Lab. Models, engines and parameters tested together on this machine.")
        Pill {
            text: I18n.tr("%1 running", page.backend.instances.filter(function (i) { return i.ready }).length)
            kind: "active"
            visible: page.backend.instances.length > 0
        }
    }

    Text {
        visible: page.displayedRecipes.length === 0
        text: page.backend.refusedRecipes.length ? I18n.tr("No recipe passed its signature check.") : I18n.tr("No recipes available.")
        color: Theme.muted
        font.family: Theme.font
        font.pixelSize: Theme.sizeBody
    }

    Flickable {
        id: recipesScroll
        Layout.fillWidth: true
        Layout.fillHeight: true
        contentWidth: width
        contentHeight: grid.implicitHeight + 24
        flickableDirection: Flickable.VerticalFlick
        boundsBehavior: Flickable.StopAtBounds
        clip: true
        WheelHandler {
            parent: recipesScroll
            target: null
            acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
            onWheel: event => {
                const delta = event.pixelDelta.y || event.angleDelta.y / 120
                            * Qt.styleHints.wheelScrollLines * wheelFont.lineSpacing
                if (!delta) return
                const top = recipesScroll.originY
                const end = top + Math.max(0, recipesScroll.contentHeight + recipesScroll.bottomMargin - recipesScroll.height)
                recipesScroll.cancelFlick()
                recipesScroll.contentY = Math.max(top, Math.min(end, recipesScroll.contentY - delta))
                event.accepted = true
            }
        }
        FontMetrics { id: wheelFont; font.family: Theme.font; font.pixelSize: Theme.sizeBody }
        ScrollBar.vertical: RScrollBar {}
        CardGrid {
            id: grid
            uniformCellHeights: false
            firstUniformIndex: page.displayedRecipes[0]?.id === page.featuredRecipeId ? 1 : 0
            x: 7; y: 6
            width: recipesScroll.width - 20
            columns: width >= 880 ? 3 : width >= 570 ? 2 : 1
            columnSpacing: 14
            rowSpacing: 14
            Repeater {
                model: page.displayedRecipes.length
                delegate: Card {
                    id: card
                    property Loader studioArt: Loader {
                        parent: card
                        anchors.fill: parent
                        anchors.margins: 1
                        z: 0
                        active: card.featured
                        sourceComponent: StudioCover {
                            radius: card.radius - 1
                            inView: recipesScroll.contentY < card.y + grid.y + card.height
                        }
                    }
                    required property int index
                    readonly property var modelData: page.displayedRecipes[index] || ({})
                    readonly property bool featured: modelData.id === page.featuredRecipeId
                    readonly property bool member: !featured && page.displayedRecipes[0]?.id === page.featuredRecipeId && (modelData.components || []).some(part => page.displayedRecipes[0].components.some(entry => entry.served_name === part.served_name))
                    Layout.columnSpan: featured ? grid.columns : 1
                    readonly property string titleSource: modelData.id === page.featuredRecipeId ? "Raytone Text & Video" : modelData.title
                    readonly property string displayTitle: I18n.tr(titleSource)
                    readonly property string action: Logic.recipeAction(modelData)
                    readonly property bool fetching: page.backend.fetching[modelData.id] === true
                    readonly property bool changing: page.backend.busy === "recipe:" + modelData.id
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.minimumHeight: featured ? implicitHeight : Math.max(216, grid.tallest)
                    Layout.preferredWidth: 1
                    fillContentHeight: true
                    highlighted: modelData.running
                    readonly property color secondaryInk: featured ? "#bcc6d8" : Theme.muted
                    border.color: featured ? "#151c2c" : Theme.glassEdge
                    readonly property string componentsText: (modelData.components || []).map(component => I18n.isolate(component.served_name) + " / " + I18n.tr(component.role)).join("  +  ")
                    padding: featured ? 20 : 16
                    spacing: featured ? 9 : 8
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 8
                        Layout.minimumHeight: 32
                        Rectangle {
                            implicitWidth: 34
                            implicitHeight: 34
                            radius: Theme.radiusCallout
                            color: card.featured ? "transparent" : Theme.surface
                            border.color: card.featured ? "transparent" : Theme.panelBorder
                            Image { anchors.centerIn: parent; width: 30; height: 30; visible: card.featured; source: visible ? "../brand/raytone-symbol-reverse.svg" : ""; fillMode: Image.PreserveAspectFit }
                            visible: mark.brand !== ""
                            ModelLogo { id: mark; visible: !card.featured; anchors.centerIn: parent; modelName: card.modelData.id || ""; extent: 23 }
                        }
                        Text {
                            visible: card.featured || card.member
                            text: card.featured ? "RAYTONE STUDIO" : I18n.tr("Studio component")
                            font.family: Theme.font
                            font.pixelSize: Theme.sizeCaption
                            font.weight: Font.DemiBold
                            font.letterSpacing: card.featured ? 1.4 : 0
                            color: card.secondaryInk
                        }
                        Item { Layout.fillWidth: true }
                        Pill {
                            inverse: card.featured
                            text: card.changing ? (card.action === "stop" ? I18n.tr("Stopping…") : I18n.tr("Starting…"))
                                : card.modelData.running ? I18n.tr("Running") : card.fetching ? I18n.tr("Downloading…")
                                : card.action === "conflict" ? I18n.tr("Conflict") : card.modelData.state === "ready" ? I18n.tr("Ready") : I18n.tr("Not downloaded")
                            kind: card.changing || card.fetching ? "pending"
                                : card.modelData.running ? "active" : card.action === "conflict" ? "error"
                                : card.modelData.state === "ready" ? "ready" : "neutral"
                        }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        spacing: card.featured ? 7 : 4
                        Text {
                            id: titleText
                            text: page.shortTitles[card.modelData.id] || card.displayTitle
                            color: card.featured ? "white" : Theme.text
                            font.family: Theme.font
                            font.pixelSize: card.featured ? 25 : Theme.sizeCard
                            font.weight: card.featured ? Font.Bold : Font.DemiBold
                            Layout.fillWidth: true
                            wrapMode: Text.Wrap
                            maximumLineCount: 2
                            elide: Text.ElideRight
                            HoverHandler { id: titleHover }
                            RTip { visible: titleHover.hovered && titleText.truncated; text: card.displayTitle }
                        }
                        Text {
                            Layout.fillWidth: true
                            text: card.componentsText
                            visible: !composition.visible
                            color: card.secondaryInk
                            font.family: Theme.font
                            font.pixelSize: Theme.sizeControl
                            elide: Text.ElideRight
                            horizontalAlignment: Text.AlignLeft
                        }
                        Text {
                            visible: card.featured
                            Layout.fillWidth: true
                            text: page.summaries[card.modelData.id] || I18n.tr(card.modelData.description || "")
                            color: card.secondaryInk
                            font.family: Theme.font
                            font.pixelSize: Theme.sizeControl
                            wrapMode: Text.Wrap
                            maximumLineCount: 2
                            elide: Text.ElideRight
                        }
                        Item { Layout.fillHeight: true }
                    }
                    Popup {
                        id: details
                        parent: Overlay.overlay
                        anchors.centerIn: parent
                        width: Math.min(684, parent.width - 40)
                        padding: 24
                        modal: true
                        focus: true
                        enter: ModalEnter {}
                        onAboutToShow: notesScroll.contentY = 0
                        Overlay.modal: GlassOverlay {}
                        background: ModalSurface {}
                        exit: Transition { NumberAnimation { property: "opacity"; to: 0; duration: 110 } }
                        contentItem: ColumnLayout {
                            spacing: 16
                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 12
                                ModelLogo { modelName: card.modelData.id || ""; extent: 34; visible: brand !== "" }
                                ColumnLayout {
                                    spacing: 4
                                    DialogText { heading: true; font.pixelSize: Theme.sizeFeatured; text: card.displayTitle; maximumLineCount: 2; elide: Text.ElideRight }
                                    DialogText { font.pixelSize: Theme.sizeCaption; text: I18n.tr("RAYTONE AI LAB · SIGNED RECIPE") }
                                }
                            }
                            Flickable {
                                id: notesScroll
                                Layout.fillWidth: true
                                implicitHeight: Math.min(560, Math.max(80, details.parent.height - 220), body.implicitHeight)
                                contentHeight: body.implicitHeight
                                contentWidth: width
                                boundsBehavior: Flickable.StopAtBounds
                                clip: true
                                ScrollBar.vertical: RScrollBar {}
                                ColumnLayout {
                                    id: body
                                    width: notesScroll.width - 12
                                    spacing: 8
                                    Pane {
                                        Layout.fillWidth: true
                                        padding: 14
                                        background: Rectangle {
                                            radius: Theme.radiusCallout
                                            color: Theme.dark ? Theme.insetSurface : Qt.rgba(0, 0, 0, 0.075)
                                        }
                                        contentItem: GridLayout {
                                            id: summaryGrid
                                            columns: notesScroll.width < 430 ? 1 : parts.count === 2 && notesScroll.width >= 510 ? 3 : 2
                                            uniformCellWidths: parts.count > 2
                                            columnSpacing: 16
                                            rowSpacing: 16
                                                Repeater {
                                                    id: parts
                                                    model: details.visible ? card.modelData.components : []
                                                    RowLayout {
                                                        required property var modelData
                                                        Layout.fillWidth: true
                                                        Layout.preferredWidth: 1
                                                        spacing: 10
                                                        ModelLogo { modelName: modelData.served_name; extent: 28; visible: brand !== "" }
                                                        ColumnLayout {
                                                            Layout.fillWidth: true
                                                            spacing: 3
                                                            DialogText { heading: true; text: modelData.served_name; font.pixelSize: 15 }
                                                            DialogText { text: I18n.tr(modelData.role); font.pixelSize: Theme.sizeCaption; color: Theme.insetText }
                                                        }
                                                    }
                                                }
                                            RowLayout {
                                                Layout.columnSpan: summaryGrid.columns === 2 && parts.count % 2 === 0 ? 2 : 1
                                                Layout.alignment: Qt.AlignLeft | Qt.AlignVCenter
                                                spacing: 20
                                                Rectangle { visible: summaryGrid.columns > 1 && (summaryGrid.columns === 3 || parts.count % 2 === 1); implicitWidth: 1; implicitHeight: 32; color: Qt.alpha(Theme.text, 0.16) }
                                                ResourceValue { label: I18n.tr("Memory"); amount: card.modelData.memory_gib; caption: Theme.insetText }
                                                ResourceValue { label: I18n.tr("Disk"); amount: card.modelData.disk_gib; caption: Theme.insetText }
                                            }
                                        }
                                    }
                                    SectionHeading { visible: notes.count > 0; text: I18n.tr("Recipe notes") }
                                    ReadingRows { id: notes; copyText: details.visible ? I18n.tr(card.modelData.description || "") : "" }
                                    Rectangle { visible: sources.count && notes.count; Layout.fillWidth: true; Layout.topMargin: 6; implicitHeight: 1; color: Theme.border }
                                    SectionHeading { visible: sources.count > 0; text: I18n.tr("Model sources") }
                                    ReadingRows { id: sources; copyText: details.visible ? I18n.tr(card.modelData.source || "") : "" }
                                }
                            }
                            RButton { Layout.alignment: Qt.AlignRight; Layout.minimumWidth: 88; text: I18n.tr("Close"); onClicked: details.close() }
                        }
                    }
                    Item {
                        Layout.fillWidth: true
                        implicitHeight: Math.max(memory.implicitHeight, disk.implicitHeight)
                        ResourceValue { id: memory; featured: card.featured; width: Math.min(card.featured ? 134 : 164,parent.width / 2); label: I18n.tr("Memory"); amount: card.modelData.memory_gib }
                        ResourceValue { id: disk; featured: card.featured; x: memory.width; width: memory.width; label: I18n.tr("Disk"); amount: card.modelData.disk_gib }
                        Row {
                            id: composition
                            anchors.right: parent.right
                            anchors.verticalCenter: parent.verticalCenter
                            visible: card.featured && card.width >= 760 && countFits
                            readonly property bool countFits: (card.modelData.components || []).length * 166 <= parent.width - memory.width - disk.width
                            spacing: 10
                            Repeater {
                                model: card.featured ? card.modelData.components : []
                                Rectangle {
                                    required property var modelData
                                    width: 156
                                    height: 40
                                    color: "#99132642"
                                    border.color: "#26ffffff"
                                    radius: Theme.radiusOption
                                    RowLayout {
                                        anchors.centerIn: parent
                                        spacing: 8
                                        ModelLogo { modelName: modelData.served_name; extent: 21; darkBackground: true }
                                        Text { text: modelData.served_name; font.family: Theme.font; font.pixelSize: Theme.sizeControl; font.weight: Font.DemiBold; color: "#f1f5fc" }
                                    }
                                }
                            }
                        }
                    }
                    Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: card.featured ? "#28ffffff" : Theme.border }
                    RowLayout {
                        Layout.fillWidth: true
                        RButton {
                            variant: "plain"
                            inverse: card.featured
                            Layout.leftMargin: -10
                            leftPadding: 10
                            rightPadding: 10
                            text: I18n.tr("Details")
                            onClicked: details.open()
                        }
                        Text {
                            id: sourceText
                            text: card.action === "conflict"
                                ? I18n.tr("Another instance serves %1. Stop it on Running to start this recipe.", card.modelData.conflicts.join(", "))
                                : ""
                            color: card.action === "conflict" ? (card.featured ? "#ffb8af" : Theme.errorText) : card.secondaryInk
                            font.family: Theme.font
                            font.pixelSize: Theme.sizeCaption
                            wrapMode: Text.Wrap
                            maximumLineCount: 2
                            elide: Text.ElideRight
                            Layout.fillWidth: true
                            HoverHandler { id: sourceHover }
                            RTip { visible: sourceHover.hovered && sourceText.truncated; text: sourceText.text }
                        }
                        RButton {
                            id: downloadButton
                            Layout.minimumWidth: Math.max(78, downloadLabel.advanceWidth + 26)
                            visible: card.action === "download"
                            variant: "download"
                            inverse: card.featured
                            text: card.fetching ? "" : downloadLabel.text
                            Accessible.name: card.fetching ? I18n.tr("Downloading…") : downloadLabel.text
                            enabled: !card.fetching
                            opacity: 1
                            TextMetrics { id: downloadLabel; font: downloadButton.font; text: I18n.tr("Download") }
                            Canvas {
                                anchors.centerIn: parent
                                width: 18
                                height: 18
                                visible: card.fetching
                                readonly property color ink: Theme.ink
                                onInkChanged: requestPaint()
                                onVisibleChanged: if (visible) requestPaint()
                                onPaint: {
                                    const brush = getContext("2d")
                                    brush.reset()
                                    brush.lineWidth = 2
                                    brush.lineCap = "round"
                                    brush.strokeStyle = ink
                                    brush.beginPath()
                                    brush.arc(9, 9, 7, 0, Math.PI * 1.45)
                                    brush.stroke()
                                }
                                RotationAnimator on rotation {
                                    running: card.fetching
                                    from: 0
                                    to: 360
                                    duration: 850
                                    loops: Animation.Infinite
                                }
                            }
                            onClicked: page.backend.fetchRecipe(card.modelData.id)
                        }
                        Button {
                            id: runSwitch
                            objectName: "recipe:" + card.modelData.id
                            visible: card.action !== "download"
                            enabled: page.backend.busy === "" && !card.fetching && card.action !== "conflict"
                            // Render the backend's state through completion instead of flipping on click.
                            checkable: false
                            checked: card.action === "stop"
                            implicitWidth: 52
                            implicitHeight: 36
                            padding: 0
                            hoverEnabled: true
                            ActionHover {}
                            Accessible.role: Accessible.CheckBox
                            Accessible.checkable: true
                            Accessible.checked: checked
                            Accessible.name: I18n.tr("Run %1", card.displayTitle)
                            RTip { visible: runSwitch.enabled && (runSwitch.hovered || runSwitch.visualFocus); text: runSwitch.checked ? I18n.tr("Stop") : I18n.tr("Start") }
                            background: null
                            contentItem: Item {
                                RSwitchTrack {
                                    anchors.right: parent.right
                                    anchors.verticalCenter: parent.verticalCenter
                                    checked: runSwitch.checked
                                    focused: runSwitch.visualFocus
                                    position: runSwitch.checked !== runSwitch.mirrored ? 1 : 0
                                    Behavior on position { SpringAnimation { spring: 4.5; damping: 0.36; epsilon: 0.002 } }
                                }
                            }
                            onClicked: page.backend.act("recipe:" + card.modelData.id,
                                                       ["recipe", card.action, card.modelData.id, "--json"],
                                                       ...(card.action === "apply" ? ["Starting %1", card.displayTitle] : ["Stopped"]))
                        }
                    }
                }
            }
        }
    }
}
