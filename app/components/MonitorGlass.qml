import QtQuick
import ".."

Rectangle {
    radius: Theme.radiusCard + 5
    antialiasing: true
    border.color: Theme.dark ? "#29ffffff" : "#caffffff"
    gradient: Gradient {
        GradientStop { position: 0; color: Theme.dark ? "#da414249" : "#f0ffffff" }
        GradientStop { position: 1; color: Theme.dark ? "#c8292a30" : "#dceff2f7" }
    }
}
