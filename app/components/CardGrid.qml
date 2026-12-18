import QtQuick
import QtQuick.Layouts

GridLayout {
    uniformCellWidths: true
    uniformCellHeights: true
    property int firstUniformIndex: 0
    readonly property real tallest: {
        let maximum = 0
        for (const child of children) {
            if (child instanceof Card && (!firstUniformIndex || child.index >= firstUniformIndex))
                maximum = Math.max(maximum, child.implicitHeight)
        }
        return Math.ceil(maximum)
    }
}
