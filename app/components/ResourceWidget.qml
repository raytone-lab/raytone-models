import QtQuick
import ".."

MonitorGlass {
    id: mini
    required property var backend
    signal moveBy(real dx, real dy)
    signal dropAt()
    signal dismiss()
    width: 310
    height: header.height + meters.implicitHeight + 12
    MouseArea {
        anchors.fill: parent
        cursorShape: pressed ? Qt.ClosedHandCursor : Qt.OpenHandCursor
        property point origin
        onPressed: event => origin = Qt.point(event.x, event.y)
        onPositionChanged: event => {
            if (pressed) mini.moveBy(event.x - origin.x, event.y - origin.y)
        }
        onReleased: mini.dropAt()
        onCanceled: mini.dropAt()
    }
    MonitorHeader {
        id: header
        width: parent.width
        title: I18n.tr("System resources")
        onDismiss: mini.dismiss()
    }
    ResourceMeters {
        id: meters
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: 12 }
        gpu: mini.backend.stats?.gpu
        memory: mini.backend.stats?.memory
    }
}
