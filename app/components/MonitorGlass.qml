import QtQuick
import ".."

Rectangle {
    radius: Theme.radiusCard + 5
    antialiasing: true
    border.color: Theme.dark ? "#29ffffff" : "#a6ffffff"
    gradient: Gradient {
        GradientStop { position: 0; color: Theme.dark ? "#8460626c" : "#c0fbfdff" }
        GradientStop { position: 1; color: Theme.dark ? "#75333740" : "#d0ffffff" }
    }
}
