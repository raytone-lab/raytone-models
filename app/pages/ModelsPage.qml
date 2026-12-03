import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import ".."
import "../components"
import "../logic.js" as Logic

ColumnLayout {
    id: page
    property var backend
    property var pendingDelete: null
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

    PageHeader {
        title: I18n.tr("Local models")
        subtitle: I18n.tr("Everything in the model store, at the commits you downloaded.")
        Pill { text: I18n.plural(page.backend.models.length, "%1 model", "%1 models"); kind: "neutral" }
    }

    Text {
        visible: page.backend.models.length === 0
        text: I18n.tr("Your model store is empty. Find a model on Discover, or download a recipe.")
        color: Theme.muted
        font.family: Theme.font
        font.pixelSize: Theme.sizeBody
    }

    Rectangle {
        Layout.fillWidth: true
        Layout.fillHeight: true
        radius: Theme.radiusCard
        color: Theme.surface
        border.color: Theme.border
        visible: page.backend.models.length > 0
        ListView {
            id: list
            anchors.fill: parent
            anchors.margins: 1
            clip: true
            model: page.backend.models
            ScrollBar.vertical: RScrollBar {}
            delegate: Rectangle {
                id: row
                required property var modelData
                required property int index
                readonly property var storeState: Logic.modelState(modelData)
                readonly property bool draft: modelData.role === "draft"
                readonly property bool runnable: storeState.kind === "ready" && !draft
                                                 && (modelData.format === "safetensors" || (modelData.format === "gguf" && Logic.ggufFiles(modelData) !== null)|| /^iic\/funasr/i.test(modelData.repo))
                width: list.width
                implicitHeight: 64
                color: index % 2 ? "transparent" : Qt.rgba(0, 0, 0, 0)
                Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.border; opacity: 0.5 }
                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: 18
                    anchors.rightMargin: 14
                    spacing: 14
                    ColumnLayout {
                        spacing: 2
                        Layout.fillWidth: true
                        Text { text: Logic.modelName(row.modelData.repo); color: Theme.text; font.family: Theme.font; font.pixelSize: Theme.sizeNav; font.weight: Font.DemiBold; elide: Text.ElideRight; Layout.fillWidth: true; horizontalAlignment: Text.AlignLeft }
                        Text {
                            text: Logic.repoOrg(row.modelData.repo) + " · " + Logic.shortRev(row.modelData.revision)
                            color: Theme.muted; font.family: Theme.mono; font.pixelSize: Theme.sizeCaption
                        }
                    }
                    Text { text: Logic.gib(row.modelData.size); color: Theme.text; font.family: Theme.font; font.pixelSize: Theme.sizeControl; Layout.preferredWidth: 80; horizontalAlignment: Text.AlignRight }
                    Text { text: row.modelData.format; color: Theme.muted; font.family: Theme.font; font.pixelSize: Theme.sizeControl; Layout.preferredWidth: 78 }
                    Text { text: row.modelData.quant || I18n.tr("Not specified"); color: Theme.muted; font.family: Theme.font; font.pixelSize: Theme.sizeControl; Layout.preferredWidth: 118; elide: Text.ElideRight }
                    Pill {
                        text: row.draft ? I18n.tr("draft")
                            : row.storeState.percent === undefined ? I18n.tr(row.storeState.kind)
                            : row.storeState.kind === "downloading" ? I18n.tr("downloading %1%", row.storeState.percent)
                            : I18n.tr("incomplete %1%", row.storeState.percent)
                        kind: row.draft ? "neutral" : row.storeState.kind === "ready" ? "ready"
                            : row.storeState.kind === "unverified" ? "neutral" : "pending"
                        Layout.preferredWidth: 110
                    }
                    RButton {
                        dense: true
                        variant: "primary"
                        text: page.backend.busy === "run:" + row.modelData.repo ? I18n.tr("Starting…") : I18n.tr("Run")
                        enabled: row.runnable && page.backend.busy === ""
                        ToolTip.visible: hovered && !row.runnable
                        ToolTip.text: row.draft ? I18n.tr("A speculative-decoding draft: it runs inside a recipe, next to its model")
                                    : row.modelData.format === "gguf" ? I18n.tr("No GGUF model file in this download")
                                    // Z-Image Turbo is text-to-image, not video: what these have in
                                    // common is the engine, and ComfyUI needs a workflow to be any use.
                                    // The app drives one from a recipe, and Apply is how a recipe starts.
                                    : row.modelData.format === "diffusion" ? I18n.tr("Start this diffusion model with Apply, on Recipes")
                                    : I18n.tr("Not downloaded completely")
                        onClicked: page.backend.act("run:" + row.modelData.repo, page.runArgs(row.modelData), "Starting %1", Logic.modelName(row.modelData.repo))
                    }
                    RButton {
                        dense: true
                        variant: "danger"
                        text: I18n.tr("Delete")
                        enabled: page.backend.busy === ""
                        onClicked: { page.pendingDelete = row.modelData; confirm.open() }
                    }
                }
            }
        }
    }

    // Ollama keeps its own library and loads a model on first use; Run keeps one in memory
    Card {
        Layout.fillWidth: true
        visible: page.backend.ollamaModels.length > 0
        spacing: 6
        Text { text: I18n.tr("OLLAMA LIBRARY"); color: Theme.muted; font.family: Theme.font; font.pixelSize: Theme.sizeDense; font.weight: Font.Bold; font.letterSpacing: I18n.rightToLeft ? 0 : 1.4 }
        ListView {
            id: olist
            Layout.fillWidth: true
            implicitHeight: Math.min(count * 38, 190)       // a long library scrolls
            clip: true
            spacing: 2
            model: page.backend.ollamaModels
            ScrollBar.vertical: RScrollBar {}
            delegate: RowLayout {
                id: orow
                required property var modelData
                width: olist.width
                height: 36
                spacing: 14
                Text { text: orow.modelData.name; color: Theme.text; font.family: Theme.font; font.pixelSize: Theme.sizeNav; font.weight: Font.DemiBold; Layout.fillWidth: true; elide: Text.ElideRight; horizontalAlignment: Text.AlignLeft }
                Text { text: Logic.gib(orow.modelData.size); color: Theme.text; font.family: Theme.font; font.pixelSize: Theme.sizeControl; Layout.preferredWidth: 80; horizontalAlignment: Text.AlignRight }
                Text { text: (orow.modelData.parameters || "") + " " + (orow.modelData.quant || ""); color: Theme.muted; font.family: Theme.font; font.pixelSize: Theme.sizeControl; Layout.preferredWidth: 118 }
                Pill { text: orow.modelData.loaded ? I18n.tr("running") : I18n.tr("on disk"); kind: orow.modelData.loaded ? "ready" : "neutral"; Layout.preferredWidth: 110 }
                RButton {
                    dense: true
                    variant: orow.modelData.loaded ? "danger" : "primary"
                    text: page.backend.busy === "ollama:" + orow.modelData.name ? "…" : (orow.modelData.loaded ? I18n.tr("Stop") : I18n.tr("Run"))
                    enabled: page.backend.busy === ""
                    onClicked: page.backend.act("ollama:" + orow.modelData.name,
                                                ["ollama", orow.modelData.loaded ? "stop" : "run", orow.modelData.name, "--json"],
                                                orow.modelData.loaded ? "Stopped %1" : "Running %1", orow.modelData.name)
                }
            }
        }
    }

    Dialog {
        id: confirm
        modal: true
        anchors.centerIn: Overlay.overlay
        width: 460
        title: I18n.tr("Delete this model?")
        background: Rectangle { radius: Theme.radiusCard; color: Theme.surface; border.color: Theme.border }
        header: Text { text: I18n.tr("Delete this model?"); color: Theme.text; font.family: Theme.font; font.pixelSize: Theme.sizeCard; font.weight: Font.Bold; padding: 20 }
        contentItem: Text {
            text: page.pendingDelete ? I18n.tr("%1 at %2\n%3 will be freed. Running instances keep it until they stop.",
                                              page.pendingDelete.repo, Logic.shortRev(page.pendingDelete.revision),
                                              Logic.gib(page.pendingDelete.size)) : ""
            color: Theme.muted; font.family: Theme.font; font.pixelSize: Theme.sizeBody; wrapMode: Text.Wrap; padding: 20
        }
        footer: DialogButtonBox {
            alignment: Qt.AlignRight
            RButton { text: I18n.tr("Cancel"); DialogButtonBox.buttonRole: DialogButtonBox.RejectRole }
            RButton { text: I18n.tr("Delete"); variant: "danger"; DialogButtonBox.buttonRole: DialogButtonBox.AcceptRole }
        }
        // this revision only, as the dialog says; other revisions of the repo stay
        onAccepted: if (page.pendingDelete) page.backend.act("delete:" + page.pendingDelete.repo,
                                                           ["delete", page.pendingDelete.repo + "@" + page.pendingDelete.revision, "--json"],
                                                           "Deleted %1", Logic.repoName(page.pendingDelete.repo))
    }
}
