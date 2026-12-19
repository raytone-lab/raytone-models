import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Qt.labs.folderlistmodel
import Quickshell
import ".."
import "../components"
import "../logic.js" as Logic

ColumnLayout {
    id: panel
    required property var backend
    required property bool openAbove
    property bool shared: false
    property var capabilities: null
    signal recipesRequested()
    signal optionsEdited()
    signal submitted(string prompt, string summary)
    signal updated(string status, string path, bool failed)
    readonly property var models: shared ? (capabilities?.models.video || []).map(name => ({served_name:name, accelerated_steps:capabilities.options.steps})) : backend.instances.filter(instance => instance.ready && instance.role === "video")
    readonly property var videoModel: models.length === 1 ? models[0] : null
    readonly property string modelName: videoModel?.served_name || ""
    readonly property var steps: videoModel?.accelerated_steps || []
    readonly property int autoSteps: steps[0] || 0
    readonly property var stepChoices: shared ? steps : Logic.videoSteps(steps)
    readonly property int selectedSteps: stepChoices[sampling.currentIndex] || autoSteps
    onModelNameChanged: sampling.currentIndex = 0
    readonly property string sizes: JSON.stringify(shared ? capabilities?.options.size || [] : backend.stats?.video_sizes || ["480p"])
    readonly property bool ready: autoSteps > 0 && !!resolution.currentText
    property bool generating: false
    property bool stopping: false
    property bool reported: false
    property real started: 0
    spacing: 8

    function showRecent() { recent.open() }
    function artifactUrl(key) {
        return /^[a-f0-9]{32}$/.test(key) ? "file://" + backend.chatDirectory + "/" + key + ".mp4" : ""
    }
    function openArtifact(key) {
        if (artifactUrl(key)) Qt.openUrlExternally(artifactUrl(key))
    }
    function options() { return {size: resolution.currentText, duration: duration.currentIndex, steps: selectedSteps} }
    function restore(options) {
        resolution.currentIndex = options ? Math.max(0, resolution.find(options.size)) : 0
        duration.currentIndex = options?.duration || 0
        sampling.currentIndex = Math.max(0, stepChoices.indexOf(options?.steps))
    }
    function generate(prompt) {
        if (!ready || generating || !prompt) return
        const seconds = duration.currentIndex === 1 ? 10 : 5
        started = Date.now()
        stopping = reported = false
        generating = true
        submitted(prompt, [modelName, resolution.currentText, I18n.tr("%1 s", seconds)].join("  ·  "))
        backend.video(prompt, resolution.currentText, seconds, modelName, selectedSteps)
    }
    function stop() {
        if (!generating || stopping) return
        stopping = true
        backend.stopVideo()
    }
    Timer {
        interval: 1000
        running: !panel.shared && panel.generating && !panel.reported && !panel.stopping
        repeat: true
        onTriggered: panel.updated(I18n.tr("Generating · %1 elapsed", Logic.clock((Date.now() - panel.started) / 1000)), "", false)
    }
    Connections {
        target: panel.shared ? null : panel.backend
        function onVideoDone(path, seconds) {
            panel.reported = true
            panel.updated(I18n.tr("Done in %1 · %2", Logic.clock(seconds), path.split("/").pop() || I18n.tr("Video generated")), path, false)
        }
        function onVideoError(message) {
            if (panel.stopping) return
            panel.reported = true
            panel.updated(message, "", true)
        }
        function onVideoEnded() {
            if (panel.generating && !panel.reported) panel.updated(I18n.tr("Stopped"), "", false)
            panel.generating = panel.stopping = false
        }
    }
    RowLayout {
        visible: panel.autoSteps > 0
        enabled: !panel.generating
        spacing: 2
        component Parameter: RComboBox {
            id: option
            onActivated: panel.optionsEdited()
            required property string label
            required property string symbol
            openAbove: panel.openAbove
            Accessible.name: label
            implicitWidth: caption.implicitWidth + 42
            Layout.minimumWidth: 70
            popup.width: Math.max(132, implicitWidth + 22)
            indicator: null
            background: Rectangle {
                radius: 8
                color: option.hovered || option.popup.visible ? Theme.glassTrack : "transparent"
                border.color: option.visualFocus ? Theme.focus : "transparent"
                Behavior on color { ColorAnimation { duration: 140 } }
            }
            contentItem: Item {
                Canvas {
                    width: 16
                    height: 16
                    x: 9
                    anchors.verticalCenter: parent.verticalCenter
                    property color ink: option.enabled ? Theme.text : Theme.muted
                    onInkChanged: requestPaint()
                    onPaint: {
                        const ctx = getContext("2d")
                        ctx.reset()
                        ctx.strokeStyle = ink
                        ctx.lineWidth = 1.35
                        ctx.lineJoin = "round"
                        ctx.lineCap = "round"
                        ctx.beginPath()
                        if (option.symbol === "screen") {
                            ctx.roundedRect(1, 3, 14, 10, 2, 2)
                        } else if (option.symbol === "steps") {
                            for (let i = 0; i < 3; ++i) {
                                ctx.moveTo(2 + i * 4, 14)
                                ctx.lineTo(2 + i * 4, 10 - i * 4)
                            }
                        } else {
                            ctx.arc(8, 8, 6.3, 0, 2 * Math.PI)
                            ctx.moveTo(8, 4.5); ctx.lineTo(8, 8); ctx.lineTo(10.5, 9.5)
                        }
                        ctx.stroke()
                    }
                }
                Text {
                    id: caption
                    x: 31
                    width: parent.width - 36
                    anchors.verticalCenter: parent.verticalCenter
                    text: option.displayText
                    font: option.font
                    color: option.enabled ? Theme.text : Theme.muted
                    elide: Text.ElideRight
                }
            }
            RTip { visible: option.hovered && !option.popup.visible; text: option.label + " · " + option.displayText }
        }
        Parameter {
            id: resolution
            symbol: "screen"
            label: I18n.tr("Resolution")
            model: JSON.parse(panel.sizes)
        }
        Parameter {
            id: duration
            symbol: "clock"
            label: I18n.tr("Duration")
            model: [I18n.tr("%1 s", 5), I18n.tr("%1 s", 10)]
        }
        Parameter {
            id: sampling
            objectName: "videoSteps"
            symbol: "steps"
            label: I18n.tr("Sampling steps")
            visible: panel.stepChoices.length > 1
            model: panel.stepChoices.map(n => I18n.tr("%1 steps", n))
        }
    }
    RowLayout {
        visible: !panel.autoSteps
        Text {
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            color: Theme.muted
            font.family: Theme.font
            font.pixelSize: Theme.sizeControl
            text: !panel.models.length ? I18n.tr("No video model is running. Start the MiniMax H3 recipe on Recipes; it takes a few minutes to load.")
                : panel.models.length > 1 ? I18n.tr("Several video models are running. Keep one active to generate.") : I18n.tr("No acceleration mode is available for this model.")
        }
        RButton { text: I18n.tr("Recipes"); onClicked: panel.recipesRequested() }
    }
    Popup {
        id: recent
        parent: Overlay.overlay
        anchors.centerIn: parent
        modal: true
        focus: true
        width: Math.min(560, parent.width - 48)
        padding: 22
        background: ModalSurface {}
        Overlay.modal: GlassOverlay {}
        enter: ModalEnter {}
        contentItem: ColumnLayout {
            spacing: 14
            RowLayout {
                Text { Layout.fillWidth: true; text: I18n.tr("RECENT VIDEOS"); font.family: Theme.font; font.pixelSize: 16; font.weight: Font.DemiBold; color: Theme.text }
                RButton { text: I18n.tr("Close"); dense: true; variant: "plain"; onClicked: recent.close() }
            }
            Text {
                visible: !files.count
                Layout.fillWidth: true
                text: I18n.tr("Videos you generate are saved in ~/Videos/Raytone.")
                color: Theme.muted; font.family: Theme.font; font.pixelSize: Theme.sizeBody; wrapMode: Text.Wrap
            }
            FolderListModel {
                id: files
                folder: "file://" + (panel.shared ? panel.backend.chatDirectory : Quickshell.env("HOME") + "/Videos/Raytone")
                nameFilters: ["*.mp4", "*.webm", "*.mkv"]
                sortField: FolderListModel.Time
                showDirs: false
            }
            ListView {
                visible: files.count > 0
                Layout.fillWidth: true
                Layout.preferredHeight: Math.min(files.count, 5) * 44
                clip: true
                model: files
                ScrollBar.vertical: RScrollBar {}
                delegate: RowLayout {
                    required property string fileName
                    required property string filePath
                    required property int fileSize
                    width: ListView.view.width - 12
                    height: 44
                    spacing: 12
                    Text { text: fileName; textFormat: Text.PlainText; color: Theme.text; font.family: Theme.font; font.pixelSize: Theme.sizeControl; elide: Text.ElideMiddle; Layout.fillWidth: true }
                    Text { text: (fileSize / 1048576).toFixed(1) + " MiB"; color: Theme.muted; font.family: Theme.font; font.pixelSize: Theme.sizeCaption }
                    RButton { text: I18n.tr("Open"); dense: true; onClicked: panel.shared ? panel.openArtifact(fileName.split(".")[0]) : panel.backend.open(filePath) }
                }
            }
        }
    }
}
