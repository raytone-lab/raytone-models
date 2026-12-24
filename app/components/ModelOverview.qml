import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import ".."
import "../logic.js" as Logic

// Each row describes the model's own work. Hardware readings belong to the host.
GlassPanel {
    id: overview
    required property var models
    required property var history
    required property string selectedId
    signal choose(string id)
    readonly property var latest: history[history.length - 1]
    readonly property var previous: history[history.length - 2]
    implicitHeight: 12 + list.implicitHeight

    function summary(m) {
        const data = Logic.mediaStatus(latest, m.id)
        if (m.engine === "acestep") {
            if (data.state === "running") return I18n.tr("Generating") + "  " + Logic.metric(data.seconds, 1, " s")
            if (data.ready !== undefined) return data.ready ? I18n.tr("Ready") : I18n.tr("Starting")
        }
        if (!m.ready) return I18n.tr("Starting")
        if (m.engine === "comfyui") {
            if (data.steps) return I18n.tr("Step %1 / %2", data.step, data.steps)
            if (data.running) return I18n.tr("Generating")
            if (data.waiting) return I18n.tr("Queued")
            return data.running === 0 ? I18n.tr("Idle") : I18n.tr("Waiting for telemetry")
        }
        if (Logic.tokenModel(m)) {
            const rate = Logic.tokensPerSecond(previous, latest, m.id)
            return rate === null ? I18n.tr("Waiting for telemetry") : Logic.metric(rate, 1, " tok/s")
        }
        return I18n.tr("Ready")
    }

    ModelScrollList {
        id: list
        objectName: "monitorModelList"
        anchors.fill: parent
        anchors.margins: 6
        rowHeight: 39
        backdrop: Qt.tint(Qt.alpha(Theme.canvas, 1), overview.color)
        spacing: 2
        model: overview.models.length
        currentIndex: overview.models.findIndex(entry => entry.id === overview.selectedId)
        highlightMoveDuration: 180
        function revealSelection() {
            if (visible && currentIndex >= 0) positionViewAtIndex(currentIndex, ListView.Contain)
        }
        onVisibleChanged: Qt.callLater(revealSelection)
        onHeightChanged: Qt.callLater(revealSelection)
        onCurrentIndexChanged: Qt.callLater(revealSelection)
        delegate: ItemDelegate {
            id: row
            required property int index
            readonly property var modelData: overview.models[index] || ({})
            highlighted: modelData.id === overview.selectedId
            width: list.width - (list.contentHeight > list.height ? 10 : 0)
            height: list.rowHeight
            hoverEnabled: true
            Accessible.name: title.text + " " + category.text + " " + summaryLabel.text
            Accessible.selected: highlighted
            onClicked: overview.choose(modelData.id)
            ActionHover {}
            background: Rectangle {
                color: row.highlighted || row.hovered ? Theme.raised : "transparent"
                border.color: row.visualFocus ? Theme.focus : "transparent"
                radius: Theme.radiusCallout
                Rectangle {
                    visible: row.highlighted
                    width: 3; height: parent.height - 16; radius: 2
                    x: 5; y: 8; color: Theme.accent
                }
            }
            contentItem: RowLayout {
                spacing: 12
                Text {
                    id: title
                    Layout.leftMargin: 10; Layout.fillWidth: true
                    text: row.modelData.served_name || ""
                    textFormat: Text.PlainText; elide: Text.ElideRight
                    color: Theme.text; font.family: Theme.font; font.pixelSize: Theme.sizeNav
                    font.weight: row.highlighted ? Font.Bold : Font.Medium
                }
                Text {
                    id: category
                    Layout.preferredWidth: 140
                    visible: overview.width > 490
                    text: (row.modelData.engine === "acestep" ? I18n.tr("Music")
                          : row.modelData.role === "video" ? I18n.tr("Video")
                          : row.modelData.chat ? I18n.tr("Chat") : row.modelData.role || "") + "   " + row.modelData.engine
                    elide: Text.ElideRight; color: Theme.muted
                    font.family: Theme.font; font.pixelSize: Theme.sizeControl
                }
                Text {
                    id: summaryLabel
                    Layout.preferredWidth: Math.min(180, overview.width * 0.38)
                    horizontalAlignment: Text.AlignRight
                    elide: Text.ElideRight
                    text: overview.summary(row.modelData)
                    color: row.highlighted ? Theme.focus : Theme.muted
                    font.family: Theme.font; font.pixelSize: Theme.sizeBody
                }
            }
        }
    }
}
