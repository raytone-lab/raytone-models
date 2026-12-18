import QtQuick
import QtCore
import QtQuick.Effects
import Quickshell
import Quickshell.Wayland
import "../logic.js" as Logic

// A non-exclusive layer leaves the desktop layout and keyboard focus alone.
// Only the visible widget receives input. Drag coordinates stay in panel space.
PanelWindow {
    id: panel
    required property var backend
    signal dismiss()
    anchors { top: true; left: true; right: true; bottom: true }
    color: "transparent"
    exclusionMode: ExclusionMode.Normal
    exclusiveZone: 0
    focusable: false
    WlrLayershell.namespace: "raytone-monitor"
    // The transparent layer covers the output. Confine input and blur to the
    // exact same rounded footprint, including while dragging and resizing.
    mask: Region { id: footprint; item: widget; radius: widget.radius }
    BackgroundEffect.blurRegion: footprint

    Settings {
        id: prefs
        location: StandardPaths.writableLocation(StandardPaths.GenericConfigLocation) + "/raytone-models/monitor.ini"
        property real horizontal: 1
        property real vertical: 0
        property int mode: 2
    }
    RectangularShadow {
        anchors.fill: widget
        radius: widget.radius
        offset: Qt.vector2d(0, 3)
        blur: 14
        spread: -2
        color: "#38000000"
    }
    MonitorWidget {
        id: widget
        backend: panel.backend
        pinned: panel.aboveWindows
        mode: prefs.mode
        onSetMode: value => prefs.mode = value
        onTogglePin: panel.aboveWindows = !panel.aboveWindows
        onDismiss: panel.dismiss()
        readonly property int inset: 12
        readonly property int spanX: Math.max(0, panel.width - width - 2 * inset)
        readonly property int spanY: Math.max(0, panel.height - height - 2 * inset)
        property real xRatio: prefs.horizontal
        property real yRatio: prefs.vertical
        x: inset + Math.round(Math.max(0, Math.min(1, xRatio)) * spanX)
        y: inset + Math.round(Math.max(0, Math.min(1, yRatio)) * spanY)
        onMoveBy: (dx, dy) => {
            xRatio = (x - inset + dx) / Math.max(1, spanX)
            yRatio = (y - inset + dy) / Math.max(1, spanY)
        }
        onDropAt: {
            prefs.horizontal = xRatio = Logic.snapFraction(x - inset, spanX)
            prefs.vertical = yRatio = Logic.snapFraction(y - inset, spanY)
        }
    }
}
