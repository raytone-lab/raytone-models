import QtQuick
import ".."

Rectangle {
    radius: Theme.radiusCard + 5
    antialiasing: true
    border.color: Theme.dark ? "#29ffffff" : "#caffffff"
    gradient: Gradient {
        GradientStop { position: 0; color: Theme.dark ? "#8460626c" : "#baffffff" }
        GradientStop { position: 1; color: Theme.dark ? "#75333740" : "#a6f4f7fb" }
    }
}
