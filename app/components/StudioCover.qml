import QtQuick

Rectangle {
    id: cover
    required property bool inView
    property color tint: "#388fed"
    Behavior on tint { ColorAnimation { duration: 420; easing.type: Easing.InOutCubic } }
    readonly property bool animate: visible && inView && Window.window?.visible === true && Window.window.visibility !== Window.Minimized
    gradient: Gradient {
        orientation: Gradient.Horizontal
        GradientStop { position: 0; color: "#070809" }
        GradientStop { position: 1; color: "#182649" }
    }
    ShaderEffect {
        anchors.fill: parent
        property real phase: 0
        readonly property color sceneTint: cover.tint
        readonly property real corner: cover.radius
        readonly property vector2d dimensions: Qt.vector2d(width, height)
        NumberAnimation on phase {
            paused: !cover.animate
            from: 0; to: Math.PI * 2
            loops: Animation.Infinite
            duration: 28000
        }
        fragmentShader: "studio.frag.qsb"
    }
}
