import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Effects
import Quickshell
import Quickshell.Io
import ".."

RButton {
    id: entry
    required property bool compact
    signal paired()
    readonly property string directory: Quickshell.env("XDG_RUNTIME_DIR") + "/raytone-pairing-4197/"
    property var status: ({})
    property double now: Date.now()
    readonly property bool online: !!status.updated && Math.abs(now - status.updated) < 9000
    readonly property int count: online ? status.count : 0
    Layout.fillWidth: true
    Layout.preferredHeight: 42
    Layout.bottomMargin: 3
    leftPadding: compact ? 0 : 16
    text: I18n.tr("Phone link")
    Accessible.name: text + (count ? ", " + I18n.tr("Connected: %1", count) : "")
    onClicked: dialog.open()
    RTip { visible: entry.compact && entry.hovered && !dialog.visible; text: entry.Accessible.name }

    FileView {
        id: snapshot
        path: entry.directory + "status.json"
        printErrors: false
        onLoaded: {
            const data = JSON.parse(text())
            entry.status = data
            if (dialog.visible && data.count && data.paired > dialog.since) {
                dialog.since = data.paired
                dialog.close()
                entry.paired()
            }
        }
    }
    Timer {
        running: entry.visible
        interval: dialog.visible ? 450 : 3000
        repeat: true
        onTriggered: { entry.now = Date.now(); snapshot.reload() }
    }
    background: Rectangle {
        radius: Theme.radiusCallout
        color: entry.down ? Theme.selected : entry.hovered ? Theme.glassRaised : Theme.glass
        border.color: entry.visualFocus ? Theme.focus : Theme.glassEdge
        Behavior on color { ColorAnimation { duration: Theme.feedbackDuration } }
    }
    component LabelText: Text {
        font.family: Theme.font
        font.pixelSize: Theme.sizeControl
        textFormat: Text.PlainText
        color: Theme.text
        elide: Text.ElideRight
    }
    contentItem: RowLayout {
        spacing: 10
        Image {
            source: Theme.icon("scan")
            sourceSize: Qt.size(40, 40)
            Layout.preferredWidth: 20
            Layout.preferredHeight: 20
            Layout.alignment: Qt.AlignCenter
            mipmap: true
            Rectangle {
                visible: entry.compact && entry.count > 0
                x: 15; y: -3; width: 10; height: 10; radius: 5
                color: Theme.switchOn
                border.width: 2; border.color: Theme.surface
            }
        }
        LabelText {
            visible: !entry.compact
            Layout.fillWidth: true
            text: entry.text
            font.pixelSize: Theme.sizeBody
            font.weight: Font.Medium
        }
        Rectangle {
            visible: !entry.compact && entry.count > 0
            implicitWidth: 7; implicitHeight: 7; radius: 4
            color: Theme.switchOn
        }
        Image {
            visible: !entry.compact && !entry.count
            source: "../icons/chevron.svg"
            rotation: -90
            transform: Translate {
                x: entry.hovered ? 2 : 0
                Behavior on x { NumberAnimation { duration: Theme.feedbackDuration; easing.type: Easing.OutCubic } }
            }
        }
    }

    Popup {
        id: dialog
        parent: Overlay.overlay
        anchors.centerIn: parent
        width: Math.min(540, parent.width - 32)
        padding: 28
        modal: true
        focus: true
        enter: ModalEnter {}
        exit: Transition { NumberAnimation { property: "opacity"; to: 0; duration: 120 } }
        Overlay.modal: GlassOverlay {}
        background: ModalSurface {
            radius: 18
            gradient: Gradient {
                orientation: Gradient.Horizontal
                GradientStop { position: 0; color: Theme.dark ? "#f02b3444" : "#f1e2eaf7" }
                GradientStop { position: 0.6; color: Theme.dark ? "#f027292e" : "#f5fafbfe" }
                GradientStop { position: 1; color: Theme.dark ? "#ee25262a" : "#eeffffff" }
            }
        }
        property double since: 0
        onAboutToShow: {
            since = Date.now()
            entry.now = since
            snapshot.reload()
        }
        onClosed: entry.forceActiveFocus(Qt.PopupFocusReason)
        contentItem: RowLayout {
            spacing: 30
            Rectangle {
                implicitWidth: Math.min(216, Math.round(dialog.width * 0.4))
                implicitHeight: implicitWidth
                radius: 18
                color: code.status === Image.Ready ? "white" : Theme.glass
                RectangularShadow {
                    anchors.fill: parent
                    radius: parent.radius
                    z: -1
                    blur: 26
                    offset: Qt.vector2d(0, 6)
                    color: Theme.dark ? "#40000000" : "#190e3369"
                }
                Image {
                    anchors.centerIn: parent
                    visible: code.status !== Image.Ready
                    source: Theme.icon("scan")
                    sourceSize: Qt.size(44,44)
                    opacity: 0.36
                }
                Image {
                    id: code
                    anchors.fill: parent
                    anchors.margins: 4
                    cache: false
                    smooth: false
                    source: dialog.visible && entry.online ? "file://" + entry.directory + "code.png?" + entry.status.started : ""
                    Accessible.name: I18n.tr("Phone link")
                }
            }
            ColumnLayout {
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                spacing: 8
                Item {
                    Layout.fillWidth: true
                    implicitHeight: 20
                    Layout.bottomMargin: 16
                    Image {
                        source: Theme.logo
                        sourceSize.width: 180
                        width: 90
                        height: 20
                        fillMode: Image.PreserveAspectFit
                    }
                    RButton {
                        anchors.right: parent.right
                        anchors.rightMargin: -9
                        anchors.verticalCenter: parent.verticalCenter
                        width: 30
                        height: 30
                        variant: "plain"
                        leftPadding: 0
                        text: I18n.tr("Close")
                        contentItem: Image { source: "../icons/close.svg"; fillMode: Image.Pad }
                        onClicked: dialog.close()
                    }
                }
                LabelText {
                    Layout.fillWidth: true
                    font.pixelSize: Theme.sizeTitle
                    font.weight: Font.DemiBold
                    text: code.status === Image.Ready ? I18n.tr("Scan to connect") : I18n.tr("Link unavailable")
                    wrapMode: Text.Wrap
                }
                LabelText {
                    Layout.fillWidth: true
                    font.pixelSize: Theme.sizeBody
                    wrapMode: Text.Wrap
                    lineHeight: 1.18
                    color: Theme.muted
                    text: code.status !== Image.Ready ? I18n.tr("Check the Box network and mobile service.")
                          : entry.status.ssid ? (entry.status.hotspot ? I18n.tr("Join the Box hotspot, then scan.") : I18n.tr("Join this Wi-Fi, then scan."))
                          : I18n.tr("Join the same network, then scan.")
                }
                LabelText {
                    visible: entry.online && !!entry.status.ssid
                    Layout.fillWidth: true
                    wrapMode: Text.WrapAnywhere
                    font.weight: Font.DemiBold
                    text: entry.status.ssid || ""
                }
                RowLayout {
                    visible: entry.online
                    Layout.topMargin: 4
                    Layout.fillWidth: true
                    spacing: 7
                    LabelText {
                        Layout.fillWidth: true
                        text: entry.status.name || ""
                        font.weight: Font.Medium
                    }
                    Rectangle {
                        implicitWidth: stateRow.implicitWidth + 20
                        implicitHeight: 26
                        radius: 13
                        color: entry.count ? Theme.readyFill : Theme.glassTrack
                        Row {
                            id: stateRow
                            anchors.centerIn: parent
                            spacing: 6
                            Rectangle {
                                id: statusDot
                                anchors.verticalCenter: parent.verticalCenter
                                width: 6; height: 6; radius: 3
                                color: entry.count ? (Theme.dark ? "#66d59b" : Theme.switchOn) : Theme.muted
                                SequentialAnimation on opacity {
                                    running: dialog.visible && !entry.count
                                    loops: Animation.Infinite
                                    NumberAnimation { from: 1; to: 0.4; duration: 940; easing.type: Easing.InOutSine }
                                    NumberAnimation { from: 0.4; to: 1; duration: 940; easing.type: Easing.InOutSine }
                                    onStopped: statusDot.opacity = 1
                                }
                            }
                            LabelText {
                                text: entry.count ? I18n.tr("Connected: %1", entry.count) : I18n.tr("Waiting for phone")
                                color: entry.count ? Theme.readyText : Theme.muted
                                font.pixelSize: Theme.sizeCaption
                            }
                        }
                    }
                }
                LabelText {
                    visible: entry.online
                    Layout.fillWidth: true
                    wrapMode: Text.Wrap
                    color: Theme.muted
                    font.pixelSize: Theme.sizeCaption
                    text: I18n.tr("Anyone on this network can control the Box.")
                }
            }
        }
    }
}
