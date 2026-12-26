import QtQuick 2.6
import QtQuick.Window 2.2
import QtPositioning 5.2
import QtSensors 5.0
import Sailfish.Silica 1.0
import Sailfish.Pickers 1.0
import io.thp.pyotherside 1.5

Page {
    id: page
    property var navigation
    property var caches: []
    property var searchBounds: []
    property real searchRadius: 1
    property var sourceMapPage: null
    property bool onlineReady: false
    property bool keySet: false
    property var offlineCaches: []
    property bool viewingOffline: false
    property bool hintRevealed: false
    readonly property bool selectedSaved: !!selected && offlineCaches.some(function(entry) {
        return entry.code === selected.code && entry.source === selected.source
    })
    property var selected: null
    property bool ready: false
    property bool loading: false
    property string message: ""
    readonly property var origin: navigation && navigation.fix
        ? QtPositioning.coordinate(navigation.fix.lat, navigation.fix.lon) : null
    readonly property var target: selected ? QtPositioning.coordinate(selected.lat, selected.lon) : null
    readonly property real distance: origin && target ? origin.distanceTo(target) : NaN
    readonly property real direction: origin && target && isFinite(compass.heading)
        ? origin.azimuthTo(target) - compass.heading - Screen.angleBetween(Screen.nativeOrientation, Screen.orientation)
        : NaN
    signal cachesImported(var entries)
    signal cacheSelected(var entry)
    signal showOnMap(var entry)
    signal showSearchOnMap(real latitude, real longitude, real radius)

    onSelectedChanged: hintRevealed = false

    function replaceEntries(entries, offline) {
        viewingOffline = !!offline
        caches = entries
        selected = null
        cachesImported(entries)
    }

    function searchOnline() {
        loading = true
        message = ""
        backend.call("opencaching.search", [searchBounds, searchRadius], function(result) {
            page.loading = false
            if (result && result.caches) {
                page.replaceEntries(result.caches)
                page.message = result.caches.length
                    ? result.caches.length + " Caches von Opencaching.de"
                      + (result.more ? " · Weitere Treffer verfügbar. Wähle einen kleineren Umkreis." : "")
                    : "Keine aktiven Caches in diesem Ausschnitt gefunden."
                if (result.caches.length && !result.more) {
                    page.cacheSelected(result.caches[0])
                    page.showSearchOnMap((page.searchBounds[0] + page.searchBounds[2]) / 2,
                                         (page.searchBounds[1] + page.searchBounds[3]) / 2,
                                         page.searchRadius)
                }
            } else {
                page.message = result && result.error ? result.error : "Online-Suche fehlgeschlagen."
            }
        })
    }

    function changeOffline() {
        loading = true
        backend.call("opencaching.set_offline", [selected, !selectedSaved], function(result) {
            page.loading = false
            if (result && result.caches) {
                page.offlineCaches = result.caches
                var saved = page.selectedSaved
                if (page.viewingOffline && !saved)
                    page.replaceEntries(page.offlineCaches, true)
                page.message = saved ? "Cache offline gespeichert." : "Cache aus Offline-Liste entfernt."
            } else {
                page.message = result && result.error ? result.error : "Offline-Liste konnte nicht gespeichert werden."
            }
        })
    }

    Compass {
        id: compass
        active: !!page.selected && page.status === PageStatus.Active && Qt.application.state === Qt.ApplicationActive
        dataRate: 10
        property real heading: NaN
        onActiveChanged: if (!active) heading = NaN
        onReadingChanged: {
            if (!active || !reading || !isFinite(reading.azimuth))
                return
            var azimuth = reading.azimuth
            heading = isFinite(heading) ? (heading + 0.3 * (((azimuth - heading + 540) % 360) - 180) + 360) % 360
                                        : azimuth
        }
    }

    Python {
        id: backend
        Component.onCompleted: {
            addImportPath(Qt.resolvedUrl("../python"))
            importModule("gpx_tracks", function() { page.ready = true })
            importModule("opencaching", function() {
                call("opencaching.has_key", [], function(value) {
                    page.keySet = !!value
                    page.onlineReady = true
                })
                call("opencaching.offline_entries", [], function(entries) {
                    page.offlineCaches = entries || []
                    if (!page.caches.length && !page.selected && page.offlineCaches.length)
                        page.replaceEntries(page.offlineCaches, true)
                })
            })
        }
        onError: {
            page.loading = false
            page.message = "Geocache-GPX konnte nicht gelesen werden."
        }
    }

    Component {
        id: keyDialog
        Dialog {
            allowedOrientations: page.allowedOrientations
            canAccept: apiKey.text.trim().length > 0
            onAccepted: backend.call("opencaching.save_key", [apiKey.text], function(result) {
                if (result && result.ok) {
                    page.keySet = true
                    page.message = "Opencaching-Schlüssel gespeichert."
                } else {
                    page.message = result && result.error ? result.error : "Schlüssel konnte nicht gespeichert werden."
                }
            })
            Column {
                width: parent.width
                DialogHeader { title: "Opencaching-API-Schlüssel" }
                TextField {
                    id: apiKey
                    width: parent.width
                    label: "Consumer Key"
                    echoMode: TextInput.Password
                    inputMethodHints: Qt.ImhNoPredictiveText
                }
                Button {
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: "Schlüssel beantragen"
                    onClicked: Qt.openUrlExternally("https://www.opencaching.de/okapi/signup.html")
                }
            }
        }
    }

    Component {
        id: picker
        FilePickerPage {
            allowedOrientations: page.allowedOrientations
            nameFilters: ["*.gpx", "*.GPX"]
            onSelectedContentPropertiesChanged: {
                if (!selectedContentProperties || !selectedContentProperties.filePath || page.loading)
                    return
                page.loading = true
                page.message = ""
                backend.call("gpx_tracks.load_caches", [selectedContentProperties.filePath], function(result) {
                    page.loading = false
                    if (result && result.caches) {
                        page.replaceEntries(result.caches)
                    } else {
                        page.message = result && result.error ? result.error : "GPX-Import fehlgeschlagen."
                    }
                })
            }
        }
    }

    SilicaListView {
        id: cacheList
        anchors.fill: parent
        model: page.caches
        PullDownMenu {
            MenuItem {
                text: "Opencaching-Schlüssel"
                enabled: page.onlineReady && !page.loading
                onClicked: pageStack.push(keyDialog)
            }
            MenuItem {
                text: "Offline gespeicherte Caches"
                enabled: !page.loading
                onClicked: {
                    page.replaceEntries(page.offlineCaches, true)
                    page.message = page.offlineCaches.length ? "" : "Keine Offline-Caches gespeichert."
                }
            }
        }
        header: Column {
            width: parent.width
            spacing: Theme.paddingMedium
            PageHeader { title: "Geocaching" }
            Button {
                anchors.horizontalCenter: parent.horizontalCenter
                text: "Geocache-GPX öffnen"
                enabled: page.ready && !page.loading
                onClicked: pageStack.push(picker)
            }
            ComboBox {
                width: parent.width
                label: "Suchumkreis"
                description: "Um die Kartenmitte"
                enabled: !page.loading
                currentIndex: [1, 2, 5, 10].indexOf(page.searchRadius)
                menu: ContextMenu {
                    Repeater {
                        model: [1, 2, 5, 10]
                        MenuItem {
                            text: modelData + " km"
                            onClicked: page.searchRadius = modelData
                        }
                    }
                }
            }
            Button {
                anchors.horizontalCenter: parent.horizontalCenter
                text: "Caches hier suchen"
                enabled: page.onlineReady && !page.loading && page.searchBounds.length === 4
                onClicked: {
                    if (page.keySet) page.searchOnline()
                    else pageStack.push(keyDialog)
                }
            }
            Button {
                anchors.horizontalCenter: parent.horizontalCenter
                text: "Wegpunkte auf der Karte zeigen"
                visible: page.caches.length > 0
                enabled: !page.loading
                onClicked: {
                    page.cacheSelected(page.selected || page.caches[0])
                    page.showOnMap(null)
                }
            }
            Label {
                x: Theme.horizontalPageMargin
                width: parent.width - 2 * x
                visible: text !== ""
                wrapMode: Text.Wrap
                text: page.loading ? "Wird geladen …" : page.message
            }
            Column {
                x: Theme.horizontalPageMargin
                width: parent.width - 2 * x
                spacing: Theme.paddingSmall
                visible: !!page.selected
                Label {
                    width: parent.width
                    wrapMode: Text.Wrap
                    textFormat: Text.PlainText
                    font.pixelSize: Theme.fontSizeLarge
                    text: page.selected ? page.selected.name : ""
                }
                Label {
                    width: parent.width
                    wrapMode: Text.Wrap
                    textFormat: Text.PlainText
                    font.pixelSize: Theme.fontSizeSmall
                    visible: text !== ""
                    text: page.selected ? [page.selected.code, page.selected.kind].filter(function(value) {
                        return value !== ""
                    }).join(" · ") : ""
                }
                Item {
                    width: parent.width
                    height: Theme.itemSizeLarge
                    visible: isFinite(page.direction)
                    Label {
                        anchors.centerIn: parent
                        font.pixelSize: Theme.itemSizeLarge * 0.72
                        color: Theme.highlightColor
                        text: "⬆"
                        rotation: isFinite(page.direction) ? page.direction : 0
                    }
                }
                Label {
                    width: parent.width
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.Wrap
                    text: isFinite(page.distance)
                        ? (page.distance < 1000 ? Math.round(page.distance) + " m"
                           : (page.distance / 1000).toFixed(2) + " km") + " Luftlinie"
                          + (isFinite(page.direction) ? "" : " · Warte auf Kompass")
                        : "Warte auf GPS-Position …"
                }
                Button {
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: "Auf der Karte zeigen"
                    onClicked: page.showOnMap(page.selected)
                }
                Button {
                    anchors.horizontalCenter: parent.horizontalCenter
                    visible: !!page.selected && page.selected.source === "opencaching.de"
                    enabled: !page.loading
                    text: page.selectedSaved ? "Offline-Kopie entfernen" : "Offline speichern"
                    onClicked: page.changeOffline()
                }
                Button {
                    anchors.horizontalCenter: parent.horizontalCenter
                    visible: !!page.selected && page.selected.hint !== "" && !page.hintRevealed
                    text: "Hinweis anzeigen"
                    onClicked: page.hintRevealed = true
                }
                Label {
                    width: parent.width
                    wrapMode: Text.Wrap
                    textFormat: Text.PlainText
                    visible: text !== ""
                    text: page.selected && page.selected.hint && page.hintRevealed ? "Hinweis\n" + page.selected.hint : ""
                }
                Label {
                    width: parent.width
                    wrapMode: Text.Wrap
                    textFormat: Text.PlainText
                    visible: text !== ""
                    text: page.selected ? page.selected.description : ""
                }
                Label {
                    width: parent.width
                    wrapMode: Text.Wrap
                    textFormat: Text.PlainText
                    font.pixelSize: Theme.fontSizeSmall
                    visible: text !== ""
                    text: page.selected && page.selected.source ? (page.selected.attribution || "Opencaching.de") : ""
                }
                Button {
                    anchors.horizontalCenter: parent.horizontalCenter
                    visible: !!page.selected && !!page.selected.url
                    text: "Auf Opencaching.de öffnen"
                    onClicked: Qt.openUrlExternally(page.selected.url)
                }
            }
            SectionHeader { text: "Wegpunkte (" + page.caches.length + ")" }
        }
        delegate: ListItem {
            width: ListView.view.width
            contentHeight: Theme.itemSizeMedium
            onClicked: {
                page.selected = modelData
                page.navigation.enabledGps = true
                page.cacheSelected(modelData)
                cacheList.positionViewAtBeginning()
            }
            Label {
                anchors.verticalCenter: parent.verticalCenter
                x: Theme.horizontalPageMargin
                width: parent.width - 2 * x
                elide: Text.ElideRight
                textFormat: Text.PlainText
                text: modelData.name + (modelData.code && modelData.code !== modelData.name ? " · " + modelData.code : "")
            }
        }
        VerticalScrollDecorator {}
    }
}
