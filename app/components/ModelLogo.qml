import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.impl as ControlsImpl
import ".."
import "../logic.js" as Logic

ControlsImpl.IconImage {
    required property string modelName
    property int extent: 24
    property bool darkBackground: Theme.dark
    property bool originalColors: false
    readonly property string colorAsset: originalColors ? Logic.modelColorAsset(modelName, brand) : ""
    readonly property string brand: Logic.modelBrand(modelName)
    readonly property bool bitmap: brand === "acemusic" || brand === "openmoss"
    visible: brand !== "" && status === Image.Ready
    source: {
        if (!brand) return ""
        if (brand === "raytone") return Theme.symbol
        const asset = colorAsset || (brand + (bitmap ? "-mono.png" : ".svg"))
        return Qt.resolvedUrl("../brand/" + asset)
    }
    width: extent
    height: extent
    Layout.preferredWidth: extent
    Layout.preferredHeight: extent
    sourceSize: Qt.size(extent * 2, extent * 2)
    fillMode: Image.PreserveAspectFit
    mipmap: true
    color: {
        if (colorAsset || bitmap || brand === "raytone") return "transparent"
        if (originalColors) {
            if (brand === "paddle") return darkBackground ? "#9EAEFF" : "#2C33E6"
            if (brand === "zimage") return darkBackground ? "#E4B75F" : "#F2AB00"
            if (!darkBackground && (brand === "hexgrad" || brand === "baai")) return "#101010"
        }
        return darkBackground ? "#E1E7F0" : "#354358"
    }
    Accessible.ignored: true
}
