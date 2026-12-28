import "Translations.js" as I18n
import QtQuick 2.0
import QtPositioning 5.3
import com.jolla.settings 1.0
import com.jolla.settings.system 1.0
import io.thp.pyotherside 1.5
import Nemo.Configuration 1.0

Item {
    id: nav
    visible: false
    property bool enabledGps: true
    property var fix: null
    property int positionAccuracy: -1
    property bool locationEnabled: locationSettings.locationEnabled
    property bool acquisitionSlow: false
    readonly property string locationStatus: !locationEnabled
            ? nav.tr("Standort ist ausgeschaltet. In Einstellungen → Standort einschalten.", "Location is off. Turn it on in Settings → Location.")
            : receiver.sourceError === PositionSource.AccessError
              ? nav.tr("Standortzugriff fehlt. Einstellungen → Standort prüfen.", "Location access is missing. Check Settings → Location.")
            : receiver.sourceError === PositionSource.ClosedError
              ? nav.tr("Standortdienst nicht verfügbar. Einstellungen → Standort prüfen.", "Location service unavailable. Check Settings → Location.")
            : positionAccuracy > 100
              ? nav.tr("Standort zu ungenau (±", "Location accuracy too low (±") + positionAccuracy + nav.tr(" m). Warte auf GPS …", " m). Waiting for GPS …")
            : acquisitionSlow ? nav.tr("Noch kein GPS-Signal. Mit freier Sicht zum Himmel erneut versuchen.", "No GPS signal yet. Try again with a clear view of the sky.")
            : awaitingFix ? nav.tr("Warte auf Standort für die Route …", "Waiting for a location to calculate the route …") : nav.tr("Warte auf Standort …", "Waiting for location …")
    property real speedKmh: -1
    property var destination: null
    property var route: null
    property bool ready: false
    property bool planning: false
    property bool guiding: false
    property bool awaitingFix: false
    property bool offRoute: false
    property string status: ""
    property bool maneuverVoice: true
    property alias preferredVoice: voicePreference.value
    property var voices: [{id: "", label: nav.tr("Automatisch", "Automatic")}]

    property bool trackRecorderReady: false
    property bool trackCommandBusy: false
    property bool trackSampleBusy: false
    property var trackRecording: ({})
    property string trackMessage: ""

    function applyTrackStatus(result) {
        if (result && result.pending !== undefined)
            trackRecording = result
        if (result && result.error)
            trackMessage = result.error
        else if (result && result.path)
            trackMessage = "Aufzeichnung gespeichert unter " + result.path
        else if (result && result.discarded)
            trackMessage = "Aufzeichnung verworfen"
    }

    function manageTrack(action, filename) {
        if (!trackRecorderReady || trackCommandBusy)
            return
        trackCommandBusy = true
        trackMessage = ""
        recorder.call("track_recording.control", [action, travelMode, Date.now() / 1000, filename || ""], function(result) {
            nav.trackCommandBusy = false
            nav.applyTrackStatus(result)
        })
    }

    function recordTrackFix(position, coordinate) {
        if (!trackRecording.active || trackCommandBusy || trackSampleBusy
                || !position.horizontalAccuracyValid || position.horizontalAccuracy > 35)
            return
        var now = Date.now()
        var stamp = position.timestamp ? position.timestamp.getTime() : now
        if (!isFinite(stamp) || stamp <= 0) stamp = now
        if (Math.abs(now - stamp) > 15000)
            return
        var altitude = position.altitudeValid && isFinite(coordinate.altitude) ? coordinate.altitude : null
        trackSampleBusy = true
        recorder.call("track_recording.record_fix", [coordinate.latitude, coordinate.longitude, stamp / 1000, altitude],
                      function(result) {
            nav.trackSampleBusy = false
            nav.applyTrackStatus(result)
        })
    }

    readonly property string travelMode: ["car", "bike", "foot"].indexOf(travelModeSetting.value) !== -1
                                         ? travelModeSetting.value : "car"
    readonly property bool carNavigation: travelMode === "car"
    readonly property bool followingTrack: !!route && !!route.gpx

    property alias language: languageSetting.value
    function tr(german, english) {
        return language === "de" ? german : I18n.translate(language, english)
    }
    function translatedError(message) {
        return language === "de" || !message ? message : I18n.error(language, message)
    }
    onLanguageChanged: refreshVoices()
    ConfigurationValue {
        id: languageSetting
        key: "/apps/osmsail-maplibre/language"
        defaultValue: "en"
    }

    ConfigurationValue {
        id: travelModeSetting
        key: "/apps/osmsail-maplibre/travel-mode"
        defaultValue: "car"
    }

    readonly property var defaultBuildExclusions: ["other_poi:tree", "other_poi:fire_hydrant"]
    ConfigurationValue {
        id: buildPois
        key: "/apps/osmsail-maplibre/build-hidden-pois"
        defaultValue: JSON.stringify(nav.defaultBuildExclusions)
    }
    readonly property var buildExclusions: {
        try {
            var values = JSON.parse(buildPois.value)
            if (Array.isArray(values)) return values
        } catch (e) {}
        return defaultBuildExclusions
    }
    function savePoiSelection(build, values) {
        if (build) buildPois.value = JSON.stringify(values)
        else {
            if (values.indexOf("catalog_v1") < 0) values.push("catalog_v1")
            mapPoiSetting.value = JSON.stringify(values)
        }
    }

    readonly property string defaultHiddenMapPois: '["camera","transit","food","pharmacy","culture","other_poi","shopping","health","tourism","leisure","charging","public_services","small_amenities","dkv","traffic_pin","geocache"]'
    readonly property var hiddenMapPois: {
        try {
            var entries = JSON.parse(mapPoiSetting.value)
            if (Array.isArray(entries)) {
                if (mapPoiSetting.value === defaultHiddenMapPois || entries.indexOf("catalog_v1") !== -1)
                    return entries
                return entries.concat(["shopping", "health", "tourism", "leisure", "charging",
                                       "public_services", "small_amenities"])
            }
        } catch (error) {
        }
        return JSON.parse(defaultHiddenMapPois)
    }

    ConfigurationValue {
        id: mapPoiSetting
        key: "/apps/osmsail-maplibre/map-hidden-pois"
        defaultValue: nav.defaultHiddenMapPois
    }

    readonly property bool cameraFeatureDisabled: cameraFeatureSetting.value

    ConfigurationValue {
        id: cameraFeatureSetting
        key: "/apps/osmsail-maplibre/camera-feature-disabled"
        defaultValue: false
    }

    function disableCameraFeature() {
        setMapPoiVisible("camera", false)
        cameraFeatureSetting.value = true
    }

    function mapPoiVisible(kind) {
        return (kind !== "camera" || !cameraFeatureDisabled) && hiddenMapPois.indexOf(kind) === -1
    }

    function setMapPoiVisible(kind, visible) {
        var entries = hiddenMapPois.filter(function(entry) { return entry !== kind })
        if (!visible)
            entries.push(kind)
        if (entries.indexOf("catalog_v1") === -1) entries.push("catalog_v1")
        mapPoiSetting.value = JSON.stringify(entries)
    }

    readonly property string routingProvider: ["osrm", "offline", "valhalla", "graphhopper", "openrouteservice"].indexOf(routingProviderSetting.value) !== -1
                                              ? routingProviderSetting.value : "osrm"

    ConfigurationValue {
        id: routingProviderSetting
        key: "/apps/osmsail-maplibre/routing-provider"
        defaultValue: "osrm"
    }

    function chooseRoutingProvider(provider) {
        if (guiding || planning || provider === routingProvider)
            return
        routingProviderSetting.value = provider
        if (route && destination && previewOrigin && !followingTrack)
            requestRoute(previewOrigin)
    }

    function chooseTravelMode(mode, keepRoute) {
        if (guiding || mode === travelMode)
            return
        travelModeSetting.value = mode
        roadInfo = ({})
        clearRoadSign()
        roadFix = null
        roadRequest++
        if (routePlannerActive || keepRoute) return
        if (followingTrack) {
            var updated = {}
            for (var key in route) updated[key] = route[key]
            updated.profile = mode
            updated.duration = Math.round(updated.distance * 3.6 / (mode === "foot" ? 4.5 : mode === "bike" ? 16 : 50))
            route = updated
        } else if (destination && (route || planning || awaitingFix)) {
            selectDestination(destination, previewOrigin || fix, false, routeViaPoints)
        }
    }

    function loadGpxTrack(track) {
        if (!track || !track.path || track.path.length < 2)
            return
        requestToken++
        guiding = false
        awaitingFix = false
        planning = false
        offRoute = false
        routeProgress = 0
        segment = 0
        nextStep = 0
        outsideSamples = 0
        instruction = ""
        travelModeSetting.value = track.profile
        roadInfo = ({})
        clearRoadSign()
        roadFix = null
        roadRequest++
        var last = track.path[track.path.length - 1]
        destination = startForMap(last[0], last[1])
        destination.label = track.name
        previewOrigin = startForMap(track.path[0][0], track.path[0][1])
        routePlannerActive = false
        routeViaPoints = []
        nextRouteVia = 0
        route = track
        status = track.name + " · " + (track.distance / 1000).toFixed(1) + " km"
        routeUpdated()
    }

    ConfigurationValue {
        id: voicePreference
        key: "/apps/osmsail-maplibre/navigation-voice"
        defaultValue: ""
    }

    function refreshVoices() {
        if (!ready)
            return
        python.call("navigation.speech_voices", [language], function(result) {
            if (result)
                nav.voices = [{id: "", label: nav.tr("Automatisch", "Automatic")}].concat(result)
        })
    }
    property bool showManeuvers: true
    property bool carKeepScreenOn: false
    property bool cameraVoice: false
    property alias maneuverMuted: maneuverMuteSetting.value
    property bool freeDriveCameraVoice: true
    property bool graphhopperKeySet: false
    property bool openrouteserviceKeySet: false
    property alias cameraMuted: cameraMuteSetting.value
    ConfigurationValue {
        id: maneuverMuteSetting
        key: "/apps/osmsail-maplibre/map-maneuver-muted"
        defaultValue: !nav.maneuverVoice
    }
    ConfigurationValue {
        id: cameraMuteSetting
        key: "/apps/osmsail-maplibre/map-camera-muted"
        defaultValue: !nav.cameraVoice
    }
    readonly property bool cameraSpeechMuted: !mapPoiVisible("camera") || (freeDrive ? !freeDriveCameraVoice : cameraMuted)

    function saveExtra(name, value, complete) {
        python.call("navigation.update_extra", [name, value], function(result) {
            if (result && !result.error) nav.applySettings(result)
            if (complete) complete(result)
        })
    }
    property bool freeDriveEnabled: false
    readonly property bool freeDrive: freeDriveEnabled && carNavigation && !guiding && locationEnabled
    readonly property bool driveHeadingUp: headingUp || freeDrive
    onFreeDriveChanged: {
        clearRouteCameras(blitzerDe)
        clearRouteCameras(openBlitzer)
        clearRouteCameras(roadstr)
        cameraRequest++
        cameraCenter = null
        nearbyCameras = []
        lufopPoints = []
        nextLufop = 0
        warnedCameras = ({})
        if (freeDrive && fix) gpsMoved()
        if (!freeDrive && !guiding) stopVoice()
    }
    function camerasNearby(points, radius) {
        if (!fix || !points) return []
        var scale = metresPerUnit()
        return points.filter(function(point) {
            var dx = point[0] - nav.fix.x, dy = point[1] - nav.fix.y
            return Math.sqrt(dx * dx + dy * dy) * scale <= radius
        })
    }

    function warnFreeDrive() {
        if (!freeDrive || !fix || positionAccuracy < 0 || positionAccuracy > 45) return
        if (osmCameras && ready) scanCameras(metresPerUnit())
        if (!headingKnown || speedKmh < 7 || cameraSpeechMuted) return
        var points = camerasNearby(onlineCameraPoints.concat(osmCameras ? nearbyCameras : []), 500)
        var angle = heading * Math.PI / 180
        var scale = metresPerUnit()
        var best = null, nearest = 501
        var now = Date.now()
        for (var key in warnedCameras)
            if (now - warnedCameras[key] > 600000) delete warnedCameras[key]
        for (var i = 0; i < points.length; i++) {
            var p = points[i], details = p[6]
            if (details && (details.hazard || details.opposite_direction)) continue
            var dx = (p[0] - fix.x) * scale, dy = (p[1] - fix.y) * scale
            var ahead = dx * Math.sin(angle) - dy * Math.cos(angle)
            var across = dx * Math.cos(angle) + dy * Math.sin(angle)
            var distance = Math.sqrt(dx * dx + dy * dy)
            if (ahead < 25 || Math.abs(across) > Math.min(60, ahead * 0.30) || distance >= nearest) continue
            var warned = false
            for (var seen in warnedCameras) {
                var coords = seen.split(":")
                var sx = (coords[0] - p[0]) * scale, sy = (coords[1] - p[1]) * scale
                if (sx * sx + sy * sy < 35 * 35) { warned = true; break }
            }
            if (!warned) { best = p; nearest = distance }
        }
        if (best) {
            var label = best[6] && best[6].label ? best[6].label : best[5] === "police"
                ? "Polizeikontrolle" : best[3] ? "Mobiler Blitzer" : "Blitzer"
            speak("camera", tr(label + " in etwa %1 Metern.", "Speed camera in about %1 metres.").replace("%1", Math.round(nearest / 25) * 25),
                  best[0] + ":" + best[1])
        }
    }

    property bool headingUp: true
    property bool lowerPosition: true
    property real heading: 0
    property var headingOrigin: null
    property var matchedFix: null
    property var matchedSegment: null
    property double lastMatchAt: 0
    readonly property var visibleRoutePath: !route ? [] : guiding && !matchedFix ? route.path.slice(segment) : route.path
    property double lastGoodFixAt: 0
    property double lastSpeedAt: 0
    property real lastTunnelSpeed: -1
    property double tunnelProbeAt: 0
    property real tunnelEnd: -1
    property real tunnelProgress: 0
    readonly property bool tunnelEstimate: guiding && tunnelEnd >= 0
    readonly property bool tunnelMode: guiding && (tunnelEstimate || !!roadInfo.tunnel)
    readonly property bool tunnelWaiting: tunnelEstimate && tunnelProgress >= tunnelEnd
    readonly property real guidanceDistance: tunnelEstimate && maneuverDistance >= 0
        ? Math.max(0, maneuverDistance - (tunnelProgress - routeProgress)) : maneuverDistance
    property real displayProgress: tunnelEstimate ? tunnelProgress : routeProgress
    Behavior on displayProgress {
        enabled: !!nav.matchedFix && nav.guiding
        NumberAnimation { duration: nav.tunnelEstimate ? 480 : 850; easing.type: Easing.Linear }
    }
    readonly property var displayRoutePosition: matchedFix && route ? pointAtProgress(displayProgress) : null
    readonly property var mapPosition: (tunnelEstimate ? displayRoutePosition : matchedFix) || fix

    function clearTunnelEstimate() {
        tunnelEnd = -1
        tunnelProbeAt = 0
    }

    function expireGps() {
        clearTunnelEstimate()
        fix = null
        headingOrigin = null
        matchedFix = null
        matchedSegment = null
        speedKmh = -1
        if (guiding) {
            activeManeuver = null
            maneuverDistance = -1
            instruction = nav.tr("GPS-Signal fehlt", "No GPS signal")
        }
    }

    function updateTunnelEstimate() {
        if (!carNavigation || !matchedFix || offRoute || !route || !lastGoodFixAt)
            return
        var age = Date.now() - lastGoodFixAt
        if (age < 3500)
            return
        if (tunnelEstimate) {
            if (age >= 60000) {
                expireGps()
                return
            }
            var estimated = Math.min(tunnelEnd, routeProgress + lastTunnelSpeed * age / 3600)
            if (estimated !== tunnelProgress) {
                tunnelProgress = estimated
                gpsMoved()
            }
            return
        }

        if (tunnelProbeAt === lastGoodFixAt || !roadReaderReady || lastTunnelSpeed < 5
                || lastGoodFixAt - lastSpeedAt > 2500)
            return
        tunnelProbeAt = lastGoodFixAt
        var requestFix = lastGoodFixAt
        var requestRoute = route
        var samples = []
        var end = Math.min(routeProgress + 1200, route.offsets[route.offsets.length - 1])
        for (var distance = routeProgress; distance <= end; distance += 30) {
            var point = pointAtProgress(distance)
            samples.push([distance, point.x, point.y])
        }
        roadReader.call("road_info.tunnel_end", [mapPath, samples], function(result) {
            if (!nav.guiding || !nav.fix || nav.route !== requestRoute || nav.lastGoodFixAt !== requestFix
                    || result === null || result === undefined || result <= nav.routeProgress
                    || Date.now() - requestFix >= 20000)
                return
            nav.tunnelProgress = nav.routeProgress
            nav.tunnelEnd = result
            nav.updateTunnelEstimate()
        })
    }

    Timer {
        interval: 500
        running: nav.guiding && !!nav.fix && nav.locationEnabled
        repeat: true
        onTriggered: nav.updateTunnelEstimate()
    }

    function pointAtProgress(progress) {
        var offsets = route.offsets, points = route.path
        var low = 0, high = offsets.length - 1
        while (low + 1 < high) {
            var middle = (low + high) >> 1
            if (offsets[middle] <= progress)
                low = middle
            else
                high = middle
        }
        var span = offsets[high] - offsets[low]
        var fraction = span > 0 ? Math.max(0, Math.min(1, (progress - offsets[low]) / span)) : 0
        return {x: points[low][0] + fraction * (points[high][0] - points[low][0]),
                y: points[low][1] + fraction * (points[high][1] - points[low][1]), index: low}
    }
    property double rerouteAfter: 0
    property string roadType: ""
    property string roadReference: ""
    property string pendingRoadType: ""
    property bool hasRoadSign: false
    property var roadInfo: ({})
    property var roadFix: null
    property int roadRequest: 0
    property bool readingRoad: false
    property bool osmCameras: true
    property bool lufopEnabled: false
    property bool lufopKeySet: false
    property bool lufopReady: false
    property bool lufopBusy: false
    property var lufopPoints: []
    property var blitzerDeGroups: []
    property var blitzerDeDisabledTypes: []
    property var blitzerDeOptions: []
    property alias blitzerDeEnabled: blitzerDe.enabled
    property alias blitzerDeStatus: blitzerDe.status
    property alias openBlitzerEnabled: openBlitzer.enabled
    property alias openBlitzerStatus: openBlitzer.status
    property alias roadstrEnabled: roadstr.enabled
    property alias roadstrStatus: roadstr.status
    readonly property var onlineCameraPoints: lufopPoints.concat(blitzerDe.points, openBlitzer.points, roadstr.points)
    readonly property var visibleOnlineCameraPoints: onlineCameraPoints.filter(function(point) {
        var category = point[2] === "Blitzer.de" && point[6] ? "blitzerde:" + point[6].group : point[2]
        return nav.mapPoiVisible(category)
    })

    QtObject {
        id: blitzerDe
        readonly property string provider: "Blitzer.de"
        readonly property string method: "navigation.blitzer_mobile_on_route"
        property bool enabled: false
        property var points: []
        property var lastCompletePoints: []
        property double lastCompleteAt: 0
        property bool busy: false
        property double nextPoll: 0
        property int generation: 0
        property string status: ""
        onEnabledChanged: if (enabled) nav.refreshRouteCameras(blitzerDe)
                          else nav.clearRouteCameras(blitzerDe)
    }

    QtObject {
        id: openBlitzer
        readonly property string provider: "OpenBlitzer"
        readonly property string method: "navigation.openblitzer_reports_on_route"
        property bool enabled: false
        property var points: []
        property var lastCompletePoints: []
        property double lastCompleteAt: 0
        property bool busy: false
        property double nextPoll: 0
        property int generation: 0
        property string status: ""
        onEnabledChanged: if (enabled) nav.refreshRouteCameras(openBlitzer)
                          else nav.clearRouteCameras(openBlitzer)
    }

    QtObject {
        id: roadstr
        readonly property string provider: "Roadstr"
        readonly property string method: "navigation.roadstr_mobile_on_route"
        property bool enabled: false
        property var points: []
        property var lastCompletePoints: []
        property double lastCompleteAt: 0
        property bool busy: false
        property double nextPoll: 0
        property int generation: 0
        property string status: ""
        onEnabledChanged: if (enabled) nav.refreshRouteCameras(roadstr)
                          else nav.clearRouteCameras(roadstr)
    }

    property string lufopStatus: ""
    property double nextLufop: 0
    property bool headingKnown: false
    property bool trafficEnabled: false
    property bool trafficKeySet: false
    property string trafficStatus: ""
    property var detour: null
    property var trafficSections: []
    property var previewOrigin: null
    property real trafficFrom: 0
    property real routeProgress: 0
    property double dismissedUntil: 0
    property int trafficRequest: 0
    property bool checkingTraffic: false
    property string mapPath: ""
    property var activeManeuver: null
    property real maneuverDistance: -1
    property var nearbyCameras: []
    property var cameraCenter: null
    property int cameraRequest: 0
    property var warnedCameras: ({})
    property var spokenManeuvers: ({})
    property bool requestingVoice: false
    property string playingVoice: ""
    property string voiceStatus: ""
    property double voiceRetryAfter: 0
    property string instruction: ""
    property int segment: 0
    property int nextStep: 0
    property real acceptedScale: 20
    property int outsideSamples: 0
    property int requestToken: 0
    signal gpsMoved
    signal routeUpdated

    onLocationEnabledChanged: if (!locationEnabled) {
        fix = null
        headingOrigin = null
        matchedFix = null
        matchedSegment = null
        positionAccuracy = -1
        speedKmh = -1
        acquisitionSlow = false
        if (guiding)
            instruction = nav.tr("Standort ist ausgeschaltet", "Location is off")
    }
    onReadyChanged: if (ready && awaitingFix && (previewOrigin || fix)) retryPlannedRoute()
    onCameraSpeechMutedChanged: {
        if (cameraSpeechMuted) {
            cameraRequest++
            cameraCenter = null
            nearbyCameras = []
            if (playingVoice === "camera") stopVoice()
        }
        if (guiding) refreshInstruction()
        if (freeDrive && !cameraSpeechMuted) warnFreeDrive()
    }
    onManeuverMutedChanged: {
        if (maneuverMuted && playingVoice === "maneuver") stopVoice()
        if (guiding) refreshInstruction()
    }
    onTrafficEnabledChanged: {
        if (trafficEnabled) checkTraffic()
        else resetTraffic()
    }
    onTrafficKeySetChanged: if (trafficKeySet && trafficEnabled) checkTraffic()
    onMapPathChanged: {
        cameraCenter = null
        roadFix = null
        roadRequest++
        readRoad()
    }
    onFixChanged: if (!fix) {
        clearTunnelEstimate()
        lastGoodFixAt = 0
        lastSpeedAt = 0
        lastTunnelSpeed = -1
        roadFix = null
        roadInfo = ({})
        clearRoadSign()
        roadRequest++
    }
    onOsmCamerasChanged: if (!osmCameras) {
        cameraRequest++
        cameraCenter = null
        nearbyCameras = []
    }
    onLufopEnabledChanged: if (!lufopEnabled) {
        lufopPoints = []
        lufopStatus = ""
        nextLufop = 0
    }
    onRouteChanged: {
        matchedFix = null
        matchedSegment = null
        lastMatchAt = 0
        clearTunnelEstimate()
        clearRouteCameras(blitzerDe)
        clearRouteCameras(openBlitzer)
        clearRouteCameras(roadstr)
        resetTraffic()
    }
    onGuidingChanged: if (!guiding) {
        clearTunnelEstimate()
        clearRouteCameras(blitzerDe)
        clearRouteCameras(openBlitzer)
        clearRouteCameras(roadstr)
        matchedFix = null
        matchedSegment = null
        activeManeuver = null
        maneuverDistance = -1
        cameraRequest++
        cameraCenter = null
        nearbyCameras = []
        resetTraffic()
        lufopPoints = []
        nextLufop = 0
        stopVoice()
    }

    function applySettings(settings) {
        headingUp = settings.heading_up
        lowerPosition = settings.lower_position
        showManeuvers = settings.show_maneuvers
        carKeepScreenOn = settings.car_keep_screen_on
        maneuverVoice = settings.maneuver_voice
        cameraVoice = settings.camera_voice
        freeDriveCameraVoice = settings.freedrive_camera_voice !== false
        graphhopperKeySet = !!settings.graphhopper_key_set
        openrouteserviceKeySet = !!settings.openrouteservice_key_set
        osmCameras = settings.osm_cameras
        blitzerDeOptions = settings.blitzer_de_options || []
        var groups = settings.blitzer_de_groups || []
        var excluded = settings.blitzer_de_disabled_types || []
        if (JSON.stringify(groups) !== JSON.stringify(blitzerDeGroups)
                || JSON.stringify(excluded) !== JSON.stringify(blitzerDeDisabledTypes)) {
            blitzerDeGroups = groups
            blitzerDeDisabledTypes = excluded
            clearRouteCameras(blitzerDe)
        }
        blitzerDe.enabled = false
        refreshRouteCameras(blitzerDe)
        openBlitzer.enabled = false
        roadstr.enabled = false
        lufopKeySet = false
        lufopEnabled = false
        trafficKeySet = false
        trafficEnabled = false
    }

    function saveSettings(maneuvers, cameras, traffic, showManeuvers, carKeepScreenOn, key, headingUp, lowerPosition, osmCameras, lufopEnabled, lufopKey, blitzerDeEnabled, openBlitzerEnabled, roadstrEnabled, blitzerDeGroups, blitzerDeDisabledTypes, complete) {
        python.call("navigation.update_settings", [maneuvers, cameras, traffic, showManeuvers, carKeepScreenOn, key, headingUp, lowerPosition, osmCameras, lufopEnabled, lufopKey, blitzerDeEnabled, openBlitzerEnabled, roadstrEnabled, blitzerDeGroups, blitzerDeDisabledTypes], function(result) {
            if (result && !result.error) {
                if (nav.maneuverVoice !== maneuvers) maneuverMuted = !maneuvers
                if (nav.cameraVoice !== cameras) cameraMuted = !cameras
                nav.applySettings(result)
            }
            complete(result)
        })
    }

    Timer {
        id: roadSignExpiry
        interval: 4500
        onTriggered: nav.clearRoadSign()
    }

    function clearRoadSign() {
        roadSignExpiry.stop()
        roadType = ""
        roadReference = ""
        pendingRoadType = ""
        hasRoadSign = false
    }

    function applyRoadInfo(result) {
        roadInfo = result && result.type !== undefined ? result : ({})
        if (roadInfo.type === undefined) {
            pendingRoadType = roadType
            roadSignExpiry.start()
            return
        }
        roadSignExpiry.stop()
        var type = roadInfo.type
        if (!hasRoadSign || type === roadType || type === pendingRoadType) {
            roadType = type
            roadReference = roadInfo.ref || ""
            hasRoadSign = true
        }
        pendingRoadType = type
    }

    function readRoad() {
        if (!carNavigation || !fix || readingRoad || !roadReaderReady || positionAccuracy > 40)
            return
        var position = matchedFix || fix
        var direction = headingKnown && speedKmh >= 5 ? (heading % 360 + 360) % 360 : -1
        if (roadFix) {
            var dx = position.x - roadFix.x, dy = position.y - roadFix.y
            var headingDelta = Math.abs((direction - roadFix.heading + 540) % 360 - 180)
            if (Math.sqrt(dx * dx + dy * dy) * metresPerUnit() < 12
                    && (direction < 0) === (roadFix.heading < 0) && headingDelta < 30)
                return
        }
        roadFix = {x: position.x, y: position.y, heading: direction}
        var request = ++roadRequest
        readingRoad = true
        roadReader.call("road_info.find_road", [mapPath, position.x, position.y, fix.lat, direction], function(result) {
            nav.readingRoad = false
            if (request === nav.roadRequest && nav.fix)
                nav.applyRoadInfo(result)
        })
    }

    function lufopAccess(key, done) {
        if (!lufopReady) {
            done({error: "Lufop wird noch geladen."})
            return
        }
        lufop.call("navigation.lufop_access", [key], function(result) {
            if (!result || result.error || !result.allowed)
                nav.recordProvider("Lufop", "Zugang", result, null,
                                   result && !result.error ? "denied" : "error")
            done(result)
        })
    }

    function lufopSummary(result) {
        if (!result || result.error)
            return result && result.error ? nav.translatedError(result.error) : "Lufop liefert keine Antwort."
        return result.count + " Treffer · " + result.mobile + " als mobil erkannt · "
                + result.recent + " in den letzten 2 Stunden aktualisiert"
                + (result.latest ? " · jüngster mobiler Zeitstempel " + result.latest : "")
                + (result.count >= 200 ? " · Trefferlimit erreicht" : "")
    }

    function testLufop(key, done, guidance) {
        if (!fix || !lufopReady) {
            done({error: "Für die Umgebungsabfrage ist ein GPS-Standort erforderlich."})
            return
        }
        var routeAtRequest = route
        lufop.call("navigation.lufop_nearby", [fix.lat, fix.lon, key], function(result) {
            if (result && result.count >= 200) result.incomplete = true
            var near = guidance && nav.guiding && nav.route === routeAtRequest && result && !result.error
                ? nav.camerasNearRoute(result.points.filter(function(point) { return point[3] })).length : null
            nav.recordProvider("Lufop", guidance === "Freifahrt" ? guidance : guidance ? "Zielführung" : "Test", result, near)
            done(result)
        })
    }

    property string cameraLogError: ""

    function recordProvider(provider, scope, result, near, status) {
        var counts = !result || result.error ? {} : {
            received: result.count,
            mobile: result.mobile,
            usable: result.points ? result.points.length : null,
            near_route: near,
            dated_mobile: result.dated_mobile,
            fresh_mobile: result.fresh_mobile,
            youngest_minutes: result.youngest_minutes,
            dated_hits: result.dated_hits,
            fresh_hits: result.fresh_hits,
            youngest_hit_minutes: result.youngest_hit_minutes,
            oldest_mobile_minutes: result.oldest_mobile_minutes
        }
        // PyOtherSide represents missing properties consistently when they are omitted.
        Object.keys(counts).forEach(function(key) {
            if (typeof counts[key] === "undefined") delete counts[key]
        })
        python.call("navigation.camera_log_record",
                    [provider, scope, status || (!result || result.error ? "error" : result.incomplete ? "partial" : "ok"),
                     counts], function(reply) {
            nav.cameraLogError = reply && reply.error ? reply.error : ""
        })
    }

    function cameraLog(exportCsv, done) {
        python.call("navigation.camera_log_report", [exportCsv], done)
    }

    function canContribute(point) {
        if (!lufopReady || !fix || tunnelEstimate || positionAccuracy < 0 || positionAccuracy > 65)
            return false
        if (!point) return true
        var dx = point[0] - fix.x, dy = point[1] - fix.y
        return Math.sqrt(dx * dx + dy * dy) * metresPerUnit() <= 180
    }

    readonly property var reportKinds: [
        {id: "mobile_camera", label: "Mobiler Blitzer"}, {id: "fixed_camera", label: "Fester Blitzer"},
        {id: "traffic_jam", label: "Stau"}, {id: "accident", label: "Unfall"},
        {id: "roadworks", label: "Baustelle"}, {id: "hazard", label: "Gefahrenstelle"},
        {id: "closure", label: "Sperrung"}, {id: "visibility", label: "Schlechte Sicht"},
        {id: "police", label: "Polizeikontrolle"}
    ]

    function reportKind(point) {
        if (!point) return "mobile_camera"
        var details = point[6]
        if (details && typeof details.reportKind === "string") return details.reportKind
        if (point[5] === "police") return "police"
        if (!details) return point[3] ? "mobile_camera" : "fixed_camera"
        return ({tailback: "traffic_jam", roadwork: "roadworks", closure: "closure",
                 hazard: ({"21": "accident", "25": "visibility"})[point[5]] || "hazard",
                 fixed: ["1", "7", "107", "110", "114"].indexOf(point[5]) !== -1 ? "fixed_camera" : "",
                 mobile: details.reportable ? "mobile_camera" : "",
                 trailer: "mobile_camera"})[details.group] || ""
    }

    function trafficReportMarker(event, point) {
        var kind = ({"Stau": "traffic_jam", "Baustelle": "roadworks",
                     "Sperrung": "closure", "Unfall": "accident"})[event.kind] || ""
        return [point[0], point[1], "TomTom", false, "", "", {label: event.kind, reportKind: kind}]
    }

    function reportLabel(kind) {
        var match = reportKinds.filter(function(item) { return item.id === kind })
        return match.length ? match[0].label : "Verkehrsmeldung"
    }

    function reportStatus(sighting, kind, marker, done) {
        var known = marker ? [marker[2]] : []
        if (sighting) {
            var trafficPoints = trafficSections.filter(function(event) { return event.path.length > 0 })
                .map(function(event) { return nav.trafficReportMarker(event, event.path[Math.floor(event.path.length / 2)]) })
            onlineCameraPoints.concat(trafficPoints).forEach(function(entry) {
                if (known.indexOf(entry[2]) !== -1 || nav.reportKind(entry) !== kind) return
                var location = nav.startForMap(entry[0], entry[1])
                var dx = (location.lon - sighting.lon) * Math.cos(sighting.lat * Math.PI / 180)
                var dy = location.lat - sighting.lat
                if (Math.sqrt(dx * dx + dy * dy) * 111320 <= 100) known.push(entry[2])
            })
        }
        var reading = ["Blitzer.de", "OSM", "TomTom"].map(function(provider) {
            return {provider: provider, state: known.indexOf(provider) !== -1 ? "present" : "read_only"}
        })
        if (!sighting || !kind || !lufopReady) {
            done(reading.concat(["OpenBlitzer", "Roadstr", "Lufop"].map(function(provider) {
                return {provider: provider, state: known.indexOf(provider) !== -1 ? "present" : "unknown"}
            })))
            return
        }
        lufop.call("navigation.camera_report_status", [sighting.lat, sighting.lon, kind, known], function(rows) {
            done(reading.concat(rows || []))
        })
    }

    function captureCamera(point) {
        if (!canContribute(point))
            return null
        var position = point ? startForMap(point[0], point[1]) : fix
        return {lat: position.lat, lon: position.lon, observed: Date.now(), kind: reportKind(point),
                police: !!point && point[5] === "police"}
    }

    function contribute(location, actions, done) {
        if (!location || !actions.length || !lufopReady) {
            done([{error: "Für die Meldung fehlen Position, Empfänger oder Verbindung zur App."}])
            return
        }
        lufop.call("navigation.camera_contribute", [location.lat, location.lon, actions], done)
    }

    function cameraDrafts(done) {
        python.call("navigation.camera_drafts", [], done)
    }

    function saveCameraDraft(draft, actions, done) {
        python.call("navigation.camera_draft_save", [draft, actions], done)
    }

    function deleteCameraDraft(id, done) {
        python.call("navigation.camera_draft_delete", [id], done)
    }

    function sendCameraDraft(id, done) {
        lufop.call("navigation.camera_draft_send", [id], done)
    }

    function clearRouteCameras(source) {
        source.generation++
        source.points = []
        source.lastCompletePoints = []
        source.lastCompleteAt = 0
        source.status = ""
        source.nextPoll = 0
    }

    function camerasNearRoute(points) {
        if (!route || !fix || !points || !points.length)
            return []
        var first = segment
        var last = pointAtProgress(routeProgress + 5000).index + 1
        var scale = metresPerUnit()
        return points.filter(function(point) {
            var match = nav.nearest(first, last, {x: point[0], y: point[1]})
            var offset = nav.route.offsets[match.index]
            var progress = offset + match.part * (nav.route.offsets[match.index + 1] - offset)
            return Math.sqrt(match.distance) * scale <= 60
                && progress >= nav.routeProgress && progress <= nav.routeProgress + 5000
        })
    }

    function refreshRouteCameras(source) {
        if (!carNavigation || (!freeDrive && (!guiding || !route || !matchedFix)) || !source.enabled || !lufopReady
                || source.busy || Date.now() < source.nextPoll)
            return
        var area = freeDrive
        var path
        if (area) {
            if (!fix || positionAccuracy < 0 || positionAccuracy > 65) return
            var size = 2000 / metresPerUnit()
            path = [[Math.max(0, fix.x-size), Math.max(0, fix.y-size)],
                    [Math.min(2147483647, fix.x+size), Math.min(2147483647, fix.y+size)]]
        } else {
            var end = pointAtProgress(routeProgress + 5000)
            path = [[matchedFix.x, matchedFix.y]]
                .concat(route.path.slice(segment + 1, end.index + 1), [[end.x, end.y]])
        }
        var routeAtRequest = route
        var generation = source.generation
        source.busy = true
        source.nextPoll = Date.now() + (source === roadstr ? 120000 : 60000)
        var args = source === blitzerDe ? [path, blitzerDeGroups, blitzerDeDisabledTypes, mapPath] : [path]
        lufop.call(source.method, args, function(result) {
            source.busy = false
            var current = generation === source.generation && routeAtRequest === nav.route && area === nav.freeDrive
            var points = current ? (area ? nav.camerasNearby(result && result.points, 2000) : nav.camerasNearRoute(result && result.points)) : []
            nav.recordProvider(source.provider, area ? "Freifahrt" : "Zielführung", result,
                               current && result && !result.error ? points.length : null)
            if (!current)
                return
            if (!result || result.error || result.incomplete) {
                var denied = result && (result.http_status === 403 || result.http_status === 401)
                if (denied) {
                    source.lastCompletePoints = []
                    source.lastCompleteAt = 0
                } else if (Date.now() - source.lastCompleteAt < 180000) {
                    var remembered = area ? nav.camerasNearby(source.lastCompletePoints, 2000) : nav.camerasNearRoute(source.lastCompletePoints)
                    var keys = Object.create(null)
                    function pointKey(point) {
                        return [point[5], point[4] || point.slice(0, 2)].join("/")
                    }
                    points.forEach(function(point) { keys[pointKey(point)] = true })
                    remembered.forEach(function(point) {
                        if (!keys[pointKey(point)]) points.push(point)
                    })
                }
                if (source === blitzerDe && !denied && (!result || result.http_status !== 429))
                    source.nextPoll = Date.now() + 20000
            } else {
                source.lastCompletePoints = points
                source.lastCompleteAt = Date.now()
            }
            source.points = points
            source.status = !result || result.error ? (result ? result.error : source.provider + ": Keine Antwort.")
                : source.provider + ": " + points.length + (area ? " Meldungen im Umkreis" : " Meldungen nahe der Route")
                    + (result.incomplete ? " (Abfrage unvollständig)" : "")
        })
    }

    function refreshLufop() {
        if (!carNavigation || (!guiding && !freeDrive) || !lufopEnabled || !lufopKeySet || !fix || !lufopReady
                || lufopBusy || Date.now() < nextLufop)
            return
        var area = freeDrive
        lufopBusy = true
        nextLufop = Date.now() + 300000
        lufopAccess("", function(access) {
            if (!nav.lufopEnabled || (area ? !nav.freeDrive : !nav.guiding) || !access || !access.allowed) {
                nav.lufopBusy = false
                if (nav.lufopEnabled && (area ? nav.freeDrive : nav.guiding)) {
                    nav.recordProvider("Lufop", area ? "Freifahrt" : "Zielführung", access, null,
                                       access && !access.error ? "denied" : "error")
                    nav.lufopPoints = []
                    nav.lufopStatus = access && access.error ? access.error : "Lufop: Deutschland ist nicht freigeschaltet."
                }
                return
            }
            nav.testLufop("", function(result) {
                nav.lufopBusy = false
                if (!nav.lufopEnabled || (area ? !nav.freeDrive : !nav.guiding))
                    return
                nav.lufopPoints = result && result.points ? (area ? nav.camerasNearby(result.points, 2000) : result.points) : []
                nav.lufopStatus = nav.lufopSummary(result)
            }, area ? "Freifahrt" : true)
        })
    }

    function distanceText(metres) {
        return metres >= 1000 ? (metres / 1000).toFixed(1).replace(".", ",") + " km"
                              : Math.max(10, Math.round(metres / 10) * 10) + " m"
    }

    function testVoice() {
        if (!ready || requestingVoice || playingVoice !== "") return
        requestingVoice = true
        voiceStatus = nav.tr("Piper-Stimme wird getestet …", "Testing Piper voice …")
        var sample = nav.tr("OsmSail Sprachtest. In einhundert Metern rechts abbiegen.",
                            "OsmSail voice test. In one hundred metres, turn right.")
        python.call("navigation.speak", [sample, preferredVoice, language], function(result) {
            nav.requestingVoice = false
            if (result === "playing") {
                nav.playingVoice = "test"
                nav.voiceStatus = ""
            } else {
                nav.voiceStatus = result === "busy"
                    ? nav.tr("Speech Note ist gerade beschäftigt.", "Speech Note is busy.")
                    : nav.tr("Keine Piper-Stimme für diese Sprache verfügbar. Prüfe Speech Note.",
                             "No Piper voice available for this language. Check Speech Note.")
            }
        })
    }

    function speak(kind, text, key) {
        if (requestingVoice || playingVoice !== "" || Date.now() < voiceRetryAfter || !ready)
            return
        requestingVoice = true
        var routeAtRequest = route
        var freeAtRequest = freeDrive
        python.call("navigation.speak", [text, preferredVoice, language], function(result) {
            nav.requestingVoice = false
            if (result === "playing") {
                if (kind === "camera" ? nav.cameraSpeechMuted : nav.maneuverMuted) {
                    nav.stopVoice()
                    return
                }
                if ((freeAtRequest ? !nav.freeDrive : !nav.guiding) || routeAtRequest !== nav.route) {
                    nav.stopVoice()
                    return
                }
                nav.playingVoice = kind
                nav.voiceStatus = ""
                if (kind === "camera") nav.warnedCameras[key] = Date.now()
                else nav.spokenManeuvers[key] = true
            } else {
                nav.voiceRetryAfter = Date.now() + (result === "busy" ? 1500 : 10000)
                if (result !== "busy") nav.voiceStatus = nav.tr("Sprachausgabe nicht verfügbar. Prüfe die Piper-Stimme in Speech Note.",
                                                            "Speech unavailable. Check the Piper voice in Speech Note.")
            }
        })
    }

    function stopVoice() {
        if (!ready)
            return
        playingVoice = ""
        python.call("navigation.speech_stop", [])
    }

    function scanCameras(scale) {
        if (cameraCenter) {
            var dx = cameraCenter.x - fix.x, dy = cameraCenter.y - fix.y
            if (Math.sqrt(dx * dx + dy * dy) * scale < 175)
                return
        }
        var token = ++cameraRequest
        cameraCenter = fix
        python.call("navigation.camera_nearby", [mapPath, fix.x, fix.y, 1400 / scale], function(result) {
            if (token === nav.cameraRequest) {
                nav.nearbyCameras = result || []
                nav.recordProvider("OSM", nav.freeDrive ? "Freifahrt" : "Zielführung", result ? {count: result.length, points: result, mobile: 0} : null,
                                   result ? nav.camerasNearRoute(result).length : null)
                if (nav.freeDrive) nav.warnFreeDrive()
                else if (nav.guiding) nav.refreshInstruction()
            }
        })
    }

    function warnCamera(covered, scale) {
        if (!carNavigation || cameraSpeechMuted)
            return
        if (osmCameras)
            scanCameras(scale)
        var points = onlineCameraPoints.concat(osmCameras ? nearbyCameras : [])
        var cameraRange = 500
        var otherRange = Math.max(220, Math.min(1000, speedKmh / 3.6 * 24))
        var range = Math.max(cameraRange, otherRange)
        var last = segment + 1
        while (last < route.offsets.length - 1 && route.offsets[last] < covered + range + 40)
            last++
        var best = null
        var bestDistance = range
        var label = "Blitzer"
        for (var i = 0; i < points.length; ++i) {
            var point = points[i]
            if (point[6] && point[6].opposite_direction)
                continue
            var group = point[6] ? point[6].group : ""
            var fixedDistance = i >= onlineCameraPoints.length || (point[2] === "Blitzer.de"
                                && point[5] !== "police" && ["fixed", "mobile", "trailer"].indexOf(group) >= 0)
            var warningDistance = fixedDistance ? cameraRange : otherRange
            var category = point[6] && point[6].hazard ? point[5] : ""
            var key = point[0] + ":" + point[1] + (category ? ":" + category : "")
            var alreadyWarned = false
            for (var warned in warnedCameras) {
                var coords = warned.split(":")
                if ((coords[2] || "") !== category)
                    continue
                var dx = coords[0] - point[0], dy = coords[1] - point[1]
                if (Math.sqrt(dx * dx + dy * dy) * scale < 35) {
                    alreadyWarned = true
                    break
                }
            }
            if (alreadyWarned)
                continue
            var match = nearest(segment, last, {x: point[0], y: point[1]})
            if (Math.sqrt(match.distance) * scale > 30)
                continue
            var start = route.offsets[match.index]
            var metres = start + match.part * (route.offsets[match.index + 1] - start) - covered
            if (metres >= 25 && metres <= warningDistance && metres <= bestDistance) {
                best = key
                label = point[6] ? point[6].label : point[5] === "police"
                      ? "Polizeikontrolle" : point[3] ? "Mobiler Blitzer" : "Blitzer"
                bestDistance = metres
            }
        }
        if (best !== null)
            speak("camera", tr(label + " in %1 Metern.", "Speed camera in %1 metres.").replace("%1", Math.round(bestDistance / 25) * 25), best)
    }

    function resetTraffic() {
        trafficRetry.stop()
        trafficRequest++
        checkingTraffic = false
        trafficStatus = ""
        detour = null
        trafficSections = []
    }

    function durationText(seconds) {
        var minutes = Math.max(1, Math.round(seconds / 60))
        return minutes >= 60 ? Math.floor(minutes / 60) + " h " + minutes % 60 + " min" : minutes + " min"
    }

    function checkTraffic() {
        var origin = guiding ? fix : previewOrigin
        if (!carNavigation || followingTrack || !trafficEnabled || !trafficKeySet || !route || !destination || !origin || offRoute || checkingTraffic || tunnelEstimate)
            return
        var navigationActive = guiding
        var token = ++trafficRequest
        var routeAtRequest = route
        var requestedAt = routeProgress
        var remaining = route.path.slice(guiding ? segment + 1 : 1)
        if (!remaining.length)
            return
        trafficRetry.stop()
        checkingTraffic = true
        python.call("navigation.check_traffic", [origin.lat, origin.lon, destination.lat, destination.lon, remaining],
                    function(result) {
            if (token !== nav.trafficRequest)
                return
            nav.checkingTraffic = false
            if (nav.route !== routeAtRequest || nav.guiding !== navigationActive || !nav.trafficEnabled)
                return
            if (!result || result.error) {
                nav.trafficStatus = result && result.error ? nav.translatedError(result.error) : "Live-Verkehr nicht erreichbar."
                nav.detour = null
                nav.trafficSections = []
                if (navigationActive && result && result.retryable)
                    trafficRetry.restart()
                return
            }
            nav.trafficStatus = (navigationActive ? "Noch " : "Fahrzeit ") + nav.durationText(result.duration)
            if (result.sections && result.sections.length) {
                var event = result.sections[0]
                var distance = event.distance - (navigationActive ? nav.routeProgress - requestedAt : 0)
                nav.trafficStatus += " · " + event.kind
                if (distance >= 25) nav.trafficStatus += " in " + nav.distanceText(distance)
            }
            if (result.delay >= 60)
                nav.trafficStatus += " · +" + Math.round(result.delay / 60) + " min"
            nav.trafficFrom = requestedAt
            nav.trafficSections = result.sections || []
            nav.detour = result.offer && Date.now() >= nav.dismissedUntil
                         && nav.nextRouteVia >= nav.routeViaPoints.length
                         && (!navigationActive || nav.routeProgress - requestedAt <= 400) ? result : null
        })
    }

    function chooseDetour() {
        if (!detour || !detour.offer || nextRouteVia < routeViaPoints.length)
            return
        stopVoice()
        routeViaPoints = []
        nextRouteVia = 0
        route = detour.offer
        segment = 0
        nextStep = 0
        outsideSamples = 0
        offRoute = false
        spokenManeuvers = ({})
        trafficStatus = ""
        if (!guiding)
            status = (route.distance / 1000).toFixed(1) + " km · " + durationText(route.duration)
        refreshInstruction()
        checkTraffic()
        routeUpdated()
    }

    function dismissDetour() {
        detour = null
        dismissedUntil = Date.now() + 10 * 60000
    }

    function project(lat, lon) {
        var radians = Math.max(-85.05112878, Math.min(85.05112878, lat)) * Math.PI / 180
        return [(lon + 180) * 2147483648 / 360,
                (1 - Math.log(Math.tan(Math.PI / 4 + radians / 2)) / Math.PI) * 1073741824]
    }

    property bool routePlannerActive: false
    readonly property bool canOpenRoutePlanner: !routePlannerActive && !planning && (!guiding || (!!destination && !followingTrack))
    signal plannerClosed(bool duringGuidance)
    signal plannerPointAdded()
    property bool pickPlannerStart: false
    property var plannerStart: null
    property var plannerTargets: []
    property string plannerMessage: ""
    property var routeViaPoints: []
    property int nextRouteVia: 0

    readonly property var planningMarkers: {
        var markers = []
        if (routePlannerActive && plannerStart)
            markers.push({lat: plannerStart.lat, lon: plannerStart.lon, marker: "S"})
        var targets = routePlannerActive ? plannerTargets : routeViaPoints.slice(nextRouteVia)
        for (var i = 0; i < targets.length; ++i)
            markers.push({lat: targets[i].lat, lon: targets[i].lon, marker: String(i + 1 + (routePlannerActive ? 0 : nextRouteVia))})
        return markers
    }

    function openRoutePlanner() {
        if (!canOpenRoutePlanner) return
        plannerStart = null
        plannerTargets = []
        pickPlannerStart = false
        plannerMessage = ""
        routePlannerActive = true
    }

    function addPlannerPoint(lat, lon, label) {
        if (!routePlannerActive || !isFinite(lat) || !isFinite(lon) || Math.abs(lat) > 85.05113 || Math.abs(lon) > 180)
            return
        plannerMessage = ""
        if (pickPlannerStart) {
            plannerStart = {lat: lat, lon: lon, label: label || ""}
            pickPlannerStart = false
            plannerPointAdded()
            return
        }
        var remaining = guiding ? 1 + routeViaPoints.length - nextRouteVia : 0
        if (plannerTargets.length + remaining >= 49) {
            plannerMessage = nav.tr("Die Route kann höchstens 50 Punkte einschließlich Start und Ziel enthalten.", "A route can contain up to 50 points including the start and destination.")
            return
        }
        var previous = plannerTargets.length ? plannerTargets[plannerTargets.length - 1] : plannerStart
        if (previous && Math.abs(previous.lat - lat) + Math.abs(previous.lon - lon) < 0.00001)
            return
        plannerTargets = plannerTargets.concat([{lat: lat, lon: lon, label: label || ""}])
        plannerPointAdded()
    }

    function cancelRoutePlanner() {
        routePlannerActive = false
        pickPlannerStart = false
        plannerClosed(guiding)
    }

    function calculatePlannerRoute() {
        if (!routePlannerActive || !plannerTargets.length || planning)
            return
        if (guiding) {
            if (!fix || tunnelEstimate) {
                plannerMessage = nav.tr("Warte auf GPS für die Routenberechnung.", "Waiting for GPS to calculate the route.")
                return
            }
            var newVias = plannerTargets.concat(routeViaPoints.slice(nextRouteVia))
            routePlannerActive = false
            plannerClosed(true)
            requestRoute(fix, true, newVias)
            return
        }
        var start = plannerStart || fix
        if (!start) {
            plannerMessage = "GPS fehlt. Setze den Start auf der Karte."
            pickPlannerStart = true
            return
        }
        var target = plannerTargets[plannerTargets.length - 1]
        var vias = plannerTargets.slice(0, -1)
        routePlannerActive = false
        pickPlannerStart = false
        plannerClosed(false)
        selectDestination({lat: target.lat, lon: target.lon, label: target.label || nav.tr("Ziel auf der Karte", "Destination on the map")}, start, false, vias)
    }

    function retryPlannedRoute(start) {
        var origin = previewOrigin || start || fix
        if (origin)
            requestRoute(origin)
        else
            awaitingFix = true
    }

    function startForMap(x, y) {
        var value = Math.PI * (1 - y / 1073741824)
        return {lat: (2 * Math.atan(Math.exp(value)) - Math.PI / 2) * 180 / Math.PI,
                lon: x * 360 / 2147483648 - 180}
    }

    function selectDestination(target, start, previewOnly, via) {
        requestToken++
        destination = target
        route = null
        previewOrigin = start || null
        routeViaPoints = via || []
        nextRouteVia = 0
        guiding = false
        awaitingFix = false
        instruction = ""
        offRoute = false
        segment = 0
        nextStep = 0
        outsideSamples = 0
        planning = false
        if (previewOnly) {
            status = target.label
            return
        }
        if (!start) {
            if (!fix) {
                planning = false
                awaitingFix = true
                status = ""
                return
            }
            start = fix
        }
        requestRoute(start)
    }

    function routeSummary(result) {
        var summary = (result.distance / 1000).toFixed(1) + " km · "
                      + Math.max(1, Math.round(result.duration / 60)) + " min"
        if (result.source === "offline")
            return summary + " · Offline"
        if (result.provider)
            summary += " · " + ({valhalla: "Valhalla", graphhopper: "GraphHopper Cloud", openrouteservice: "OpenRouteService", osrm: "FOSSGIS (OSRM)"}[result.provider] || result.provider)
        if (result.routing_check === "motorway_exit")
            return summary + " · Offline-Alternative bleibt auf " + result.routing_reference
        if (result.routing_check === "completed")
            return summary + " · Lokal verglichen"
        if (result.routing_check === "unavailable")
            return summary + " · Offline-Vergleich nicht verfügbar"
        return summary
    }

    function chooseOfflineRoute() {
        if (guiding || planning || !route || !route.offline_alternative)
            return
        route = route.offline_alternative
        status = routeSummary(route)
        routeUpdated()
    }

    function requestRoute(start, rerouting, newVias) {
        if (!destination || planning || (rerouting && followingTrack))
            return
        if (!ready) {
            awaitingFix = true
            return
        }
        var token = ++requestToken
        planning = true
        awaitingFix = false
        previewOrigin = start
        status = rerouting ? nav.tr("Route wird neu berechnet …", "Recalculating route …")
               : (travelMode === "bike" ? nav.tr("Fahrradroute", "Cycling route") : travelMode === "foot" ? nav.tr("Fußroute", "Walking route") : nav.tr("Autoroute", "Driving route"))
                 + nav.tr(" wird berechnet …", " is being calculated …")
        if (rerouting) {
            instruction = status
            stopVoice()
        }
        var motorwayReroute = rerouting && carNavigation && roadType === "motorway"
                              && headingKnown && speedKmh >= 40 && positionAccuracy > 0 && positionAccuracy <= 40
        var vias = newVias || (rerouting ? routeViaPoints.slice(nextRouteVia) : routeViaPoints)
        var args = [start.lat, start.lon, destination.lat, destination.lon, travelMode,
                    motorwayReroute ? (heading % 360 + 360) % 360 : null,
                    motorwayReroute ? positionAccuracy * 1.5 : null, vias, mapPath, routingProvider, language]
        python.call("navigation.plan_checked", args, function(result) {
            if (token !== requestToken)
                return
            planning = false
            if (!result || result.error) {
                status = result && result.error ? nav.translatedError(result.error) : nav.tr("Routenberechnung fehlgeschlagen.", "Could not calculate the route.")
                if (newVias) {
                    instruction = nav.tr("Zwischenziele konnten nicht eingefügt werden", "Could not insert waypoints")
                } else if (rerouting) {
                    instruction = status
                    rerouteAfter = Date.now() + 20000
                }
                return
            }
            if (rerouting) {
                segment = 0
                nextStep = 0
                outsideSamples = 0
                offRoute = false
                routeProgress = 0
                rerouteAfter = Date.now() + 12000
                spokenManeuvers = ({})
            }
            previewOrigin = start
            routeViaPoints = vias
            nextRouteVia = 0
            route = result
            if (rerouting)
                refreshInstruction()
            checkTraffic()
            status = routeSummary(result)
            routeUpdated()
        })
    }

    function startGuidance() {
        if (!route || guiding)
            return
        if (!fix) {
            status = locationStatus
            return
        }
        rerouteAfter = 0
        acceptedScale = scaleForSpeed()
        resetTraffic()
        guiding = true
        warnedCameras = ({})
        spokenManeuvers = ({})
        dismissedUntil = 0
        nextRouteVia = 0
        segment = 0
        nextStep = 0
        outsideSamples = 0
        status = ""
        routeProgress = 0
        refreshInstruction()
        checkTraffic()
        gpsMoved()
    }

    function stopGuidance() {
        requestToken++
        guiding = false
        planning = false
        awaitingFix = false
        if (!followingTrack) {
            destination = null
            route = null
            routeViaPoints = []
            nextRouteVia = 0
        }
        status = followingTrack ? route.name : ""
        instruction = ""
        offRoute = false
    }

    function scaleForSpeed() {
        if (travelMode === "foot")
            return 20
        if (travelMode === "bike")
            return Math.max(20, Math.min(60, 20 + (speedKmh - 8) * 0.9))
        var speed = Math.max(20, speedKmh)
        if (speed <= 60)
            return 20 + (speed - 20) * 0.5
        return Math.min(110, 40 + (speed - 60) * 0.85)
    }

    function updateHeading(direction, directionValid) {
        if (!headingOrigin) {
            headingOrigin = fix
            return
        }
        var dx = fix.x - headingOrigin.x, dy = fix.y - headingOrigin.y
        var distance = Math.sqrt(dx * dx + dy * dy) * metresPerUnit()
        var course = direction
        if (!directionValid || speedKmh < 7) {
            if (distance < Math.max(10, Math.min(25, positionAccuracy)) || (speedKmh >= 0 && speedKmh < 3))
                return
            course = (Math.atan2(dx, -dy) * 180 / Math.PI + 360) % 360
        }
        headingOrigin = fix
        headingKnown = true
        // Pick the shortest rotation across North.
        heading += ((course - heading) % 360 + 540) % 360 - 180
    }

    function metresPerUnit() {
        return 40075016.69 * Math.cos(fix.lat * Math.PI / 180) / 2147483648
    }

    function updateSpeed() {
        if (speedKmh < 0)
            return
        var target = scaleForSpeed()
        if (Math.abs(target - acceptedScale) >= 0.7)
            acceptedScale += (target - acceptedScale) * 0.5
    }

    function nearest(first, last, position) {
        var points = route.path
        var point = position || fix
        var best = {distance: Infinity, index: segment, part: 0}
        for (var i = first; i < last; i++) {
            var a = points[i], b = points[i + 1]
            var dx = b[0] - a[0], dy = b[1] - a[1]
            var length = dx * dx + dy * dy
            var t = length ? ((point.x - a[0]) * dx + (point.y - a[1]) * dy) / length : 0
            t = Math.max(0, Math.min(1, t))
            var vx = a[0] + t * dx - point.x, vy = a[1] + t * dy - point.y
            var distance = vx * vx + vy * vy
            if (distance < best.distance)
                best = {distance: distance, index: i, part: t}
        }
        return best
    }

    function refreshInstruction(newFix) {
        if (!guiding || !route || !fix || tunnelEstimate)
            return
        var last = route.path.length - 1
        var scale = metresPerUnit()
        var threshold = Math.max(carNavigation ? 40 : 25, positionAccuracy * 1.6)
        var legEnd = last
        var viaOffsets = route.via_offsets || []
        if (nextRouteVia < viaOffsets.length)
            legEnd = Math.min(last, pointAtProgress(viaOffsets[nextRouteVia] + 20).index + 1)
        var matched = nearest(Math.max(0, segment - 35), Math.min(legEnd, segment + 160))
        var distance = Math.sqrt(matched.distance) * scale
        if (distance > threshold && !outsideSamples && !offRoute && routeProgress === 0) {
            matched = nearest(0, legEnd)
            distance = Math.sqrt(matched.distance) * scale
        }
        if (distance > threshold) {
            if (newFix && positionAccuracy <= 45)
                outsideSamples++
            if (offRoute || outsideSamples >= 3 || Date.now() - lastMatchAt > 4500) {
                matchedFix = null
                matchedSegment = null
            }
            if (outsideSamples >= 3) {
                if (!offRoute)
                    resetTraffic()
                offRoute = true
                activeManeuver = null
                maneuverDistance = -1
                if (followingTrack)
                    instruction = nav.tr("GPX-Track verlassen · Zur Strecke zurückkehren", "Off the GPX track · Return to the track")
                else if (!planning && Date.now() >= rerouteAfter)
                    requestRoute(fix, true)
            }
            return
        }
        var backOnRoute = offRoute
        outsideSamples = 0
        offRoute = false
        segment = matched.index
        var a = route.path[segment], b = route.path[segment + 1]
        matchedSegment = [a, b]
        var snapped = distance <= 25 ? {x: a[0] + (b[0] - a[0]) * matched.part,
                                       y: a[1] + (b[1] - a[1]) * matched.part} : null
        var offsets = route.offsets
        var covered = offsets[segment] + matched.part * (offsets[segment + 1] - offsets[segment])
        if (!matchedFix || !snapped)
            matchedFix = null
        routeProgress = covered
        matchedFix = snapped
        if (snapped)
            lastMatchAt = Date.now()
        while (nextRouteVia < viaOffsets.length && covered + 12 >= viaOffsets[nextRouteVia])
            nextRouteVia++
        if (backOnRoute)
            checkTraffic()
        if (detour && covered - trafficFrom > 400)
            detour = null
        while (nextStep < route.steps.length - 1 && offsets[route.steps[nextStep].index] < covered - 12)
            nextStep++
        var step = route.steps[nextStep]
        var remaining = Math.max(0, offsets[step.index] - covered)
        if (step.arrival && remaining < (carNavigation ? 25 : 12)) {
            guiding = false
            instruction = ""
            status = followingTrack ? nav.tr("Ende des GPX-Tracks erreicht", "End of GPX track reached") : nav.tr("Ziel erreicht", "Destination reached")
        } else {
            activeManeuver = step
            maneuverDistance = remaining
            var arrivalLabel = followingTrack ? nav.tr("Track-Ende", "End of track") : nav.tr("Ziel", "Destination")
            instruction = distanceText(remaining) + " · " + (step.arrival ? arrivalLabel : step.text)
            var announceWithin = carNavigation ? Math.max(170, Math.min(850, speedKmh / 3.6 * 20))
                              : travelMode === "bike" ? Math.max(45, Math.min(170, speedKmh / 3.6 * 16)) : 35
            warnCamera(covered, scale)
            if (!maneuverMuted && remaining > 12 && remaining <= announceWithin && !spokenManeuvers[nextStep]) {
                var message = step.arrival ? (followingTrack ? nav.tr("Sie erreichen das Track-Ende.", "You are approaching the end of the track.") : nav.tr("Sie erreichen Ihr Ziel.", "You are approaching your destination."))
                    : nav.tr("In %1 Metern ", "In %1 metres ").replace("%1", Math.max(20, Math.round(remaining / 20) * 20)) + step.text + "."
                speak("maneuver", message, nextStep)
            }
        }
    }

    Python {
        id: recorder
        Component.onCompleted: {
            addImportPath(Qt.resolvedUrl("../python"))
            importModule("track_recording", function() {
                nav.trackRecorderReady = true
                call("track_recording.status", [], function(result) { nav.applyTrackStatus(result) })
            })
        }
        onError: {
            nav.trackCommandBusy = false
            nav.trackSampleBusy = false
            nav.trackMessage = "GPX-Aufzeichnung zurzeit nicht verfügbar."
        }
    }

    Python {
        id: python
        Component.onCompleted: {
            addImportPath(Qt.resolvedUrl("../python"))
            importModule("navigation", function() {
                nav.ready = true
                call("navigation.settings", [], function(settings) { if (settings) nav.applySettings(settings) })
            })
        }
        onError: {
            nav.planning = false
            nav.status = nav.tr("Routenmodul konnte nicht gestartet werden.", "Could not start the routing module.")
        }
    }

    property bool roadReaderReady: false
    Python {
        id: roadReader
        Component.onCompleted: {
            addImportPath(Qt.resolvedUrl("../python"))
            importModule("road_info", function() {
                nav.roadReaderReady = true
                nav.readRoad()
            })
        }
        onError: nav.readingRoad = false
    }
    Python {
        id: lufop
        Component.onCompleted: {
            addImportPath(Qt.resolvedUrl("../python"))
            importModule("navigation", function() { nav.lufopReady = true })
        }
        onError: {
            nav.lufopBusy = false
            blitzerDe.busy = false
            openBlitzer.busy = false
            roadstr.busy = false
        }
    }

    Timer {
        interval: 800
        repeat: true
        running: nav.playingVoice !== ""
        onTriggered: python.call("navigation.speech_poll", [], function(active) {
            if (!active) nav.playingVoice = ""
        })
    }

    Timer {
        id: trafficRetry
        interval: 25000
        onTriggered: nav.checkTraffic()
    }

    Timer {
        interval: 180000
        repeat: true
        running: nav.guiding && nav.trafficEnabled && nav.trafficKeySet
        onTriggered: nav.checkTraffic()
    }

    LocationConfiguration { id: locationSettings }

    PositionSource {
        id: receiver
        active: nav.enabledGps && nav.locationEnabled
        preferredPositioningMethods: PositionSource.AllPositioningMethods
        updateInterval: 1000
        onPositionChanged: {
            var fixPosition = position.coordinate
            if (!position.latitudeValid || !position.longitudeValid || !fixPosition.isValid)
                return
            nav.positionAccuracy = position.horizontalAccuracyValid ? Math.round(position.horizontalAccuracy) : -1
            if (position.horizontalAccuracyValid && position.horizontalAccuracy > 100)
                return
            if (nav.tunnelMode && (!position.horizontalAccuracyValid || position.horizontalAccuracy > 45))
                return
            nav.recordTrackFix(position, fixPosition)
            if (nav.tunnelEstimate)
                nav.roadFix = null
            nav.clearTunnelEstimate()
            nav.lastGoodFixAt = Date.now()
            nav.acquisitionSlow = false
            var point = nav.project(fixPosition.latitude, fixPosition.longitude)
            nav.fix = {lat: fixPosition.latitude, lon: fixPosition.longitude, x: point[0], y: point[1]}
            staleFix.restart()
            if (position.speedValid && position.speed >= 0) {
                nav.speedKmh = position.speed * 3.6
                nav.lastTunnelSpeed = nav.speedKmh
                nav.lastSpeedAt = nav.lastGoodFixAt
                staleSpeed.restart()
                nav.updateSpeed()
            }
            if (nav.awaitingFix)
                nav.retryPlannedRoute()
            nav.updateHeading(position.direction, position.directionValid && isFinite(position.direction))
            nav.refreshInstruction(true)
            nav.readRoad()
            nav.refreshLufop()
            nav.refreshRouteCameras(blitzerDe)
            nav.refreshRouteCameras(openBlitzer)
            nav.refreshRouteCameras(roadstr)
            nav.warnFreeDrive()
            nav.gpsMoved()
        }
    }

    Timer {
        interval: 30000
        running: receiver.active && !nav.fix && !nav.acquisitionSlow
        onTriggered: nav.acquisitionSlow = true
    }

    Timer {
        id: staleSpeed
        interval: 6000
        onTriggered: nav.speedKmh = -1
    }

    Timer {
        id: staleFix
        interval: 20000
        onTriggered: {
            if (nav.tunnelEstimate) restart()
            else nav.expireGps()
        }
    }
}
