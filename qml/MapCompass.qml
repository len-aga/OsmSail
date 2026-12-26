import QtQuick 2.0
import Sailfish.Silica 1.0

Rectangle {
    id: compass
    property real bearing: 0
    signal alignNorth()
    width: Math.round(Theme.itemSizeSmall * 0.72)
    height: width
    radius: width / 2
    color: "#60094482"
    border.color: "#80c5d6e3"
    border.width: 1
    Accessible.name: "Kompass, Karte nach Norden ausrichten"
    Accessible.role: Accessible.Button
    Accessible.onPressAction: compass.alignNorth()
    MouseArea {
        anchors.fill: parent
        onClicked: compass.alignNorth()
    }
    Item {
        anchors.fill: parent
        rotation: -compass.bearing
        Label {
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.top: parent.top
            anchors.topMargin: Theme.paddingSmall / 2
            text: "N"
            color: "#ff4747"
            font.bold: true
            font.pixelSize: Math.round(parent.width * 0.28)
        }
        Label {
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.verticalCenter: parent.verticalCenter
            anchors.verticalCenterOffset: Theme.paddingSmall / 2
            text: "▲"
            color: "#ff4747"
            font.pixelSize: Math.round(parent.width * 0.44)
        }
    }
}
