import QtQuick 2.0
import Sailfish.Silica 1.0

Rectangle {
    id: card
    property var navigation
    readonly property bool motorway: !!navigation && navigation.roadType === "motorway"
    readonly property bool rural: !!navigation && navigation.roadType === "rural"
    readonly property bool signStyle: !!navigation && (navigation.guiding || motorway || rural)
    readonly property string roadNumber: (navigation && navigation.roadReference || "").replace(/\s+/g, "")

    function arrow(direction) {
        switch (direction) {
        case "left": case "sharp left": return "←"
        case "right": case "sharp right": return "→"
        case "slight left": return "↖"
        case "slight right": return "↗"
        case "uturn": case "left u turn": return "↶"
        case "right u turn": return "↷"
        case "none": return "·"
        default: return "↑"
        }
    }

    height: contents.height + 2 * contents.y
    radius: signStyle ? Theme.paddingSmall : Theme.paddingMedium
    color: motorway ? "#bd0653ad" : rural ? "#c9ffd328" : signStyle ? "#f5ffffff" : "#a6203345"
    readonly property color signText: signStyle && !motorway ? "#151515" : "white"

    Rectangle {
        anchors.fill: parent
        anchors.margins: Theme.paddingSmall / 2
        radius: card.radius
        color: "transparent"
        border.width: Math.max(2, Theme.paddingSmall / 4)
        border.color: card.signText
        visible: card.signStyle
    }
    visible: !!navigation && (navigation.guiding && ((navigation.showManeuvers && !!navigation.activeManeuver)
                                    || navigation.offRoute) || (!!navigation.route
                                    && (navigation.trafficStatus !== "" || !!navigation.detour)))

    Column {
        id: contents
        x: Theme.paddingMedium
        y: card.signStyle ? Theme.paddingMedium : Theme.paddingSmall
        width: parent.width - 2 * x
        spacing: Theme.paddingSmall

        Item {
            visible: !!card.navigation && (card.navigation.offRoute || (card.navigation.showManeuvers && !!card.navigation.activeManeuver))
            width: parent.width
            height: Math.max(symbol.implicitHeight, signDetails.height)

            Label {
                id: symbol
                width: card.signStyle ? Theme.itemSizeSmall : Theme.itemSizeExtraSmall
                anchors.left: parent.left
                anchors.verticalCenter: parent.verticalCenter
                horizontalAlignment: Text.AlignHCenter
                color: card.signText
                font.bold: card.signStyle
                font.pixelSize: card.signStyle ? Theme.fontSizeExtraLarge * 1.35 : Theme.fontSizeExtraLarge
                text: {
                    var step = card.navigation && card.navigation.activeManeuver
                    if (!step) return ""
                    if (step.arrival) return "●"
                    if (step.action === "roundabout" || step.action === "rotary"
                            || step.action === "roundabout turn") return "⟳"
                    if (card.motorway && step.action === "off ramp")
                        return step.direction.indexOf("left") >= 0 ? "↖" : "↗"
                    return card.arrow(step.direction)
                }
            }

            Column {
                id: signDetails
                anchors.left: symbol.right
                anchors.leftMargin: Theme.paddingSmall
                anchors.right: parent.right
                spacing: Theme.paddingSmall / 2

                Item {
                    width: parent.width
                    height: visible ? Math.max(distance.implicitHeight, shield.height) : 0
                    visible: card.signStyle && !!card.navigation.activeManeuver

                    Label {
                        id: distance
                        anchors.left: parent.left
                        anchors.right: shield.visible ? shield.left : parent.right
                        anchors.verticalCenter: parent.verticalCenter
                        text: visible ? card.navigation.distanceText(card.navigation.guidanceDistance) : ""
                        color: card.signText
                        font.bold: true
                        font.pixelSize: Theme.fontSizeSmall
                    }
                    Rectangle {
                        id: shield
                        visible: card.roadNumber !== ""
                        anchors.right: parent.right
                        anchors.verticalCenter: parent.verticalCenter
                        width: shieldText.implicitWidth + Theme.paddingMedium
                        height: shieldText.implicitHeight + Theme.paddingSmall / 2
                        color: card.motorway ? "#063f85" : card.rural ? "#ffdd42" : "#ffffff"
                        border.color: card.signText
                        border.width: 2
                        radius: Theme.paddingSmall / 2
                        Label {
                            id: shieldText
                            anchors.centerIn: parent
                            text: card.roadNumber
                            color: card.signText
                            font.bold: true
                            font.pixelSize: Theme.fontSizeSmall
                        }
                    }
                }
                Label {
                    width: parent.width
                    color: card.signText
                    font.bold: card.signStyle
                    textFormat: Text.PlainText
                    wrapMode: Text.Wrap
                    maximumLineCount: 2
                    elide: Text.ElideRight
                    text: {
                        var step = card.navigation && card.navigation.activeManeuver
                        if (!card.signStyle || !step)
                            return card.navigation ? card.navigation.instruction : ""
                        return step.arrival && !card.navigation.followingTrack ? "Ziel" : step.text
                    }
                }
            }
        }

        Row {
            id: lanes
            width: parent.width
            spacing: Theme.paddingSmall
            visible: !!card.navigation && card.navigation.showManeuvers && laneList.length > 0
            property var laneList: {
                var step = card.navigation && card.navigation.activeManeuver
                return step && step.lanes && card.navigation.guidanceDistance <= 500 ? step.lanes : []
            }
            Repeater {
                model: lanes.laneList
                delegate: Rectangle {
                    width: Math.min(Theme.itemSizeSmall, (lanes.width - lanes.spacing * (lanes.laneList.length - 1))
                                    / Math.max(1, lanes.laneList.length))
                    height: Theme.itemSizeExtraSmall
                    radius: Theme.paddingSmall
                    color: modelData.valid ? "#288363" : "#495968"
                    Accessible.name: modelData.valid ? "Empfohlene Spur" : "Andere Spur"
                    Label {
                        anchors.fill: parent
                        color: "white"
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                        font.pixelSize: Theme.fontSizeSmall
                        text: (modelData.directions || []).map(card.arrow).join("")
                        elide: Text.ElideRight
                    }
                }
            }
        }

        Label {
            width: parent.width
            visible: text !== ""
            color: card.signStyle && !card.motorway ? card.signText : "#fff1bd"
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            font.pixelSize: Theme.fontSizeSmall
            text: card.navigation ? card.navigation.trafficStatus : ""
        }

        Row {
            width: parent.width
            visible: !!card.navigation && !!card.navigation.detour
            spacing: Theme.paddingSmall
            Button {
                width: (parent.width - parent.spacing) * 0.62
                text: card.navigation && card.navigation.detour && card.navigation.detour.savings >= 60
                    ? "Umfahren · −" + Math.round(card.navigation.detour.savings / 60) + " min" : "Umfahren"
                onClicked: card.navigation.chooseDetour()
            }
            Button {
                width: (parent.width - parent.spacing) * 0.38
                text: "Behalten"
                onClicked: card.navigation.dismissDetour()
            }
        }
    }
}
