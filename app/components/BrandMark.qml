import QtQuick
import QtQuick.Layouts
import QtQuick.Effects
import ".."

Rectangle {
    id: tile
    required property string brand
    property bool bare: false
    readonly property bool raytone: brand === "codesphere" || brand === "console" || brand === "scene-cpu"
    readonly property string asset: ({claude: "claudecode", hermes: "hermesagent", copilot: "githubcopilot", "cursor-agent": "cursor",
                                      acestep: "acemusic", funasr: "modelscope", "qwen-tts": "qwen"})[brand] || brand
    implicitWidth: 40
    implicitHeight: 40
    radius: Theme.radiusCallout
    color: bare ? "transparent" : Theme.raised
    Image {
        anchors.centerIn: parent
        visible: tile.asset !== "crush"
        width: tile.bare ? 28 : 24
        height: width
        fillMode: Image.PreserveAspectFit
        sourceSize: Qt.size(72, 72)
        source: tile.raytone ? Theme.symbol : Qt.resolvedUrl("../brand/" + tile.asset + (["crush", "sglang", "acemusic"].includes(tile.asset) ? ".png" : ".svg"))
        mipmap: true
        layer.enabled: !tile.bare && !tile.raytone
        layer.effect: MultiEffect {
            saturation: -0.75
            brightness: Theme.dark && !["crush", "sglang", "acemusic"].includes(tile.asset) ? 0.86 : 0
        }
    }
    Loader {
        anchors.centerIn: parent
        active: tile.asset === "crush"
        sourceComponent: Canvas {
            width: 96
            height: 96
            scale: 0.36
            readonly property url icon: Qt.resolvedUrl("../brand/crush.png")
            Component.onCompleted: loadImage(icon)
            onImageLoaded: requestPaint()
            onPaint: {
                if (!isImageLoaded(icon)) return
                const context = getContext("2d")
                context.beginPath()
                const spans = [[18,23,41],[23,17,46],[28,12,48],[54,18,48],[60,24,48],[65,30,48],[70,36,48],[75,42,48]]
                for (const [top, left, right] of spans) {
                    const depth = top === 28 ? 26 : 5
                    context.rect(left, top, right - left, depth)
                    context.rect(96 - right, top, right - left, depth)
                }
                context.clip()
                context.drawImage(icon, 0, 0, 96, 96)
            }
        }
    }
}
