import QtQuick 2.0
import Sailfish.Silica 1.0
import io.thp.pyotherside 1.5

Page {
    id: page
    property string preferredMap: ""
    property string pinnedMap: ""
    property string folder: ""
    property var maps: []
    property string status: ""
    property bool onlineChecked: false
    property bool checking: false
    property bool busy: false
    property var selectedPaths: []
    property int availableUpdates: 0
    property int updateIndex: 0
    property var updateQueue: []
    property var failedUpdates: []
    property string progressStage: ""
    property real received: 0
    property real total: 0
    readonly property bool updating: busy && updateQueue.length > 0
    signal mapSelected(string path)
    signal mapChanged(string oldPath, string path)
    backNavigation: !busy

    function dateText(date) {
        if (!date)
            return "unbekannt"
        var parts = date.split("-")
        return parts[2] + "." + parts[1] + "." + parts[0]
    }

    function refresh(online) {
        checking = true
        python.call("map_library.list_maps", [preferredMap, online], function(result) {
            page.checking = false
            if (result && result.maps) {
                page.maps = result.maps.sort(function(a, b) {
                    return Number(b.can_update) - Number(a.can_update)
                           || a.filename.localeCompare(b.filename)
                })
                var candidates = page.maps.filter(function(item) { return item.can_update })
                page.availableUpdates = candidates.length
                page.selectedPaths = page.selectedPaths.filter(function(path) {
                    return candidates.some(function(item) { return item.path === path })
                })
                page.folder = result.folder
                page.onlineChecked = online && !result.online_error
                if (result.online_error)
                    page.status = result.online_error
            }
        })
    }

    function setSelected(path, selected) {
        var paths = selectedPaths.filter(function(candidate) { return candidate !== path })
        if (selected)
            paths.push(path)
        selectedPaths = paths
    }

    function startUpdates() {
        if (busy || checking)
            return
        updateQueue = maps.filter(function(item) {
            return item.can_update && selectedPaths.indexOf(item.path) !== -1
        })
        if (!updateQueue.length)
            return
        updateIndex = 0
        failedUpdates = []
        status = ""
        busy = true
        updateNext()
    }

    function updateNext() {
        if (updateIndex === updateQueue.length) {
            var completed = updateQueue.length - failedUpdates.length
            status = completed + " von " + updateQueue.length + " Karten aktualisiert."
            if (failedUpdates.length)
                status += "\n" + failedUpdates.join("\n")
            busy = false
            updateQueue = []
            refresh(onlineChecked)
            return
        }

        var item = updateQueue[updateIndex]
        received = total = 0
        progressStage = "Wird vorbereitet …"
        python.call("map_library.update_map", [item.path, item.archive], function(result) {
            if (result && result.path && !result.error) {
                page.setSelected(item.path, false)
                page.mapChanged(item.path, result.path)
            } else {
                page.failedUpdates.push(item.filename + " · "
                                        + (result && result.error ? result.error : "Update fehlgeschlagen."))
            }
            page.updateIndex++
            page.updateNext()
        })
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
                page.status = "Karte gelöscht."
                page.refresh(page.onlineChecked)
            } else page.status = result && result.error || "Karte konnte nicht gelöscht werden."
        })
    }

    function moveMap(item) {
        if (checking || busy)
            return
        busy = true
        status = "Karte wird verschoben …"
        python.call("map_library.move_map", [item.path], function(result) {
            page.busy = false
            if (!result || result.error) {
                page.status = result && result.error ? result.error : "Karte konnte nicht verschoben werden."
                return
            }
            if (page.preferredMap === item.path)
                page.preferredMap = result.path
            page.mapChanged(item.path, result.path)
            page.status = "Karte verschoben."
            page.refresh(page.onlineChecked)
        })
    }

    function changeFolder(value) {
        busy = true
        python.call("map_library.set_folder", [value], function(result) {
            page.busy = false
            if (!result || result.error) {
                page.status = result && result.error ? result.error : "Kartenordner konnte nicht gespeichert werden."
                return
            }
            page.folder = result.folder
            page.status = ""
            page.refresh(page.onlineChecked)
        })
    }

    Python {
        id: python
        Component.onCompleted: {
            addImportPath(Qt.resolvedUrl("../python"))
            setHandler("mapDownloadProgress", function(stage, current, expected) {
                if (page.updating) {
                    page.progressStage = stage
                    page.received = current
                    page.total = expected
                }
            })
            importModule("map_library", function() { page.refresh(false) })
        }
        onError: {
            page.checking = false
            page.busy = false
            page.updateQueue = []
            page.status = "Kartenverwaltung konnte den Vorgang nicht abschließen."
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
                DialogHeader { title: "Kartenordner" }
                TextField {
                    id: folderInput
                    width: parent.width
                    text: page.folder
                    label: "Ordnername oder vollständiger Pfad"
                    placeholderText: "OsmAnd-Karten"
                    inputMethodHints: Qt.ImhNoPredictiveText
                }
                Label {
                    x: Theme.horizontalPageMargin
                    width: parent.width - 2 * x
                    wrapMode: Text.Wrap
                    font.pixelSize: Theme.fontSizeSmall
                    text: "Ein Ordnername ohne vollständigen Pfad legt den Ordner unter Dokumente an."
                }
            }
        }
    }

    SilicaListView {
        anchors.top: parent.top
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: updatePanel.top
        clip: true
        model: page.maps
        header: Column {
            width: parent.width
            spacing: Theme.paddingSmall
            PageHeader { title: "Installierte Karten" }
            Button {
                anchors.horizontalCenter: parent.horizontalCenter
                text: page.pinnedMap ? "Automatische Kartenauswahl" : "Kartenauswahl automatisch"
                enabled: !page.busy && !page.checking && page.pinnedMap !== ""
                onClicked: {
                    page.mapSelected("")
                    pageStack.pop()
                }
            }
            Label {
                x: Theme.horizontalPageMargin
                width: parent.width - 2 * x
                wrapMode: Text.WrapAnywhere
                font.pixelSize: Theme.fontSizeSmall
                text: page.folder
            }
            Row {
                anchors.horizontalCenter: parent.horizontalCenter
                width: parent.width - 2 * Theme.horizontalPageMargin
                spacing: Theme.paddingSmall
                Button {
                    width: (parent.width - parent.spacing) / 2
                    text: "Kartenordner"
                    enabled: !page.busy && !page.checking && page.folder !== ""
                    onClicked: pageStack.push(editFolder)
                }
                Button {
                    width: (parent.width - parent.spacing) / 2
                    text: "Online vergleichen"
                    visible: false
                    enabled: !page.busy && !page.checking && page.maps.length > 0
                    onClicked: {
                        page.status = ""
                        page.refresh(true)
                    }
                }
            }
            Label {
                x: Theme.horizontalPageMargin
                width: parent.width - 2 * x
                wrapMode: Text.Wrap
                visible: text !== ""
                font.pixelSize: Theme.fontSizeSmall
                text: page.checking ? "Karten werden geprüft …" : page.status
            }
        }

        ViewPlaceholder {
            enabled: !page.checking && page.maps.length === 0
            text: "Keine Karten installiert"
        }

        delegate: ListItem {
            id: mapRow
            RemorseItem { id: remorse }
            width: ListView.view.width
            contentHeight: card.implicitHeight + 2 * Theme.paddingSmall
            enabled: !page.busy && !page.checking
            onClicked: {
                if ((modelData.version !== null || modelData.format === "PMTiles") && page.pinnedMap !== modelData.path) {
                    page.mapSelected(modelData.path)
                    pageStack.pop()
                }
            }

            Column {
                id: card
                x: Theme.horizontalPageMargin
                y: Theme.paddingSmall
                width: parent.width - 2 * Theme.horizontalPageMargin
                spacing: Theme.paddingSmall

                Row {
                    width: parent.width
                    spacing: Theme.paddingSmall

                    BackgroundItem {
                        id: updateCheck
                        visible: modelData.can_update
                        width: Theme.itemSizeExtraSmall
                        height: Theme.itemSizeExtraSmall
                        property bool checked: page.selectedPaths.indexOf(modelData.path) !== -1
                        Accessible.role: Accessible.CheckBox
                        Accessible.checked: checked
                        Accessible.name: modelData.filename + " zur Aktualisierung auswählen"
                        onClicked: page.setSelected(modelData.path, !checked)

                        Rectangle {
                            anchors.centerIn: parent
                            width: Theme.iconSizeSmall
                            height: width
                            radius: Theme.paddingSmall / 2
                            color: updateCheck.checked ? Theme.highlightBackgroundColor : "transparent"
                            border.color: updateCheck.checked ? Theme.highlightColor : Theme.secondaryColor

                            Image {
                                anchors.centerIn: parent
                                width: parent.width - Theme.paddingSmall
                                height: width
                                source: "image://theme/icon-s-checkmark"
                                visible: updateCheck.checked
                            }
                        }
                    }

                    Label {
                        width: parent.width - deleteButton.width - parent.spacing
                               - (updateCheck.visible ? updateCheck.width + parent.spacing : 0)
                        text: modelData.filename.replace(/\.(obf|pmtiles)$/i, "").replace(/_europe$/i, "").replace(/_/g, " · ")
                        wrapMode: Text.WrapAnywhere
                        font.pixelSize: Theme.fontSizeMedium
                    }
                    IconButton {
                        id: deleteButton
                        icon.source: "image://theme/icon-m-delete"
                        Accessible.name: "Karte löschen"
                        onClicked: {
                            var path = modelData.path
                            remorse.execute(mapRow, "Kartendatei löschen (auch für OsmSail+)", function() { page.deleteMap(path) })
                        }
                    }
                }

                Label {
                    width: parent.width
                    wrapMode: Text.Wrap
                    font.pixelSize: Theme.fontSizeSmall
                    color: Theme.secondaryColor
                    text: (modelData.format === "PMTiles" ? "PMTiles" : "Datenstand " + page.dateText(modelData.date))
                          + (modelData.version !== null ? " · OBF " + modelData.version : "")
                          + (page.pinnedMap === modelData.path ? " · Aktive Karte" : "")
                }

                Label {
                    width: parent.width
                    wrapMode: Text.Wrap
                    visible: page.onlineChecked
                    font.pixelSize: Theme.fontSizeSmall
                    color: modelData.update_status === "current" ? "#4caf50"
                           : modelData.can_update ? "#ff9800" : Theme.secondaryColor
                    text: modelData.online_date
                          ? (modelData.can_update ? "Update verfügbar"
                             : modelData.update_status === "current" ? "Aktuell" : "Lokal neuer")
                            + " · Online " + page.dateText(modelData.online_date)
                          : "Kein Online-Datenstand gefunden"
                }

                Button {
                    visible: modelData.can_move
                    text: "In Kartenordner verschieben"
                    onClicked: page.moveMap(modelData)
                }
            }
        }
        VerticalScrollDecorator {}
    }

    Column {
        id: updatePanel
        width: parent.width
        anchors.bottom: parent.bottom
        spacing: Theme.paddingSmall

        SectionHeader {
            visible: page.availableUpdates > 0 || page.updating
            text: page.updating ? "Karte " + (page.updateIndex + 1) + " von " + page.updateQueue.length
                  : page.availableUpdates + " Karten mit Update"
        }

        Row {
            anchors.horizontalCenter: parent.horizontalCenter
            width: parent.width - 2 * Theme.horizontalPageMargin
            spacing: Theme.paddingSmall
            visible: page.availableUpdates > 0 && !page.updating

            Button {
                width: (parent.width - parent.spacing) / 2
                text: page.selectedPaths.length === page.availableUpdates ? "Auswahl aufheben" : "Alle auswählen"
                enabled: !page.checking && !page.busy
                onClicked: page.selectedPaths = page.selectedPaths.length === page.availableUpdates ? []
                           : page.maps.filter(function(item) { return item.can_update })
                                      .map(function(item) { return item.path })
            }

            Button {
                width: (parent.width - parent.spacing) / 2
                text: "Aktualisieren (" + page.selectedPaths.length + ")"
                enabled: !page.checking && !page.busy && page.selectedPaths.length > 0
                onClicked: page.startUpdates()
            }
        }

        Label {
            x: Theme.horizontalPageMargin
            width: parent.width - 2 * x
            visible: page.updating
            wrapMode: Text.WrapAnywhere
            font.pixelSize: Theme.fontSizeSmall
            text: page.updating && page.updateIndex < page.updateQueue.length ? page.updateQueue[page.updateIndex].filename + "\n" + page.progressStage
                  + (page.total > 0 ? " · " + Math.floor(100 * page.received / page.total) + " %" : "") : ""
        }

        ProgressBar {
            width: parent.width
            visible: page.updating
            minimumValue: 0
            maximumValue: page.total > 0 ? page.total : 1
            value: page.total > 0 ? page.received : 0
            indeterminate: page.total <= 0
        }
    }
}
