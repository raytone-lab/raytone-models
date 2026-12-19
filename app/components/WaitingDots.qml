import QtQuick
import ".."

Row {
    spacing: 4
    Repeater {
        model: 3
        Rectangle {
            required property int index
            width: 5
            height: 5
            radius: width / 2
            color: Theme.muted
            opacity: 0.35
            SequentialAnimation on opacity {
                running: parent.visible
                loops: Animation.Infinite
                PauseAnimation { duration: 110 * index }
                NumberAnimation { from: 0.35; to: 1; duration: 230 }
                NumberAnimation { from: 1; to: 0.35; duration: 280 }
                PauseAnimation { duration: 420 - 110 * index }
            }
        }
    }
}
