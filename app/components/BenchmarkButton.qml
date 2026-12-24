import QtQuick
import QtQuick.Layouts
import QtQuick.Shapes
import ".."

RButton {
    id: benchmark
    required property var backend
    objectName: "openBenchmark"
    text: I18n.tr("Benchmark")
    readonly property string website: "https://benchmark.ruidong.com/"
    Accessible.description: I18n.tr("Compare model performance in your browser.")
    onClicked: {
        if (!Qt.openUrlExternally(website))
            benchmark.backend.lastError = I18n.tr("Could not open the browser. Visit %1 manually.", website)
    }
    RTip { visible: benchmark.hovered; text: benchmark.Accessible.description }
    contentItem: RowLayout {
        spacing: 6
        Shape {
            Layout.preferredWidth: 14
            Layout.preferredHeight: 14
            preferredRendererType: Shape.CurveRenderer
            ShapePath {
                strokeWidth: 2.5
                strokeColor: Theme.availableText
                capStyle: ShapePath.RoundCap
                PathSvg { path: "M2 12V9 M7 12V5 M12 12V2" }
            }
        }
        Text { text: benchmark.text; font: benchmark.font; color: Theme.availableText }
        Shape {
            Layout.preferredWidth: 12
            Layout.preferredHeight: 12
            preferredRendererType: Shape.CurveRenderer
            ShapePath {
                strokeWidth: 1.5
                strokeColor: Theme.availableText
                fillColor: "transparent"
                capStyle: ShapePath.RoundCap
                joinStyle: ShapePath.RoundJoin
                PathSvg { path: "M2 10L10 2 M3 2H10V9" }
            }
        }
    }
    background: Rectangle {
        radius: Theme.radiusOption
        color: Qt.tint(Theme.availableFill, Qt.alpha(Theme.availableText, benchmark.down ? 0.18 : benchmark.hovered ? 0.1 : 0))
        border.width: benchmark.visualFocus ? 2 : 0
        border.color: Theme.focus
        Behavior on color { ColorAnimation { duration: Theme.feedbackDuration } }
    }
}
