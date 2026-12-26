import QtQuick 2.6
import Sailfish.Silica 1.0
import io.thp.pyotherside 1.5

Page {
    id: page
    property var regions: []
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
        if (!navigation || navigation.language !== "en" || !value) return value
        var translations = {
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
        if (translations[value]) return translations[value]
        var failurePrefix = "Kartenerstellung fehlgeschlagen: "
        if (value.indexOf(failurePrefix) === 0)
            return translations[failurePrefix] + statusText(value.slice(failurePrefix.length))
        var parts = value.split(": ")
        if (parts.length === 2 && translations[parts[0]] && translations[parts[1]])
            return translations[parts[0]] + ": " + translations[parts[1]]
        return value
    }

    function applyStatus(job) {
        if (!job) return
        busy = !!job.running
        installed = job.installed || installed
        selected = selected.filter(function(key) { return installed.indexOf(key) < 0 })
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
            var region = regions.filter(function(entry) { return entry.key === job.key })[0]
            var name = region ? region.name : job.key || ""
            phase = (job.position ? job.position + "/" + job.keys.length + " · " + name + " · " : "")
                    + statusText(job.stage)
        } else {
            phase = statusText(job.error) || (job.results || []).map(function(result) {
                return result.key + " · " + (statusText(result.error) || tr("Installiert", "Installed"))
                    + (result.seconds !== undefined ? " · " + duration(result.seconds) : "")
            }).join("\n")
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

    Column {
        id: controls
        width: parent.width
        PageHeader { title: page.tr("Weltliste", "Download maps") }
        SearchField {
            width: parent.width
            placeholderText: page.tr("Kontinent, Land oder Region", "Continent, country or region")
            onTextChanged: page.query = text.trim().toLowerCase()
        }
        Label {
            x: Theme.horizontalPageMargin
            width: parent.width - 2 * x
            wrapMode: Text.Wrap
            font.pixelSize: Theme.fontSizeSmall
            text: page.busy || page.phase ? phaseText()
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
                return page.phase || page.selected.length + page.tr(" ausgewählt", " selected")
            }
        }
        Button {
            anchors.horizontalCenter: parent.horizontalCenter
            enabled: !page.busy && page.selected.length > 0
            text: page.tr("Herunterladen und erstellen (", "Download and build (") + page.selected.length + ")"
            onClicked: {
                page.busy = true
                page.phase = page.tr("Kartenerstellung starten", "Starting map build")
                backend.call("world_maps.start_job", [page.selected.slice()], page.applyStatus)
            }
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
        ProgressBar {
            width: parent.width
            visible: page.busy
            maximumValue: Math.max(1, page.total)
            value: page.received
            indeterminate: page.total <= 0
        }

    }

    SilicaListView {
        anchors { top: controls.bottom; left: parent.left; right: parent.right; bottom: parent.bottom }
        clip: true
        model: page.regions.filter(function(region) {
            return (region.group + " " + region.name).toLowerCase().indexOf(page.query) >= 0
        })
        delegate: TextSwitch {
            width: ListView.view.width
            text: modelData.name
            description: page.installed.indexOf(modelData.key) >= 0 ? page.tr("Installiert", "Installed") : modelData.group
            enabled: !page.busy && page.installed.indexOf(modelData.key) < 0
            checked: page.selected.indexOf(modelData.key) >= 0
            onClicked: page.toggle(modelData.key)
        }
        VerticalScrollDecorator {}
    }
}
