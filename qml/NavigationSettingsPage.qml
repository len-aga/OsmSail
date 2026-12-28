import QtQuick 2.0
import Sailfish.Silica 1.0
import io.thp.pyotherside 1.5

Page {
    id: page
    property var navigation

    Component {
        id: diagnosticsPage
        DiagnosticsPage { navigation: page.navigation }
    }

    onStatusChanged: if (status === PageStatus.Active) {
        navigation.refreshVoices()
        voiceRetry.restart()
    }

    Timer {
        id: voiceRetry
        interval: 1800
        onTriggered: if (page.status === PageStatus.Active && page.navigation.voices.length === 1)
            page.navigation.refreshVoices()
    }
    property bool show3dBuildings: false
    property bool terrainContours: false
    property bool terrainHillshade: false
    property int tiltAngle: 45
    property bool terrainReady: false
    property string terrainStatus: ""
    property bool saving: false
    signal terrainChanged(bool contours, bool hillshade, int angle, bool buildings)
    signal terrainDownloadRequested
    signal downloadRequested
    signal mapLibraryRequested
    Component {
        id: elevationCredits

        Page {
            allowedOrientations: page.allowedOrientations

            SilicaFlickable {
                anchors.fill: parent
                contentHeight: credits.height
                VerticalScrollDecorator {}

                Column {
                    id: credits
                    width: parent.width
                    spacing: Theme.paddingMedium

                    PageHeader {
                        title: page.navigation.tr("Höhendaten und Lizenzen", "Elevation data and licences")
                    }
                    Label {
                        x: Theme.horizontalPageMargin
                        width: parent.width - 2 * x
                        wrapMode: Text.Wrap
                        text: page.navigation.tr(
                            "OsmSail lädt Mapzen-Skadi-Kacheln aus dem AWS Open Data Registry. Höhenlinien und Geländeschummerung werden offline aus den gespeicherten Kacheln berechnet.",
                            "OsmSail downloads Mapzen Skadi tiles from the AWS Open Data Registry. Contours and hillshade are calculated offline from the saved tiles.")
                    }
                    Button {
                        anchors.horizontalCenter: parent.horizontalCenter
                        text: "AWS Open Data Registry"
                        onClicked: Qt.openUrlExternally("https://registry.opendata.aws/terrain-tiles/")
                    }
                    Button {
                        anchors.horizontalCenter: parent.horizontalCenter
                        text: page.navigation.tr("Lizenzen und Quellen bei Mapzen", "Mapzen licences and attribution")
                        onClicked: Qt.openUrlExternally("https://github.com/tilezen/joerd/blob/master/docs/attribution.md")
                    }
                    SectionHeader { text: page.navigation.tr("Datenquellen", "Data sources") }
                    Repeater {
                        model: [
                            page.navigation.tr("Europa · Copernicus EU-DEM mit Förderung der Europäischen Union",
                                               "Europe · Copernicus EU-DEM funded by the European Union"),
                            "US Geological Survey · 3DEP, GMTED2010, SRTM",
                            "NOAA · ETOPO1",
                            "ArcticDEM · DigitalGlobe imagery, NSF awards 1043681, 1559691, 1542736",
                            "Australia · © Commonwealth of Australia (Geoscience Australia) 2017",
                            "Austria · © offene Daten Österreichs – Digitales Geländemodell (DGM) Österreich",
                            "Canada · Open Government Licence – Canada",
                            "Mexico · INEGI, Continental relief, 2016",
                            "New Zealand · Copyright 2011 Crown copyright (c) Land Information New Zealand and the New Zealand Government",
                            "Norway · © Kartverket",
                            "United Kingdom · © Environment Agency copyright and/or database right 2015"
                        ]
                        Label {
                            x: Theme.horizontalPageMargin
                            width: parent.width - 2 * x
                            wrapMode: Text.Wrap
                            font.pixelSize: Theme.fontSizeSmall
                            text: modelData
                        }
                    }
                }
            }
        }
    }

    Component {
        id: cameraNotice
        Dialog {
            allowedOrientations: page.allowedOrientations
            onAccepted: {
                if (deactivate) page.navigation.disableCameraFeature()
                else page.navigation.setMapPoiVisible("camera", true)
            }
            id: warningDialog
            property bool deactivate: false
            canAccept: true

            SilicaFlickable {
                anchors.fill: parent
                contentHeight: notice.height + Theme.paddingLarge
                VerticalScrollDecorator {}
                Column {
                    id: notice
                    width: parent.width
                    spacing: Theme.paddingMedium

                    DialogHeader {
                        title: page.navigation.tr("Blitzer-POIs", "Speed camera POIs")
                        acceptText: warningDialog.deactivate ? page.navigation.tr("Deaktivieren", "Disable")
                                               : page.navigation.tr("Aktivieren", "Enable")
                        cancelText: page.navigation.tr("Abbrechen", "Cancel")
                    }
                    Label {
                        x: Theme.horizontalPageMargin
                        width: parent.width - 2 * x
                        wrapMode: Text.Wrap
                        text: page.navigation.tr(
                            "Die Nutzung von Blitzerwarnfunktionen beim Fahren ist in manchen Ländern verboten. In Deutschland dürfen Fahrzeugführende solche Funktionen nach § 23 Abs. 1c StVO nicht verwenden. Beachte die Vorschriften an deinem Aufenthaltsort.",
                            "Some countries prohibit drivers from using speed camera alerts. In Germany, drivers may not use these functions under section 23(1c) of the road traffic regulations. Check the rules where you are.")
                    }
                    Label {
                        x: Theme.horizontalPageMargin
                        width: parent.width - 2 * x
                        wrapMode: Text.Wrap
                        color: Theme.secondaryColor
                        text: page.navigation.tr(
                            "Mit „Deaktivieren“ verschwinden die Blitzer-POIs, ihre Schalter und ihre Ansagen aus OsmSail. Über die App-Einstellungen lassen sie sich danach nicht wieder aktivieren.",
                            "Disabling removes speed camera POIs, controls and alerts from OsmSail. You cannot re-enable them in the app settings.")
                    }
                    Button {
                        anchors.horizontalCenter: parent.horizontalCenter
                        visible: !warningDialog.deactivate
                        text: page.navigation.tr("Deaktivieren …", "Disable …")
                        onClicked: warningDialog.deactivate = true
                    }
                    Button {
                        anchors.horizontalCenter: parent.horizontalCenter
                        text: page.navigation.tr("§ 23 StVO öffnen", "Open German traffic regulations")
                        onClicked: Qt.openUrlExternally("https://www.gesetze-im-internet.de/stvo_2013/__23.html")
                    }
                }
            }
        }
    }

    Component {
        id: mapPoiSettings
        Page {
            allowedOrientations: page.allowedOrientations
            SilicaFlickable {
                anchors.fill: parent
                contentHeight: poiSettings.height + Theme.paddingLarge
                VerticalScrollDecorator {}
                Column {
                    id: poiSettings
                    width: parent.width
                    PageHeader { title: page.navigation.tr("Karten-Pins und POIs", "Map pins and points of interest") }
                    Label {
                        x: Theme.horizontalPageMargin
                        width: parent.width - 2 * x
                        wrapMode: Text.Wrap
                        font.pixelSize: Theme.fontSizeSmall
                        color: Theme.secondaryColor
                        text: page.navigation.tr("Ansagen stellst du separat ein.", "Voice alerts are configured separately.")
                    }
                    SectionHeader { text: page.navigation.tr("Kartenpunkte", "Points of interest") }
                    Button {
                        anchors.horizontalCenter: parent.horizontalCenter
                        text: page.navigation.tr("POIs auf der Karte", "POIs on the map")
                        onClicked: pageStack.push(Qt.resolvedUrl("PoiSelectionPage.qml"),
                                                 {navigation: page.navigation, buildMode: false})
                    }
                    TextSwitch {
                        visible: !page.navigation.cameraFeatureDisabled
                        text: page.navigation.tr("OSM-Blitzer", "OSM speed cameras")
                        checked: page.navigation.mapPoiVisible("camera")
                        onClicked: {
                            if (checked) {
                                checked = Qt.binding(function() { return page.navigation.mapPoiVisible("camera") })
                                pageStack.push(cameraNotice)
                            } else {
                                page.navigation.setMapPoiVisible("camera", false)
                            }
                        }
                    }
                    Label {
                        visible: !page.navigation.cameraFeatureDisabled
                        x: Theme.horizontalPageMargin
                        width: parent.width - 2 * x
                        color: Theme.highlightColor
                        wrapMode: Text.Wrap
                        text: page.navigation.tr("Blitzerwarnungen sind beim Fahren in manchen Ländern verboten.",
                                                 "Some countries prohibit drivers from using speed camera alerts.")
                    }
                    Button {
                        visible: !page.navigation.cameraFeatureDisabled
                        anchors.horizontalCenter: parent.horizontalCenter
                        text: page.navigation.tr("Weiterlesen", "Read more")
                        onClicked: pageStack.push(cameraNotice)
                    }
                }
            }
        }
    }

    function saveTerrain(contours, hillshade, angle, buildings) {
        terrainChanged(contours, hillshade, angle, buildings)
        terrainPython.call("terrain.save", [contours, hillshade, angle, buildings], function(result) {
            if (result && result.error)
                page.terrainStatus = page.navigation.translatedError(result.error)
        })
    }
    Python {
        id: terrainPython
        Component.onCompleted: {
            addImportPath(Qt.resolvedUrl("../python"))
            importModule("terrain", function() { page.terrainReady = true })
        }
        onError: {
            page.terrainStatus = page.navigation.tr("Geländedaten konnten nicht geladen werden.", "Could not load terrain data.")
        }
    }


    property string openSection: ""
    property string saveError: ""
    function toggleSection(key, section) {
        openSection = openSection === key ? "" : key
        reveal.targetSection = openSection ? section : null
        reveal.restart()
    }
    Timer {
        id: reveal
        property Item targetSection
        interval: 30
        onTriggered: {
            if (targetSection)
                settingsList.contentY = Math.min(targetSection.y, Math.max(0, settingsList.contentHeight - settingsList.height))
            settingsList.returnToBounds()
        }
    }

    SilicaFlickable {
        id: settingsList
        anchors { top: parent.top; bottom: footer.top; left: parent.left; right: parent.right }
        clip: true
        contentHeight: form.height + Theme.paddingLarge
        Column {
            id: form
            width: settingsList.width
            PageHeader { title: page.navigation.tr("Einstellungen", "Settings") }
            ComboBox {
                label: page.navigation.tr("Sprache", "Language")
                currentIndex: ["de", "en", "fr", "it", "es", "fi", "sv", "nl", "cs"].indexOf(page.navigation.language)
                menu: ContextMenu {
                    MenuItem { text: "Deutsch"; onClicked: page.navigation.language = "de" }
                    MenuItem { text: "English"; onClicked: page.navigation.language = "en" }
                    MenuItem { text: "Français"; onClicked: page.navigation.language = "fr" }
                    MenuItem { text: "Italiano"; onClicked: page.navigation.language = "it" }
                    MenuItem { text: "Español"; onClicked: page.navigation.language = "es" }
                    MenuItem { text: "Suomi"; onClicked: page.navigation.language = "fi" }
                    MenuItem { text: "Svenska"; onClicked: page.navigation.language = "sv" }
                    MenuItem { text: "Nederlands"; onClicked: page.navigation.language = "nl" }
                    MenuItem { text: "Čeština"; onClicked: page.navigation.language = "cs" }
                }
            }
            SettingsSection {
                id: mapsSection
                title: page.navigation.tr("Karten", "Maps")
                summary: page.navigation.tr("Installierte Karten", "Installed maps") + " · " + page.navigation.tr("Kartenpunkte", "Points of interest")
                expanded: page.openSection === "maps"
                onToggled: page.toggleSection("maps", mapsSection)
                Row {
                    anchors.horizontalCenter: parent.horizontalCenter
                    width: parent.width - 2 * Theme.horizontalPageMargin
                    spacing: Theme.paddingSmall
                    Button {
                        width: parent.width
                        text: page.navigation.tr("Karten herunterladen", "Download maps")
                        onClicked: page.downloadRequested()
                    }
                }
                Button {
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: page.navigation.tr("Installierte Karten", "Installed maps")
                    onClicked: page.mapLibraryRequested()
                }
                Button {
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: page.navigation.tr("Karten-Pins und POIs", "Map pins and points of interest")
                    onClicked: pageStack.push(mapPoiSettings)
                }
            }
            SettingsSection {
                id: navigationSection
                title: page.navigation.tr("Navigation", "Navigation")
                summary: page.navigation.tr("Verkehrsmittel", "Travel mode") + " · " + page.navigation.tr("Standard-Routenplaner", "Default routing service")
                expanded: page.openSection === "navigation"
                onToggled: page.toggleSection("navigation", navigationSection)
                ComboBox {
                    label: page.navigation.tr("Verkehrsmittel", "Travel mode")
                    description: page.navigation.guiding ? page.navigation.tr("Die Auswahl ist nach dem Stopp der Navigation verfügbar.", "Available after stopping navigation.")
                        : page.navigation.tr("Neue Routen werden für dieses Verkehrsmittel berechnet.", "New routes use this travel mode.")
                    enabled: !page.navigation.guiding
                    currentIndex: ["car", "bike", "foot"].indexOf(page.navigation.travelMode)
                    menu: ContextMenu {
                        MenuItem {
                            text: page.navigation.tr("Auto", "Car")
                            onClicked: page.navigation.chooseTravelMode("car")
                        }
                        MenuItem {
                            text: page.navigation.tr("Fahrrad", "Bicycle")
                            onClicked: page.navigation.chooseTravelMode("bike")
                        }
                        MenuItem {
                            text: page.navigation.tr("Zu Fuß", "Walking")
                            onClicked: page.navigation.chooseTravelMode("foot")
                        }
                    }
                }
                ComboBox {
                    label: page.navigation.tr("Standard-Routenplaner", "Default routing service")
                    description: page.navigation.routingProvider === "offline"
                        ? page.navigation.tr("Berechnet die Route mit den installierten Offline-Karten.", "Calculate routes using installed offline maps.")
                        : page.navigation.tr("Online berechnen und mit der Offline-Route vergleichen.", "Calculate online and compare with the offline route.")
                    enabled: !page.navigation.guiding && !page.navigation.planning
                    currentIndex: ["osrm", "valhalla", "offline", "graphhopper", "openrouteservice"].indexOf(page.navigation.routingProvider)
                    menu: ContextMenu {
                        MenuItem {
                            text: "FOSSGIS (OSRM)"
                            onClicked: page.navigation.chooseRoutingProvider("osrm")
                        }
                        MenuItem {
                            text: page.navigation.tr("Valhalla (online)", "Valhalla (online)")
                            onClicked: page.navigation.chooseRoutingProvider("valhalla")
                        }
                        MenuItem {
                            text: "Offline · PMTiles (Beta)"
                            onClicked: page.navigation.chooseRoutingProvider("offline")
                        }
                        MenuItem {
                            text: "GraphHopper Cloud"
                            onClicked: page.navigation.chooseRoutingProvider("graphhopper")
                        }
                        MenuItem {
                            text: "OpenRouteService"
                            onClicked: page.navigation.chooseRoutingProvider("openrouteservice")
                        }
                    }
                }
                TextSwitch {
                    id: visual
                    text: page.navigation.tr("Abbiege- und Spurhinweise anzeigen", "Show turn and lane guidance")
                    checked: page.navigation.showManeuvers
                }
                TextSwitch {
                    id: showKeys
                    text: page.navigation.tr("API-Schlüssel", "API key") + " · GraphHopper / OpenRouteService"
                    checked: false
                }
                Repeater {
                    model: [
                        {id: "graphhopper", title: "GraphHopper Cloud", stored: page.navigation.graphhopperKeySet},
                        {id: "openrouteservice", title: "OpenRouteService", stored: page.navigation.openrouteserviceKeySet}
                    ]
                    delegate: Column {
                        visible: showKeys.checked
                        width: parent.width
                        property string feedback: ""
                        SectionHeader {
                            text: modelData.title
                        }
                        TextField {
                            id: routingKey
                            width: parent.width
                            label: page.navigation.tr("API-Schlüssel", "API key")
                            placeholderText: modelData.stored ? page.navigation.tr("Schlüssel hinterlegt", "Key saved") : page.navigation.tr("API-Schlüssel eingeben", "Enter API key")
                            echoMode: TextInput.Password
                            inputMethodHints: Qt.ImhSensitiveData | Qt.ImhNoPredictiveText
                        }
                        Button {
                            anchors.horizontalCenter: parent.horizontalCenter
                            text: page.navigation.tr("Schlüssel speichern", "Save key")
                            enabled: routingKey.text.trim().length > 0
                            onClicked: page.navigation.saveExtra(modelData.id + "_key", routingKey.text, function(result) {
                                if (result && !result.error) {
                                    routingKey.text = ""
                                    feedback = page.navigation.tr("Schlüssel gespeichert.", "Key saved.")
                                } else {
                                    feedback = result && result.error ? page.navigation.translatedError(result.error) : page.navigation.tr("Speichern fehlgeschlagen.", "Could not save settings.")
                                }
                            })
                        }
                        Label {
                            visible: feedback !== ""
                            x: Theme.horizontalPageMargin
                            text: feedback
                            font.pixelSize: Theme.fontSizeSmall
                        }
                    }
                }
            }
            SettingsSection {
                id: displaySection
                title: page.navigation.tr("Kartenansicht", "Map display")
                summary: page.navigation.tr("Karte in Fahrtrichtung ausrichten", "Align map with direction of travel")
                expanded: page.openSection === "display"
                onToggled: page.toggleSection("display", displaySection)
                TextSwitch {
                    id: heading
                    text: page.navigation.tr("Karte in Fahrtrichtung ausrichten", "Align map with direction of travel")
                    description: page.navigation.tr("Ausgeschaltet bleibt Norden oben.", "North stays up when switched off.")
                    checked: page.navigation.headingUp
                }
                TextSwitch {
                    id: lowerPosition
                    text: page.navigation.tr("Position im unteren Kartendrittel", "Position in the lower third")
                    description: page.navigation.tr("Ausgeschaltet bleibt der Standort beim Folgen in der Mitte.", "Your location stays centred when switched off.")
                    checked: page.navigation.lowerPosition
                }
                TextSwitch {
                    text: page.navigation.tr("Gebäude in 3D anzeigen", "Show 3D buildings")
                    description: page.navigation.tr("Ausgeschaltet bleiben die Gebäudegrundrisse sichtbar.", "Building outlines remain visible when switched off.")
                    enabled: page.terrainReady
                    checked: page.show3dBuildings
                    onClicked: page.saveTerrain(page.terrainContours, page.terrainHillshade, page.tiltAngle, checked)
                }
                Slider {
                    width: parent.width
                    label: page.navigation.tr("3D-Kippwinkel", "3D tilt angle")
                    minimumValue: 20
                    maximumValue: 60
                    stepSize: 1
                    value: page.tiltAngle
                    valueText: Math.round(value) + "°"
                    enabled: page.terrainReady
                    onPressedChanged: {
                        if (!pressed && value !== page.tiltAngle)
                            page.saveTerrain(page.terrainContours, page.terrainHillshade, Math.round(value), page.show3dBuildings)
                    }
                }
            }
            SettingsSection {
                id: terrainSection
                title: page.navigation.tr("Gelände", "Terrain")
                summary: page.navigation.tr("Höhenlinien", "Contour lines") + " · " + page.navigation.tr("Geländeschummerung", "Terrain hillshade")
                expanded: page.openSection === "terrain"
                onToggled: page.toggleSection("terrain", terrainSection)
                TextSwitch {
                    text: page.navigation.tr("Höhenlinien", "Contour lines")
                    description: page.navigation.tr("Höhenangaben in Metern.", "Elevations are shown in metres.")
                    enabled: page.terrainReady
                    checked: page.terrainContours
                    onClicked: page.saveTerrain(checked, page.terrainHillshade, page.tiltAngle, page.show3dBuildings)
                }
                TextSwitch {
                    text: page.navigation.tr("Geländeschummerung", "Terrain hillshade")
                    description: page.navigation.tr("Licht und Schatten machen Hänge und Täler sichtbar.", "Shading shows slopes and valleys.")
                    enabled: page.terrainReady
                    checked: page.terrainHillshade
                    onClicked: page.saveTerrain(page.terrainContours, checked, page.tiltAngle, page.show3dBuildings)
                }
                Button {
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: page.navigation.tr("Höhendaten herunterladen", "Download elevation data")
                    onClicked: page.terrainDownloadRequested()
                }
                Button {
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: page.navigation.tr("Höhendaten und Lizenzen", "Elevation data and licences")
                    onClicked: pageStack.push(elevationCredits)
                }
            }
            SettingsSection {
                id: voiceSection
                title: page.navigation.tr("Sprachausgabe", "Voice guidance")
                summary: page.navigation.tr("Stimme für Ansagen", "Voice for announcements") + " · Piper"
                expanded: page.openSection === "voice"
                onToggled: page.toggleSection("voice", voiceSection)
                ComboBox {
                    label: page.navigation.tr("Stimme für Ansagen", "Voice for announcements")
                    description: page.navigation.voices.length === 1 ? page.navigation.tr("Eine Piper-Stimme für die gewählte Sprache in Speech Note herunterladen.", "Download a Piper voice for the selected language in Speech Note.") : ""
                    currentIndex: Math.max(0, page.navigation.voices.map(function(voice) { return voice.id }).indexOf(page.navigation.preferredVoice))
                    menu: ContextMenu {
                        Repeater {
                            model: page.navigation.voices
                            MenuItem {
                                text: modelData.label
                                onClicked: page.navigation.preferredVoice = modelData.id
                            }
                        }
                    }
                }
                Button {
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: page.navigation.tr("Stimme testen", "Test voice")
                    enabled: page.navigation.ready && !page.navigation.requestingVoice && page.navigation.playingVoice === ""
                    onClicked: page.navigation.testVoice()
                }
                Label {
                    x: Theme.horizontalPageMargin
                    width: parent.width - 2 * x
                    wrapMode: Text.Wrap
                    visible: text.length > 0
                    text: page.navigation.voiceStatus
                }
                TextSwitch {
                    id: maneuvers
                    text: page.navigation.tr("Gesprochene Abbiegehinweise", "Spoken turn directions")
                    checked: page.navigation.maneuverVoice
                }
                TextSwitch {
                    id: cameras
                    text: page.navigation.tr("Ansagen für Blitzer", "Speed camera announcements")
                    description: page.navigation.tr("Warnungen für die aktivierten Quellen entlang der Route.", "Warnings for offline OpenStreetMap speed cameras.")
                    visible: !page.navigation.cameraFeatureDisabled
                    checked: page.navigation.cameraVoice
                }
            }
            Label {
                x: Theme.horizontalPageMargin
                width: parent.width - 2 * x
                wrapMode: Text.Wrap
                visible: text.length > 0
                text: page.terrainStatus
            }
            Item { width: 1; height: Theme.paddingMedium }
            Button {
                anchors.horizontalCenter: parent.horizontalCenter
                text: page.navigation.tr("Diagnose", "Diagnostics")
                onClicked: pageStack.push(diagnosticsPage)
            }
        }
        VerticalScrollDecorator {}
    }

    Column {
        id: footer
        anchors.bottom: parent.bottom
        width: parent.width
        spacing: Theme.paddingSmall
        Rectangle { width: parent.width; height: 1; color: Theme.secondaryColor; opacity: 0.3 }
        Label {
            x: Theme.horizontalPageMargin
            width: parent.width - 2*x
            text: page.saveError
            visible: text.length > 0
            wrapMode: Text.Wrap
            color: Theme.highlightColor
        }
        Button {
            anchors.horizontalCenter: parent.horizontalCenter
            text: page.navigation.tr("Speichern", "Save")
            enabled: !page.saving
            onClicked: {
                page.saveError = ""
                page.saving = true
                page.navigation.saveSettings(maneuvers.checked, cameras.checked, false,
                    visual.checked, false, "", heading.checked, lowerPosition.checked,
                    true, false, "", false, false, false, [], [], function(result) {
                        page.saving = false
                        if (result && !result.error) pageStack.pop()
                        else page.saveError = page.navigation.tr("Speichern fehlgeschlagen.", "Could not save settings.")
                    })
            }
        }
        Item { width: 1; height: Theme.paddingSmall }
    }
}
