import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import ".."
import "../components"

ColumnLayout {
    id: page
    property var backend
    readonly property var about: ({
        "vllm": I18n.tr("OpenAI and Anthropic APIs, NVFP4 and FP8, speculative decoding. The main engine on the Thor."),
        "sglang": I18n.tr("Structured generation and fast prefix caching; NVIDIA's Thor build."),
        "llamacpp": I18n.tr("GGUF models, built for sm_110."),
        "ollama": I18n.tr("GGUF models with Ollama's own library; runs as a system service."),
        "comfyui": I18n.tr("Video and image generation (MiniMax-H3).")
    })
    readonly property var names: ({ "vllm": "vLLM", "sglang": "SGLang", "llamacpp": "llama.cpp", "ollama": "Ollama", "comfyui": "ComfyUI" })
    spacing: 16

    PageHeader { title: I18n.tr("Engines"); subtitle: I18n.tr("What runs the models. Images are pinned by digest; nothing is pulled when an engine starts.") }

    Card {
        Layout.fillWidth: true
        padding: 16
        spacing: 0
        Repeater {
            model: page.backend.engines
            delegate: ColumnLayout {
                id: engineRow
                required property var modelData
                required property int index
                readonly property string family: modelData.engine.toLowerCase().replace(/^(vllm|sglang|llamacpp|comfyui|scene-cpu)-.+$/, "$1")
                Layout.fillWidth: true
                spacing: 0
                Rectangle {
                    visible: engineRow.index > 0
                    Layout.fillWidth: true
                    Layout.leftMargin: 52
                    implicitHeight: 1
                    color: Theme.border
                }
                RowLayout {
                    Layout.minimumHeight: 82
                    Layout.fillWidth: true
                    spacing: 18
                    BrandMark { brand: engineRow.family }
                    ColumnLayout {
                        spacing: 4
                        Layout.fillWidth: true
                        Text { text: page.names[engineRow.modelData.engine] || engineRow.modelData.engine; color: Theme.text; font.family: Theme.font; font.pixelSize: Theme.sizeCard; font.weight: Font.Bold }
                        Text { text: page.about[engineRow.modelData.engine] || ""; visible: !!text; color: Theme.muted; font.family: Theme.font; font.pixelSize: Theme.sizeBody; wrapMode: Text.Wrap; Layout.fillWidth: true }
                        Text {
                            visible: !!engineRow.modelData.image
                            Layout.fillWidth: true
                            wrapMode: Text.Wrap
                            text: (engineRow.modelData.tag ? engineRow.modelData.tag + " · " : "") + String(engineRow.modelData.image || "").replace(/@sha256:([0-9a-f]{12}).*/, "@sha256:$1…")
                            color: Theme.muted; font.family: Theme.mono; font.pixelSize: Theme.sizeCaption
                        }
                        Text { visible: !!engineRow.modelData.checked; text: engineRow.modelData.checked || ""; color: Theme.muted; font.family: Theme.font; font.pixelSize: Theme.sizeCaption; wrapMode: Text.Wrap; Layout.fillWidth: true }
                    }
                    Pill { text: engineRow.modelData.configured ? I18n.tr("Configured") : I18n.tr("Not configured"); kind: engineRow.modelData.configured ? "ready" : "neutral" }
                }
            }
        }
    }
    Item { Layout.fillHeight: true }
}
