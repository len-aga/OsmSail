import QtQuick 2.0
import Sailfish.Silica 1.0
import io.thp.pyotherside 1.5

Page {
    id: page
    property var navigation
    property var mapPage
    property string preferredMap: ""
    property string pinnedMap: ""
    property string folder: ""
    property var maps: []
    property string feedback: ""
    property bool checking: false
    property bool busy: false
    property bool ready: false
    onStatusChanged: if (ready && status === PageStatus.Active) refresh()
    signal indexUpdated(string path)
    signal mapSelected(string path)
    signal mapChanged(string oldPath, string path)
    backNavigation: !busy

    function dateText(date) {
        if (!date)
            return page.navigation.tr("unbekannt", "unknown")
        var parts = date.split("-")
        return parts[2] + "." + parts[1] + "." + parts[0]
    }

    function refresh() {
        checking = true
        python.call("map_library.list_maps", [preferredMap, false], function(result) {
            page.checking = false
            if (result && result.maps) {
                page.maps = result.maps.sort(function(a,b) { return a.title.localeCompare(b.title) })
                page.folder = result.folder
            }
        })
    }

    function sizeText(bytes) {
        return bytes >= 1073741824 ? (bytes / 1073741824).toFixed(2) + " GiB"
                                   : (bytes / 1048576).toFixed(1) + " MiB"
    }

    function deleteMap(path) {
        if (checking || busy) return
        busy = true
        python.call("map_library.delete_map", [path, preferredMap], function(result) {
            page.busy = false
            if (result && result.deleted) {
                if (page.preferredMap === path) page.preferredMap = ""
                if (page.pinnedMap === path) page.pinnedMap = ""
                page.mapChanged(path, "")
                page.feedback = page.navigation.tr("Karte gelöscht.", "Map deleted.")
                page.refresh()
            } else page.feedback = result && page.navigation.translatedError(result.error) || page.navigation.tr("Karte konnte nicht gelöscht werden.", "Could not delete the map.")
        })
    }

    function changeFolder(value) {
        busy = true
        python.call("map_library.set_folder", [value], function(result) {
            page.busy = false
            if (!result || result.error) {
                page.feedback = result && result.error ? page.navigation.translatedError(result.error) : page.navigation.tr("Kartenordner konnte nicht gespeichert werden.", "Could not save the map folder.")
                return
            }
            page.folder = result.folder
            page.feedback = ""
            page.refresh()
        })
    }

    Python {
        id: python
        Component.onCompleted: {
            addImportPath(Qt.resolvedUrl("../python"))
            importModule("map_library", function(ok) { page.ready = ok; if (ok) page.refresh() })
        }
        onError: {
            page.checking = false
            page.busy = false
            page.feedback = page.navigation.tr("Kartenverwaltung konnte den Vorgang nicht abschließen.", "Could not complete the map operation.")
        }
    }

    Component {
        id: editFolder
        Dialog {
            allowedOrientations: page.allowedOrientations
            canAccept: !page.busy
            onAccepted: page.changeFolder(folderInput.text)
            Column {
                width: parent.width
                DialogHeader { title: page.navigation.tr("Kartenordner", "Map folder") }
                TextField {
                    id: folderInput
                    width: parent.width
                    text: page.folder
                    label: page.navigation.tr("Ordnername oder vollständiger Pfad", "Folder name or full path")
                    placeholderText: page.navigation.tr("Karten", "Maps")
                    inputMethodHints: Qt.ImhNoPredictiveText
                }
                Label {
                    x: Theme.horizontalPageMargin
                    width: parent.width - 2 * x
                    wrapMode: Text.Wrap
                    font.pixelSize: Theme.fontSizeSmall
                    text: page.navigation.tr("Ein Ordnername ohne vollständigen Pfad legt den Ordner unter Dokumente an.", "Enter a folder name without a path to create it in Documents.")
                }
            }
        }
    }

    SilicaListView {
        id: list
        anchors.fill: parent
        model: page.maps
        spacing: Theme.paddingMedium
        PullDownMenu {
            MenuItem {
                text: page.navigation.tr("Kartenordner", "Map folder")
                enabled: !page.busy && !page.checking && !!page.folder
                onClicked: pageStack.push(editFolder)
            }
        }
        header: Column {
            width: list.width
            PageHeader { title: page.navigation.tr("Installierte Karten", "Installed maps") }
            TextSwitch {
                text: page.navigation.tr("Automatische Kartenauswahl", "Automatic map selection")
                automaticCheck: false
                checked: !page.pinnedMap
                enabled: !page.busy && !page.checking && (!!page.pinnedMap || !!page.preferredMap)
                onClicked: page.mapSelected(checked ? page.preferredMap : "")
            }
            Label {
                x: Theme.horizontalPageMargin
                width: parent.width - 2*x
                color: Theme.secondaryColor
                font.pixelSize: Theme.fontSizeSmall
                wrapMode: Text.Wrap
                text: page.feedback || page.folder
            }
        }
        ViewPlaceholder {
            enabled: page.ready && !page.checking && !page.maps.length
            text: page.navigation.tr("Keine Karten installiert", "No maps installed")
        }
        delegate: ListItem {
            id: mapRow
            width: list.width
            contentHeight: card.height + 2 * Theme.paddingMedium
            enabled: !page.busy && !page.checking
            RemorseItem { id: remorse }
            onClicked: {
                if (modelData.format === "PMTiles") {
                    pageStack.push(Qt.resolvedUrl("WorldMapsPage.qml"), {
                        navigation: page.navigation, region: modelData, library: page
                    })
                }
            }
            Rectangle {
                anchors.fill: parent
                anchors.leftMargin: Theme.paddingMedium
                anchors.rightMargin: Theme.paddingMedium
                radius: Theme.paddingMedium
                color: Theme.rgba(page.preferredMap === modelData.path ? Theme.highlightColor : Theme.primaryColor, 0.09)
                z: -1
            }
            Column {
                id: card
                x: Theme.horizontalPageMargin
                y: Theme.paddingMedium
                width: parent.width - 2*x - deleteButton.width
                spacing: Theme.paddingSmall
                Label {
                    width: parent.width
                    wrapMode: Text.Wrap
                    font.bold: true
                    color: page.preferredMap === modelData.path ? Theme.highlightColor : Theme.primaryColor
                    text: modelData.title + (modelData.format === "PMTiles" ? "  ›" : "")
                }
                Label {
                    width: parent.width
                    font.pixelSize: Theme.fontSizeSmall
                    color: Theme.secondaryColor
                    wrapMode: Text.Wrap
                    text: modelData.format
                          + "  ·  " + page.sizeText(modelData.bytes)
                          + (page.preferredMap === modelData.path ? "  ·  " + page.navigation.tr("Aktive Karte", "Active map") : "")
                }
                Label {
                    width: parent.width
                    font.pixelSize: Theme.fontSizeSmall
                    color: Theme.secondaryColor
                    wrapMode: Text.Wrap
                    text: "POI  ·  " + page.dateText(modelData.poi_date)
                          + (modelData.routing_update ? "  ·  " + page.navigation.tr("Routingindex aktualisieren", "Update routing index")
                             : modelData.routing ? "  ·  Offline-Routing ✓" : "")
                }
            }
            IconButton {
                id: deleteButton
                anchors.right: parent.right
                anchors.rightMargin: Theme.horizontalPageMargin
                anchors.verticalCenter: parent.verticalCenter
                icon.source: "image://theme/icon-m-delete"
                Accessible.name: page.navigation.tr("Karte löschen", "Delete map")
                onClicked: {
                    var path = modelData.path
                    remorse.execute(mapRow, page.navigation.tr("Karte löschen", "Delete map") + " · " + modelData.title,
                                    function() { page.deleteMap(path) })
                }
            }
        }
        VerticalScrollDecorator {}
    }
}
