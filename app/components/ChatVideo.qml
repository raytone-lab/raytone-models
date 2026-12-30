import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Effects
import QtMultimedia
import ".."

Item {
    id: root
    objectName: "chatPlayer"
    readonly property alias duration: player.duration
    readonly property alias position: player.position
    readonly property alias source: player.source
    readonly property bool failed: player.error !== MediaPlayer.NoError
    property var playbackWindow: null
    property int previousVisibility: Window.Windowed
    readonly property bool expanded: playbackWindow !== null
    readonly property bool playing: player.playbackState === MediaPlayer.PlayingState
    readonly property var remote: parent?.remotePlayback
    readonly property string artifact: parent?.artifact || ""
    property string applied: ""
    property bool ready: false
    function syncPlayback() {
        if (!ready || !artifact || !duration || !remote || remote.request_id === applied) return
        applied = remote.request_id
        if (remote.artifact_id !== artifact) {
            if (playing) player.pause()
            return
        }
        if (remote.writer === parent.writer) return
        const elapsed = remote.playing ? Math.max(0, Date.now() - remote.at_ms) : 0
        const target = Math.min(duration, remote.position_ms + elapsed)
        const start = remote.playing && target < duration
        if (!start && playing) player.pause()
        if (Math.abs(player.position - target) > (start && playing ? 50 : 0)) player.position = target
        if (start && !playing) player.play()
    }
    onRemoteChanged: syncPlayback()
    onDurationChanged: syncPlayback()
    onArtifactChanged: { applied = ""; syncPlayback() }
    function clock(ms) {
        const seconds = Math.floor(ms / 1000)
        return Math.floor(seconds / 60) + ":" + String(seconds % 60).padStart(2, "0")
    }
    function toggle() {
        const start = !playing
        if (start) {
            if (player.mediaStatus === MediaPlayer.EndOfMedia) player.position = 0
            player.play()
        } else player.pause()
        parent.broadcast(start, player.position)
    }
    function exitFullscreen() {
        const host = playbackWindow
        if (!host) return
        playbackWindow = null
        if (host.visibility === Window.FullScreen) host.visibility = previousVisibility
    }
    function fullscreen() {
        if (expanded) return exitFullscreen()
        const host = root.Window.window
        if (!host) return
        previousVisibility = host.visibility
        playbackWindow = host
        host.showFullScreen()
    }
    MediaPlayer {
        id: player
        source: root.parent?.mediaUrl || ""
        audioOutput: AudioOutput { id: sound }
        videoOutput: output
        onMediaStatusChanged: if (mediaStatus === MediaPlayer.LoadedMedia && !root.ready) {
            pause()
            root.ready = true
            root.syncPlayback()
        } else if (mediaStatus === MediaPlayer.EndOfMedia && root.remote?.artifact_id === root.artifact && root.remote.playing) {
            root.parent.broadcast(false, duration)
        }
    }
    Shortcut { sequence: "Escape"; enabled: root.expanded; onActivated: root.exitFullscreen() }
    Component.onDestruction: exitFullscreen()
    Connections {
        target: root.playbackWindow
        function onVisibilityChanged() {
            if (root.playbackWindow?.visibility !== Window.FullScreen) root.playbackWindow = null
        }
    }
    component PlayerButton: ToolButton {
        id: control
        Layout.preferredWidth: 36
        Layout.preferredHeight: 36
        hoverEnabled: true
        background: Rectangle {
            radius: 18
            color: control.down ? "#45ffffff" : control.hovered ? "#26ffffff" : "transparent"
            Behavior on color { ColorAnimation { duration: 120 } }
        }
        contentItem: Text {
            text: control.text
            color: "white"
            font.pixelSize: 18
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
        }
    }
    Rectangle {
        id: corners
        anchors.fill: parent
        radius: 14
        visible: false
        layer.enabled: true
    }
    Rectangle {
        id: frame
        parent: root.expanded ? root.playbackWindow.contentItem : root
        z: root.expanded ? 1000 : 0
        anchors.fill: parent
        color: "#121318"
        layer.enabled: !root.expanded
        layer.effect: MultiEffect { maskEnabled: true; maskSource: corners }
        VideoOutput {
            id: output
            objectName: "chatVideoOutput"
            anchors.fill: parent
            fillMode: VideoOutput.PreserveAspectFit
            endOfStreamPolicy: VideoOutput.KeepLastFrame
        }
        MouseArea {
            anchors.fill: parent
            onClicked: root.toggle()
        }
        Rectangle {
            width: parent.width
            height: 96
            anchors.bottom: parent.bottom
            gradient: Gradient {
                GradientStop { position: 0; color: "transparent" }
                GradientStop { position: 1; color: "#cf000000" }
            }
        }
        RowLayout {
            anchors { left: parent.left; right: parent.right; bottom: seek.top; leftMargin: 12; rightMargin: 12 }
            spacing: 6
            PlayerButton { text: root.playing ? "Ⅱ" : "▶"; onClicked: root.toggle() }
            Text {
                text: root.clock(seek.pressed ? seek.value : player.position) + " / " + root.clock(player.duration)
                color: "white"
                font.family: Theme.font
                font.pixelSize: 13
                Layout.fillWidth: true
            }
            PlayerButton {
                enabled: player.hasAudio
                opacity: enabled ? 1 : 0.55
                onClicked: sound.muted = !sound.muted
                contentItem: Canvas {
                    property bool silent: sound.muted || !player.hasAudio
                    onSilentChanged: requestPaint()
                    onPaint: {
                        const ctx = getContext("2d")
                        ctx.reset()
                        ctx.translate(width / 2, height / 2)
                        ctx.fillStyle = ctx.strokeStyle = "white"
                        ctx.lineWidth = 1.6
                        ctx.beginPath()
                        ctx.moveTo(-9,-3); ctx.lineTo(-5,-3); ctx.lineTo(0,-7); ctx.lineTo(0,7); ctx.lineTo(-5,3); ctx.lineTo(-9,3); ctx.fill()
                        ctx.beginPath()
                        if (silent) {
                            ctx.moveTo(3,-3); ctx.lineTo(9,3); ctx.moveTo(3,3); ctx.lineTo(9,-3)
                        } else {
                            ctx.arc(0,0,5,-0.8,0.8); ctx.stroke(); ctx.beginPath(); ctx.arc(0,0,9,-0.8,0.8)
                        }
                        ctx.stroke()
                    }
                }
            }
            PlayerButton { text: root.expanded ? "⤡" : "⛶"; onClicked: root.fullscreen() }
        }
        Slider {
            id: seek
            objectName: "chatVideoSeek"
            anchors { bottom: parent.bottom; left: parent.left; right: parent.right; leftMargin: 16; rightMargin: 16; bottomMargin: 6 }
            height: 22
            padding: 0
            enabled: player.seekable
            to: Math.max(1,player.duration)
            value: player.position
            onMoved: {
                player.position = value
                if (!pressed && root.ready) root.parent.broadcast(root.playing, value)
            }
            onPressedChanged: if (!pressed && root.ready) root.parent.broadcast(root.playing, value)
            background: Rectangle {
                y: 9; height: 4; radius: 2; color: "#65ffffff"
                width: seek.availableWidth
                Rectangle { width: parent.width * seek.visualPosition; height: 4; radius: 2; color: "white" }
            }
            handle: Rectangle {
                x: seek.visualPosition * (seek.width - width)
                y: 6; width: 10; height: 10; radius: 5; color: "white"
            }
        }
    }
}
