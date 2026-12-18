pragma Singleton

import QtQuick
import QtCore
import Quickshell
import Quickshell.Io
import "."

QtObject {
    id: root

    readonly property string themeFile: Quickshell.env("HOME") + "/.local/state/omarchy/current/theme/colors.toml"
    readonly property Settings preferences: Settings {
        location: StandardPaths.writableLocation(StandardPaths.GenericConfigLocation) + "/raytone-models/appearance.ini"
        property string appearance: "light"
    }
    property string systemMode: "light"
    property int modalDepth: 0
    property string mode: preferences.appearance === "system" ? systemMode : preferences.appearance
    readonly property bool dark: mode !== "light"

    readonly property color background: dark ? "#161618" : "#F4F6FA"
    readonly property color rail: dark ? "#151619" : "#DDE2EB"
    readonly property color canvas: dark ? "#E6202125" : "#C4FFFFFF"
    readonly property color selected: dark ? "#3B3B40" : "#DFE6F4"
    readonly property color hoverBorder: dark ? "#55555B" : "#C2CDDF"
    readonly property color surface: dark ? "#212124" : "#FFFFFF"
    readonly property color raised: dark ? "#2D2D31" : "#EFF2F7"
    readonly property color text: dark ? "#F2F2F3" : "#1C202B"
    readonly property color muted: dark ? "#B1B1B9" : "#626D81"
    readonly property color border: dark ? "#19FFFFFF" : "#E0E5EE"
    readonly property color glass: dark ? "#C12E3035" : "#adffffff"
    readonly property color glassRaised: dark ? "#CC36383E" : "#c7ffffff"
    readonly property color glassEdge: dark ? "#0Affffff" : "#8cffffff"
    readonly property color panelBorder: glassEdge
    readonly property color glassTrack: dark ? "#40000000" : "#120c152c"
    readonly property color insetSurface: dark ? "#202226" : "#e5eaf2"
    readonly property color insetText: dark ? "#bbc1cc" : "#505e73"
    readonly property color availableText: dark ? "#afceff" : "#315b97"
    readonly property color availableFill: dark ? "#223550" : "#e2edff"
    readonly property color assignedText: dark ? "#d2c1ff" : "#63469b"
    readonly property color assignedFill: dark ? "#392e50" : "#eee8fc"
    readonly property var settle: [0.16, 0.82, 0.24, 1.065, 1, 1, 1]
    readonly property color ink: dark ? "#EAEAED" : "#232E4D"
    readonly property color accent: dark ? "#ACB9FA" : "#0076EE"
    readonly property color accentText: dark ? "#101014" : "#FFFFFF"
    readonly property color focus: dark ? "#B6C2FF" : "#0067D9"
    readonly property color readyText: dark ? "#9EDBBB" : "#246044"
    readonly property color readyFill: dark ? "#203D39" : "#E6F2EB"
    readonly property color switchOn: dark ? "#32875A" : "#27824F"
    readonly property color switchOff: dark ? "#606067" : "#6B788B"
    readonly property color pendingText: dark ? "#F2CE87" : "#765217"
    readonly property color pendingFill: dark ? "#423723" : "#FBEFDA"
    readonly property color errorText: dark ? "#F4B3B8" : "#9E3547"
    readonly property color errorFill: dark ? "#432C3C" : "#FBE9EC"

    // Use the installed Arabic UI face when available, with the platform fallback for other scripts.
    readonly property string font: I18n.rightToLeft && Qt.fontFamilies().includes("Noto Sans Arabic") ? "Noto Sans Arabic"
                                 : Qt.application.font.family
    readonly property string displayFont: !I18n.rightToLeft && Qt.fontFamilies().includes("SF Pro Display") ? "SF Pro Display" : font
    readonly property int pressDuration: 100
    readonly property int feedbackDuration: 150
    readonly property int switchDuration: 200
    readonly property int morphDuration: 300
    readonly property var easeOut: [0.22, 1, 0.36, 1, 1, 1]
    readonly property var easeSpring: [0.24, 0.78, 0.32, 1, 1, 1]
    readonly property var easeEnter: [0.16, 1, 0.3, 1, 1, 1]
    readonly property string mono: Qt.fontFamilies().indexOf("JetBrainsMono Nerd Font") >= 0 ? "JetBrainsMono Nerd Font"
                                 : Qt.platform.os === "osx" ? "Menlo" : "monospace"

    readonly property int sizeTelemetry: 30
    readonly property int sizeTitle: 24
    readonly property int sizeFeatured: 20
    readonly property int sizeCard: 17
    readonly property int sizeNav: 15
    readonly property int sizeBody: 14
    readonly property int sizeControl: 13
    readonly property int sizeCaption: 12
    readonly property int sizeDense: 11

    readonly property int radiusCard: 11
    readonly property int radiusCallout: 9
    readonly property int radiusOption: 8

    function icon(name) {
        return Qt.resolvedUrl("icons/" + name + (dark ? "-dark.svg" : "-light.svg"))
    }

    readonly property string brandVariant: dark ? "reverse" : "color"
    readonly property url logo: Qt.resolvedUrl("brand/raytone-lockup-" + brandVariant + ".svg")
    readonly property url symbol: Qt.resolvedUrl("brand/raytone-symbol-" + brandVariant + ".svg")

    readonly property FileView themeView: FileView {
        path: root.themeFile
        watchChanges: true
        printErrors: false
        onFileChanged: reload()
        onLoaded: {
            var m = String(text()).match(/^\s*mode\s*=\s*["']?(light|dark)["']?/m)
            root.systemMode = m ? m[1] : "light"
        }
    }
}
