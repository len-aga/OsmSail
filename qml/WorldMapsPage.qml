import QtQuick 2.6
import "RegionTree.js" as RegionTree
import Sailfish.Silica 1.0
import Nemo.Configuration 1.0
import io.thp.pyotherside 1.5

Page {
    id: page
    ConfigurationValue {
        id: buildRouting
        key: "/apps/osmsail-maplibre/build-routing"
        defaultValue: true
    }
    property var regions: []
    property var expanded: []
    property var foldedMatches: []
    property var steps: []
    property bool showSteps: false
    property double lastJob: 0

    function expand(key) {
        var next = (query ? foldedMatches : expanded).slice()
        var i = next.indexOf(key)
        if (i < 0) next.push(key)
        else next.splice(i, 1)
        if (query) foldedMatches = next
        else expanded = next
    }
    property var selected: []
    property string query: ""
    property bool loading: true
    property bool busy: false
    property string phase: ""
    property real received: 0
    property real total: 0
    property int elapsed: 0
    property var installed: []
    property bool backendReady: false
    property var region: null
    property var library: null
    property var excluded: []
    property bool rebuild: !!region
    property bool routingReady: !!region && region.routing
    property bool ownJob: false
    property bool otherJob: false
    property bool notified: false
    property bool cancelling: false

    property var navigation
    property int stepElapsed: -1
    property int remaining: -1
    property bool downloadEstimate: false
    property bool sizeEstimate: false

    function tr(de, en) { return navigation ? navigation.tr(de, en) : de }

    function duration(seconds) {
        var minutes = Math.floor(seconds / 60)
        return minutes ? minutes + " min " + seconds % 60 + " s" : seconds + " s"
    }

    function statusText(value) {
        if (!navigation || navigation.language === "de" || !value) return value
        var translations = {
            "Routingindex erstellen": "Build routing index",
            "Kartenerstellung starten": "Starting map build",
            "Katalog prüfen": "Checking region catalogue",
            "Planetiler herunterladen": "Downloading Planetiler",
            "Osmium herunterladen": "Downloading Osmium",
            "OSM-Rohdaten herunterladen": "Downloading OSM data",
            "Karte erzeugen": "Generating map tiles",
            "OSM-Daten einlesen": "Reading OSM data",
            "Kartenobjekte erzeugen": "Generating map features",
            "Kacheln komprimieren und schreiben": "Compressing and writing tiles",
            "Offline-Adressindex erstellen": "Building offline address index",
            "Offline-Ortsindex erstellen": "Building offline place index",
            "Offline-POIs indexieren": "Indexing offline POIs",
            "Karte und Adressindex installieren": "Installing map and offline indexes",
            "Kartenerstellung abgebrochen.": "Map build cancelled.",
            "Die Kartenerstellung wurde unterbrochen.": "Map build was interrupted.",
            "Die Kartenerstellung konnte nicht abgebrochen werden.": "Could not cancel the map build.",
            "Der Hintergrunddienst konnte nicht gestartet werden.": "Could not start the background service.",
            "Ungültige Kartenauswahl.": "Invalid map selection.",
            "Karte oder Adressindex ist bereits vorhanden.": "The map or an offline index already exists.",
            "Der Geofabrik-Katalog konnte nicht geladen werden.": "Could not load the Geofabrik catalogue.",
            "Region nicht gefunden.": "Region not found.",
            "Ungültige Region.": "Invalid region.",
            "Kartenerstellung fehlgeschlagen: ": "Map build failed: ",
            "Planetiler konnte die Karte nicht erzeugen.": "Planetiler could not generate the map.",
            "Der Kartenbau benötigt ARM64 und Python 3.11.": "Map building requires ARM64 and Python 3.11.",
            "Prüfsumme stimmt nicht überein.": "Checksum mismatch."
        }
        if (translations[value]) return tr(value, translations[value])
        var failurePrefix = "Kartenerstellung fehlgeschlagen: "
        if (value.indexOf(failurePrefix) === 0)
            return tr(failurePrefix, translations[failurePrefix]) + statusText(value.slice(failurePrefix.length))
        var parts = value.split(": ")
        if (parts.length === 2 && translations[parts[0]] && translations[parts[1]])
            return tr(parts[0], translations[parts[0]]) + ": " + tr(parts[1], translations[parts[1]])
        return value
    }

    function applyStatus(job) {
        if (!job) return
        if (region) {
            var relevant = job.rebuild && (job.keys || []).indexOf(region.region) >= 0
            otherJob = !!job.running && !relevant
            if (!relevant && (!ownJob || !job.error)) { busy = false; return }
            if (!job.running && !ownJob && !job.error) return
            if (job.running) ownJob = true
            if (ownJob && !job.running && !notified && (job.results || []).some(function(r) {
                    return r.key === page.region.region && !!r.path
                })) {
                notified = true
                if (job.routing_only) routingReady = true
                library.indexUpdated(region.path)
            }
        }
        if (job.running && !busy) controlPane.contentY = 0
        if (job.started !== lastJob) {
            lastJob = job.started || 0
            showSteps = !!job.running
        }
        if (busy && !job.running && job.steps && job.steps.length) showSteps = true
        if (JSON.stringify(steps) !== JSON.stringify(job.steps || [])) steps = job.steps || []
        busy = !!job.running
        if (job.installed && job.installed.join() !== installed.join()) installed = job.installed
        selected = selected.filter(function(key) { return page.rebuild === (installed.indexOf(key) >= 0) })
        received = job.received || 0
        total = job.total || 0
        elapsed = job.started ? Math.max(0, Math.floor(Date.now() / 1000 - job.started)) : 0
        stepElapsed = job.stage_started ? Math.max(0, Math.floor(Date.now() / 1000 - job.stage_started)) : -1
        downloadEstimate = total > 0
        sizeEstimate = !!job.stage_estimate_scaled
        remaining = downloadEstimate && stepElapsed >= 5 && received > 0 && total > received
                  ? Math.ceil(stepElapsed * (total - received) / received)
                  : !downloadEstimate && stepElapsed >= 0 && job.stage_estimate > stepElapsed
                    ? Math.ceil(job.stage_estimate - stepElapsed) : -1
        if (busy) {
            var currentRegion = regions.filter(function(entry) { return entry.key === job.key })[0]
            var name = currentRegion ? RegionTree.title(currentRegion, navigation.language) : job.key || ""
            phase = (job.position ? job.position + "/" + job.keys.length + " · " + name + " · " : "")
                    + statusText(job.stage)
        } else {
            phase = statusText(job.error) || (job.results || []).map(function(result) {
                return (page.region ? page.region.title : result.key) + " · " + (statusText(result.error) || tr("Installiert", "Installed"))
                    + (result.seconds !== undefined ? " · " + duration(result.seconds) : "")
            }).filter(function(text, i) { return !page.region || job.results[i].key === page.region.region }).join("\n")
        }
    }

    function refreshStatus() {
        backend.call("world_maps.job_status", [], applyStatus)
    }

    Timer {
        interval: 1000
        repeat: true
        running: page.backendReady && page.status === PageStatus.Active
        triggeredOnStart: true
        onTriggered: page.refreshStatus()
    }

    property string error: ""

    function toggle(key) {
        var next = selected.slice()
        var index = next.indexOf(key)
        if (index < 0) next.push(key)
        else next.splice(index, 1)
        selected = next
    }

    Python {
        id: backend
        Component.onCompleted: {
            addImportPath(Qt.resolvedUrl("../python"))
            backend.importModule("world_maps", function(ok) {
                if (!ok) {
                    page.loading = false
                    page.error = page.tr("Kartenkatalog konnte nicht geöffnet werden.", "Could not open the map catalogue.")
                    return
                }
                page.backendReady = true
                if (page.region) {
                    page.regions = [{key: page.region.region, name: page.region.title, group: ""}]
                    backend.importModule("map_library", function(ok) {
                        if (!ok) { page.error = page.tr("Katalog nicht verfügbar", "Catalogue unavailable"); return }
                        backend.call("map_library.poi_selection", [page.region.region], function(values) {
                            page.excluded = Array.isArray(values) ? values : page.navigation.buildExclusions.slice()
                            page.loading = false
                        })
                    })
                    return
                }
                backend.call("world_maps.catalog", [], function(result) {
                    page.loading = false
                    page.regions = result && result.entries || []
                    page.error = result && page.statusText(result.error) || ""
                })
            })
        }
        onError: {
            page.loading = false
            page.busy = false
            page.error = page.tr("Kartenkatalog konnte nicht geladen werden.", "Could not load the map catalogue.")
        }
    }

    SilicaFlickable {
        id: controlPane
        width: parent.width
        height: page.region || page.busy || page.showSteps ? parent.height : Math.min(controls.height, parent.height * 0.7)
        contentHeight: controls.height + Theme.paddingMedium
        clip: true
        VerticalScrollDecorator {}
        Column {
        id: controls
        width: controlPane.width
        spacing: Theme.paddingSmall
        PageHeader { title: page.region ? page.region.title : page.tr("Weltliste", "Download maps") }
        Label {
            x: Theme.horizontalPageMargin
            width: parent.width - 2*x
            visible: !!page.region && !page.busy && !page.showSteps
            font.pixelSize: Theme.fontSizeSmall
            color: Theme.secondaryColor
            wrapMode: Text.Wrap
            text: page.region ? "PMTiles  ·  " + page.library.sizeText(page.region.bytes)
                    + "  ·  " + page.library.dateText(page.region.date) : ""
        }
        Button {
            anchors.horizontalCenter: parent.horizontalCenter
            visible: !!page.region && !page.busy && !page.showSteps
            text: page.tr("Karte öffnen", "Open map")
            onClicked: {
                page.library.mapSelected(page.region.path)
                pageStack.pop(page.library.mapPage)
            }
        }
        Button {
            anchors.horizontalCenter: parent.horizontalCenter
            visible: !!page.region && !page.busy && !page.showSteps
            enabled: !page.busy && !page.loading && !page.otherJob
            text: page.routingReady ? page.tr("Routingindex aktualisieren", "Update routing index")
                                    : page.tr("Routingindex erstellen", "Build routing index")
            onClicked: {
                controlPane.contentY = 0
                page.busy = true
                page.ownJob = true
                page.notified = false
                page.phase = page.tr("Routingindex erstellen", "Build routing index")
                backend.call("world_maps.start_job", [[page.region.region], [], true, true], page.applyStatus)
            }
        }
        Label {
            x: Theme.horizontalPageMargin
            width: parent.width - 2*x
            visible: !!page.region && !page.busy && !page.showSteps
            font.pixelSize: Theme.fontSizeSmall
            wrapMode: Text.Wrap
            text: page.tr("Offline-Routing (Testversion). Lädt OSM-Rohdaten erneut und benötigt zusätzlichen Speicher.",
                          "Experimental offline routing. Downloads OSM data again and needs additional storage.")
        }
        SectionHeader {
            visible: !!page.region && !page.busy && !page.showSteps
            text: page.tr("Kartenpunkte", "Points of interest")
        }
        Label {
            visible: !!page.region && !page.busy && !page.showSteps
            x: Theme.horizontalPageMargin
            width: parent.width - 2*x
            font.pixelSize: Theme.fontSizeSmall
            wrapMode: Text.Wrap
            text: page.tr("Lädt OSM-Rohdaten erneut. Karte und Adressen bleiben erhalten.", "Downloads OSM data again. Map and addresses are kept.")
        }
        Button {
            anchors.horizontalCenter: parent.horizontalCenter
            visible: !page.busy && !page.showSteps
            enabled: !page.busy && !page.loading
            text: page.tr("POIs auswählen", "Choose POIs")
            onClicked: pageStack.push(Qt.resolvedUrl("PoiSelectionPage.qml"), {navigation: page.navigation, buildMode: true, regionEditor: page.region ? page : null})
        }
        TextSwitch {
            visible: !page.region && page.installed.length > 0 && !page.busy && !page.showSteps
            text: page.tr("Nur POI-Index neu erstellen", "Rebuild POI index only")
            checked: page.rebuild
            description: checked ? page.tr("Lädt OSM-Rohdaten erneut. Karte und Adressen bleiben erhalten.", "Downloads OSM data again. Map and addresses are kept.") : ""
            onClicked: { page.rebuild = checked; page.selected = []; page.phase = "" }
        }
        TextSwitch {
            visible: !page.region && !page.rebuild && !page.busy && !page.showSteps
            text: page.tr("Offline-Routing", "Offline routing")
            checked: buildRouting.value
            onClicked: buildRouting.value = checked
            description: checked
                ? page.tr("Routen ohne Internet berechnen. Benötigt mehr Speicher und Bauzeit.",
                          "Plan routes without internet. Uses more storage and takes longer to build.")
                : page.tr("Karte und Suche bleiben offline verfügbar. Für Routen ist ein Online-Dienst nötig. Unter „Installierte Karten“ kannst du den Routingindex später erstellen.",
                          "Maps and search still work offline. Routes require an online service. You can add routing later under Installed maps.")
        }
        SearchField {
            id: search
            visible: !page.region && !page.busy && !page.showSteps
            width: parent.width
            placeholderText: page.tr("Kontinent, Land oder Region", "Continent, country or region")
            onTextChanged: { page.foldedMatches = []; page.query = text.trim().toLowerCase() }
        }
        Label {
            x: Theme.horizontalPageMargin
            width: parent.width - 2 * x
            wrapMode: Text.Wrap
            font.pixelSize: Theme.fontSizeSmall
            text: page.otherJob ? page.tr("Kartenerstellung läuft bereits", "A map build is already running")
                  : page.busy || page.phase ? phaseText()
                  : page.loading ? page.tr("Regionen werden geladen …", "Loading regions \u2026") : page.error || phaseText()
            function phaseText() {
                if (page.busy) {
                    var timing = page.tr("Gesamt ", "Total ") + page.duration(page.elapsed)
                    if (page.stepElapsed >= 0)
                        timing = page.tr("Schritt ", "Step ") + page.duration(page.stepElapsed) + " · " + timing
                    if (page.remaining >= 0)
                        timing += "\n" + (page.downloadEstimate ? page.tr("Download noch etwa ", "Download remaining about ")
                                                  : page.tr("Schritt noch etwa ", "Step remaining about ")) + page.duration(page.remaining)
                    if (page.remaining >= 0 && page.sizeEstimate)
                        timing += page.tr(" (nach Dateigröße geschätzt)", " (estimated from file size)")
                    return page.phase + "\n" + timing
                }
                return page.phase || (page.region ? "" : page.selected.length + page.tr(" ausgewählt", " selected"))
            }
        }
        Button {
            anchors.horizontalCenter: parent.horizontalCenter
            visible: !page.busy && !page.showSteps
            enabled: !page.loading && !page.busy && !page.otherJob && (!!page.region || page.selected.length > 0)
            text: page.region ? page.tr("POIs aktualisieren", "Update POIs") : (page.rebuild ? page.tr("Index neu erstellen (", "Rebuild index (") : page.tr("Herunterladen und erstellen (", "Download and build (")) + page.selected.length + ")"
            onClicked: {
                controlPane.contentY = 0
                page.busy = true
                page.phase = page.tr("Kartenerstellung starten", "Starting map build")
                page.ownJob = true
                page.notified = false
                var excluded = page.region ? page.excluded.slice() : page.navigation.buildExclusions.slice()
                if (page.navigation.cameraFeatureDisabled) excluded.push("camera")
                backend.call("world_maps.start_job", [page.region ? [page.region.region] : page.selected.slice(), excluded, page.rebuild, false, buildRouting.value], page.applyStatus)
                page.selected = []
            }
        }
        ProgressBar {
            width: parent.width
            visible: page.busy
            maximumValue: Math.max(1, page.total)
            value: page.received
            indeterminate: page.total <= 0
        }
        Repeater {
            model: page.showSteps ? page.steps : []
            delegate: Item {
                width: controls.width
                height: Math.max(Theme.itemSizeExtraSmall, stepLabel.implicitHeight + Theme.paddingMedium)
                Label {
                    id: symbol
                    x: Theme.horizontalPageMargin
                    anchors.verticalCenter: parent.verticalCenter
                    text: modelData.state === "done" ? "✓" : modelData.state === "active" ? "▶"
                          : modelData.state === "failed" ? "!" : "○"
                    color: modelData.state === "done" ? "#56ce91" : modelData.state === "failed" ? "#ff7777" : stepLabel.color
                    font.bold: true
                }
                Label {
                    id: stepLabel
                    x: Theme.horizontalPageMargin + Theme.iconSizeSmall + Theme.paddingMedium
                    width: parent.width - x - Theme.horizontalPageMargin
                    anchors.verticalCenter: parent.verticalCenter
                    font.pixelSize: Theme.fontSizeSmall
                    font.bold: modelData.state === "active"
                    color: font.bold ? Theme.highlightColor : modelData.state === "waiting" ? Theme.secondaryColor : Theme.primaryColor
                    text: page.tr("Schritt ", "Step ") + (index + 1) + ": " + page.statusText(modelData.label)
                    wrapMode: Text.Wrap
                }
            }
        }
        Button {
            anchors.horizontalCenter: parent.horizontalCenter
            visible: !page.busy && page.showSteps
            text: "OK"
            onClicked: page.showSteps = false
        }
        Label {
            x: Theme.horizontalPageMargin
            width: parent.width - 2 * x
            visible: page.busy
            wrapMode: Text.Wrap
            font.pixelSize: Theme.fontSizeSmall
            text: page.tr("Du kannst OsmSail schließen. Die Kartenerstellung läuft im Hintergrund weiter.", "You can close OsmSail. The map build continues in the background.")
        }
        Button {
            anchors.horizontalCenter: parent.horizontalCenter
            visible: page.busy
            enabled: !page.cancelling
            text: page.cancelling ? page.tr("Wird abgebrochen …", "Cancelling \u2026") : page.tr("Abbrechen", "Cancel")
            onClicked: {
                page.cancelling = true
                backend.call("world_maps.cancel_job", [], function(job) {
                    page.cancelling = false
                    page.applyStatus(job)
                })
            }
        }
        }
    }

    SilicaListView {
        id: tree
        anchors { top: controlPane.bottom; left: parent.left; right: parent.right; bottom: parent.bottom }
        clip: true
        visible: !page.region && !page.busy && !page.showSteps
        model: visible ? RegionTree.rows(page.regions, page.expanded, page.query,
                                        page.navigation ? page.navigation.language : "en", page.rebuild, page.installed, page.foldedMatches) : []
        delegate: Item {
            width: tree.width
            height: modelData.branch ? folder.height : choice.height
            property real indent: Math.min(width * 0.22, modelData.depth * Theme.paddingLarge)
            BackgroundItem {
                id: folder
                x: parent.indent
                width: parent.width - x
                visible: modelData.branch
                height: Math.max(Theme.itemSizeSmall, folderTitle.implicitHeight + Theme.paddingLarge)
                onClicked: {
                    var offset = tree.contentY
                    page.expand(modelData.key)
                    tree.contentY = Math.max(tree.originY, Math.min(offset, tree.originY + tree.contentHeight - tree.height))
                }
                Label {
                    id: folderTitle
                    x: Theme.horizontalPageMargin
                    width: parent.width - 2*x
                    anchors.verticalCenter: parent.verticalCenter
                    font.bold: true
                    color: folder.highlighted || modelData.open ? Theme.highlightColor : Theme.primaryColor
                    text: (modelData.open ? "▾  " : "▸  ") + modelData.name + "  (" + modelData.count + ")"
                    wrapMode: Text.Wrap
                }
            }
            TextSwitch {
                id: choice
                x: parent.indent
                width: parent.width - x
                visible: !modelData.branch
                text: modelData.name
                description: page.rebuild ? modelData.group : page.installed.indexOf(modelData.key) >= 0 ? page.tr("Installiert", "Installed") : ""
                enabled: !page.busy && page.rebuild === (page.installed.indexOf(modelData.key) >= 0)
                checked: page.selected.indexOf(modelData.key) >= 0
                onClicked: page.toggle(modelData.key)
            }
        }
        VerticalScrollDecorator {}
    }
}
