import QtQuick 2.0
import Sailfish.Silica 1.0

Rectangle {
    id: scalePlate
    property real metresPerPixel: 0
    property real zoom: 0
    property bool automaticZoom: false
    visible: metresPerPixel > 0
    property real scaleDistance: {
        if (metresPerPixel <= 0) return 0
        var estimate = metresPerPixel * Theme.itemSizeLarge
        if (automaticZoom) estimate = Math.max(20, estimate)
        var power = Math.pow(10, Math.floor(Math.log(estimate) / Math.LN10))
        return power * (estimate >= 5 * power ? 5 : estimate >= 2 * power ? 2 : 1)
    }
    width: scaleMark.width + 2 * Theme.paddingSmall
    height: scaleMark.height + 2 * Theme.paddingSmall
    radius: Theme.paddingSmall
    color: "#6696c7f5"
    Column {
        id: scaleMark
        anchors.centerIn: parent
        spacing: 2
        width: Math.max(scaleLabel.implicitWidth, scaleLine.width)
        Label {
            id: scaleLabel
            anchors.horizontalCenter: parent.horizontalCenter
            font.pixelSize: Theme.fontSizeExtraSmall
            color: "#27353c"
            text: {
                var distance = scalePlate.scaleDistance
                var label = distance >= 1000 ? distance / 1000 + " km" : distance + " m"
                var zoom = String(Math.round(scalePlate.zoom * 10) / 10).replace(".", ",")
                return label + " (" + zoom + ")"
            }
        }
        Rectangle {
            id: scaleLine
            anchors.horizontalCenter: parent.horizontalCenter
            width: scalePlate.metresPerPixel > 0 ? scalePlate.scaleDistance / scalePlate.metresPerPixel : 0
            height: 2
            color: "#27353c"
        }
    }
}
