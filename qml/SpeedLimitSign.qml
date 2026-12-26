import QtQuick 2.0
import Sailfish.Silica 1.0

Rectangle {
    id: sign
    property var navigation
    property bool mapVisible: true
    readonly property int limit: navigation && navigation.roadInfo.limit > 0
                                 ? navigation.roadInfo.limit : 0
    visible: mapVisible && !!navigation && navigation.guiding && navigation.carNavigation && !!navigation.fix
             && !navigation.tunnelEstimate && navigation.positionAccuracy > 0 && navigation.positionAccuracy <= 40 && limit > 0
    width: Theme.itemSizeSmall
    height: width
    radius: width / 2
    color: "#baffffff"
    border.color: "#dbcc1825"
    border.width: Math.max(4, width * 0.10)
    Accessible.name: "Tempolimit " + limit + " Kilometer pro Stunde"

    Label {
        anchors.centerIn: parent
        color: "#171717"
        font.bold: true
        font.pixelSize: sign.width * 0.37
        text: sign.limit > 0 ? sign.limit.toString() : ""
    }
}
