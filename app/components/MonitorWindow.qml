import QtQuick
import QtCore
import QtQuick.Effects
import Quickshell
import Quickshell.Wayland
import ".."
import "../logic.js" as Logic

// A non-exclusive layer leaves the desktop layout and keyboard focus alone.
// Only the visible widget receives input. Drag coordinates stay in panel space.
PanelWindow {
    id: panel
    required property var backend
    property bool resourcesOnly: false
    signal dismiss()
    anchors { top: true; left: true; right: true; bottom: true }
    color: "transparent"
    exclusionMode: ExclusionMode.Normal
    exclusiveZone: 0
    focusable: false
    WlrLayershell.namespace: "raytone-monitor"
    mask: Region { item: widget; radius: widget.radius }
    Item {
        id: blurBounds
        readonly property int inset: 2
        anchors.fill: widget
        anchors.margins: inset
    }
    BackgroundEffect.blurRegion: Region {
        item: blurBounds
        radius: Math.max(0, widget.radius - blurBounds.inset)
    }

    Settings {
        id: prefs
        location: StandardPaths.writableLocation(StandardPaths.GenericConfigLocation) + "/raytone-models/" + (panel.resourcesOnly ? "resources.ini" : "monitor.ini")
        property real horizontal: 1
        property real vertical: panel.resourcesOnly ? 1 : 0
        property int mode: 2
    }
    RectangularShadow {
        anchors.fill: widget
        radius: widget.radius
        offset: Qt.vector2d(0, 5)
        blur: 22
        spread: -2
        color: Theme.dark ? "#29000000" : "#19213e60"
    }
    Component {
        id: inferenceView
        MonitorWidget {
            backend: panel.backend
            pinned: panel.aboveWindows
            mode: prefs.mode
            onSetMode: value => prefs.mode = value
            onTogglePin: panel.aboveWindows = !panel.aboveWindows
        }
    }
    Component {
        id: resourceView
        ResourceWidget { backend: panel.backend }
    }
    Loader {
        id: widget
        sourceComponent: panel.resourcesOnly ? resourceView : inferenceView
        readonly property real radius: item?.radius ?? 0
        readonly property int inset: 18
        readonly property int spanX: Math.max(0, panel.width - width - 2 * inset)
        readonly property int spanY: Math.max(0, panel.height - height - 2 * inset)
        property real xRatio: prefs.horizontal
        property real yRatio: prefs.vertical
        x: inset + Math.round(Math.max(0, Math.min(1, xRatio)) * spanX)
        y: inset + Math.round(Math.max(0, Math.min(1, yRatio)) * spanY)
        Connections {
            target: widget.item
            function onDismiss() { panel.dismiss() }
            function onMoveBy(dx, dy) {
                widget.xRatio = (widget.x - widget.inset + dx) / Math.max(1, widget.spanX)
                widget.yRatio = (widget.y - widget.inset + dy) / Math.max(1, widget.spanY)
            }
            function onDropAt() {
                prefs.horizontal = widget.xRatio = Logic.snapFraction(widget.x - widget.inset, widget.spanX)
                prefs.vertical = widget.yRatio = Logic.snapFraction(widget.y - widget.inset, widget.spanY)
            }
        }
    }
}
