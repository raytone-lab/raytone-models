import QtQuick
import ".."

Item {
    Component.onCompleted: Theme.modalDepth++
    Component.onDestruction: Theme.modalDepth--
}
