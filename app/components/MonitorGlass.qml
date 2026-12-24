import QtQuick
import ".."

Rectangle {
    radius: Theme.radiusCard + 5
    antialiasing: true
    border.color: Theme.dark ? "#29ffffff" : "#24304767"
    gradient: Gradient {
        GradientStop { position: 0; color: Theme.dark ? "#8460626c" : "#d6ffffff" }
        GradientStop { position: 1; color: Theme.dark ? "#75333740" : "#98f2f7ff" }
    }
}
