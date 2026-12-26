import QtQuick 2.6
import Sailfish.Silica 1.0

Rectangle {
    id: panel
    property var navigation
    signal searchRequested(bool startPoint)
    signal fullscreenRequested(bool fullscreen)
    signal mapPointRequested(bool startPoint)
    property bool selectingMapPoint: false
    property bool fullscreen: false
    property bool searchAvailable: false
    function localized(de, en) { return navigation ? navigation.tr(de, en) : de }
    visible: !!navigation && navigation.routePlannerActive && !selectingMapPoint
    implicitHeight: contents.height + 2 * Theme.paddingSmall
    height: visible ? implicitHeight : 0
    radius: Theme.paddingSmall
    color: "#e016273a"

    Column {
        id: contents
        x: Theme.paddingSmall
        y: Theme.paddingSmall
        width: parent.width - 2 * x
        spacing: Theme.paddingSmall

        Label {
            width: parent.width
            wrapMode: Text.Wrap
            color: "#fff"
            font.bold: true
            text: !panel.navigation ? "" : panel.navigation.plannerMessage
                  || (panel.navigation.guiding
                      ? (panel.navigation.plannerTargets.length
                         ? panel.navigation.plannerTargets.length + panel.localized(" neue Zwischenziele", " new waypoints")
                         : panel.localized("Zwischenziele auf der Karte antippen", "Tap waypoints on the map"))
                      : panel.navigation.pickPlannerStart ? panel.localized("Startpunkt auf der Karte antippen", "Tap the starting point on the map")
                  : panel.navigation.plannerTargets.length
                      ? panel.navigation.plannerTargets.length + panel.localized(" Punkte · Der letzte Punkt ist das Ziel", " points · The last point is the destination")
                      : panel.localized("Ziel oder Zwischenpunkte auf der Karte antippen", "Tap your destination or waypoints on the map"))
        }
        Row {
            width: parent.width
            visible: !!panel.navigation && !panel.navigation.guiding
            spacing: Theme.paddingSmall
            Repeater {
                model: [
                    {id: "car", title: panel.localized("Auto", "Car")},
                    {id: "bike", title: panel.localized("Fahrrad", "Bicycle")},
                    {id: "foot", title: panel.localized("Zu Fuß", "On foot")}
                ]
                MapControl {
                    width: (contents.width - 2 * Theme.paddingSmall) / 3
                    overMap: true
                    text: modelData.title
                    selected: !!panel.navigation && panel.navigation.travelMode === modelData.id
                    enabled: !!panel.navigation && !panel.navigation.planning
                    onClicked: panel.navigation.chooseTravelMode(modelData.id)
                }
            }
        }
        Row {
            width: parent.width
            visible: panel.searchAvailable
            spacing: Theme.paddingSmall
            MapControl {
                visible: !!panel.navigation && !panel.navigation.guiding
                width: (parent.width - parent.spacing) / 2
                overMap: true
                text: panel.localized("Start suchen", "Find start")
                onClicked: panel.searchRequested(true)
            }
            MapControl {
                width: panel.navigation && panel.navigation.guiding ? parent.width
                                                                    : (parent.width - parent.spacing) / 2
                overMap: true
                text: panel.navigation && panel.navigation.guiding
                      ? panel.localized("Zwischenziel suchen", "Find waypoint")
                      : panel.localized("Punkt suchen", "Find point")
                onClicked: panel.searchRequested(false)
            }
        }
        MapControl {
            width: parent.width
            overMap: true
            text: panel.fullscreen ? panel.localized("Vollbild verlassen", "Exit full screen")
                                   : panel.localized("Karte im Vollbild", "Full-screen map")
            onClicked: panel.fullscreenRequested(!panel.fullscreen)
        }
        MapControl {
            width: parent.width
            overMap: true
            text: panel.localized("Weiteren Punkt auf der Karte auswählen", "Select another point on the map")
            enabled: !!panel.navigation
            onClicked: panel.mapPointRequested(false)
        }
        Row {
            width: parent.width
            spacing: Theme.paddingSmall
            MapControl {
                visible: !panel.navigation || !panel.navigation.guiding
                width: (parent.width - parent.spacing) / 2
                overMap: true
                selected: !!panel.navigation && (panel.navigation.pickPlannerStart || !!panel.navigation.plannerStart)
                text: panel.navigation && panel.navigation.plannerStart ? panel.localized("GPS als Start", "Start from GPS position") : panel.localized("Start auf der Karte", "Start from the map")
                onClicked: {
                    panel.navigation.plannerMessage = ""
                    if (panel.navigation.plannerStart) {
                        panel.navigation.plannerStart = null
                        panel.navigation.pickPlannerStart = false
                    } else {
                        panel.mapPointRequested(true)
                    }
                }
            }
            MapControl {
                width: (parent.width - parent.spacing) / 2
                overMap: true
                text: panel.localized("Letzten Punkt löschen", "Remove last point")
                enabled: !!panel.navigation && (panel.navigation.plannerTargets.length > 0 || !!panel.navigation.plannerStart)
                onClicked: {
                    if (panel.navigation.plannerTargets.length > 0) {
                        panel.navigation.plannerTargets = panel.navigation.plannerTargets.slice(0, -1)
                    } else {
                        panel.navigation.plannerStart = null
                        panel.navigation.pickPlannerStart = false
                    }
                    panel.navigation.plannerMessage = ""
                }
            }
        }
        Row {
            width: parent.width
            spacing: Theme.paddingSmall
            MapControl {
                width: (parent.width - parent.spacing) / 2
                overMap: true
                text: panel.localized("Abbrechen", "Cancel")
                onClicked: panel.navigation.cancelRoutePlanner()
            }
            MapControl {
                width: (parent.width - parent.spacing) / 2
                overMap: true
                text: panel.navigation && panel.navigation.guiding ? panel.localized("Einfügen", "Insert") : panel.localized("Route berechnen", "Calculate route")
                enabled: !!panel.navigation && panel.navigation.plannerTargets.length > 0
                onClicked: panel.navigation.calculatePlannerRoute()
            }
        }
    }
}
