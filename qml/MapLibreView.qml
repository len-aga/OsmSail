import QtQuick 2.6
import QtPositioning 5.2
import MapboxMap 1.0

MapboxMap {
    id: map
    property string preferredMap
    property bool pinnedMap
    property bool details
    property var reader
    property var alertsReader
    property bool alertsReady: false
    readonly property bool showDwd: false
    property bool alertsBusy: false
    property double lastAlertsRequest: 0
    property var dwdWarnings: []
    property string dwdStatus: ""
    property double dwdTime: 0
    property bool dwdStale: false
    property var radarReader
    property bool radarReady: false
    readonly property bool showRadar: false
    property bool radarBusy: false
    property double lastRadarRequest: 0
    property bool radarAgain: false
    property string radarStatus: ""
    property var radarLayers: []
    property string radarSignature: ""
    property var trafficReader
    property var cachePins: []
    property var hiddenPois: []
    property int dkvRevision: 0
    property bool show3dBuildings: false
    property bool contours: false
    property bool hillshade: false
    property bool fixedCameras: true
    property bool showOnlineCameras: true
    readonly property bool showFlow: false
    readonly property bool flowEnabled: showFlow && navigation && navigation.carNavigation && navigation.trafficEnabled && navigation.trafficKeySet
    property bool flowBusy: false
    property string flowMessage: ""
    property bool flowLayerReady: false
    property var offlinePoints: []
    property var cameraPoints: []
    signal cameraSelected(var camera)
    signal cachePinSelected(var entry)
    signal poiSelected(var poi)
    property var navigation
    property bool following: true
    property real scalePixels: 1
    property real followMarkerOffset: 0
    property real manualBearing: 0
    property bool manuallyRotated: false
    property bool resumeAfterGesture: false
    readonly property bool automaticZoom: following && !!navigation && navigation.guiding
    property var drawnRoute: null
    property var drawnPosition: null
    property var drawnDestination: null
    property bool drewGuidance: false
    property bool styleReady: false
    property bool styleLoading: false
    property bool busy: false
    property bool waiting: false
    property var loadedArea: null
    property bool zoomingByGesture: false
    readonly property bool waitingForCamera: zoomingByGesture || gestures.pinchMode === "rotate" || cameraSettle.running
    property var recentAreas: []
    property var overlayData: ({})
    property string message: ""
    property bool tilted: false
    property real buildingFade: 0

    onBuildingFadeChanged: {
        if (styleReady) applyBuildingFade()
    }

    NumberAnimation {
        id: buildingFadeAnimation
        target: map
        property: "buildingFade"
        duration: 240
        easing.type: Easing.InOutQuad
    }

    styleJson: '{"version":8,"sources":{},"layers":[]}'
    // The Qt MapLibre renderer limits the camera pitch to 60 degrees.
    property real tiltAngle: 45
    pitch: tilted ? tiltAngle : 0
    margins: Qt.rect(0, 0, 1, automaticZoom ? 1 - 2 * followMarkerOffset : 1)
    Behavior on zoomLevel {
        enabled: map.automaticZoom && !map.gestureInProgress
        NumberAnimation { duration: 650; easing.type: Easing.InOutQuad }
    }
    bearing: manuallyRotated ? manualBearing
             : navigation && (navigation.guiding || navigation.freeDrive) && navigation.driveHeadingUp ? (following ? navigation.heading : manualBearing) : 0
    Behavior on bearing {
        enabled: map.following && !!map.navigation && (map.navigation.guiding || map.navigation.freeDrive)
        RotationAnimation {
            duration: 500
            direction: RotationAnimation.Shortest
            easing.type: Easing.OutQuad
        }
    }
    minimumZoomLevel: 8
    maximumZoomLevel: 20

    function pauseFollowing() {
        if (!following) return
        manualBearing = bearing
        following = false
    }

    function resumeFollowing() {
        if (gestureInProgress) {
            resumeAfterGesture = true
            return
        }
        resumeAfterGesture = false
        following = true
        manuallyRotated = false
        syncNavigation()
    }

    function alignNorth() {
        pauseFollowing()
        manualBearing = 0
        manuallyRotated = true
    }

    function zoomManually(amount, point) {
        var target = Math.max(minimumZoomLevel, Math.min(maximumZoomLevel, zoomLevel + amount))
        if (target === zoomLevel) return
        pauseFollowing()
        setZoomLevel(target, point)
    }

    property bool regionalPoiLayers: false
    readonly property bool regionalArchive: /\.pmtiles$/i.test(preferredMap)

    function start() {
        if (styleLoading) return
        var requestedMap = preferredMap
        styleLoading = true
        styleReady = false
        reader.call("maplibre_preview.live_style",
                    [center.latitude, requestedMap], function(style) {
            styleLoading = false
            if (requestedMap !== preferredMap) {
                start()
                return
            }
            if (!style) {
                message = "Kartenquelle konnte nicht geladen werden."
                return
            }
            if (regionalArchive) {
                var bounds = style.sources.regional.bounds
                if (center.longitude < bounds[0] || center.longitude > bounds[2]
                        || center.latitude < bounds[1] || center.latitude > bounds[3]) {
                    map.pauseFollowing()
                    map.center = QtPositioning.coordinate((bounds[1] + bounds[3]) / 2,
                                                          (bounds[0] + bounds[2]) / 2)
                    map.zoomLevel = 9
                }
            }
            style.glyphs = Qt.resolvedUrl("maplibre-font/").toString() + "{fontstack}/{range}.pbf"
            map.styleJson = JSON.stringify(style)
            var makiIcons = ["restaurant", "cafe", "shop", "hospital", "pharmacy", "bus",
                             "museum", "lodging", "park", "charging-station", "information",
                             "toilet", "marker", "bank", "school"]
            makiIcons.forEach(function(icon) {
                map.addImagePath("maki-" + icon, Qt.resolvedUrl("poi-icons/maki/" + icon + ".png").toString())
            })
            regionalPoiLayers = style.layers.some(function(layer) { return layer.id === "regional-pois" })
            map.addImagePath("forest-pattern", Qt.resolvedUrl("map-patterns/forest.png").toString())
            map.addImagePath("fields-pattern", Qt.resolvedUrl("map-patterns/fields.png").toString())
            map.addImagePath("shield-motorway", Qt.resolvedUrl("road-shields/motorway.png").toString())
            map.addImagePath("shield-rural", Qt.resolvedUrl("road-shields/rural.png").toString())
            map.addImagePath("geocache-pin", Qt.resolvedUrl("poi-icons/geocache.png").toString())
            map.addImagePath("poi-parking", Qt.resolvedUrl("poi-icons/parking.png").toString())
            var parkingTypes = ["garage", "underground", "unknown"]
            parkingTypes.forEach(function(kind) {
                map.addImagePath("poi-parking-" + kind, Qt.resolvedUrl("poi-icons/parking-" + kind + ".png").toString())
            })
            map.addImagePath("poi-fuel", Qt.resolvedUrl("poi-icons/fuel.png").toString())
            map.addImagePath("dkv-badge", Qt.resolvedUrl("poi-icons/dkv-badge.png").toString())
            var brands = ["agip", "aral", "eni", "esso"]
            brands.forEach(function(brand) {
                map.addImagePath("poi-fuel-" + brand, Qt.resolvedUrl("poi-icons/fuel-" + brand + "-map.png").toString())
            })
            map.addImagePath("osm-camera-pin", Qt.resolvedUrl("blitzer-pins/osm.png").toString())
            var pinColors = ["bc333d", "7f3ab1", "d47722", "2875ad"]
            pinColors.forEach(function(color) {
                map.addImagePath("blitzer-pin-" + color,
                                 Qt.resolvedUrl("blitzer-pins/" + color + ".png").toString())
            })
            loadedArea = null
            recentAreas = []
            overlayData = ({})
            drawnRoute = null
            drawnPosition = null
            drawnDestination = null
            drewGuidance = false
            radarSignature = ""
            radarLayers = []
            flowLayerReady = false
            buildingFadeAnimation.stop()
            buildingFade = tilted && show3dBuildings ? 1 : 0
            styleReady = true
            syncRegionalPois()
            applyBuildingFade()
            if (buildingFade > 0)
                map.setLayoutProperty("buildings-3d", "visibility", "visible")
            syncNavigation()
            syncCameras()
            syncIncidents()
            syncPlannerMarkers()
            syncOutdoor()
            syncMarkerSize()
            refresh.restart()
            if (showRadar) radarRefresh.restart()
            if (showDwd) alertsRefresh.restart()
            if (flowEnabled) flowRefresh.restart()
        })
    }

    function applyBuildingFade() {
        map.setPaintProperty("building", "fill-opacity", 1 - 0.78 * buildingFade)
        map.setPaintProperty("buildings-3d", "fill-extrusion-opacity", 0.30 * buildingFade)
        if (buildingFade === 0)
            map.setLayoutProperty("buildings-3d", "visibility", "none")
    }

    function syncBuildings() {
        if (!styleReady) return
        var fadeTarget = tilted && show3dBuildings ? 1 : 0
        buildingFadeAnimation.stop()
        if (fadeTarget === 1)
            map.setLayoutProperty("buildings-3d", "visibility", "visible")
        if (buildingFade === fadeTarget) {
            applyBuildingFade()
            return
        }
        buildingFadeAnimation.from = buildingFade
        buildingFadeAnimation.to = fadeTarget
        buildingFadeAnimation.start()
    }

    onShow3dBuildingsChanged: syncBuildings()

    function syncMarkerSize() {
        if (!styleReady || width < 1) return
        var density = Math.max(1, Math.min(2.2, width / 450))
        setPaintProperty("gps", "circle-radius", 9 * density)
        setPaintProperty("gps", "circle-stroke-width", 2 * density)
    }

    function geographicPoint(x, y) {
        var world = 2147483648
        var latitude = (2 * Math.atan(Math.exp(Math.PI * (1 - 2 * y / world))) - Math.PI / 2) * 180 / Math.PI
        return [x * 360 / world - 180, latitude]
    }

    function setFreeDriveScale() {
        var latitude = navigation && navigation.fix ? navigation.fix.lat : center.latitude
        var worldMetres = 40075016.69 * Math.cos(latitude * Math.PI / 180)
        var target = Math.log(worldMetres * scalePixels / (512 * 50.01)) / Math.LN2
        if (isFinite(target))
            zoomLevel = Math.max(minimumZoomLevel, Math.min(maximumZoomLevel, target))
    }

    readonly property bool rawFixVisible: !!navigation && !!navigation.fix
    property real displayFixX: rawFixVisible ? navigation.fix.x : 0
    property real displayFixY: rawFixVisible ? navigation.fix.y : 0
    property bool animateRawFix: false
    Behavior on displayFixX {
        enabled: map.animateRawFix && map.rawFixVisible
        NumberAnimation { duration: 850 }
    }
    Behavior on displayFixY {
        enabled: map.animateRawFix && map.rawFixVisible
        NumberAnimation { duration: 850 }
    }
    onRawFixVisibleChanged: {
        if (rawFixVisible) Qt.callLater(function() { map.animateRawFix = map.rawFixVisible })
        else animateRawFix = false
    }
    onDisplayFixXChanged: navigationUpdate.start()
    onDisplayFixYChanged: navigationUpdate.start()

    function syncNavigation() {
        if (!styleReady || !navigation) return
        var route = navigation.route
        var destination = navigation.destination
        var routePosition = navigation.guiding ? navigation.displayRoutePosition : null
        var position = routePosition || (rawFixVisible ? {x: displayFixX, y: displayFixY} : null)
        var point = position ? geographicPoint(position.x, position.y) : null
        if (following && point) {
            center = QtPositioning.coordinate(point[1], point[0])
            if (automaticZoom) {
                var metres = Math.max(20, navigation.acceptedScale)
                var worldMetres = 40075016.69 * Math.cos(point[1] * Math.PI / 180)
                var target = Math.log(worldMetres * scalePixels / (512 * metres)) / Math.LN2
                zoomLevel = Math.max(minimumZoomLevel, Math.min(maximumZoomLevel, target))
            }
        }

        if (route === drawnRoute && ((!position && !drawnPosition) || (position && drawnPosition
                && position.x === drawnPosition.x && position.y === drawnPosition.y)) && destination === drawnDestination
                && automaticZoom === drewGuidance)
            return
        drawnRoute = route
        drawnPosition = position
        drawnDestination = destination
        drewGuidance = automaticZoom
        var features = []
        if (point)
            features.push({type: "Feature", properties: {kind: "position"},
                           geometry: {type: "Point", coordinates: point}})
        if (destination && isFinite(destination.lon) && isFinite(destination.lat))
            features.push({type: "Feature", properties: {kind: "destination"},
                           geometry: {type: "Point", coordinates: [destination.lon, destination.lat]}})
        if (route && route.path.length > 1) {
            var start = routePosition ? routePosition.index + 1
                      : navigation.guiding ? navigation.segment : 0
            // Keep the entire route when browsing. While following, build only
            // the part that can approach the screen, even on a long route.
            var end = route.path.length
            if (automaticZoom && routePosition && zoomLevel >= 12) {
                var visibleDistance = Math.max(2500, map.metersPerPixel * Math.max(width, height) * 8)
                var lastOffset = navigation.displayProgress + visibleDistance
                end = start
                while (end < route.path.length && route.offsets[end] <= lastOffset)
                    end++
                end = Math.min(route.path.length, end + 1)
            }
            var line = routePosition ? [point] : []
            for (var index = start; index < end; index++)
                line.push(geographicPoint(route.path[index][0], route.path[index][1]))
            if (line.length >= 2)
                features.push({type: "Feature", properties: {kind: "route"},
                               geometry: {type: "LineString", coordinates: line}})
        }
        showFeatures("active-route", features)
    }

    function showFeatures(source, features) {
        var data = JSON.stringify({type: "FeatureCollection", features: features})
        // Weather data can also reach the source directly from the Python reader.
        var cacheable = source !== "dwd-alerts"
        if (cacheable && overlayData[source] === data) return
        map.updateSource(source, {type: "geojson", data: data})
        if (cacheable) overlayData[source] = data
    }

    function syncOutdoor() {
        if (!styleReady || !navigation) return
        setPaintProperty("path", "line-color", navigation.carNavigation ? "#b2a18c" : "#796244")
        setPaintProperty("path", "line-width", navigation.carNavigation ? 1 : 2)
    }

    function syncPlannerMarkers() {
        if (!styleReady || !navigation) return
        var entries = navigation.planningMarkers.map(function(point) {
            return {type: "Feature", geometry: {type: "Point", coordinates: [point.lon, point.lat]},
                    properties: {marker: point.marker, color: point.marker === "S" ? "#167549" : "#1d5ca6"}}
        })
        cachePins.forEach(function(point) {
            entries.push({type: "Feature", geometry: {type: "Point", coordinates: [point.lon, point.lat]},
                          properties: {marker: "C"}})
        })
        showFeatures("route-markers", entries)
    }

    onCachePinsChanged: syncPlannerMarkers()

    function syncCameras() {
        if (!styleReady) return
        var visibility = fixedCameras ? "visible" : "none"
        setLayoutProperty("fixed-camera-symbol", "visibility", visibility)
        cameraPoints = showOnlineCameras && navigation && navigation.carNavigation ? navigation.visibleOnlineCameraPoints : []
        showFeatures("cameras", cameraPoints.map(function(camera) {
            var color = camera[6] ? camera[6].color : camera[3] ? "#a43339" : "#593289"
            return {type: "Feature", geometry: {type: "Point", coordinates: geographicPoint(camera[0], camera[1])},
                    properties: {color: color, pin: camera[2] === "Blitzer.de" ? "blitzer-pin-" + color.slice(1) : "",
                                 symbol: camera[6] ? camera[6].symbol : camera[5] === "police" ? "P" : camera[3] ? "M" : "L"}}
        }))
    }

    function syncIncidents() {
        if (!styleReady || !navigation) return
        var features = []
        var showPins = hiddenPois.indexOf("traffic_pin") === -1
        navigation.trafficSections.forEach(function(event) {
            var path = event.path.map(function(point) { return geographicPoint(point[0], point[1]) })
            if (!path.length) return
            var color = event.kind === "Baustelle" ? "#ad560c" : event.kind === "Sperrung" ? "#752251" : "#ce282d"
            if (path.length > 1)
                features.push({type: "Feature", geometry: {type: "LineString", coordinates: path},
                               properties: {kind: "line", color: color}})
            if (showPins) {
                var symbol = event.kind === "Baustelle" ? "B" : event.kind === "Sperrung" ? "×"
                           : event.kind === "Unfall" ? "U" : "!"
                features.push({type: "Feature", geometry: {type: "Point", coordinates: path[Math.floor(path.length / 2)]},
                               properties: {kind: "point", color: color, symbol: symbol}})
            }
        })
        showFeatures("incidents", features)
    }

    function choosePoint(location, pinHead, lonPerPixel, latPerPixel) {
        var best = null
        var bestCamera = null
        var radius = 45
        function distance(point, anchored) {
            var zoomScale = 512 * Math.pow(2, zoomLevel)
            var pixelLon = Math.max(360 / zoomScale, Math.abs(lonPerPixel))
            var pixelLat = Math.max(360 * Math.cos(location.latitude * Math.PI / 180) / zoomScale, Math.abs(latPerPixel))
            function gap(target) {
                var dx = (point[0] - target.longitude) / pixelLon
                var dy = (point[1] - target.latitude) / pixelLat
                return Math.sqrt(dx * dx + dy * dy)
            }
            return anchored && pinHead ? Math.min(gap(location), gap(pinHead)) : gap(location)
        }
        if (zoomLevel >= 12) {
            cameraPoints.forEach(function(camera) {
                var d = distance(geographicPoint(camera[0], camera[1]), camera[2] === "Blitzer.de")
                if (d < radius) {
                    radius = d
                    bestCamera = camera
                }
            })
            if (navigation && hiddenPois.indexOf("traffic_pin") === -1) {
                navigation.trafficSections.forEach(function(event) {
                    if (!event.path.length) return
                    var point = event.path[Math.floor(event.path.length / 2)]
                    var d = distance(geographicPoint(point[0], point[1]), false)
                    if (d < radius) {
                        radius = d
                        bestCamera = navigation.trafficReportMarker(event, point)
                    }
                })
            }
        }
        var cache = null
        var cacheDistance = 45
        cachePins.forEach(function(entry) {
            var gap = distance([entry.lon, entry.lat], true)
            if (gap < cacheDistance) {
                cacheDistance = gap
                cache = entry
            }
        })
        if (cache && (!bestCamera || cacheDistance < radius)) {
            cachePinSelected(cache)
            return
        }
        if (bestCamera) {
            cameraSelected(bestCamera)
            return
        }
        offlinePoints.forEach(function(poi) {
            if (poi.kind === "place" || poi.kind === "number"
                    || (poi.kind === "camera" ? !fixedCameras || zoomLevel < 13 : zoomLevel < 14))
                return
            var d = distance(poi.point, poi.kind === "camera")
            if (d < radius) {
                radius = d
                best = poi
            }
        })
        if (best) {
            poiSelected(best)
        } else if (regionalArchive && regionalPoiLayers && zoomLevel >= 14) {
            var tap = gestures.tapId
            var path = preferredMap
            reader.call("maplibre_preview.regional_poi", [path, zoomLevel, location.latitude, location.longitude,
                        pinHead ? pinHead.latitude : location.latitude,
                        pinHead ? pinHead.longitude : location.longitude, hiddenPois], function(poi) {
                if (poi && tap === gestures.tapId && path === preferredMap) poiSelected(poi)
            })
        }
    }

    function requestDwd() {
        if (!styleReady || !showDwd || !alertsReady || alertsBusy || width < 1 || height < 1)
            return
        var now = Date.now()
        if (now - lastAlertsRequest < 15000) {
            alertsRefresh.interval = Math.max(500, 15000 - (now - lastAlertsRequest))
            alertsRefresh.start()
            return
        }
        alertsRefresh.interval = 1200
        lastAlertsRequest = now
        alertsBusy = true
        if (!dwdStatus) dwdStatus = "DWD-Warnungen werden geladen …"
        var path = navigation && navigation.route
                 ? navigation.route.path.slice(navigation.guiding ? navigation.segment : 0) : []
        var padding = tilted ? 3.2 : 1.8
        alertsReader.call("dwd_alerts.alerts_view", [center.latitude, center.longitude,
                    zoomLevel, width * padding, height * padding, path], function(result) {
            alertsBusy = false
            if (!showDwd) return
            if (!result || !result.time) {
                map.showFeatures("dwd-alerts", [])
                dwdWarnings = []
                dwdTime = 0
                dwdStatus = "DWD-Warnungen zurzeit nicht verfügbar"
                return
            }
            map.updateSource("dwd-alerts", {type: "geojson", data: result.data})
            dwdWarnings = result.warnings
            dwdTime = result.time
            dwdStale = result.stale
            dwdStatus = "DWD · " + (dwdWarnings.length === 1 ? "1 Warnung" : dwdWarnings.length + " Warnungen")
            if (path.length) dwdStatus += " · " + result.onRoute + " auf Route"
            if (dwdStale) dwdStatus += " · gespeichert"
        })
    }

    function clearRadar() {
        radarLayers.forEach(function(id) {
            map.removeLayer(id)
            map.removeSource(id)
        })
        radarLayers = []
        radarSignature = ""
    }

    function requestRadar() {
        if (!styleReady || !showRadar || !radarReady || width < 1 || height < 1)
            return
        if (radarBusy) {
            radarAgain = true
            return
        }
        var now = Date.now()
        if (now - lastRadarRequest < 15000) {
            radarRefresh.interval = Math.max(500, 15000 - (now - lastRadarRequest))
            radarRefresh.start()
            return
        }
        lastRadarRequest = now
        radarRefresh.interval = 1800
        radarBusy = true
        radarAgain = false
        if (!radarStatus) radarStatus = "Wetterradar wird geladen …"
        var padding = tilted ? 2.5 : 1.6
        radarReader.call("weather_radar.radar_view", [center.latitude, center.longitude,
                    zoomLevel, width * padding, height * padding], function(result) {
            radarBusy = false
            if (!showRadar) return
            if (radarAgain) radarRefresh.restart()
            if (!result || !result.tiles || !result.tiles.length) {
                clearRadar()
                radarStatus = result && result.error ? result.error : "Wetterradar zurzeit nicht verfügbar"
                return
            }

            radarStatus = "LibreWXR · " + Qt.formatTime(new Date(result.time * 1000), "hh:mm")
            if (result.stale) radarStatus += " · gespeichert"
            if (result.partial) radarStatus += " · unvollständig"

            var signature = result.time + ":" + result.tiles.map(function(tile) { return tile.id }).join(",")
            if (signature === radarSignature) return
            clearRadar()
            var layers = []
            result.tiles.forEach(function(tile) {
                var id = "maplibre-radar-" + tile.id
                map.addSource(id, {type: "image", url: tile.url, coordinates: tile.corners})
                map.addLayer(id, {type: "raster", source: id,
                             paint: {"raster-opacity": 0.48, "raster-fade-duration": 0}}, "road")
                layers.push(id)
            })
            radarSignature = signature
            radarLayers = layers
        })
    }

    function requestFlow() {
        if (!styleReady || !flowEnabled || flowBusy || flowLayerReady)
            return
        flowBusy = true
        trafficReader.call("navigation_traffic.traffic_tile_source", [], function(result) {
            flowBusy = false
            if (!styleReady || !flowEnabled) return
            if (!result || !result.source) {
                flowMessage = result && result.error ? result.error : "Verkehrsdaten konnten nicht geladen werden."
                return
            }
            map.addSource("traffic-flow", result.source)
            map.addLayer("traffic-flow", {
                type: "line", source: "traffic-flow", "source-layer": "Traffic flow",
                layout: {"line-cap": "round", "line-join": "round"},
                paint: {
                    "line-color": ["step", ["coalesce", ["get", "traffic_level"], 1],
                                   "#b92734", 0.35, "#e65c20", 0.65, "#f19c23", 0.85, "#218d42"],
                    "line-width": ["interpolate", ["exponential", 1.5], ["zoom"],
                                   8, 2, 14, 3.5, 16, 6, 18, 24, 19, 44, 21, 68],
                    "line-opacity": 0.82
                }
            }, "incident-outline")
            flowLayerReady = true
            flowMessage = ""
        })
    }

    function mercatorY(latitude) {
        var radians = Math.max(-85.05112878, Math.min(85.05112878, latitude)) * Math.PI / 180
        return Math.log(Math.tan(Math.PI / 4 + radians / 2)) / (2 * Math.PI)
    }

    function viewportKey(zoom) {
        return JSON.stringify([preferredMap, pinnedMap, zoom, tilted, width, height,
                               details, contours, hillshade, dkvRevision, hiddenPois])
    }

    function coversViewport(area, key, longitude, y, worldPixels) {
        if (!area || area.key !== key) return false
        var dx = Math.abs(longitude - area.longitude) * worldPixels / 360
        var dy = Math.abs(y - area.y) * worldPixels
        // The extra ground visible in 3D depends on pitch. Keep the existing
        // overlap budget in that view.
        if (tilted) return dx < area.width * 0.23 && dy < area.height * 0.23

        var angle = bearing * Math.PI / 180
        var sin = Math.abs(Math.sin(angle)), cos = Math.abs(Math.cos(angle))
        var scale = Math.pow(2, area.zoom - zoomLevel - 1)
        var halfWidth = (width * cos + height * sin) * scale / 2
        var halfHeight = (width * sin + height * cos) * scale / 2
        var offset = automaticZoom ? Math.abs(followMarkerOffset) * height * scale : 0
        var horizontalReserve = sin * offset + area.width * 0.04
        var verticalReserve = cos * offset + area.height * 0.04
        return dx < Math.max(area.width * 0.06, area.width / 2 - halfWidth - horizontalReserve)
            && dy < Math.max(area.height * 0.06, area.height / 2 - halfHeight - verticalReserve)
    }

    function showViewport(area) {
        loadedArea = area
        offlinePoints = area.result.points || []
        showFeatures("road-shields", area.result.shields || [])
        map.updateSource("obf", {type: "geojson", data: area.result.data})
        message = ""
    }

    function rememberViewport(area) {
        var entries = recentAreas.filter(function(entry) {
            return entry !== area && Date.now() - entry.loadedAt < 45000
        })
        if (area.result.data.length <= 1800000) entries.unshift(area)
        recentAreas = entries.slice(0, 3)
    }

    function request() {
        if (!styleReady || width < 1 || height < 1 || waitingForCamera) return
        if (regionalArchive) {
            var path = preferredMap
            reader.call("maplibre_preview.regional_services", [path, center.latitude, center.longitude,
                        zoomLevel, width, height,
                        fixedCameras ? hiddenPois : hiddenPois.concat(["camera"])], function(points) {
                if (!styleReady || path !== preferredMap || !points) return
                offlinePoints = points
                showFeatures("obf", points.map(function(point) {
                    return {type: "Feature", geometry: {type: "Point", coordinates: point.point},
                            properties: point}
                }))
            })
            return
        }
        // MapLibre uses 512 logical pixels per tile, the OBF reader uses 256.
        var zoom = Math.max(8, Math.min(20, Math.round(zoomLevel + 1)))
        var latitude = center.latitude
        var longitude = center.longitude
        var y = mercatorY(latitude)
        var worldPixels = 256 * Math.pow(2, zoom)
        var key = viewportKey(zoom)
        if (coversViewport(loadedArea, key, longitude, y, worldPixels)) return
        var now = Date.now()
        for (var index = 0; index < recentAreas.length; index++) {
            var cached = recentAreas[index]
            if (now - cached.loadedAt < 45000 && coversViewport(cached, key, longitude, y, worldPixels)) {
                rememberViewport(cached)
                showViewport(cached)
                return
            }
        }
        if (busy) {
            waiting = true
            return
        }
        busy = true
        waiting = false
        var nextArea = {key: key, zoom: zoom, longitude: longitude, y: y}
        var diagonal = Math.sqrt(width * width + height * height)
        var size = Math.ceil(Math.min(4400, Math.max(700, diagonal
                   * (tilted ? 1.8 : 1.25) * Math.pow(2, zoom - zoomLevel - 1))))
        reader.call("maplibre_preview.viewport", [preferredMap, pinnedMap, details,
                    latitude, longitude, zoom, size, size, contours, hillshade, hiddenPois], function(result) {
            busy = false
            var liveZoom = Math.max(8, Math.min(20, Math.round(zoomLevel + 1)))
            if (!styleReady || key !== viewportKey(liveZoom)) {
                refresh.restart()
                return
            }
            var currentLon = map.center.longitude
            var currentY = mercatorY(map.center.latitude)
            var alreadyCovered = coversViewport(loadedArea, key, currentLon, currentY, worldPixels)
            if (result && result.count) {
                nextArea.width = result.width
                nextArea.height = result.height
                nextArea.result = result
                nextArea.loadedAt = Date.now()
                rememberViewport(nextArea)
                if (alreadyCovered || waitingForCamera) return
                if (Math.abs(currentLon - longitude) * worldPixels / 360 > result.width / 2
                        || Math.abs(currentY - y) * worldPixels > result.height / 2) {
                    refresh.start()
                    return
                }
                showViewport(nextArea)
            } else if (!alreadyCovered && !waitingForCamera) {
                message = result && result.error ? result.error : navigation.tr("Keine Offline-Karte hier.", "No offline map here.")
            }
            if (waiting) refresh.restart()
        })
    }

    onDetailsChanged: refresh.restart()
    onPreferredMapChanged: if (reader) start()
    onPinnedMapChanged: refresh.restart()
    onContoursChanged: refresh.restart()
    onHillshadeChanged: refresh.restart()
    onBearingChanged: if (!tilted && !waitingForCamera) refresh.start()

    function syncRegionalPois() {
        if (!styleReady || !regionalArchive || !regionalPoiLayers) return
        var visibility = hiddenPois.indexOf("other_poi") === -1 ? "visible" : "none"
        setLayoutProperty("regional-pois", "visibility", visibility)
        setLayoutProperty("regional-poi-labels", "visibility", visibility)
    }

    onHiddenPoisChanged: {
        syncRegionalPois()
        loadedArea = null
        syncIncidents()
        refresh.restart()
    }

    onDkvRevisionChanged: {
        loadedArea = null
        recentAreas = []
        refresh.restart()
    }

    onFixedCamerasChanged: {
        syncCameras()
        if (regionalArchive) refresh.restart()
    }
    onShowOnlineCamerasChanged: syncCameras()
    onFlowEnabledChanged: {
        if (flowLayerReady)
            map.setLayoutProperty("traffic-flow", "visibility", flowEnabled ? "visible" : "none")
        else if (flowEnabled)
            flowRefresh.restart()
        if (!flowEnabled) {
            flowRefresh.stop()
            flowMessage = ""
        }
    }
    onAlertsReadyChanged: if (showDwd) alertsRefresh.start()
    onShowDwdChanged: {
        if (showDwd) {
            lastAlertsRequest = 0
            alertsRefresh.interval = 1200
            alertsRefresh.start()
        } else {
            alertsRefresh.stop()
            dwdWarnings = []
            dwdStatus = ""
            dwdTime = 0
            if (styleReady) showFeatures("dwd-alerts", [])
        }
    }
    onRadarReadyChanged: if (showRadar) radarRefresh.restart()
    onShowRadarChanged: {
        if (showRadar) {
            lastRadarRequest = 0
            radarRefresh.interval = 1800
            radarRefresh.start()
        } else {
            radarRefresh.stop()
            radarAgain = false
            radarStatus = ""
            clearRadar()
        }
    }
    onFollowingChanged: syncNavigation()
    onGestureInProgressChanged: {
        if (gestureInProgress) {
            pauseFollowing()
            alertsRefresh.stop()
            radarRefresh.stop()
        } else {
            if (zoomingByGesture || cameraSettle.running) {
                cameraSettle.restart()
                zoomingByGesture = false
            }
            if (resumeAfterGesture) resumeFollowing()
            refresh.restart()
            if (showRadar) radarRefresh.restart()
            if (showDwd) alertsRefresh.restart()
        }
    }
    onCenterChanged: {
        refresh.start()
        if (showRadar && !gestureInProgress) radarRefresh.start()
        if (showDwd && !gestureInProgress) alertsRefresh.start()
    }
    onZoomLevelChanged: {
        if (gestureInProgress)
            zoomingByGesture = true
        else if (automaticZoom)
            refresh.start()
        else
            cameraSettle.restart()
        if (showRadar && !gestureInProgress) radarRefresh.start()
        if (showDwd && !gestureInProgress) alertsRefresh.start()
    }
    onWidthChanged: {
        syncMarkerSize()
        refresh.restart()
        if (showRadar) radarRefresh.start()
        if (showDwd) alertsRefresh.start()
    }
    onHeightChanged: {
        refresh.restart()
        if (showRadar) radarRefresh.start()
        if (showDwd) alertsRefresh.start()
    }
    onTiltedChanged: {
        syncBuildings()
        refresh.restart()
        if (showRadar) radarRefresh.start()
        if (showDwd) alertsRefresh.start()
    }

    Connections {
        target: map.navigation
        onVisibleOnlineCameraPointsChanged: map.syncCameras()
        onTravelModeChanged: map.syncOutdoor()
        onPlanningMarkersChanged: map.syncPlannerMarkers()
        onPlannerClosed: if (duringGuidance) {
            map.resumeFollowing()
        }
        onCarNavigationChanged: map.syncCameras()
        onTrafficSectionsChanged: map.syncIncidents()
        onDestinationChanged: {
            if (map.navigation.destination && !map.navigation.guiding) {
                var target = map.navigation.destination
                map.pauseFollowing()
                map.center = QtPositioning.coordinate(target.lat, target.lon)
                if (map.regionalArchive) map.zoomLevel = Math.max(16, map.zoomLevel)
            }
            map.syncNavigation()
        }
        onAcceptedScaleChanged: if (map.following) navigationUpdate.start()
        onFixChanged: navigationUpdate.start()
        onMatchedFixChanged: navigationUpdate.start()
        onDisplayRoutePositionChanged: navigationUpdate.start()
        onRouteChanged: {
            if (map.navigation.followingTrack && !map.navigation.guiding) {
                var start = map.navigation.route.path[0]
                var coordinate = map.geographicPoint(start[0], start[1])
                map.pauseFollowing()
                map.center = QtPositioning.coordinate(coordinate[1], coordinate[0])
            }
            navigationUpdate.start()
            if (map.showDwd) alertsRefresh.start()
        }
        onSegmentChanged: {
            navigationUpdate.start()
            if (map.showDwd) alertsRefresh.start()
        }
        onGuidingChanged: {
            if (map.navigation.guiding) map.resumeFollowing()
            navigationUpdate.start()
        }
    }
    Timer { id: navigationUpdate; interval: map.automaticZoom || map.animateRawFix ? 42 : 120; onTriggered: map.syncNavigation() }
    // Keep the current source while zoom moves through intermediate OBF levels.
    Timer { id: cameraSettle; interval: 180; onTriggered: map.request() }
    Timer { id: refresh; interval: map.gestureInProgress ? 150 : 90; onTriggered: map.request() }
    Timer { id: alertsRefresh; interval: 1200; onTriggered: map.requestDwd() }
    Timer { interval: 120000; repeat: true; running: showDwd; onTriggered: map.requestDwd() }
    Timer { id: radarRefresh; interval: 1800; onTriggered: map.requestRadar() }
    Timer { interval: 120000; repeat: true; running: showRadar; onTriggered: map.requestRadar() }
    Timer { id: flowRefresh; interval: 450; onTriggered: map.requestFlow() }
    Timer { interval: 120000; repeat: true; running: flowEnabled; onTriggered: map.requestFlow() }
    gestureInProgress: gestures.moving

    MapLibreGestureArea {
        id: gestures
        anchors.fill: parent
        map: parent
        onRotated: {
            if (!map.gestureInProgress)
                cameraSettle.restart()
            map.manualBearing = angle
            map.manuallyRotated = true
        }
        property int tapId: 0
        property var tapLocation: null
        property var tapHead: null
        property real tapLonPerPixel
        property real tapLatPerPixel
        onClicked: {
            tapId++
            tapLocation = null
            tapHead = null
            tapFallback.stop()
            map.queryCoordinateForPixel(Qt.point(mouse.x, mouse.y), "poi-base-" + tapId)
            if (!map.navigation || !map.navigation.routePlannerActive)
                map.queryCoordinateForPixel(Qt.point(mouse.x, mouse.y + (map.regionalArchive ? 71 : 75)), "poi-pin-" + tapId)
        }
    }
    function finishPoiTap() {
        if (!gestures.tapLocation) return
        tapFallback.stop()
        var location = gestures.tapLocation
        gestures.tapLocation = null
        choosePoint(location, gestures.tapHead, gestures.tapLonPerPixel, gestures.tapLatPerPixel)
    }

    Timer { id: tapFallback; interval: 100; onTriggered: map.finishPoiTap() }
    Connections {
        target: map
        onReplyCoordinateForPixel: {
            if (tag === "poi-base-" + gestures.tapId) {
                if (map.navigation && map.navigation.routePlannerActive) {
                    map.navigation.addPlannerPoint(geocoordinate.latitude, geocoordinate.longitude)
                } else {
                    gestures.tapLocation = geocoordinate
                    gestures.tapLonPerPixel = degLonPerPixel
                    gestures.tapLatPerPixel = degLatPerPixel
                    if (gestures.tapHead) map.finishPoiTap()
                    else tapFallback.restart()
                }
            } else if (tag === "poi-pin-" + gestures.tapId) {
                gestures.tapHead = geocoordinate
                if (gestures.tapLocation) map.finishPoiTap()
            }
        }
    }
}
