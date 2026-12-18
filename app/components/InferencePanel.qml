import QtQuick
import QtQuick.Layouts
import ".."

ColumnLayout {
    id: panel
    required property var backend
    required property var selected
    required property var stats
    required property var history
    signal picked(string key)
    property int minutes: 1
    readonly property var counters: stats?.instances?.find(entry => entry.id === selected?.id)?.counters
    readonly property bool chat: selected?.chat !== false
    readonly property bool audio: selected?.role === "music" && !!backend.previewEnabled
    readonly property var points: history.filter(entry => entry.time > stats.time - 60 * minutes)
    readonly property real peak: Math.max(0,...points.map(entry => entry.speed))
    readonly property real mean: points.reduce((total,entry) => total + entry.speed,0) / Math.max(1,points.length)
    readonly property string speed: points.length ? points[points.length-1].speed + " tok/s" : "—"
    Layout.fillWidth: true
    spacing: 12
    GridLayout {
        Layout.fillWidth: true
        columns: Math.max(1,Math.min(3, panel.backend.instances.length, Math.floor(panel.width / 205)))
        uniformCellWidths: true
        columnSpacing: 8
        Repeater {
            model: panel.backend.instances
            RButton {
                id: option
                required property var modelData
                readonly property bool active: modelData.id === panel.selected?.id
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                implicitHeight: 56
                Accessible.selected: active
                text: modelData.served_name
                onClicked: panel.picked(modelData.id)
                background: Rectangle {
                    radius: Theme.radiusCallout
                    color: option.active ? Theme.glassRaised : option.hovered ? Theme.glass : Theme.glassTrack
                    border.color: option.visualFocus ? Theme.focus : Theme.glassEdge
                    Behavior on color { ColorAnimation { duration: Theme.feedbackDuration } }
                    Behavior on border.color { ColorAnimation { duration: 160 } }
                }
                contentItem: RowLayout {
                    spacing: 9
                    Rectangle { width: 6; height: 6; radius: 3; color: option.active ? Theme.switchOn : Theme.hoverBorder }
                    ColumnLayout {
                        spacing: 2
                        Text { Layout.fillWidth: true; text: option.text; font: option.font; color: Theme.text; elide: Text.ElideMiddle }
                        Text { text: I18n.tr(option.modelData.role || "chat") + "  ·  " + option.modelData.engine; font.family: Theme.font; font.pixelSize: Theme.sizeCaption; color: Theme.muted }
                    }
                    Text { visible: option.width > 250; text: option.modelData.chat === false ? I18n.tr("Ready") : option.active ? panel.speed : ":" + option.modelData.port; color: Theme.muted; font.family: Theme.font; font.pixelSize: Theme.sizeCaption }
                }
            }
        }
    }
    Card {
        Layout.fillWidth: true
        spacing: 14
        RowLayout {
            Layout.fillWidth: true
            Text { Layout.fillWidth: true; text: panel.selected?.served_name || ""; elide: Text.ElideMiddle; color: Theme.text; font.family: Theme.font; font.pixelSize: Theme.sizeCard; font.weight: Font.DemiBold }
            Text { text: (panel.selected?.engine || "") + "  ·  :" + (panel.selected?.port || ""); color: Theme.muted; font.family: Theme.mono; font.pixelSize: Theme.sizeControl }
            SegmentedControl {
                visible: panel.chat
                cellWidth: 68
                labels: [I18n.tr("1 min"),I18n.tr("5 min")]
                currentIndex: panel.minutes === 1 ? 0 : 1
                onSelected: index => panel.minutes = index ? 5 : 1
            }
        }
        GridLayout {
            id: metricGrid
            Layout.fillWidth: true
            columns: panel.chat ? 4 : 3
            uniformCellWidths: true
            Repeater {
                model: panel.chat ? [[I18n.tr("Generation speed"),panel.speed], [I18n.tr("First token"),panel.counters?.ttft != null ? panel.counters.ttft + " ms" : "—"],
                    [I18n.tr("KV cache"),panel.counters?.kv != null ? panel.counters.kv + "%" : "—"], [I18n.tr("Active / queued"),(panel.counters?.running ?? "—") + " / " + (panel.counters?.waiting ?? "—")]] :
                    [[I18n.tr("Service"),I18n.tr(panel.selected?.ready ? "Ready" : "Starting")], [I18n.tr("Task"),I18n.tr(panel.audio && panel.backend.benchmark === panel.selected?.id ? "Running" : panel.audio && panel.backend.completedTest === panel.selected?.id ? "Completed" : "Idle")],
                    [I18n.tr("Last duration"),panel.audio && panel.backend.completedTest === panel.selected?.id ? "0.2 s" : "—"]]
                ColumnLayout {
                    required property var modelData
                    Layout.fillWidth: true
                    Layout.preferredWidth: Math.max(1, (panel.width - 32 - (metricGrid.columns - 1) * metricGrid.columnSpacing) / metricGrid.columns)
                    Text { text: parent.modelData[0]; color: Theme.muted; font.family: Theme.font; font.pixelSize: Theme.sizeCaption }
                    Text { text: parent.modelData[1]; color: Theme.text; font.family: Theme.font; font.pixelSize: 18; font.weight: Font.DemiBold }
                }
            }
        }
        RButton {
            visible: panel.audio
            enabled: !panel.backend.benchmark
            text: I18n.tr("Test 2 s audio · no file saved")
            onClicked: panel.backend.testAudio(panel.selected.id)
        }
        Canvas {
            id: trend
            visible: panel.chat
            Layout.fillWidth: true
            Layout.preferredHeight: 138
            property var data: panel.points
            property color grid: Theme.border
            property color line: Theme.dark ? "#77d5c9" : "#19877f"
            onGridChanged: requestPaint()
            onDataChanged: requestPaint()
            onVisibleChanged: requestPaint()
            onPaint: {
                const brush = getContext("2d")
                brush.reset()
                const bottom = height-18
                const maxRate = Math.max(25,Math.ceil(panel.peak/10)*10)
                brush.fillStyle = Theme.muted
                brush.font = "11px sans-serif"
                for (let step=0; step<=4; step++) {
                    const top = 7 + (bottom-7)*step/4
                    brush.fillText(String(Math.round(maxRate*(4-step)/4)),0,top+3)
                    brush.strokeStyle = grid
                    brush.beginPath(); brush.moveTo(28,top); brush.lineTo(width,top); brush.stroke()
                    if (panel.stats?.time) brush.fillText(Qt.formatTime(new Date((panel.stats.time - (4-step)*panel.minutes*15)*1000),"hh:mm:ss"),28+(width-82)*step/4,height-2)
                }
                if (!data.length) return
                const horizontal = point => 28+(width-31)*(1-(panel.stats.time-point.time)/(60*panel.minutes))
                const vertical = point => bottom-(bottom-7)*point.speed/maxRate
                brush.beginPath()
                for (const point of data) brush.lineTo(horizontal(point),vertical(point))
                brush.strokeStyle = line; brush.lineWidth = 2; brush.stroke()
                const last = data[data.length-1]
                brush.lineTo(horizontal(last),bottom); brush.lineTo(horizontal(data[0]),bottom); brush.closePath()
                const fade = brush.createLinearGradient(0,0,0,bottom)
                fade.addColorStop(0,Qt.alpha(line,0.24)); fade.addColorStop(1,Qt.alpha(line,0.01))
                brush.fillStyle = fade; brush.fill()
                brush.beginPath(); brush.arc(horizontal(last), vertical(last),3,0,Math.PI*2); brush.fillStyle = line; brush.fill()
            }
        }
        Text {
            visible: panel.chat
            color: Theme.muted; font.family: Theme.font; font.pixelSize: Theme.sizeControl
            text: panel.points.length ? I18n.tr("Mean %1 · Peak %2 tok/s",panel.mean.toFixed(1),panel.peak) : I18n.tr("Waiting for telemetry")
        }
    }
    Card {
        visible: panel.chat
        Layout.fillWidth: true
        RowLayout {
            Layout.fillWidth: true
            Text { Layout.fillWidth: true; text: I18n.tr("Inference activity"); color: Theme.text; font.family: Theme.font; font.pixelSize: Theme.sizeNav; font.weight: Font.DemiBold }
            Text { text: I18n.tr("Input %1 · Output %2",panel.counters?.prompt_tokens ?? "—",panel.counters?.generation_tokens ?? "—"); color: Theme.muted; font.family: Theme.font; font.pixelSize: Theme.sizeControl }
        }
        Text { text: (panel.stats?.time ? Qt.formatTime(new Date(panel.stats.time*1000),"hh:mm:ss") : "—") + "    ·    " + panel.speed; color: Theme.muted; font.family: Theme.mono; font.pixelSize: Theme.sizeControl }
    }
}
