import QtQuick 2.0
import Sailfish.Silica 1.0
import io.thp.pyotherside 1.5

Page {
    id: page
    signal mapReady(string path)
    property string preferredMap: ""
    property var entries: []
    property bool loading: true
    property bool downloading: false
    property string status: ""
    property real received: 0
    property real total: 0
    backNavigation: !downloading

    function filterEntries() {
        var query = search.text.toLowerCase().trim()
        matches.clear()
        for (var i = 0; i < entries.length; i++) {
            var entry = entries[i]
            if (installedOnly.checked && !entry.installed_path)
                continue
            if (query === "" || entry.country.toLowerCase().indexOf(query) !== -1
                    || entry.label.toLowerCase().indexOf(query) !== -1
                    || entry.filename.toLowerCase().indexOf(query) !== -1)
                matches.append(entry)
        }
    }

    property var selected: []
    property var queue: []
    property int completed: 0
    property var failures: []
    signal mapRemoved(string path)

    function toggle(filename) {
        var next = selected.slice()
        var index = next.indexOf(filename)
        if (index < 0) next.push(filename)
        else next.splice(index, 1)
        selected = next
    }

    function startDownloads() {
        queue = entries.filter(function(entry) {
            return selected.indexOf(entry.filename) >= 0
        })
        if (!queue.length) return
        completed = 0
        failures = []
        downloading = true
        nextDownload()
    }

    function nextDownload() {
        if (!queue.length) {
            downloading = false
            status = completed + " Karten heruntergeladen."
            if (failures.length) status += "\n" + failures.join("\n")
            return
        }
        var entry = queue.shift()
        received = total = 0
        status = entry.label + " · Download wird vorbereitet …"
        python.call(entry.installed_path ? "map_library.update_map" : "map_library.download_map",
                    entry.installed_path ? [entry.installed_path, entry.filename] : [entry.filename],
                    function(result) {
            if (result && result.path && !result.error) {
                entry.installed_path = result.path
                entry.update_status = "current"
                page.toggle(entry.filename)
                page.completed++
                page.filterEntries()
                page.mapReady(result.path)
            } else {
                page.failures.push(entry.label + ": " + (result && result.error || "Download fehlgeschlagen."))
            }
            page.nextDownload()
        })
    }

    function deleteMap(filename, path) {
        downloading = true
        python.call("map_library.delete_map", [path, preferredMap], function(result) {
            page.downloading = false
            if (result && result.deleted) {
                page.entries.forEach(function(entry) {
                    if (entry.filename === filename) {
                        entry.installed_path = ""
                        entry.update_status = ""
                    }
                })
                page.mapRemoved(path)
                page.filterEntries()
                page.status = "Karte gelöscht."
            } else page.status = result && result.error || "Karte konnte nicht gelöscht werden."
        })
    }

    ListModel { id: matches }

    Python {
        id: python
        Component.onCompleted: {
            addImportPath(Qt.resolvedUrl("../python"))
            setHandler("mapDownloadProgress", function(stage, current, expected) {
                page.status = stage + " · " + (current / 1048576).toFixed(1) + " MB"
                page.received = current
                page.total = expected
            })
            python.importModule("map_library", function(ok) {
                if (!ok) {
                    page.loading = false
                    page.status = "Kartenverwaltung konnte nicht geladen werden."
                    return
                }
                python.call("map_library.download_catalog", [page.preferredMap], function(result) {
                    page.loading = false
                    if (result && result.entries) {
                        page.entries = result.entries
                        page.filterEntries()
                    } else {
                        page.status = result && result.error ? result.error : "Kartenliste nicht verfügbar."
                    }
                })
            })
        }
        onError: function(traceback) {
            console.warn(traceback)
            page.loading = false
            page.downloading = false
            page.status = "Kartenliste oder Download fehlgeschlagen."
        }
    }

    Column {
        id: controls
        width: parent.width
        PageHeader { title: "OsmAnd-Karten" }
        Button {
            anchors.horizontalCenter: parent.horizontalCenter
            text: "Weltliste (OSM-Rohdaten)"
            enabled: !page.downloading
            onClicked: pageStack.push(Qt.resolvedUrl("WorldMapsPage.qml"))
        }
        SearchField {
            id: search
            width: parent.width
            placeholderText: "Land oder Region suchen"
            enabled: !page.loading && !page.downloading
            onTextChanged: page.filterEntries()
        }
        TextSwitch {
            id: installedOnly
            text: "Nur installierte Karten"
            enabled: !page.loading && !page.downloading
            onCheckedChanged: page.filterEntries()
        }
        Label {
            x: Theme.horizontalPageMargin
            width: parent.width - 2 * x
            font.pixelSize: Theme.fontSizeSmall
            wrapMode: Text.Wrap
            visible: text.length > 0
            text: page.loading ? "Kartenliste wird geladen …" : page.status
        }
        Button {
            anchors.horizontalCenter: parent.horizontalCenter
            enabled: !page.downloading && page.selected.length > 0
            text: "Herunterladen (" + page.selected.length + ")"
            onClicked: page.startDownloads()
        }
        ProgressBar {
            width: parent.width
            visible: page.downloading
            minimumValue: 0
            maximumValue: page.total > 0 ? page.total : 1
            value: page.total > 0 ? page.received : 0
            indeterminate: page.total <= 0
        }
    }

    SilicaListView {
        anchors.top: controls.bottom
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        model: matches
        section.property: "country"
        section.delegate: SectionHeader { text: section }
        clip: true
        ViewPlaceholder {
            enabled: !page.loading && page.status === "" && matches.count === 0
            text: "Keine passenden Karten"
        }
        delegate: BackgroundItem {
            width: ListView.view.width
            enabled: !page.downloading
            height: Theme.itemSizeMedium
            id: mapRow
            highlighted: down || page.selected.indexOf(model.filename) >= 0
            onClicked: {
                if (!model.installed_path || model.update_status === "outdated")
                    page.toggle(model.filename)
            }
            RemorseItem { id: remorse }
            IconButton {
                id: deleteButton
                visible: !!model.installed_path
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                icon.source: "image://theme/icon-m-delete"
                Accessible.name: "Karte löschen"
                onClicked: {
                    var path = model.installed_path
                    var filename = model.filename
                    remorse.execute(mapRow, "Kartendatei löschen (auch für OsmSail+)", function() { page.deleteMap(filename, path) })
                }
            }
            Column {
                anchors.verticalCenter: parent.verticalCenter
                x: Theme.horizontalPageMargin
                width: parent.width - 2 * x - (deleteButton.visible ? deleteButton.width : 0)
                Label {
                    width: parent.width
                    text: model.label
                    elide: Text.ElideRight
                }
                Label {
                    width: parent.width
                    visible: model.installed_path !== ""
                    text: model.update_status === "current" ? "Installiert · Aktuell"
                          : model.update_status === "outdated" ? "Installiert · Update verfügbar"
                          : model.update_status === "newer" ? "Installiert · Neuer als online"
                          : "Installiert"
                    font.pixelSize: Theme.fontSizeSmall
                    color: model.update_status === "current" ? "#4caf50"
                           : model.update_status === "outdated" ? "#ff9800"
                           : Theme.highlightColor
                }
            }
        }
        VerticalScrollDecorator {}
    }
}
