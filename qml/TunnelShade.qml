import QtQuick 2.0
import Sailfish.Silica 1.0

Item {
    id: tunnel
    property var navigation

    Rectangle {
        anchors.fill: parent
        color: "#66071526"
    }
    Rectangle {
        anchors.horizontalCenter: parent.horizontalCenter
        y: Math.min(parent.height * 0.70, parent.height - height)
        width: notice.implicitWidth + 2 * Theme.paddingMedium
        height: notice.implicitHeight + 2 * Theme.paddingSmall
        radius: Theme.paddingSmall
        color: "#e016273a"
        Label {
            id: notice
            anchors.centerIn: parent
            color: "#fff"
            font.pixelSize: Theme.fontSizeSmall
            text: !tunnel.navigation || !tunnel.navigation.tunnelEstimate ? "Tunnel"
                  : tunnel.navigation.tunnelWaiting ? "Tunnel · Warte auf GPS"
                  : "Tunnel · Position geschätzt"
        }
    }
}
