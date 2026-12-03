import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import ".."
import "../components"
import "../logic.js" as Logic

ColumnLayout {
    id: page
    property var backend
    readonly property string featuredRecipeId: "raytone-studio"
    readonly property var displayedRecipes: {
        var recipes = backend.recipes.filter(function (recipe) { return recipe.id !== "qwen38-27b-coder" })
        var index = recipes.findIndex(function (recipe) { return recipe.id === page.featuredRecipeId })
        return index > 0 ? [recipes[index]].concat(recipes.slice(0, index), recipes.slice(index + 1)) : recipes
    }
    spacing: 18

    PageHeader {
        title: I18n.tr("Recipes")
        subtitle: I18n.tr("Curated by Raytone AI Lab. Models, engines and parameters tested together on this machine.")
        Pill {
            text: I18n.tr("%1 running", page.backend.instances.filter(function (i) { return i.ready }).length)
            kind: "ready"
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
        contentHeight: grid.implicitHeight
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
        GridLayout {
            id: grid
            width: recipesScroll.width
            columns: 2
            uniformCellWidths: true
            columnSpacing: 16
            rowSpacing: 16
            Repeater {
                model: page.displayedRecipes
                delegate: Card {
                    id: card
                    required property var modelData
                    required property int index
                    readonly property string titleSource: modelData.id === page.featuredRecipeId ? "Raytone Text & Video" : modelData.title
                    readonly property string displayTitle: I18n.tr(titleSource)
                    readonly property string action: Logic.recipeAction(modelData)
                    readonly property bool fetching: page.backend.fetching[modelData.id] === true
                    readonly property bool changing: page.backend.busy === "recipe:" + modelData.id
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.columnSpan: index === 0 ? 2 : 1
                    Layout.preferredWidth: 1
                    fillContentHeight: true
                    highlighted: modelData.running
                    spacing: 10
                    RowLayout {
                        Layout.fillWidth: true
                        Text {
                            text: I18n.tr("RAYTONE AI LAB · SIGNED RECIPE")
                            color: Theme.muted
                            font.family: Theme.font
                            font.pixelSize: Theme.sizeDense
                            font.letterSpacing: I18n.rightToLeft ? 0 : 1.4
                            font.weight: Font.Bold
                            elide: Text.ElideRight
                            Layout.fillWidth: true
                        }
                        Pill {
                            text: card.changing ? (card.action === "stop" ? I18n.tr("Stopping…") : I18n.tr("Starting…"))
                                : card.modelData.running ? I18n.tr("Running") : card.fetching ? I18n.tr("Downloading…")
                                : card.action === "conflict" ? I18n.tr("Conflict") : card.modelData.state === "ready" ? I18n.tr("Ready") : I18n.tr("Not downloaded")
                            kind: card.changing || card.fetching ? "pending"
                                : card.modelData.running || card.modelData.state === "ready" && card.action !== "conflict" ? "ready"
                                : card.action === "conflict" ? "error" : "neutral"
                        }
                    }
                    Text {
                        // Bounded, like the description and the source line below. A card has to
                        // keep room for its Apply button whatever the recipe says, and these three
                        // are the only unbounded text on it -- the trio's title is 69 characters,
                        // which is three lines on a half-width card. What is cut is on hover, so
                        // the bound costs nothing that cannot be got back.
                        id: titleText
                        text: card.displayTitle
                        color: Theme.text
                        font.family: Theme.font
                        font.pixelSize: card.index === 0 ? Theme.sizeFeatured : Theme.sizeCard
                        font.weight: Font.Bold
                        wrapMode: Text.Wrap
                        maximumLineCount: 2
                        elide: Text.ElideRight
                        Layout.fillWidth: true
                        verticalAlignment: Text.AlignTop
                        readonly property int titleHeight: card.index === 0 ? implicitHeight : 2 * Math.ceil(titleMetrics.height) + 1
                        Layout.minimumHeight: titleHeight
                        Layout.preferredHeight: titleHeight
                        Layout.maximumHeight: titleHeight
                        FontMetrics { id: titleMetrics; font: titleText.font }
                        HoverHandler { id: titleHover }
                        ToolTip.visible: titleHover.hovered && titleText.truncated
                        ToolTip.text: titleText.text
                    }
                    Text {
                        // Only the featured card shows this, and it runs to 917 characters on the
                        // trio -- a wall of text where the card is meant to be a summary.
                        id: descriptionText
                        text: I18n.tr(card.modelData.description || "")
                        visible: text !== "" && card.index === 0
                        color: Theme.muted
                        font.family: Theme.font
                        font.pixelSize: Theme.sizeBody
                        wrapMode: Text.Wrap
                        maximumLineCount: 3
                        elide: Text.ElideRight
                        Layout.fillWidth: true
                        HoverHandler { id: descriptionHover }
                        ToolTip.visible: descriptionHover.hovered && descriptionText.truncated
                        ToolTip.text: descriptionText.text
                    }
                    Flow {
                        id: facts
                        // A Flow, not a RowLayout. Card's content column is anchored to both sides
                        // of the card, so the column cannot be widened by what is in it -- what
                        // overflowed was this row: without Layout.fillWidth a RowLayout takes its
                        // implicit width and the layout cannot shrink it below that, and the
                        // component list is the widest thing on a card (monospace, one entry per
                        // component). Nothing here clips, so it simply drew on top of the next
                        // card, and the scroller pins contentWidth to the viewport, so there
                        // was no horizontal scroll to reach it either. Narrowing the window made it
                        // worse rather than better: still nothing could shrink, so the memory and
                        // disk figures went off the edge instead.
                        //
                        // Giving the list Layout.fillWidth also stops the overflow, but then the
                        // two figures keep their implicit widths and the list gets whatever is
                        // left -- a sliver, two or three characters wide on a half-width card. A
                        // Flow instead moves the figures to the next line whole and leaves the list
                        // the full width, which is also the existing look when it all fits.
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        spacing: 18
                        Text {
                            // width, not Layout.fillWidth: a Flow positions its children at their
                            // own widths rather than distributing space, so capping it here is what
                            // makes the list wrap instead of overflow. implicitWidth is the
                            // unwrapped width and does not depend on width, so this is not a loop.
                            width: Math.min(implicitWidth, facts.width)
                            text: (card.modelData.components || []).map(c => I18n.isolate(c.served_name) + " / " + I18n.tr(c.role)).join("  +  ")
                            color: Theme.text
                            font.family: Theme.mono
                            font.pixelSize: Theme.sizeControl
                            // Wrap, not WordWrap: it prefers the "  +  " separators and falls back
                            // to breaking inside an entry only when one does not fit at all, which
                            // is the right order but is not a promise that entries stay whole.
                            wrapMode: Text.Wrap
                        }
                        // capped the same way: a Flow does not shrink its children either, so
                        // without this the figures are what hangs over the next card once the row
                        // is narrow enough -- which is the thing this page must not do again
                        Text { width: Math.min(implicitWidth, facts.width); text: I18n.tr("<b>%1 GiB</b> memory", card.modelData.memory_gib); textFormat: Text.StyledText; wrapMode: Text.Wrap; color: Theme.text; font.family: Theme.font; font.pixelSize: Theme.sizeBody }
                        Text { width: Math.min(implicitWidth, facts.width); text: I18n.tr("<b>%1 GiB</b> disk", card.modelData.disk_gib); textFormat: Text.StyledText; wrapMode: Text.Wrap; color: Theme.text; font.family: Theme.font; font.pixelSize: Theme.sizeBody }
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        Text {
                            // Bound the source text so it leaves room for the action control.
                            id: sourceText
                            text: card.action === "conflict"
                                ? I18n.tr("Another instance serves %1. Stop it on Running to start this recipe.", card.modelData.conflicts.join(", "))
                                : I18n.tr(card.modelData.source || "")
                            color: card.action === "conflict" ? Theme.errorText : Theme.muted
                            font.family: Theme.font
                            font.pixelSize: Theme.sizeCaption
                            wrapMode: Text.Wrap
                            maximumLineCount: 2
                            elide: Text.ElideRight
                            Layout.fillWidth: true
                            HoverHandler { id: sourceHover }
                            ToolTip.visible: sourceHover.hovered && sourceText.truncated
                            ToolTip.text: sourceText.text
                        }
                        RButton {
                            visible: card.action === "download"
                            variant: "primary"
                            text: card.fetching ? I18n.tr("Downloading…") : I18n.tr("Download")
                            enabled: page.backend.busy === "" && !card.fetching
                            onClicked: page.backend.fetchRecipe(card.modelData.id)
                        }
                        Button {
                            id: runSwitch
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
                            ToolTip.visible: enabled && (hovered || visualFocus)
                            ToolTip.text: checked ? I18n.tr("Stop") : I18n.tr("Start")
                            background: null
                            contentItem: Item {
                                Rectangle {
                                    id: track
                                    anchors.right: parent.right
                                    anchors.verticalCenter: parent.verticalCenter
                                    width: 42
                                    height: 22
                                    opacity: runSwitch.enabled ? 1 : 0.55
                                    color: runSwitch.checked ? Theme.readyFill : Theme.raised
                                    border.color: runSwitch.visualFocus ? Theme.focus
                                                : runSwitch.checked ? Theme.readyText : Theme.border
                                    border.width: runSwitch.visualFocus ? 2 : 1
                                    Rectangle {
                                        width: 16
                                        height: 16
                                        anchors.verticalCenter: parent.verticalCenter
                                        x: runSwitch.checked !== runSwitch.mirrored ? track.width - width - 3 : 3
                                        color: runSwitch.checked ? Theme.readyText : Theme.muted
                                        Behavior on x { NumberAnimation { duration: 120; easing.type: Easing.OutCubic } }
                                    }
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
