import QtQuick 2.0
import Sailfish.Silica 1.0

Rectangle {
    id: popup
    property var entries: []
    signal chosen(var entry)
    visible: entries.length > 0
    height: visible ? rows.implicitHeight + 2 : 0
    radius: Theme.paddingSmall
    color: Theme.colorScheme === Theme.DarkOnLight ? "#f8f6f1" : "#252a33"
    border.color: Theme.secondaryColor

    Column {
        id: rows
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.margins: 1

        Repeater {
            model: popup.entries
            delegate: Item {
                id: row
                readonly property var entry: modelData
                width: rows.width
                height: Theme.itemSizeExtraSmall

                Rectangle {
                    anchors.fill: parent
                    color: pointer.pressed ? Theme.highlightBackgroundColor : "transparent"
                }
                Rectangle {
                    id: fuelMark
                    anchors.left: parent.left
                    anchors.leftMargin: Theme.paddingMedium
                    anchors.verticalCenter: parent.verticalCenter
                    visible: row.entry.fuel === true
                    width: Theme.iconSizeMedium
                    height: row.height - Theme.paddingSmall
                    radius: Theme.paddingSmall / 2
                    color: "#fff"
                    Image {
                        anchors.fill: parent
                        anchors.margins: Theme.paddingSmall / 2
                        fillMode: Image.PreserveAspectFit
                        source: !fuelMark.visible ? "" : row.entry.fuel_logo
                                ? Qt.resolvedUrl("poi-icons/fuel-" + row.entry.fuel_logo + ".png")
                                : Qt.resolvedUrl("poi-icons/fuel.png")
                    }
                }
                Label {
                    anchors.left: fuelMark.visible ? fuelMark.right : parent.left
                    anchors.leftMargin: Theme.paddingMedium
                    anchors.right: dkvMark.visible ? dkvMark.left : parent.right
                    anchors.rightMargin: Theme.paddingMedium
                    anchors.verticalCenter: parent.verticalCenter
                    text: row.entry.label
                    textFormat: Text.PlainText
                    font.pixelSize: Theme.fontSizeSmall
                    elide: Text.ElideRight
                }
                Rectangle {
                    id: dkvMark
                    anchors.right: parent.right
                    anchors.rightMargin: Theme.paddingMedium
                    anchors.verticalCenter: parent.verticalCenter
                    visible: row.entry.dkv === true
                    width: dkvText.implicitWidth + 2 * Theme.paddingSmall
                    height: dkvText.implicitHeight + Theme.paddingSmall / 2
                    radius: Theme.paddingSmall / 2
                    color: "#e5eef7"
                    Accessible.name: "DKV-Karte wird akzeptiert"
                    Label {
                        id: dkvText
                        anchors.centerIn: parent
                        text: "DKV"
                        color: "#173550"
                        font.bold: true
                        font.pixelSize: Theme.fontSizeExtraSmall
                    }
                }
                MouseArea {
                    id: pointer
                    anchors.fill: parent
                    onClicked: popup.chosen(row.entry)
                }
            }
        }
    }
}
