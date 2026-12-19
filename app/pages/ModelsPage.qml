import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import ".."
import "../components"
import "../logic.js" as Logic

ColumnLayout {
    id: page
    property var backend
    signal discoverRequested()
    signal recipesRequested()
    property var pendingDelete: null
    function linkedRecipes(entry) {
        if (!entry.repo) return []
        const matches = backend.recipes.filter(recipe => recipe.id === entry.download?.recipe ||
            (recipe.components || []).some(part => {
                if (part.repo) return !!entry.snapshot && (part.snapshot === entry.snapshot || part.draft_snapshot === entry.snapshot)
                return part.model?.repo === entry.repo && (!part.model.revision || part.model.revision === entry.revision || backend.previewEnabled)
            }))
        return matches.map(recipe => recipe.id === "raytone-studio" ? I18n.tr("Raytone Text & Video") : I18n.tr(recipe.title || recipe.id))
    }
    property bool listMode: false
    readonly property int actionWidth: Math.max(76, Math.ceil(actionMetrics.advanceWidth(I18n.tr("Details"))) + 16)
    FontMetrics { id: actionMetrics; font.family: Theme.font; font.pixelSize: Theme.sizeControl; font.weight: Font.DemiBold }
    onListModeChanged: scroll.contentY = 0
    StopDialog {
        id: stopDialog
        onConfirmed: (name, key) => {
            if (page.backend.busy) return
            if (page.backend.instances.some(entry => entry.id === key && entry.served_name === name))
                page.backend.act("stop:" + key, ["stop", key, "--json"], "Stopped %1", name)
            else if (key === "ollama:" + name && page.backend.ollamaModels.some(entry => entry.name === name && entry.loaded))
                page.backend.act(key, ["ollama", "stop", name, "--json"], "Stopped %1", name)
        }
    }
    spacing: 18

    function runArgs(m) {
        // conservative settings until a recipe carries the model's own
        var name = Logic.servedName(m.repo)
        if (m.format === "gguf") {
            var g = Logic.ggufFiles(m)
            var gargs = ["start", m.repo + "@" + m.revision, "--engine", "llamacpp", "--name", name.replace(/-gguf$/, ""),
                         "--arg", "model-file=" + g.model, "--arg", "ctx-size=32768", "--arg", "n-gpu-layers=999",
                         "--arg", "flash-attn=on", "--arg", "jinja", "--json"]
            if (g.mmproj) gargs.splice(gargs.length - 1, 0, "--arg", "mmproj-file=" + g.mmproj)
            return gargs
        }
        if (/^iic\/funasr/i.test(m.repo))
            return ["start", m.repo + "@" + m.revision, "--engine", "funasr",
                    "--name", "funasr-zh", "--arg", "device=cpu", "--json"]
        if (/^Qwen\/Qwen3-TTS/i.test(m.repo))
            return ["start", m.repo + "@" + m.revision, "--engine", "qwen-tts",
                    "--name", "Qwen3-TTS", "--memory-gib", "12", "--json"]
        if (/^AceStep\/Ace-Step/i.test(m.repo))
            return ["start", m.repo + "@" + m.revision, "--engine", "acestep",
                    "--name", "Ace-Step1.5", "--memory-gib", "16", "--json"]
        var args = ["start", m.repo + "@" + m.revision, "--engine", "vllm", "--name", name,
                    "--arg", "gpu-memory-utilization=0.6", "--arg", "max-model-len=65536", "--arg", "enable-prefix-caching", "--json"]
        if (/qwen3\.?8/i.test(m.repo))
            args = args.concat(["--arg", "enable-auto-tool-choice", "--arg", "tool-call-parser=qwen3_coder", "--arg", "reasoning-parser=qwen3"])
        return args
    }

    property var responses: ({})
    readonly property var library: backend.models.concat(backend.ollamaModels)
    readonly property var filtered: library.filter(entry => [entry.repo, entry.name, entry.role, entry.format, entry.quant, I18n.tr(entry.role || "")].join(" ").toLowerCase().includes(filterField.text.trim().toLowerCase()))
    readonly property real diskBytes: library.reduce((sum, entry) => sum + (entry.size || 0), 0)

    component Metric: ColumnLayout {
        required property string label
        required property string value
        Layout.fillWidth: true
        Layout.preferredWidth: 1
        Layout.minimumWidth: 0
        spacing: 5
        Text {
            Layout.fillWidth: true
            horizontalAlignment: Text.AlignHCenter
            text: parent.label
            font.family: Theme.font
            font.pixelSize: Theme.sizeCaption
            color: Theme.muted
            elide: Text.ElideRight
        }
        Text {
            Layout.fillWidth: true
            horizontalAlignment: Text.AlignHCenter
            text: parent.value || "—"
            font.family: Theme.font
            font.pixelSize: Theme.sizeBody
            font.weight: Font.DemiBold
            color: text === "—" ? Theme.muted : Theme.text
            elide: Text.ElideRight
            HoverHandler { id: metricHover }
            RTip { visible: metricHover.hovered && parent.truncated; text: parent.text }
        }
    }

    PageHeader {
        title: I18n.tr("Local models")
        subtitle: I18n.plural(page.library.length, "%1 model", "%1 models") + "  ·  " + I18n.tr("Disk") + "  " + Logic.gib(page.diskBytes)
        RButton { text: I18n.tr("Recipes"); visible: page.library.length > 0; onClicked: page.recipesRequested() }
        RButton { text: I18n.tr("Discover"); visible: page.library.length > 0; variant: "primary"; onClicked: page.discoverRequested() }
    }

    RowLayout {
        Layout.fillWidth: true
        visible: page.library.length > 0
        Text { Layout.fillWidth: true; text: I18n.tr("%1 running", page.backend.instances.filter(entry => entry.ready && entry.engine !== "ollama" && page.backend.models.some(item => item.snapshot && item.snapshot === entry.snapshot)).length + page.backend.ollamaModels.filter(entry => entry.loaded).length); color: Theme.muted; font.family: Theme.font; font.pixelSize: Theme.sizeControl }
        TextField {
            id: filterField
            placeholderText: I18n.tr("Filter models")
            placeholderTextColor: Theme.muted
            color: Theme.text
            font.family: Theme.font
            font.pixelSize: Theme.sizeControl
            Layout.preferredWidth: 208
            implicitHeight: 36
            leftPadding: 32
            onTextChanged: scroll.contentY = 0
            Keys.onEscapePressed: clear()
            background: Rectangle {
                color: Theme.glassRaised
                radius: Theme.radiusOption
                border.color: filterField.activeFocus ? Theme.muted : Theme.border
                Image { x: 10; anchors.verticalCenter: parent.verticalCenter; source: Theme.icon("discover"); width: 15; height: 15 }
            }
        }
        SegmentedControl {
            labels: [I18n.tr("Cards"), I18n.tr("List")]
            currentIndex: page.listMode ? 1 : 0
            onSelected: index => page.listMode = index === 1
        }
    }

    StartPanel {
        visible: page.library.length === 0
        icon: "models"
        text: I18n.tr("Your model store is empty. Find a model on Discover, or download a recipe.")
        primary: I18n.tr("Discover")
        secondary: I18n.tr("Recipes")
        onPrimaryClicked: page.discoverRequested()
        onSecondaryClicked: page.recipesRequested()
    }

    Flickable {
        id: scroll
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        contentWidth: width
        contentHeight: grid.implicitHeight + 24
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: RScrollBar {}
        CardGrid {
            id: grid
            x: 2
            y: 3
            width: scroll.width - 14
            columns: page.listMode ? 1 : width >= 1360 && page.library.length >= 3 ? 3 : width >= 840 ? 2 : 1
            columnSpacing: 16
            rowSpacing: page.listMode ? 8 : 16
            Repeater {
                model: page.filtered
                delegate: Card {
                    id: row
                    required property var modelData
                    required property int index
                    readonly property bool ollama: !modelData.repo
                    readonly property string key: ollama ? "ollama:" + modelData.name : modelData.snapshot || ""
                    readonly property var instance: page.backend.instances.find(entry => key && (ollama ? entry.engine === "ollama" && entry.served_name === modelData.name : entry.snapshot === key))
                    readonly property var recipe: ollama ? null : Logic.modelRecipe(page.backend.recipes, key)
                    readonly property bool running: ollama ? !!modelData.loaded : !!instance?.ready
                    readonly property bool starting: !ollama && ((!!instance && !instance.ready) || page.backend.busy === "run:" + modelData.repo)
                    readonly property bool stopping: !!instance && page.backend.busy === "stop:" + instance.id
                    readonly property var sample: page.responses[key]
                    readonly property real capacity: Number(instance?.context || modelData.context || 0)
                    readonly property var storeState: Logic.modelState(modelData)
                    readonly property bool draft: modelData.role === "draft"
                    readonly property bool chatCapable: !draft && modelData.chat !== false && instance?.chat !== false && modelData.format !== "diffusion" && !/^(iic\/funasr|Qwen\/Qwen3-TTS|AceStep\/Ace-Step)/i.test(modelData.repo || "")
                    readonly property bool runnable: storeState.kind === "ready" && !draft
                        && (!recipe || Logic.recipeAction(recipe) === "apply")
                        && (modelData.format === "safetensors" || (modelData.format === "gguf" && Logic.ggufFiles(modelData) !== null) || /^iic\/funasr/i.test(modelData.repo))
                    readonly property string name: ollama ? modelData.name : Logic.modelName(modelData.repo)
                    readonly property var linked: page.linkedRecipes(modelData)
                    readonly property string stateText: draft ? I18n.tr("draft") : storeState.percent === undefined ? I18n.tr(storeState.kind)
                        : storeState.kind === "downloading" ? I18n.tr("downloading %1%", storeState.percent) : I18n.tr("incomplete %1%", storeState.percent)
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.minimumHeight: grid.tallest
                    Layout.preferredWidth: 1
                    fillContentHeight: true
                    padding: page.listMode ? 13 : 18
                    spacing: page.listMode ? 8 : 15
                    GridLayout {
                        id: details
                        readonly property bool inlineSpecs: page.listMode && grid.width >= 830
                        Layout.fillWidth: true
                        columns: inlineSpecs ? 3 : 2
                        columnSpacing: 12
                        rowSpacing: 12
                        RowLayout {
                            Layout.columnSpan: page.listMode ? 1 : 2
                            Layout.fillWidth: true
                            Layout.preferredWidth: details.inlineSpecs ? 3 : 1
                            spacing: 9
                            Rectangle {
                                implicitWidth: 40
                                implicitHeight: 40
                                color: Theme.raised
                                radius: Theme.radiusCallout
                                visible: logo.brand !== ""
                                ModelLogo { id: logo; anchors.centerIn: parent; modelName: row.name; extent: 26 }
                            }
                            ColumnLayout {
                                Layout.fillWidth: true
                                Layout.minimumWidth: 0
                                spacing: 3
                                Text {
                                    Layout.fillWidth: true
                                    Layout.minimumWidth: 0
                                    text: row.name
                                    maximumLineCount: 1
                                    font.family: Theme.font
                                    font.pixelSize: Theme.sizeCard
                                    font.weight: Font.DemiBold
                                    color: Theme.text
                                    elide: Text.ElideMiddle
                                    HoverHandler { id: nameHover }
                                    RTip {
                                        visible: nameHover.hovered
                                        text: row.name + " · " + (row.ollama ? "Ollama" : Logic.repoOrg(row.modelData.repo) + " · " + Logic.shortRev(row.modelData.revision))
                                    }
                                }
                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: 8
                                    Pill {
                                        text: row.starting ? I18n.tr("Starting") : row.running ? I18n.tr("running") : row.ollama ? I18n.tr("on disk") : row.stateText
                                        kind: row.starting ? "pending" : row.running ? "active" : row.ollama || row.draft ? "neutral"
                                            : row.storeState.kind === "downloading" ? "pending"
                                            : row.storeState.kind === "incomplete" ? "error" : row.storeState.kind
                                    }
                                    Text {
                                        Layout.fillWidth: true
                                        Layout.minimumWidth: 0
                                        font.family: Theme.font
                                        font.pixelSize: Theme.sizeCaption
                                        color: Theme.muted
                                        elide: Text.ElideRight
                                        text: [row.modelData.revision ? I18n.tr("Version") + " " + Logic.shortRev(row.modelData.revision) : "",
                                            row.linked.length ? row.linked[0] + (row.linked.length > 1 ? " +" + (row.linked.length - 1) : "") : ""].filter(Boolean).join("  ·  ")
                                    }
                                }
                            }
                        }
                        RowLayout {
                            Layout.row: details.inlineSpecs ? 0 : 1
                            Layout.column: details.inlineSpecs ? 1 : 0
                            Layout.columnSpan: details.inlineSpecs ? 1 : 2
                            Layout.fillWidth: true
                            Layout.preferredWidth: 4
                            spacing: 8
                            Metric { label: row.ollama ? I18n.tr("Parameters") : I18n.tr("Format"); value: row.modelData.parameters || row.modelData.format || "—" }
                            Metric { label: I18n.tr("Disk"); value: Logic.gib(row.modelData.size) }
                            Metric { label: row.chatCapable ? I18n.tr("Context length") : I18n.tr("Files"); value: row.chatCapable ? (row.capacity > 0 ? row.capacity.toLocaleString(I18n.locale, "f", 0) : "—") : String(row.modelData.files?.length ?? "—") }
                        }
                        RowLayout {
                            Layout.row: page.listMode ? 0 : 3
                            Layout.column: page.listMode ? (details.inlineSpecs ? 2 : 1) : 0
                            Layout.columnSpan: page.listMode ? 1 : 2
                            Layout.alignment: Qt.AlignRight | Qt.AlignVCenter
                            spacing: 8
                            ModelAction {
                                Layout.minimumWidth: page.actionWidth
                                Layout.preferredWidth: page.actionWidth
                                Layout.preferredHeight: 32
                                objectName: "model:" + row.key
                                visible: !row.ollama
                                stopping: row.running
                                text: row.stopping ? I18n.tr("Stopping…") : row.starting ? I18n.tr("Starting…")
                                    : row.running ? I18n.tr("Stop") : I18n.tr("Run")
                                enabled: !row.starting && (row.running || row.runnable) && page.backend.busy === ""
                                RTip {
                                    visible: parent.hovered && !row.running && !row.runnable
                                    text: row.recipe?.conflicts?.length ? I18n.tr("Another instance serves %1. Stop it on Running to start this recipe.", row.recipe.conflicts.join(", "))
                                            : row.draft ? I18n.tr("A speculative-decoding draft: it runs inside a recipe, next to its model")
                                            : row.modelData.format === "gguf" ? I18n.tr("No GGUF model file in this download")
                                            // Z-Image Turbo is text-to-image, not video: what these have in
                                            // common is the engine, and ComfyUI needs a workflow to be any use.
                                            // The app drives one from a recipe, and Apply is how a recipe starts.
                                            : row.modelData.format === "diffusion" ? I18n.tr("Start this diffusion model with Apply, on Recipes")
                                            : I18n.tr("Not downloaded completely")
                                }
                                onClicked: {
                                    if (row.running) return stopDialog.ask(row.instance.served_name, row.instance.id)
                                    if (!row.runnable || row.instance) return
                                    const args = row.recipe ? ["recipe", "apply", row.recipe.id, "--json"] : page.runArgs(row.modelData)
                                    page.backend.act("run:" + row.modelData.repo, args, "Starting %1", row.name)
                                }
                            }
                            RButton {
                                Layout.preferredWidth: page.actionWidth
                                Layout.preferredHeight: 32
                                leftPadding: 8
                                text: actionMetrics.advanceWidth(I18n.tr("Model details")) <= page.actionWidth - 16 ? I18n.tr("Model details") : I18n.tr("Details")
                                Accessible.name: I18n.tr("Model details") + " · " + row.name
                                onClicked: {
                                    inspector.entry = row.modelData
                                    inspector.open()
                                }
                            }
                            ModelAction {
                                Layout.minimumWidth: page.actionWidth
                                Layout.preferredWidth: page.actionWidth
                                Layout.preferredHeight: 32
                                visible: row.ollama
                                stopping: !!row.modelData.loaded
                                text: page.backend.busy === "ollama:" + row.modelData.name ? "…" : (row.modelData.loaded ? I18n.tr("Stop") : I18n.tr("Run"))
                                enabled: page.backend.busy === ""
                                onClicked: {
                                    if (stopping) stopDialog.ask(row.name, row.key)
                                    else page.backend.act(row.key, ["ollama", "run", row.name, "--json"], "Running %1", row.name)
                                }
                            }
                        }
                        Rectangle {
                        visible: !page.listMode
                        Layout.row: 2
                        Layout.column: 0
                        Layout.columnSpan: 2
                        Layout.fillWidth: true
                        Layout.minimumHeight: 92
                        implicitHeight: performance.implicitHeight + 18
                        radius: Theme.radiusCallout
                        color: Theme.insetSurface
                        ColumnLayout {
                            id: performance
                            anchors.centerIn: parent
                            width: parent.width - 26
                            spacing: 8
                            RowLayout {
                                visible: !row.chatCapable
                                Layout.fillWidth: true
                                Metric { label: I18n.tr("Engine"); value: row.instance?.engine || row.modelData.engine || "—" }
                                Metric { label: I18n.tr("Local port"); value: row.instance?.port ? String(row.instance.port) : "—" }
                            }
                            RowLayout {
                                visible: row.chatCapable
                                Layout.fillWidth: true
                                Metric { label: I18n.tr("First token"); value: row.sample?.first != null ? row.sample.first.toFixed(2) + " s" : "—" }
                                Metric { label: I18n.tr("Generation speed"); value: row.sample?.speed != null ? row.sample.speed.toFixed(1) + " tok/s" : "—" }
                                Metric {
                                    label: I18n.tr("Context used")
                                    value: row.sample?.tokens == null ? "—" : row.sample.tokens.toLocaleString(I18n.locale, "f", 0) + (row.sample.capacity ? " · " + (100 * row.sample.tokens / row.sample.capacity).toFixed(1) + "%" : " tokens")
                                }
                            }
                            ProgressLine {
                                Layout.fillWidth: true
                                visible: row.chatCapable
                                value: row.sample?.tokens != null && row.sample.capacity ? row.sample.tokens / row.sample.capacity : 0
                                color: Theme.glassTrack
                            }
                            Text {
                                Layout.fillWidth: true
                                horizontalAlignment: Text.AlignHCenter
                                text: !row.chatCapable ? I18n.tr(row.modelData.role || "Chat metrics do not apply to this model.") : row.sample ? I18n.tr("Latest chat · input and output tokens combined") : I18n.tr("Metrics appear after a chat in this app.")
                                font.family: Theme.font
                                font.pixelSize: Theme.sizeCaption
                                color: Theme.insetText
                                elide: Text.ElideRight
                            }
                        }
                        }
                    }
                }
            }
        }
    }

    Popup {
        id: inspector
        property var entry: ({})
        readonly property var linked: page.linkedRecipes(entry)
        parent: Overlay.overlay
        anchors.centerIn: parent
        width: Math.min(540, parent.width - 40)
        modal: true
        focus: true
        padding: 24
        enter: ModalEnter {}
        exit: Transition { NumberAnimation { property: "opacity"; to: 0; duration: 110 } }
        background: ModalSurface {}
        Overlay.modal: GlassOverlay {}
        onAboutToShow: infoScroll.contentY = 0
        contentItem: ColumnLayout {
            spacing: 18
            RowLayout {
                spacing: 12
                ModelLogo { modelName: inspector.entry.repo || inspector.entry.name || ""; extent: 32; visible: brand !== "" }
                ColumnLayout {
                    spacing: 3
                    DialogText { text: I18n.tr("Model details"); font.pixelSize: Theme.sizeCaption }
                    DialogText { heading: true; font.pixelSize: Theme.sizeFeatured; maximumLineCount: 2; elide: Text.ElideMiddle; text: inspector.entry.repo ? Logic.modelName(inspector.entry.repo) : inspector.entry.name || "" }
                }
            }
            Flickable {
                id: infoScroll
                Layout.fillWidth: true
                implicitHeight: Math.min(infoBody.implicitHeight, Math.max(80, inspector.parent.height - 240))
                contentWidth: width
                contentHeight: infoBody.implicitHeight
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: RScrollBar {}
                ColumnLayout {
                    id: infoBody
                    width: infoScroll.width - 8
                    spacing: 14
                    Repeater {
                        model: [ [I18n.tr("Repository"), inspector.entry.repo || inspector.entry.name],
                            [I18n.tr("Version"), inspector.entry.revision || inspector.entry.digest],
                            [I18n.tr("Linked recipes"), inspector.linked.join("\n") || I18n.tr("No linked recipes")],
                            [I18n.tr("Format"), inspector.entry.format], [I18n.tr("Quantization"), inspector.entry.quant],
                            [I18n.tr("Disk"), Logic.gib(inspector.entry.size)] ]
                        RowLayout {
                            required property var modelData
                            spacing: 16
                            DialogText { Layout.preferredWidth: 96; Layout.fillWidth: false; Layout.alignment: Qt.AlignTop; text: modelData[0] }
                            DialogText { color: Theme.text; text: modelData[1] || "—" }
                        }
                    }
                }
            }
            RowLayout {
                Layout.fillWidth: true
                RButton {
                    visible: !!inspector.entry.repo
                    enabled: !!inspector.entry.revision && !page.backend.busy
                    variant: "danger"
                    text: I18n.tr("Delete model")
                    onClicked: {
                        page.pendingDelete = inspector.entry
                        inspector.close()
                        confirm.open()
                    }
                }
                Item { Layout.fillWidth: true }
                RButton { Layout.minimumWidth: 92; text: I18n.tr("Close"); onClicked: inspector.close() }
            }
        }
    }
    Dialog {
        id: confirm
        enter: ModalEnter {}
        Overlay.modal: GlassOverlay {}
        modal: true
        anchors.centerIn: Overlay.overlay
        width: Math.min(460, (Overlay.overlay?.width ?? page.width) - 32)
        padding: 22
        title: I18n.tr("Delete this model?")
        background: ModalSurface {}
        exit: Transition { NumberAnimation { property: "opacity"; to: 0; duration: 110 } }
        header: Item { implicitHeight: 0 }
        contentItem: ColumnLayout {
            spacing: 12
            DialogText { heading: true; font.pixelSize: Theme.sizeFeatured; text: confirm.title }
            DialogText {
                heading: true
                text: page.pendingDelete ? page.pendingDelete.repo + "  ·  " + Logic.shortRev(page.pendingDelete.revision) : ""
            }
            DialogText {
                text: page.pendingDelete ? I18n.tr("%1 will be freed. Running instances keep it until they stop.", Logic.gib(page.pendingDelete.size)) : ""
            }
        }
        footer: DialogButtonBox {
            background: null
            padding: 22
            topPadding: 0
            spacing: 10
            alignment: Qt.AlignRight
            RButton { implicitWidth: Math.max(88, implicitContentWidth + 26); text: I18n.tr("Cancel"); DialogButtonBox.buttonRole: DialogButtonBox.RejectRole }
            RButton { implicitWidth: Math.max(88, implicitContentWidth + 26); text: I18n.tr("Delete"); variant: "danger"; DialogButtonBox.buttonRole: DialogButtonBox.AcceptRole }
        }
        // this revision only, as the dialog says; other revisions of the repo stay
        onAccepted: if (page.pendingDelete) page.backend.act("delete:" + page.pendingDelete.repo,
                                                           ["delete", page.pendingDelete.repo + "@" + page.pendingDelete.revision, "--json"],
                                                           "Deleted %1", Logic.repoName(page.pendingDelete.repo))
    }
}
