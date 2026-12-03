import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Qt.labs.folderlistmodel
import Quickshell
import ".."
import "../components"
import "../logic.js" as Logic

// Text to video with MiniMax H3 on the local ComfyUI instance; videos land in ~/Videos/Raytone.
ColumnLayout {
    id: page
    property var backend
    property bool generating: false
    property var status: []
    property bool failed: false
    property string lastVideo: ""
    property real started: 0
    property int duration: 5
    // i.role, not the engine: comfyui serves video and stills both, and with only a text-to-image
    // instance running this page used to show it as ready, enable Generate, and hide the "no video
    // model" card -- then the CLI refused the request it had just invited. The CLI sends the role
    // already resolved (cli._role), so there is one answer rather than a default on each side.
    readonly property var videoModels: page.backend.instances.filter(function (i) { return i.role === "video" && i.ready })
    readonly property var videoModel: videoModels.length === 1 ? videoModels[0] : null
    readonly property var steps: videoModel ? videoModel.accelerated_steps || [] : []
    readonly property int autoSteps: steps[0] || 0
    readonly property int alternateSteps: autoSteps === 2 && steps.includes(4) ? 4 : autoSteps === 8 ? 20 : 0
    property bool useAlternate: false
    readonly property string modelName: videoModel ? videoModel.served_name : ""
    onModelNameChanged: useAlternate = false
    onAlternateStepsChanged: useAlternate = false
    readonly property string folder: Quickshell.env("HOME") + "/Videos/Raytone"
    spacing: 14

    function generate() {
        var text = prompt.text.trim()
        if (!text || generating || !autoSteps) return
        generating = true
        failed = false
        lastVideo = ""
        started = Date.now()
        status = ["Queued"]
        page.backend.video(text, size.currentText, duration, modelName, useAlternate ? alternateSteps : autoSteps)
    }

    Timer {
        interval: 1000; repeat: true; running: page.generating
        onTriggered: page.status = ["Generating · %1 elapsed", Logic.clock((Date.now() - page.started) / 1000)]
    }

    Connections {
        target: page.backend
        function onVideoDone(path, secs) {
            page.generating = false
            page.lastVideo = path
            page.status = ["Done in %1 · %2", Logic.clock(secs), path.split("/").pop()]
        }
        function onVideoError(message) { page.generating = false; page.failed = true; page.status = [message] }
        function onVideoEnded() { page.generating = false }
    }

    PageHeader {
        title: I18n.tr("Video")
        subtitle: I18n.tr("Text to video with sound, generated on this machine.")
        Pill { text: "MiniMax H3"; kind: page.videoModels.length ? "ready" : "neutral" }
    }

    Card {
        Layout.fillWidth: true
        visible: page.videoModels.length === 0
        Text {
            text: I18n.tr("No video model is running. Start the MiniMax H3 recipe on Recipes; it takes a few minutes to load.")
            color: Theme.muted; font.family: Theme.font; font.pixelSize: Theme.sizeBody; wrapMode: Text.Wrap; Layout.fillWidth: true
        }
    }

    Card {
        Layout.fillWidth: true
        spacing: 12
        Text { text: I18n.tr("DESCRIBE THE VIDEO"); color: Theme.muted; font.family: Theme.font; font.pixelSize: Theme.sizeDense; font.weight: Font.Bold; font.letterSpacing: I18n.rightToLeft ? 0 : 1.4 }
        Rectangle {
            Layout.fillWidth: true
            implicitHeight: 130
            radius: Theme.radiusCallout
            color: Theme.background
            border.color: prompt.activeFocus ? Theme.focus : Theme.border
            border.width: prompt.activeFocus ? 2 : 1
            ScrollView {
                anchors.fill: parent
                anchors.margins: 10
                contentWidth: availableWidth
                ScrollBar.vertical.policy: ScrollBar.AlwaysOff
                ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
                TextArea {
                    id: prompt
                    placeholderText: I18n.tr("The scene, the shots and the camera, then the sound: dialogue, effects, music.")
                    placeholderTextColor: Theme.muted
                    color: Theme.text
                    font.family: Theme.font
                    font.pixelSize: Theme.sizeNav
                    wrapMode: TextArea.Wrap
                    background: null
                }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: 10
            // 768p only where the CLI allows it: with JetPack's fan curve it passed the Thor's thermal
            // guard (docs/evidence/p4-video.md); the Thor edition's curve (raytone-thor-omarchy) allows it
            RComboBox { id: size; model: page.backend.stats && page.backend.stats.video_sizes ? page.backend.stats.video_sizes : ["480p"]; implicitWidth: 110 }
            RComboBox {
                model: [I18n.tr("%1 s", 5), I18n.tr("%1 s", 10)]
                currentIndex: page.duration === 5 ? 0 : 1
                onActivated: index => page.duration = index === 0 ? 5 : 10
                implicitWidth: 100
            }
            RComboBox {
                id: mode
                objectName: "videoMode"
                visible: page.autoSteps > 0
                enabled: page.alternateSteps > 0 && !page.generating
                Accessible.name: I18n.tr("Generation mode")
                model: page.alternateSteps ? [I18n.tr("Auto acceleration"), I18n.tr("%1 steps", page.alternateSteps)]
                                           : [I18n.tr("Auto acceleration")]
                currentIndex: page.useAlternate ? 1 : 0
                onActivated: index => page.useAlternate = index === 1
                implicitWidth: Math.ceil(modeMetrics.advanceWidth(I18n.tr("Auto acceleration"))) + 52
                FontMetrics { id: modeMetrics; font: mode.font }
            }
            Item { Layout.fillWidth: true }
            RButton {
                variant: page.generating ? "danger" : "primary"
                text: page.generating ? I18n.tr("Stop") : I18n.tr("Generate")
                enabled: page.generating || (prompt.text.trim() !== "" && page.autoSteps > 0)
                onClicked: page.generating ? page.backend.stopVideo() : page.generate()
            }
        }
        RowLayout {
            Layout.fillWidth: true
            Text {
                id: progressText
                text: page.status.length ? I18n.tr(...page.status)
                         : page.videoModels.length > 1 ? I18n.tr("Several video models are running. Keep one active to generate.")
                         : page.videoModel && !page.autoSteps ? I18n.tr("No acceleration mode is available for this model.") : ""
                color: page.failed ? Theme.errorText : Theme.muted
                font.family: Theme.font; font.pixelSize: Theme.sizeBody; wrapMode: Text.Wrap; Layout.fillWidth: true
            }
            visible: progressText.text !== ""
            RButton { text: I18n.tr("Open"); dense: true; visible: page.lastVideo !== ""; onClicked: page.backend.open(page.lastVideo) }
        }
    }

    Card {
        Layout.fillWidth: true
        Layout.fillHeight: true
        Text { text: I18n.tr("RECENT VIDEOS"); color: Theme.muted; font.family: Theme.font; font.pixelSize: Theme.sizeDense; font.weight: Font.Bold; font.letterSpacing: I18n.rightToLeft ? 0 : 1.4 }
        Text {
            visible: files.count === 0
            text: I18n.tr("Videos you generate are saved in ~/Videos/Raytone.")
            color: Theme.muted; font.family: Theme.font; font.pixelSize: Theme.sizeBody
        }
        Repeater {
            model: FolderListModel {
                id: files
                folder: "file://" + page.folder
                nameFilters: ["*.mp4", "*.webm", "*.mkv"]
                sortField: FolderListModel.Time
                showDirs: false
            }
            delegate: RowLayout {
                required property string fileName
                required property string filePath
                required property int fileSize
                required property int index
                visible: index < 5
                Layout.fillWidth: true
                Text { text: fileName; color: Theme.text; font.family: Theme.mono; font.pixelSize: Theme.sizeControl; elide: Text.ElideMiddle; Layout.fillWidth: true }
                Text { text: Math.round(fileSize / 1048576 * 10) / 10 + " MiB"; color: Theme.muted; font.family: Theme.font; font.pixelSize: Theme.sizeCaption }
                RButton { text: I18n.tr("Open"); dense: true; onClicked: page.backend.open(filePath) }
            }
        }
    }

    Text {
        text: I18n.tr("Video model: MiniMax H3 by MiniMax, open weights (Comfy-Org's repackage), run locally with ComfyUI.")
        color: Theme.muted; font.family: Theme.font; font.pixelSize: Theme.sizeCaption; wrapMode: Text.Wrap; Layout.fillWidth: true
    }
}
