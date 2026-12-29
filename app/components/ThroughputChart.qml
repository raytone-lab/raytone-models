import QtQuick
import QtQuick.Controls
import ".."
import "../logic.js" as Logic

Item {
    id: chart
    required property var series
    required property int seconds
    required property bool paused
    property var selected: null
    signal picked(var point)
    implicitHeight: 175
    readonly property real ceiling: Math.max(25, Math.ceil(series.peak / 25) * 25)
    readonly property real start: series.end - seconds
    readonly property var marker: hover.hovered ? nearest(hover.point.position.x) : selected
    function nearest(x) {
        const t = start + seconds * x / plot.width
        return series.points.reduce((a, b) => !a || Math.abs(b.time - t) < Math.abs(a.time - t) ? b : a, null)
    }
    function xAt(t) { return (t - start) * plot.width / seconds }
    function yAt(rate) { return plot.height * (1 - rate / ceiling) }

    Item {
        id: plot
        anchors.fill: parent
        anchors.margins: 6
        anchors.leftMargin: 37
        anchors.bottomMargin: 22
        Repeater {
            model: 6
            delegate: Rectangle {
                required property int index
                width: plot.width; height: 1
                y: index * plot.height / 5
                color: Theme.border
                opacity: 0.65
                Text {
                    anchors.right: parent.left; anchors.rightMargin: 7
                    anchors.verticalCenter: parent.verticalCenter
                    text: chart.ceiling * (5 - parent.index) / 5
                    font.family: Theme.mono; font.pixelSize: Theme.sizeCaption; color: Theme.text
                }
            }
        }
        Repeater {
            id: ticks
            model: chart.seconds === 300 ? (plot.width < 460 ? 3 : 6) : (plot.width < 420 ? 3 : 5)
            delegate: Text {
                required property int index
                readonly property real fraction: index / (ticks.count - 1)
                x: Math.max(0, Math.min(plot.width - width, plot.width * fraction - width / 2))
                y: plot.height + 5
                text: chart.series.points.length
                      ? I18n.monitorTime(chart.seconds * (1 - fraction), chart.paused, true) : ""
                font.family: Theme.mono; font.pixelSize: Theme.sizeCaption; color: Theme.muted
            }
        }
        Canvas {
            id: trace
            anchors.fill: parent
            property var samples: chart.series
            property color ink: Theme.focus
            onSamplesChanged: requestPaint()
            onInkChanged: requestPaint()
            onWidthChanged: requestPaint()
            onHeightChanged: requestPaint()
            onPaint: {
                const c = getContext("2d")
                c.reset()
                const fill = c.createLinearGradient(0, 0, 0, height)
                fill.addColorStop(0, Qt.alpha(ink, 0.32))
                fill.addColorStop(1, Qt.alpha(ink, 0.03))
                c.strokeStyle = ink
                c.lineWidth = 2
                c.lineJoin = "round"
                c.fillStyle = fill
                let first = null, last = null
                for (const p of samples.points.concat([null])) {
                    if (!p || p.rate === null) {
                        if (first !== null) {
                            c.stroke()
                            c.lineTo(last, height)
                            c.lineTo(first, height)
                            c.fill()
                            first = null
                        }
                        continue
                    }
                    last = chart.xAt(p.time)
                    if (first === null) {
                        first = last
                        c.beginPath()
                        c.moveTo(first, chart.yAt(p.rate))
                    } else c.lineTo(last, chart.yAt(p.rate))
                }
            }
        }
        HoverHandler { id: hover; cursorShape: Qt.CrossCursor }
        TapHandler { onTapped: eventPoint => chart.picked(chart.nearest(eventPoint.position.x)) }
        Rectangle {
            visible: !!chart.marker
            x: visible ? chart.xAt(chart.marker.time) : 0
            width: 1; height: parent.height
            color: Theme.focus
        }
        Rectangle {
            readonly property var point: chart.marker || chart.series.points[chart.series.points.length - 1]
            visible: !!point && point.rate !== null
            x: visible ? chart.xAt(point.time) - width / 2 : 0
            y: visible ? chart.yAt(point.rate) - height / 2 : 0
            width: 8; height: 8; radius: 4; color: Theme.focus
        }
        Rectangle {
            visible: !!chart.marker
            x: Math.max(0, Math.min(plot.width - width, chart.marker ? chart.xAt(chart.marker.time) - width / 2 : 0))
            width: hint.implicitWidth + 18; height: hint.implicitHeight + 10
            color: Theme.rail; radius: 6; border.color: Theme.border
            Text {
                id: hint
                anchors.centerIn: parent
                color: Theme.text; font.family: Theme.mono; font.pixelSize: Theme.sizeControl
                text: chart.marker ? I18n.monitorTime(chart.series.end - chart.marker.time, chart.paused) + "  "
                                     + Logic.metric(chart.marker.rate, 1, " tok/s") : ""
            }
        }
    }
}
