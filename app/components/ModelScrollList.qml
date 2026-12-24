import QtQuick
import QtQuick.Controls
import ".."

ListView {
    id: list
    required property int rowHeight
    property color backdrop: Qt.alpha(Theme.canvas, 1)
    readonly property int visibleRows: Math.min(count, 5)
    readonly property bool fadeTop: count > visibleRows && !atYBeginning
    readonly property bool fadeBottom: count > visibleRows && !atYEnd
    implicitHeight: Math.max(0, visibleRows * (rowHeight + spacing) - spacing)
    clip: true
    boundsBehavior: Flickable.StopAtBounds
    flickableDirection: Flickable.VerticalFlick
    snapMode: ListView.SnapToItem
    ScrollBar.vertical: RScrollBar {}

    component EdgeFade: Rectangle {
        parent: list
        z: 2
        width: Math.max(0, list.width - 10)
        height: Math.round(list.rowHeight * 0.34)
        visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: 140; easing.type: Easing.OutCubic } }
        gradient: Gradient {
            GradientStop { position: 0; color: list.backdrop }
            GradientStop { position: 0.55; color: Qt.alpha(list.backdrop, 0.32) }
            GradientStop { position: 1; color: Qt.alpha(list.backdrop, 0) }
        }
    }
    EdgeFade { opacity: list.fadeTop ? 1 : 0 }
    EdgeFade {
        anchors.bottom: parent.bottom
        rotation: 180
        opacity: list.fadeBottom ? 1 : 0
    }
}
