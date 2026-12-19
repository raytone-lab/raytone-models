import QtQuick
import QtQuick.Layouts
import QtQuick.Effects
import ".."

Item {
    id: meter
    required property var memory
    property string deviceName: ""
    readonly property var liftCurve: [0.22, 0.8, 0.22, 1, 1, 1]
    readonly property var fadeCurve: [0.25, 0.1, 0.25, 1, 1, 1]
    readonly property bool valid: !!memory && memory.total > 0 && memory.available >= 0 && memory.available <= memory.total
    readonly property real fraction: valid ? 1 - memory.available / memory.total : 0
    readonly property string used: valid ? ((memory.total - memory.available) / 1073741824).toFixed(1) : "—"
    readonly property string percent: valid ? Math.round(fraction * 100) + "%" : "—"
    property bool expanded: false
    property bool pinned: false
    function setOpen(open) {
        delay.stop()
        expanded = open
    }
    function togglePin() {
        forceActiveFocus()
        pinned = !pinned
        setOpen(pinned)
    }
    function dismiss() {
        pinned = false
        setOpen(false)
    }
    Timer {
        id: delay
        interval: hover.hovered ? 130 : 180
        onTriggered: meter.setOpen(hover.hovered || meter.pinned)
    }
    Keys.onSpacePressed: togglePin()
    Keys.onReturnPressed: togglePin()
    Keys.onEnterPressed: togglePin()
    Keys.onEscapePressed: dismiss()
    onVisibleChanged: if (!visible) dismiss()
    onActiveFocusChanged: if (!activeFocus) {
        pinned = false
        if (!hover.hovered) setOpen(false)
    }
    function containsPoint(source, position) {
        return panel.contains(panel.mapFromItem(source, position))
    }
    Layout.fillWidth: true
    implicitHeight: 42
    activeFocusOnTab: true
    Accessible.role: Accessible.Button
    Accessible.onPressAction: togglePin()
    Accessible.name: I18n.tr("Unified memory") + " " + used + " GiB " + percent

    onExpandedChanged: {
        opening.stop()
        closing.stop()
        if (expanded) opening.start()
        else closing.start()
    }
    ParallelAnimation {
        id: opening
        NumberAnimation { target: panel; property: "height"; to: 144; duration: 460; easing.type: Easing.BezierSpline; easing.bezierCurve: meter.liftCurve }
        NumberAnimation { target: summary; property: "opacity"; to: 0; duration: 110; easing.type: Easing.BezierSpline; easing.bezierCurve: meter.fadeCurve }
        NumberAnimation { target: summaryShift; property: "y"; to: 5; duration: 110; easing.type: Easing.BezierSpline; easing.bezierCurve: meter.liftCurve }
        SequentialAnimation {
            PauseAnimation { duration: 110 }
            NumberAnimation { target: details; property: "opacity"; to: 1; duration: 260; easing.type: Easing.BezierSpline; easing.bezierCurve: meter.fadeCurve }
        }
        SequentialAnimation {
            PauseAnimation { duration: 70 }
            NumberAnimation { target: detailsShift; property: "y"; to: 0; duration: 360; easing.type: Easing.BezierSpline; easing.bezierCurve: meter.liftCurve }
        }
    }
    ParallelAnimation {
        id: closing
        NumberAnimation { target: panel; property: "height"; to: 42; duration: 340; easing.type: Easing.BezierSpline; easing.bezierCurve: [0.4, 0, 0.2, 1, 1, 1] }
        NumberAnimation { target: details; property: "opacity"; to: 0; duration: 140; easing.type: Easing.BezierSpline; easing.bezierCurve: meter.fadeCurve }
        NumberAnimation { target: detailsShift; property: "y"; to: 10; duration: 240; easing.type: Easing.BezierSpline; easing.bezierCurve: meter.fadeCurve }
        SequentialAnimation {
            PauseAnimation { duration: 140 }
            NumberAnimation { target: summary; property: "opacity"; to: 1; duration: 180; easing.type: Easing.BezierSpline; easing.bezierCurve: meter.fadeCurve }
        }
        SequentialAnimation {
            PauseAnimation { duration: 100 }
            NumberAnimation { target: summaryShift; property: "y"; to: 0; duration: 280; easing.type: Easing.BezierSpline; easing.bezierCurve: meter.liftCurve }
        }
    }

    component MeterText: Text {
        font.family: Theme.font
        font.pixelSize: 12
        color: "#DDE6FA"
    }

    Rectangle {
        id: panel
        anchors.bottom: parent.bottom
        width: parent.width
        height: 42
        radius: 11
        color: "#050A1D"
        clip: true
        HoverHandler {
            id: hover
            cursorShape: Qt.PointingHandCursor
            onHoveredChanged: if (!meter.pinned) delay.restart()
        }
        TapHandler { onTapped: meter.togglePin() }
        Rectangle {
            id: mask
            anchors.fill: parent
            radius: panel.radius
            layer.enabled: true
            visible: false
        }
        Image {
            anchors.fill: parent
            source: "../brand/workspace.webp"
            fillMode: Image.PreserveAspectCrop
            verticalAlignment: Image.AlignBottom
            opacity: 0.87
            layer.enabled: true
            layer.effect: MultiEffect { maskEnabled: true; maskSource: mask }
        }
        RowLayout {
            id: summary
            anchors.bottom: parent.bottom
            anchors.bottomMargin: 10
            anchors.horizontalCenter: parent.horizontalCenter
            width: parent.width - 28
            height: 22
            spacing: 8
            opacity: 1
            transform: Translate { id: summaryShift; y: 0 }
            Image { source: "../icons/engines-dark.svg"; sourceSize: Qt.size(15, 15) }
            MeterText { text: meter.used + " GiB"; font.pixelSize: 13; font.weight: Font.DemiBold; color: "white" }
            MeterText { text: meter.percent }
            Item { Layout.fillWidth: true }
            Rectangle { width: 6; height: 6; radius: 3; color: meter.valid ? "#22A06B" : "#8993A6" }
        }
        Item {
            id: details
            anchors.bottom: parent.bottom
            anchors.bottomMargin: 14
            anchors.horizontalCenter: parent.horizontalCenter
            width: parent.width - 28
            height: 116
            opacity: 0
            transform: Translate { id: detailsShift; y: 10 }
            Row {
                spacing: 6
                Image { anchors.verticalCenter: parent.verticalCenter; source: "../icons/engines-dark.svg"; sourceSize: Qt.size(14, 14) }
                MeterText { text: I18n.tr("Local device") }
            }
            MeterText {
                y: 25
                width: parent.width
                text: meter.deviceName || I18n.tr("LOCAL WORKSPACE")
                elide: Text.ElideRight
                color: "white"
                font.pixelSize: 14
                font.weight: Font.DemiBold
            }
            RowLayout {
                y: 52
                width: parent.width
                spacing: 4
                MeterText { text: meter.used; font.pixelSize: 22; font.weight: Font.DemiBold; color: "white"; Layout.alignment: Qt.AlignBaseline }
                MeterText { text: meter.valid ? "/ " + Math.round(meter.memory.total / 1073741824) + " GiB" : ""; Layout.alignment: Qt.AlignBaseline }
                Item { Layout.fillWidth: true }
                MeterText { text: meter.percent; color: "#E6EDF5"; font.weight: Font.DemiBold; Layout.alignment: Qt.AlignBaseline }
            }
            Rectangle {
                y: 86
                width: parent.width
                height: 5
                radius: 3
                color: "#29FFFFFF"
                Rectangle {
                    width: parent.width * meter.fraction
                    height: parent.height
                    radius: 3
                    color: "#E4B747"
                    Behavior on width { NumberAnimation { duration: 260; easing.type: Easing.OutCubic } }
                }
            }
            MeterText { anchors.bottom: parent.bottom; text: I18n.tr("Unified memory") }
        }
    }
}
