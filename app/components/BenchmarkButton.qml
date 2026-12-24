import QtQuick
import QtQuick.Layouts
import QtQuick.Shapes
import ".."

RButton {
    id: benchmark
    required property var backend
    objectName: "openBenchmark"
    leftPadding: 12
    rightPadding: 12
    readonly property bool engaged: hovered || visualFocus
    text: I18n.tr("Benchmark")
    readonly property string website: "https://benchmark.ruidong.com/"
    Accessible.description: I18n.tr("Compare model performance in your browser.")
    onClicked: {
        if (!Qt.openUrlExternally(website))
            benchmark.backend.lastError = I18n.tr("Could not open the browser. Visit %1 manually.", website)
    }
    RTip { visible: benchmark.hovered; text: benchmark.Accessible.description }
    contentItem: RowLayout {
        spacing: 8
        Shape {
            Layout.preferredWidth: 16
            Layout.preferredHeight: 16
            preferredRendererType: Shape.CurveRenderer
            ShapePath {
                strokeWidth: 1.45
                strokeColor: Theme.text
                fillColor: "transparent"
                capStyle: ShapePath.RoundCap
                joinStyle: ShapePath.RoundJoin
                PathSvg { path: "M2.35 12.5 A6.6 6.6 0 1 1 13.65 12.5 M8 9.1 L11.1 6" }
            }
        }
        Text { text: benchmark.text; font: benchmark.font; color: Theme.text }
        Shape {
            Layout.preferredWidth: 12
            Layout.preferredHeight: 12
            transform: Translate {
                x: benchmark.engaged && !benchmark.down ? 1.5 : 0
                y: -x
                Behavior on x { NumberAnimation { duration: 180; easing.type: Easing.OutCubic } }
            }
            preferredRendererType: Shape.CurveRenderer
            ShapePath {
                strokeWidth: 1.4
                strokeColor: benchmark.engaged ? Theme.text : Theme.muted
                Behavior on strokeColor { ColorAnimation { duration: Theme.feedbackDuration } }
                fillColor: "transparent"
                capStyle: ShapePath.RoundCap
                joinStyle: ShapePath.RoundJoin
                PathSvg { path: "M2 10L10 2 M3 2H10V9" }
            }
        }
    }
}
