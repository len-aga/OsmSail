import QtQuick 2.0
import Sailfish.Silica 1.0
import io.thp.pyotherside 1.5

Page {
    id: page
    property var navigation
    property var terrainView
    property var regions: []
    property string query: ""
    property var selectedRegions: []
    property var queue: []
    property var errors: []
    property bool ready: false
    property bool busy: false
    property string message: ""
    property int done: 0
    property int total: 0
    signal terrainDownloaded
    backNavigation: !busy

    function reload() {
        python.call("terrain.region_catalog", [], function(entries) {
            if (!entries) {
                page.message = page.navigation.tr("Höhendaten konnten nicht geladen werden.", "Could not load elevation data.")
                return
            }
            page.regions = entries
            page.ready = true
        })
    }

    function toggle(key) {
        var next = selectedRegions.slice()
        var index = next.indexOf(key)
        if (index < 0) next.push(key)
        else next.splice(index, 1)
        selectedRegions = next
    }

    function start() {
        queue = selectedRegions.length ? selectedRegions.slice() : [""]
        errors = []
        busy = true
        nextDownload()
    }

    function nextDownload() {
        if (!queue.length) {
            busy = false
            message = errors.length ? errors.join("\n") : page.navigation.tr("Höhendaten sind offline verfügbar.", "Elevation data is available offline.")
            terrainDownloaded()
            reload()
            return
        }
        var region = queue.shift()
        done = total = 0
        message = page.navigation.tr("Download wird vorbereitet …", "Preparing download …")
        python.call(region ? "terrain.download_region" : "terrain.download",
                    region ? [region] : terrainView, function(result) {
            if (result && result.count) {
                if (region) page.toggle(region)
            } else page.errors.push(result && page.navigation.translatedError(result.error) || page.navigation.tr("Höhendownload fehlgeschlagen.", "Elevation download failed."))
            page.nextDownload()
        })
    }

    Python {
        id: python
        Component.onCompleted: {
            addImportPath(Qt.resolvedUrl("../python"))
            setHandler("terrainDownloadProgress", function(done, total) {
                page.done = done
                page.total = total
                page.message = done + page.navigation.tr(" von ", " of ") + total + page.navigation.tr(" Kacheln verfügbar", " tiles available")
            })
            python.importModule("terrain", function(ok) {
                if (ok) page.reload()
                else page.message = page.navigation.tr("Höhendatenmodul konnte nicht geladen werden.", "Could not load the elevation module.")
            })
        }
        onError: function(traceback) {
            console.warn(traceback)
            page.busy = false
            page.message = page.navigation.tr("Höhendaten konnten nicht geladen werden.", "Could not load elevation data.")
        }
    }

    Column {
        id: controls
        width: parent.width
        PageHeader { title: page.navigation.tr("Höhendaten", "Elevation data") }
        SearchField {
            width: parent.width
            placeholderText: page.navigation.tr("Region oder installierte Karte suchen", "Find a region or installed map")
            onTextChanged: page.query = text.trim().toLowerCase()
            enabled: !page.busy
        }
        Button {
            anchors.horizontalCenter: parent.horizontalCenter
            text: page.selectedRegions.length ? page.navigation.tr("Herunterladen (", "Download (") + page.selectedRegions.length + ")" : page.navigation.tr("Kartenausschnitt laden", "Download visible area")
            enabled: page.ready && !page.busy
            onClicked: page.start()
        }
        Label {
            x: Theme.horizontalPageMargin
            width: parent.width - 2 * x
            wrapMode: Text.Wrap
            visible: text.length > 0
            text: page.message || (!page.ready ? page.navigation.tr("Höhendaten werden geladen …", "Loading elevation data …") : "")
        }
        ProgressBar {
            width: parent.width
            visible: page.busy
            maximumValue: Math.max(1, page.total)
            value: page.done
            indeterminate: page.total === 0
        }
        SectionHeader { text: page.navigation.tr("Regionen und installierte Karten", "Regions and installed maps") }
    }

    SilicaListView {
        anchors.top: controls.bottom
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        clip: true
        model: page.regions.filter(function(entry) {
            return entry.name.toLowerCase().indexOf(page.query) >= 0
        })
        delegate: BackgroundItem {
            width: ListView.view.width
            enabled: !page.busy
            height: Theme.itemSizeMedium
            highlighted: down || page.selectedRegions.indexOf(modelData.key) >= 0
            onClicked: if (modelData.present < modelData.total) page.toggle(modelData.key)
            Column {
                anchors.verticalCenter: parent.verticalCenter
                x: Theme.horizontalPageMargin
                width: parent.width - 2 * x
                Label {
                    width: parent.width
                    text: modelData.name
                    elide: Text.ElideRight
                }
                Label {
                    width: parent.width
                    font.pixelSize: Theme.fontSizeSmall
                    color: Theme.secondaryColor
                    text: modelData.present === modelData.total ? page.navigation.tr("Installiert", "Installed")
                        : modelData.present + page.navigation.tr(" von ", " of ") + modelData.total + page.navigation.tr(" Kacheln · bis zu ", " tiles · up to ") + modelData.remaining_mib + " MiB"
                }
            }
        }
        ViewPlaceholder {
            enabled: page.ready && view.count === 0
            text: page.navigation.tr("Keine passenden Höhendaten-Gebiete", "No matching regions")
        }
        VerticalScrollDecorator {}
        id: view
    }
}
