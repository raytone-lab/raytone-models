import QtQuick
import QtQuick.Layouts
import ".."
import "../logic.js" as Logic

RowLayout {
    id: meters
    required property var gpu
    required property var memory
    property bool relativeMemory: false
    readonly property var used: Logic.memoryPercent(memory)
    spacing: 8
    component Gauge: Rectangle {
        id: gauge
        required property string label
        required property string reading
        required property var percent
        required property color tint
        Layout.fillWidth: true
        Layout.preferredWidth: 1
        implicitHeight: 56
        radius: Theme.radiusCallout
        color: Theme.dark ? "#18ffffff" : "#bbffffff"
        Accessible.role: Accessible.ProgressBar
        Accessible.name: label + " " + reading
        RowLayout {
            anchors { left: parent.left; right: parent.right; top: parent.top; margins: 11 }
            spacing: 4
            Text {
                Layout.fillWidth: true
                text: gauge.label
                font.family: Theme.font
                font.pixelSize: 11
                font.weight: Font.DemiBold
                color: Theme.dark ? Theme.muted : gauge.tint
            }
            Text {
                text: gauge.reading
                font.family: Theme.font
                font.features: ({"tnum":1})
                font.pixelSize: 14
                font.weight: Font.DemiBold
                color: Theme.text
            }
        }
        Rectangle {
            anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: 12 }
            height: 5
            radius: 2.5
            color: Theme.dark ? Theme.glassTrack : Qt.alpha(gauge.tint, 0.13)
            Rectangle {
                height: parent.height
                radius: parent.radius
                color: gauge.tint
                width: Number.isFinite(gauge.percent) ? parent.width * Math.max(0, Math.min(1, gauge.percent / 100)) : 0
                Behavior on width { NumberAnimation { duration: 320; easing.type: Easing.OutCubic } }
            }
        }
    }
    Gauge {
        label: "GPU"
        percent: meters.gpu?.busy
        reading: Logic.metric(percent, 0, "%")
        tint: Theme.dark ? "#84b5ff" : "#3565c9"
        HoverHandler { id: gpuHover }
        RTip { visible: gpuHover.hovered; text: I18n.tr("GPU busy") }
    }
    Gauge {
        id: memoryGauge
        label: "MEM"
        percent: meters.used
        readonly property string amount: percent === null ? "—" : Logic.metric((meters.memory.total - meters.memory.available) / Logic.GIB, 1, " GiB")
        reading: meters.relativeMemory ? Logic.metric(percent, 0, "%") : amount
        tint: Theme.dark ? "#55d6bf" : "#087f73"
        HoverHandler { id: memoryHover }
        RTip { visible: memoryHover.hovered; text: I18n.tr("Unified memory") + "  " + (meters.relativeMemory ? memoryGauge.amount : Logic.metric(meters.used, 0, "%")) }
    }
}
