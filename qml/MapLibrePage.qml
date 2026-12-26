import QtQuick 2.6
import QtQuick.Window 2.2
import QtPositioning 5.2
import Sailfish.Silica 1.0
import io.thp.pyotherside 1.5
import Nemo.Configuration 1.0

Page {
    id: page
    property real tiltAngle: 45

    function reloadOfflineTiles() { if (view.item) view.item.request() }
    function terrainViewport() {
        var item = view.item
        var center = item ? item.center : QtPositioning.coordinate(latitude, longitude)
        var point = navigation.project(center.latitude, center.longitude)
        return [point[0], point[1], item ? item.zoomLevel : zoom, width, height]
    }
    function saveOfflineMap() {
        reader.call("obf_map.save_map_view", [pinnedMap ? preferredMap : "", details])
    }
    property string preferredMap
    property bool pinnedMap
    property bool details
    property real latitude
    property real longitude
    property real zoom
    property bool useStartupScale: false
    property bool mapOnly: false
    property var searchPage
    property var cachePins: []
    property int dkvRevision: 0
    property var settingsPage
    property var attributionPage
    property string readerError: ""
    readonly property bool readyMap: view.status === Loader.Ready
    readonly property bool guiding: !!navigation && navigation.guiding
    onGuidingChanged: {
        if (guiding) mapOnly = true
    }
    signal cachePinSelected(var entry)
    signal routeAction
    signal cameraVisibilityEdited(bool enabled)

    function geocachingBounds() {
        var item = view.item
        if (!item || !page.navigation) return []
        var point = page.navigation.project(item.center.latitude, item.center.longitude)
        var units = 2147483648 / (512 * Math.pow(2, item.zoomLevel))
        var angle = item.bearing * Math.PI / 180
        var halfWidth = units * (Math.abs(Math.cos(angle)) * item.width
                                 + Math.abs(Math.sin(angle)) * item.height) / 2
        var halfHeight = units * (Math.abs(Math.sin(angle)) * item.width
                                  + Math.abs(Math.cos(angle)) * item.height) / 2
        var sw = page.navigation.startForMap(point[0] - halfWidth, point[1] + halfHeight)
        var ne = page.navigation.startForMap(point[0] + halfWidth, point[1] - halfHeight)
        return [sw.lat, Math.max(-180, sw.lon), ne.lat, Math.min(180, ne.lon)]
    }

    function openSettings() {
        pageStack.push(page.settingsPage, {geocachingBounds: geocachingBounds(), geocachingMapPage: page})
    }

    function showCache(entry) {
        if (!view.item || !entry) return
        view.item.pauseFollowing()
        view.item.center = QtPositioning.coordinate(entry.lat, entry.lon)
        view.item.zoomLevel = Math.max(16, view.item.zoomLevel)
    }

    function showCacheSearch(latitude, longitude, radius) {
        var item = view.item
        if (!item) return
        var metresPerWorld = 40075016.69 * Math.cos(latitude * Math.PI / 180)
        var visiblePixels = Math.min(item.width, item.height) * 0.73
        var zoom = Math.log(metresPerWorld * visiblePixels / (512 * 2000 * radius)) / Math.LN2
        item.pauseFollowing()
        item.center = QtPositioning.coordinate(latitude, longitude)
        item.zoomLevel = Math.max(item.minimumZoomLevel, Math.min(item.zoomLevel, zoom))
    }

    function setCameraVisibility(enabled) {
        showOnlineCameras = enabled
        cameraVisibilityEdited(enabled)
    }

    function toggleFreeDrive() {
        if (!navigation) return
        if (!navigation.carNavigation) {
            navigation.chooseTravelMode("car", true)
            navigation.freeDriveEnabled = true
        } else {
            navigation.freeDriveEnabled = !navigation.freeDriveEnabled
        }
        if (navigation.freeDriveEnabled) mapOnly = true
        if (navigation.freeDriveEnabled && view.item) {
            view.item.resumeFollowing()
            view.item.setFreeDriveScale()
        }
    }

    function recenter() {
        if (!view.item) return
        view.item.resumeFollowing()
    }

    function openPlanner() {
        if (!navigation || !view.item) return
        view.item.pauseFollowing()
        navigation.openRoutePlanner()
    }

    function changeZoom(amount) {
        if (!view.item) return
        view.item.zoomManually(amount, Qt.point(view.width / 2, view.height / 2))
    }
    property var navigation: null
    property bool initialFollow: false
    property real initialBearing: 0
    property bool initiallyRotated: false

    property bool show3dBuildings: false
    property bool contours: false
    property bool hillshade: false
    property alias showOnlineCameras: cameraDisplaySetting.value
    ConfigurationValue {
        id: cameraDisplaySetting
        key: "/apps/osmsail-maplibre/map-camera-display"
        defaultValue: true
    }
    readonly property bool cameraPoisEnabled: !!navigation && navigation.mapPoiVisible("camera")

    Component {
        id: cameraMapToggle
        MapControl {
            overMap: true
            width: Theme.itemSizeSmall
            selected: page.showOnlineCameras
            iconSource: "image://theme/icon-m-location"
            crossedOut: !selected
            Accessible.name: selected ? page.navigation.tr("Blitzer-POIs ausblenden", "Hide speed cameras")
                                      : page.navigation.tr("Blitzer-POIs einblenden", "Show speed cameras")
            onClicked: page.setCameraVisibility(!selected)
        }
    }

    Component {
        id: poiDialog
        MapPoiDialog { navigation: page.navigation; allowedOrientations: page.allowedOrientations }
    }

    Component {
        id: warningDetails
        Page {
            id: warningPage
            property var warnings: []
            property double updated: 0
            property bool cached: false
            allowedOrientations: page.allowedOrientations

            SilicaFlickable {
                anchors.fill: parent
                contentHeight: warningList.height
                VerticalScrollDecorator {}
                Column {
                    id: warningList
                    width: parent.width
                    spacing: Theme.paddingMedium
                    PageHeader { title: "DWD-Wetterwarnungen" }
                    Label {
                        x: Theme.horizontalPageMargin
                        width: parent.width - 2 * x
                        wrapMode: Text.Wrap
                        color: Theme.secondaryColor
                        text: "Stand " + Qt.formatDateTime(new Date(warningPage.updated * 1000), "dd.MM. hh:mm")
                            + (warningPage.cached ? " · gespeichert" : "")
                    }
                    Label {
                        x: Theme.horizontalPageMargin
                        width: parent.width - 2 * x
                        visible: !warningPage.warnings.length
                        text: "Keine aktiven DWD-Warnungen im Ausschnitt oder entlang der Route."
                        wrapMode: Text.Wrap
                    }
                    Repeater {
                        model: warningPage.warnings
                        Column {
                            x: Theme.horizontalPageMargin
                            width: warningList.width - 2 * x
                            spacing: Theme.paddingSmall
                            Label {
                                width: parent.width
                                font.bold: true
                                color: Theme.highlightColor
                                wrapMode: Text.Wrap
                                textFormat: Text.PlainText
                                text: modelData.title + (modelData.onRoute ? " · Auf der Route" : "")
                            }
                            Label {
                                width: parent.width
                                color: Theme.secondaryColor
                                wrapMode: Text.Wrap
                                text: Qt.formatDateTime(new Date(modelData.start * 1000), "dd.MM. hh:mm")
                                    + " – " + Qt.formatDateTime(new Date(modelData.end * 1000), "dd.MM. hh:mm")
                            }
                            Label {
                                width: parent.width
                                wrapMode: Text.Wrap
                                textFormat: Text.PlainText
                                text: modelData.description
                            }
                            Label {
                                width: parent.width
                                visible: text !== ""
                                wrapMode: Text.Wrap
                                textFormat: Text.PlainText
                                text: modelData.instruction
                            }
                        }
                    }
                }
            }
        }
    }

    Python {
        id: reader
        Component.onCompleted: {
            addImportPath(Qt.resolvedUrl("../python"))
            importModule("terrain", function() {
                call("terrain.settings", [], function(options) {
                    if (!options) return
                    page.contours = options.contours
                    page.hillshade = options.hillshade
                    page.show3dBuildings = options.buildings
                    page.tiltAngle = Math.min(60, options.angle)
                })
            })
            importModule("obf_map", function() {
                call("obf_map.startup", [], function(options) {
                    if (options && !page.preferredMap) {
                        page.preferredMap = options.map_path || ""
                        page.pinnedMap = options.map_pinned
                        page.details = options.details
                        if (!page.navigation.fix && page.preferredMap && !/\.pmtiles$/i.test(page.preferredMap)) {
                            call("obf_map.map_position", [page.preferredMap, page.width, page.height], function(position) {
                                if (position && !position.error && !page.navigation.fix) {
                                    var center = page.navigation.startForMap(position.x, position.y)
                                    page.latitude = center.lat
                                    page.longitude = center.lon
                                    page.zoom = position.zoom
                                    if (view.item) view.item.center = QtPositioning.coordinate(center.lat, center.lon)
                                }
                            })
                        }
                    }
                    importModule("maplibre_preview", function(success) {
                        if (success) view.source = "MapLibreView.qml"
                    })
                })
            })
        }
        onError: function(traceback) {
            console.warn("OsmSail-Kartenleser:", traceback)
            page.readerError = page.navigation.tr("MapLibre-Kartenleser konnte nicht geladen werden.", "Could not load the MapLibre map reader.")
        }
    }

    function selectRegionalMap(point) {
        if (!point || view.status !== Loader.Ready) return
        var current = preferredMap
        reader.call("maplibre_preview.regional_map_at", [current, point.lat, point.lon], function(path) {
            if (page.preferredMap !== current || !path || path === current) return
            page.pinnedMap = false
            view.item.center = QtPositioning.coordinate(point.lat, point.lon)
            page.preferredMap = path
            page.saveOfflineMap()
        })
    }

    Connections {
        target: page.navigation
        onFixChanged: if (view.item && view.item.following) regionalMapCheck.start()
        onDestinationChanged: if (!page.navigation.guiding) page.selectRegionalMap(page.navigation.destination)
    }

    Timer {
        id: regionalMapCheck
        interval: 800
        onTriggered: if (view.item && view.item.following) page.selectRegionalMap(page.navigation.fix)
    }

    Timer {
        interval: 2000
        repeat: true
        running: page.status === PageStatus.Active && view.status === Loader.Ready && !page.preferredMap
        onTriggered: reader.call("obf_map.startup", [], function(options) {
            if (!page.preferredMap && options && options.map_path) {
                page.preferredMap = options.map_path
                page.pinnedMap = options.map_pinned
            }
        })
    }

    Loader {
        id: view
        objectName: "maplibreLoader"
        anchors.top: page.mapOnly ? parent.top : toolbar.bottom
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: page.mapOnly ? parent.bottom : attribution.top
        onLoaded: {
            if (page.navigation.fix && page.initialFollow) regionalMapCheck.start()
            item.preferredMap = Qt.binding(function() { return page.preferredMap })
            item.pinnedMap = Qt.binding(function() { return page.pinnedMap })
            item.details = Qt.binding(function() { return page.details })
            item.tiltAngle = Qt.binding(function() { return page.tiltAngle })
            item.reader = reader
            item.show3dBuildings = Qt.binding(function() { return page.show3dBuildings })
            item.contours = Qt.binding(function() { return page.contours })
            item.hillshade = Qt.binding(function() { return page.hillshade })
            item.fixedCameras = Qt.binding(function() {
                return !!page.navigation && page.navigation.carNavigation && page.navigation.osmCameras
                       && page.navigation.mapPoiVisible("camera") && page.showOnlineCameras
            })
            item.showOnlineCameras = Qt.binding(function() { return page.cameraPoisEnabled && page.showOnlineCameras })
            item.navigation = page.navigation
            item.hiddenPois = Qt.binding(function() { return page.navigation ? page.navigation.hiddenMapPois : [] })
            item.dkvRevision = Qt.binding(function() { return page.dkvRevision })
            item.cachePins = Qt.binding(function() { return page.cachePins })
            item.cachePinSelected.connect(function(entry) { page.cachePinSelected(entry) })
            item.manualBearing = page.initialBearing
            item.manuallyRotated = page.initiallyRotated
            item.following = page.initialFollow
            item.scalePixels = Theme.itemSizeLarge
            item.followMarkerOffset = Qt.binding(function() {
                if (!page.navigation || !page.navigation.lowerPosition || view.height <= 0) return 0
                return page.height > page.width
                    ? Math.min(0.34, 0.18 + 20 * Screen.pixelDensity / view.height) : 0.18
            })
            var initialCenter = QtPositioning.coordinate(page.latitude, page.longitude)
            if (initialCenter.isValid)
                item.center = initialCenter
            if (page.useStartupScale || !isFinite(page.zoom))
                item.setFreeDriveScale()
            else
                item.zoomLevel = Math.max(8, Math.min(20, page.zoom - 1))
            item.start()
        }
    }

    TunnelShade {
        anchors.fill: view
        navigation: page.navigation
        visible: view.status === Loader.Ready && !!navigation && navigation.tunnelMode
    }

    Connections {
        target: view.item
        onPoiSelected: pageStack.push(poiDialog, {poi: poi})
    }

    Column {
        id: toolbar
        anchors.top: parent.top
        width: parent.width
        visible: !page.mapOnly
        spacing: Theme.paddingSmall
        Item {
            width: parent.width
            height: header.height
            Item {
                id: header
                width: settingsButton.x
                height: Theme.itemSizeSmall
                Label {
                    anchors.left: parent.left
                    anchors.leftMargin: Theme.horizontalPageMargin
                    anchors.verticalCenter: parent.verticalCenter
                    text: "OsmSail"
                    font.pixelSize: Theme.fontSizeLarge
                    color: Theme.highlightColor
                }
            }
            Button {
                id: settingsButton
                anchors.right: fullscreen.left
                anchors.rightMargin: Theme.paddingSmall
                anchors.verticalCenter: parent.verticalCenter
                width: Theme.itemSizeSmall
                text: "⚙"
                enabled: !!page.settingsPage
                Accessible.name: "Navigationseinstellungen"
                onClicked: page.openSettings()
            }
            Button {
                id: fullscreen
                anchors.right: parent.right
                anchors.rightMargin: Theme.horizontalPageMargin
                anchors.verticalCenter: parent.verticalCenter
                width: Theme.itemSizeSmall
                text: "⛶"
                enabled: page.readyMap
                Accessible.name: "Vollbildkarte öffnen"
                onClicked: page.mapOnly = true
            }
        }
        Row {
            anchors.horizontalCenter: parent.horizontalCenter
            spacing: Theme.paddingSmall
            Button {
                text: page.navigation.tr("Ziel suchen", "Find destination")
                enabled: !!page.searchPage
                onClicked: {
                    var center = view.item ? view.item.center : QtPositioning.coordinate(page.latitude, page.longitude)
                    pageStack.push(page.searchPage, {searchCenter: {lat: center.latitude, lon: center.longitude}})
                }
            }
            Button {
                text: page.guiding ? page.navigation.tr("Zwischenziel +", "Waypoint +") : page.navigation.tr("Route planen", "Plan route")
                Accessible.name: page.guiding ? page.navigation.tr("Zwischenziel hinzufügen", "Add waypoint") : page.navigation.tr("Route planen", "Plan route")
                enabled: page.readyMap && !!page.navigation && page.navigation.canOpenRoutePlanner
                onClicked: page.openPlanner()
            }
        }

        Row {
            width: parent.width - 2 * Theme.horizontalPageMargin
            anchors.horizontalCenter: parent.horizontalCenter
            spacing: Theme.paddingSmall
            MapControl {
                width: (parent.width - 3 * parent.spacing) / 4
                enabled: page.readyMap && !!page.navigation
                selected: !!page.navigation && page.navigation.locationEnabled && !!view.item && view.item.following
                text: page.navigation && !page.navigation.locationEnabled ? page.navigation.tr("GPS aus", "GPS off")
                    : view.item && view.item.following ? page.navigation.tr("GPS an", "GPS on") : "GPS"
                onClicked: {
                    if (page.navigation.fix && view.item.following) view.item.pauseFollowing()
                    else page.recenter()
                }
            }
            MapControl {
                width: (parent.width - 3 * parent.spacing) / 4
                enabled: page.readyMap
                text: "−"
                onClicked: page.changeZoom(-0.5)
            }
            MapControl {
                width: (parent.width - 3 * parent.spacing) / 4
                enabled: page.readyMap
                text: "+"
                onClicked: page.changeZoom(0.5)
            }
            MapControl {
                width: (parent.width - 3 * parent.spacing) / 4
                enabled: !!page.navigation && !!page.navigation.destination
                         && (page.guiding || !page.navigation.planning)
                text: !page.navigation ? "Route" : page.navigation.offRoute && !page.navigation.followingTrack && !page.navigation.planning ? page.navigation.tr("Neu", "Recalculate")
                    : page.guiding ? page.navigation.tr("Stopp", "Stop") : page.navigation.route ? "Start" : "Route"
                onClicked: page.routeAction()
            }
        }
        Button {
            anchors.horizontalCenter: parent.horizontalCenter
            visible: !!page.navigation && !page.navigation.guiding && !page.navigation.planning
                     && !!page.navigation.route && !!page.navigation.route.offline_alternative
            text: visible ? page.navigation.tr("Offline über ", "Offline via ") + page.navigation.route.routing_reference : page.navigation.tr("Offline-Variante", "Offline alternative")
            onClicked: page.navigation.chooseOfflineRoute()
        }
        MapControl {
            anchors.horizontalCenter: parent.horizontalCenter
            width: parent.width / 2
            visible: !!page.navigation && !page.guiding && !page.navigation.routePlannerActive
            text: page.navigation.tr("Freifahrt", "Free drive")
            selected: !!page.navigation && page.navigation.freeDrive
            onClicked: page.toggleFreeDrive()
        }
        Label {
            id: statusLabel
            anchors.horizontalCenter: parent.horizontalCenter
            width: parent.width - 2 * Theme.horizontalPageMargin
            height: Math.max(Theme.itemSizeExtraSmall, implicitHeight) + Theme.paddingSmall
            font.pixelSize: Theme.fontSizeSmall
            wrapMode: Text.Wrap
            text: page.mapStatus
        }
    }

    readonly property string mapStatus: readerError !== "" ? readerError : view.status === Loader.Error ? page.navigation.tr("MapLibre ist auf diesem Gerät nicht verfügbar.", "MapLibre is unavailable on this device.")
        : !view.item ? page.navigation.tr("MapLibre wird geladen …", "Loading MapLibre …")
        : page.navigation && (page.guiding || page.navigation.freeDriveEnabled)
          && !page.navigation.fix ? page.navigation.locationStatus
        : view.item.message || view.item.flowMessage
              || (page.navigation ? page.navigation.voiceStatus || page.navigation.status : "")
              || (!page.preferredMap ? page.navigation.tr("Keine Offline-Karte geladen.", "No offline map loaded.") : "")

    Row {
        id: fullscreenLeftControls
        visible: page.mapOnly
        anchors.top: fullscreenControls.top
        anchors.left: parent.left
        anchors.leftMargin: Theme.paddingMedium
        spacing: Theme.paddingSmall
        Loader {
            active: page.guiding && page.cameraPoisEnabled
            visible: active
            sourceComponent: cameraMapToggle
        }
        MapControl {
            overMap: true
            visible: page.readyMap && !!page.navigation && page.navigation.canOpenRoutePlanner
            width: Theme.itemSizeSmall
            text: "⚑"
            Accessible.name: page.guiding ? page.navigation.tr("Zwischenziel hinzufügen", "Add waypoint") : page.navigation.tr("Route planen", "Plan route")
            onClicked: page.openPlanner()
        }
    }

    Row {
        id: fullscreenControls
        visible: page.mapOnly
        anchors.top: parent.top
        anchors.right: parent.right
        anchors.margins: Theme.paddingMedium
        spacing: Theme.paddingSmall
        MapControl {
            overMap: true
            width: Theme.itemSizeSmall
            text: "⚙"
            visible: !!page.settingsPage
            Accessible.name: "Navigationseinstellungen"
            onClicked: page.openSettings()
        }
        MapControl {
            overMap: true
            width: Theme.itemSizeSmall
            text: "↙"
            Accessible.name: "Vollbildkarte verlassen"
            onClicked: {
                if (page.selectingPlannerPoint) page.finishPlannerPointSelection()
                else page.mapOnly = false
            }
        }
    }

    ManeuverCard {
        id: maneuver
        z: 4
        navigation: page.navigation
        anchors.top: page.mapOnly ? fullscreenControls.bottom : view.top
        anchors.topMargin: Theme.paddingSmall
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.leftMargin: Theme.horizontalPageMargin
        anchors.rightMargin: Theme.horizontalPageMargin
    }

    property bool selectingPlannerPoint: false
    property bool plannerPreviousFullscreen: false

    function finishPlannerPointSelection() {
        if (!selectingPlannerPoint) return
        selectingPlannerPoint = false
        mapOnly = plannerPreviousFullscreen
        navigation.pickPlannerStart = false
    }

    Connections {
        target: page.navigation
        onPlannerPointAdded: page.finishPlannerPointSelection()
        onPlannerClosed: page.finishPlannerPointSelection()
    }

    Rectangle {
        id: plannerPointNotice
        visible: page.selectingPlannerPoint
        z: 6
        anchors.top: fullscreenControls.bottom
        anchors.horizontalCenter: view.horizontalCenter
        anchors.topMargin: Theme.paddingSmall
        width: Math.min(view.width - 2 * Theme.horizontalPageMargin, Theme.itemSizeLarge * 6)
        height: pointPrompt.height + 2 * Theme.paddingSmall
        radius: Theme.paddingSmall
        color: "#e016273a"
        Label {
            id: pointPrompt
            width: parent.width - 2 * Theme.paddingSmall
            anchors.centerIn: parent
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.Wrap
            color: "#ffffff"
            text: !page.navigation ? "" : page.navigation.plannerMessage ||
                  (page.navigation.pickPlannerStart
                   ? page.navigation.tr("Startpunkt auf der Karte auswählen.", "Select a starting point on the map.")
                   : page.navigation.tr("Einen Punkt auf der Karte auswählen.", "Select a point on the map."))
        }
    }

    RoutePlannerControls {
        id: plannerControls
        navigation: page.navigation
        fullscreen: page.mapOnly
        selectingMapPoint: page.selectingPlannerPoint
        onMapPointRequested: {
            page.plannerPreviousFullscreen = page.mapOnly
            page.navigation.plannerMessage = ""
            page.navigation.pickPlannerStart = startPoint
            page.selectingPlannerPoint = true
            page.mapOnly = true
        }
        onFullscreenRequested: page.mapOnly = fullscreen
        searchAvailable: !!page.searchPage && !!view.item
        onSearchRequested: {
            var center = view.item.center
            pageStack.push(page.searchPage, {
                searchCenter: {lat: center.latitude, lon: center.longitude},
                plannerSearch: true,
                plannerStartSearch: startPoint
            })
        }
        z: 5
        width: Math.min(view.width - 2 * Theme.horizontalPageMargin, Theme.itemSizeLarge * 6)
        anchors.horizontalCenter: view.horizontalCenter
        anchors.top: page.mapOnly ? fullscreenControls.bottom : view.top
        anchors.topMargin: Theme.paddingSmall
    }

    MapCompass {
        id: compass
        visible: page.readyMap
        anchors.left: view.left
        anchors.leftMargin: Theme.paddingMedium
        y: Math.max(view.y,
                    page.mapOnly ? fullscreenLeftControls.y + fullscreenLeftControls.height : 0,
                    maneuver.visible ? maneuver.y + maneuver.height : 0,
                    plannerControls.visible ? plannerControls.y + plannerControls.height : 0,
                    plannerPointNotice.visible ? plannerPointNotice.y + plannerPointNotice.height : 0)
           + Theme.paddingMedium
        bearing: view.item ? view.item.bearing : 0
        onAlignNorth: if (view.item) view.item.alignNorth()
    }

    MapVoiceControls {
        id: voiceControls
        navigation: page.navigation
        anchors.left: view.left
        anchors.bottom: view.bottom
        anchors.margins: Theme.paddingMedium
    }

    Loader {
        active: !page.mapOnly && page.readyMap && page.cameraPoisEnabled
                && page.guiding
        visible: active
        sourceComponent: cameraMapToggle
        anchors.left: voiceControls.right
        anchors.leftMargin: Theme.paddingSmall
        anchors.bottom: view.bottom
        anchors.bottomMargin: Theme.paddingMedium
    }

    MapScale {
        id: scalePlate
        anchors.left: view.left
        anchors.leftMargin: Theme.paddingMedium
        anchors.bottom: view.bottom
        anchors.bottomMargin: voiceControls.visible ? voiceControls.height + 2 * Theme.paddingMedium
                            : page.mapOnly ? Theme.itemSizeSmall + 2 * Theme.paddingMedium : Theme.paddingMedium
        metresPerPixel: view.item ? view.item.metersPerPixel : 0
        zoom: view.item ? view.item.zoomLevel + 1 : 0
        automaticZoom: view.item ? view.item.automaticZoom : false
    }

    Column {
        anchors.left: view.left
        anchors.bottom: scalePlate.top
        anchors.margins: Theme.paddingMedium
        spacing: Theme.paddingSmall
        Rectangle {
            width: Math.min(radarLabel.implicitWidth + 2 * Theme.paddingSmall, page.width - 2 * Theme.paddingMedium)
            height: radarLabel.height + 2 * Theme.paddingSmall
            radius: Theme.paddingSmall
            color: "#66094482"
            visible: !!view.item && view.item.showRadar && radarLabel.text !== ""
            Label {
                id: radarLabel
                anchors.centerIn: parent
                width: parent.width - 2 * Theme.paddingSmall
                wrapMode: Text.Wrap
                color: "#fff"
                style: Text.Outline
                styleColor: "#8020384a"
                font.pixelSize: Theme.fontSizeSmall
                text: view.item ? view.item.radarStatus : ""
            }
        }
        Rectangle {
            width: Math.min(dwdLabel.implicitWidth + 2 * Theme.paddingSmall, page.width - 2 * Theme.paddingMedium)
            height: dwdLabel.height + 2 * Theme.paddingSmall
            radius: Theme.paddingSmall
            color: "#66094482"
            visible: !!view.item && view.item.showDwd && dwdLabel.text !== ""
            Label {
                id: dwdLabel
                anchors.centerIn: parent
                width: parent.width - 2 * Theme.paddingSmall
                wrapMode: Text.Wrap
                color: "#fff"
                style: Text.Outline
                styleColor: "#8020384a"
                font.pixelSize: Theme.fontSizeSmall
                text: view.item ? view.item.dwdStatus : ""
            }
            MouseArea {
                anchors.fill: parent
                enabled: !!view.item && view.item.dwdTime > 0
                onClicked: pageStack.push(warningDetails, {
                    warnings: view.item.dwdWarnings, updated: view.item.dwdTime, cached: view.item.dwdStale
                })
            }
        }
    }

    SpeedLimitSign {
        id: speedLimit
        navigation: page.navigation
        mapVisible: page.readyMap
        anchors.right: view.right
        anchors.bottom: view.bottom
        anchors.margins: Theme.paddingMedium
    }

    Column {
        id: zoomControls
        visible: page.readyMap && page.mapOnly
        anchors.right: view.right
        anchors.bottom: speedLimit.visible ? speedLimit.top : view.bottom
        anchors.margins: Theme.paddingMedium
        spacing: Theme.paddingSmall
        MapControl {
            overMap: true
            width: Theme.itemSizeSmall
            text: "+"
            Accessible.name: "Hineinzoomen"
            onClicked: page.changeZoom(0.5)
        }
        MapControl {
            overMap: true
            width: Theme.itemSizeSmall
            text: "−"
            Accessible.name: "Herauszoomen"
            onClicked: page.changeZoom(-0.5)
        }
    }

    MapControl {
        id: centerButton
        overMap: true
        visible: page.readyMap
        enabled: !!page.navigation && !!page.navigation.fix
        anchors.right: view.right
        anchors.rightMargin: Theme.paddingMedium
        y: Math.min(view.y + view.height * 0.73 - height / 2,
                    page.mapOnly ? zoomControls.y - height - Theme.paddingSmall
                    : (speedLimit.visible ? speedLimit.y : view.y + view.height) - height - Theme.paddingMedium)
        width: Theme.itemSizeSmall
        text: "◎"
        selected: !!view.item && view.item.following
        Accessible.name: "Auf Standort zentrieren"
        onClicked: page.recenter()
    }

    MapControl {
        id: viewMode
        overMap: true
        visible: page.readyMap
        anchors.right: centerButton.right
        anchors.bottom: centerButton.top
        anchors.bottomMargin: Theme.paddingSmall
        width: Theme.itemSizeSmall
        selected: !!view.item && view.item.tilted
        text: view.item && view.item.tilted ? "3D" : "2D"
        Accessible.name: view.item && view.item.tilted ? "Zur 2D-Karte wechseln" : "Zur 3D-Karte wechseln"
        onClicked: view.item.tilted = !view.item.tilted
    }

    Label {
        id: attribution
        visible: !page.mapOnly || page.readyMap
        z: 7
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: page.mapOnly && voiceControls.visible ? voiceControls.top : parent.bottom
        anchors.bottomMargin: page.mapOnly ? Theme.paddingSmall : 0
        color: page.mapOnly ? "#20252a" : Theme.secondaryColor
        style: page.mapOnly ? Text.Outline : Text.Normal
        styleColor: "#ffffff"
        font.pixelSize: Theme.fontSizeSmall
        text: "© OpenStreetMap"
        Accessible.role: Accessible.Link
        Accessible.onPressAction: if (page.attributionPage) pageStack.push(page.attributionPage)
        MouseArea {
            anchors.fill: parent
            enabled: !!page.attributionPage
            onClicked: pageStack.push(page.attributionPage)
        }
    }
}
