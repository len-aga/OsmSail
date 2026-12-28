import QtQuick 2.6
import Sailfish.Silica 1.0

ApplicationWindow {
    id: app
    initialPage: Component {
        MapLibrePage {
            id: map
            latitude: 51.16
            longitude: 10.45
            zoom: 6
            useStartupScale: true
            initialFollow: true
            navigation: nav
            settingsPage: settings
            searchPage: search
            attributionPage: attribution
            property var previewStart
            onRouteAction: {
                if (nav.offRoute && nav.fix && !nav.planning) nav.requestRoute(nav.fix, true)
                else if (nav.guiding) nav.stopGuidance()
                else if (nav.route) { recenter(); nav.startGuidance() }
                else nav.retryPlannedRoute(previewStart)
            }

            NavigationController { id: nav; mapPath: map.preferredMap }
            Component {
                id: settings
                NavigationSettingsPage {
                    navigation: nav
                    show3dBuildings: map.show3dBuildings
                    terrainContours: map.contours
                    terrainHillshade: map.hillshade
                    tiltAngle: map.tiltAngle
                    onTerrainChanged: function(contours, hillshade, angle, buildings) {
                        map.contours = contours
                        map.hillshade = hillshade
                        map.tiltAngle = angle
                        map.show3dBuildings = buildings
                    }
                    onDownloadRequested: pageStack.push(downloads)
                    onMapLibraryRequested: pageStack.push(library)
                    onTerrainDownloadRequested: pageStack.push(terrainDownloads)
                }
            }
            Component {
                id: search
                AddressPage {
                    navigation: nav
                    preferredMap: map.preferredMap
                    onDestinationSelected: {
                        if (plannerSearch) {
                            if (nav.routePlannerActive) {
                                nav.pickPlannerStart = plannerStartSearch
                                nav.addPlannerPoint(destination.lat, destination.lon, destination.label)
                            }
                            return
                        }
                        map.previewStart = fromMap ? searchCenter : null
                        nav.selectDestination(destination, map.previewStart, previewOnly)
                        if (previewOnly) map.showCache(destination)
                    }
                }
            }
            Component {
                id: downloads
                WorldMapsPage { navigation: nav }
            }
            Component {
                id: library
                MapLibraryPage {
                    mapPage: map
                    navigation: nav
                    preferredMap: map.preferredMap
                    pinnedMap: map.pinnedMap ? map.preferredMap : ""
                    onIndexUpdated: if (map.preferredMap === path) map.reloadOfflineTiles()
                    onMapSelected: {
                        map.pinnedMap = !!path
                        map.preferredMap = path
                        map.saveOfflineMap()
                    }
                    onMapChanged: function(oldPath, path) {
                        if (map.preferredMap === oldPath) {
                            map.preferredMap = path
                            if (!path) map.pinnedMap = false
                            map.saveOfflineMap()
                            map.reloadOfflineTiles()
                        }
                    }
                }
            }
            Component {
                id: terrainDownloads
                TerrainDownloadPage {
                    navigation: nav
                    terrainView: map.terrainViewport()
                    onTerrainDownloaded: map.reloadOfflineTiles()
                }
            }
            Component {
                id: attribution
                Page {
                    Column {
                        width: parent.width
                        PageHeader { title: nav.tr("Kartendaten", "Map data") }
                        Button {
                            anchors.horizontalCenter: parent.horizontalCenter
                            text: "© OpenStreetMap"
                            onClicked: Qt.openUrlExternally("https://www.openstreetmap.org/copyright")
                        }
                        Button {
                            anchors.horizontalCenter: parent.horizontalCenter
                            text: nav.tr("OSM-Auszüge von Geofabrik", "OSM extracts by Geofabrik")
                            onClicked: Qt.openUrlExternally("https://download.geofabrik.de/")
                        }
                        Button {
                            anchors.horizontalCenter: parent.horizontalCenter
                            text: "FOSSGIS · OSRM"
                            onClicked: Qt.openUrlExternally("https://routing.openstreetmap.de/")
                        }
                    }
                }
            }
        }
    }
}
