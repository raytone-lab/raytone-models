import QtQuick
import QtQuick.Controls
import ".."

// Like recipes, wait for the backend to report the new state before moving the thumb.
Button {
    id: control
    required property string label
    property string hint: checked ? I18n.tr("Stop") : I18n.tr("Start")
    checkable: false
    Accessible.description: hint
    implicitWidth: 52
    implicitHeight: 36
    padding: 0
    hoverEnabled: true
    ActionHover {}
    Accessible.role: Accessible.CheckBox
    Accessible.checkable: true
    Accessible.checked: checked
    Accessible.name: control.label
    RTip {
        visible: control.hint && (control.hovered || control.visualFocus)
        text: control.hint
    }
    background: null
    contentItem: Item {
        RSwitchTrack {
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            checked: control.checked
            focused: control.visualFocus
            position: control.checked !== control.mirrored ? 1 : 0
            Behavior on position { SpringAnimation { spring: 4.5; damping: 0.36; epsilon: 0.002 } }
        }
    }
}
