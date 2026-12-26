import QtQuick 2.0
import Sailfish.Silica 1.0

Button {
    id: control
    property bool selected: false
    property bool overMap: false
    property url iconSource
    property url badgeSource
    property bool crossedOut: false

    Image {
        anchors.centerIn: parent
        width: Math.min(parent.width, parent.height) * 0.62
        height: width
        fillMode: Image.PreserveAspectFit
        source: control.iconSource
    }

    Image {
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.margins: Theme.paddingSmall / 2
        width: Math.min(parent.width, parent.height) * 0.38
        height: width
        fillMode: Image.PreserveAspectFit
        source: control.badgeSource
    }

    Rectangle {
        anchors.centerIn: parent
        width: Math.min(parent.width, parent.height) * 0.71
        height: Math.max(2, Theme.paddingSmall / 3)
        rotation: -45
        radius: height / 2
        color: "#ff6969"
        visible: control.crossedOut
    }
    color: "#ffffff"
    highlightColor: "#ffffff"
    backgroundColor: overMap ? (selected ? "#542068ad" : "#3d094482")
                             : (selected ? "#22577d" : "#182835")
    highlightBackgroundColor: overMap ? "#65467ca3" : "#467ca3"
    border.color: overMap ? "#5cd4e4ee" : "#d4e4ee"
    border.highlightColor: "#ffffff"

    Rectangle {
        anchors.top: parent.top
        anchors.right: parent.right
        anchors.margins: Math.max(3, Theme.paddingSmall / 2)
        width: Math.max(12, Math.round(control.height * 0.26))
        height: width
        radius: width / 2
        color: "#68e68c"
        border.color: "#164c30"
        border.width: Math.max(1, width / 8)
        visible: control.selected && control.enabled
        z: 1
    }
}
