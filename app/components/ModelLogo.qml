import QtQuick
import QtQuick.Layouts
import QtQuick.Effects
import ".."

Image {
    id: logo
    required property string modelName
    property int extent: 24
    property bool darkBackground: Theme.dark
    readonly property string brand: {
        const name = modelName.toLowerCase().split("/").pop()
        if (/^raytone-studio(?:-|$)/.test(name)) return "raytone"
        if (/^ace-?step/.test(name)) return "acemusic"
        if (/^bge/.test(name)) return "baai"
        if (/^funasr/.test(name)) return "modelscope"
        if (/^gpt-oss/.test(name)) return "openai"
        if (/^lfm/.test(name)) return "liquid"
        if (/^(embedding|med)gemma/.test(name)) return "gemma"
        if (/^glm/.test(name)) return "zhipu"
        if (/^moss/.test(name)) return "openmoss"
        if (/^inkling/.test(name)) return "inkling"
        if (/^minicpm/.test(name)) return "minicpm"
        if (/^muse[-_. ]glimmer/.test(name)) return "muse"
        if (/^(nvidia-)?nemotron/.test(name)) return "nvidia"
        if (/^(pi-h3|minimax)/.test(name)) return "minimax"
        if (/^qwen/.test(name)) return "qwen"
        if (/^gemma/.test(name)) return "gemma"
        if (/^deepseek/.test(name)) return "deepseek"
        if (/^(mistral|mixtral)/.test(name)) return "mistral"
        if (/^(meta-)?llama/.test(name)) return "meta"
        return ""
    }
    visible: brand !== "" && status === Image.Ready
    source: !brand ? "" : brand === "raytone" ? Theme.symbol : Qt.resolvedUrl("../brand/" + brand + (["acemusic", "openmoss"].includes(brand) ? ".png" : ".svg"))
    width: extent
    height: extent
    Layout.preferredWidth: extent
    Layout.preferredHeight: extent
    sourceSize: Qt.size(extent * 2, extent * 2)
    fillMode: Image.PreserveAspectFit
    mipmap: true
    layer.enabled: darkBackground && !["raytone", "acemusic", "openmoss"].includes(brand) && visible
    layer.effect: MultiEffect { brightness: 0.87 }
    Accessible.ignored: true
}
