import QtQuick 2.6
import Sailfish.Silica 1.0
import Sailfish.Pickers 1.0
import io.thp.pyotherside 1.5

Page {
    id: page
    property var navigation
    property bool ready: false
    property bool busy: false
    property var tracks: []
    property string message: ""

    function loadFile(path) {
        if (!ready || busy) return
        busy = true
        message = ""
        tracks = []
        backend.call("gpx_tracks.load_tracks", [path, navigation.carNavigation ? "foot" : navigation.travelMode],
                     function(result) {
            page.busy = false
            if (result && result.tracks) page.tracks = result.tracks
            else page.message = result && result.error ? result.error : "GPX-Datei konnte nicht geöffnet werden."
        })
    }

    function exportRoute() {
        if (!ready || busy || !navigation.route) return
        busy = true
        message = ""
        backend.call("gpx_tracks.export_track", [navigation.route,
                     navigation.destination ? navigation.destination.label : ""], function(result) {
            page.busy = false
            page.message = result && result.path ? "Gespeichert unter " + result.path
                         : result && result.error ? result.error : "GPX-Export fehlgeschlagen."
        })
    }

    Python {
        id: backend
        Component.onCompleted: {
            addImportPath(Qt.resolvedUrl("../python"))
            importModule("gpx_tracks", function() { page.ready = true })
        }
        onError: {
            page.busy = false
            page.message = "GPX-Funktion zurzeit nicht verfügbar."
        }
    }

    Component {
        id: filePicker
        FilePickerPage {
            allowedOrientations: page.allowedOrientations
            nameFilters: ["*.gpx", "*.GPX"]
            onSelectedContentPropertiesChanged: {
                if (selectedContentProperties && selectedContentProperties.filePath)
                    page.loadFile(selectedContentProperties.filePath)
            }
        }
    }

    Component {
        id: saveRecording
        Dialog {
            id: saveDialog
            allowedOrientations: page.allowedOrientations
            canAccept: name.text.trim().length > 0
            onAccepted: page.navigation.manageTrack("save", name.text)
            Column {
                width: parent.width
                DialogHeader { title: "Speichern unter"; acceptText: "Speichern" }
                TextField {
                    id: name
                    width: parent.width
                    label: "Dateiname"
                    placeholderText: "z. B. Radtour am Rhein"
                    maximumLength: 100
                    EnterKey.enabled: name.text.trim().length > 0
                    EnterKey.iconSource: "image://theme/icon-m-enter-accept"
                    EnterKey.onClicked: saveDialog.accept()
                }
            }
        }
    }

    Component {
        id: discardRecording
        Dialog {
            allowedOrientations: page.allowedOrientations
            onAccepted: page.navigation.manageTrack("discard")
            Column {
                width: parent.width
                DialogHeader { title: "Aufzeichnung abbrechen"; acceptText: "Verwerfen"; cancelText: "Behalten" }
                Label {
                    x: Theme.horizontalPageMargin
                    width: parent.width - 2 * x
                    wrapMode: Text.Wrap
                    text: "Die bisher erfassten GPS-Punkte dieser Aufzeichnung werden verworfen."
                }
            }
        }
    }

    SilicaFlickable {
        anchors.fill: parent
        contentHeight: contents.height
        VerticalScrollDecorator {}
        Column {
            id: contents
            width: parent.width
            spacing: Theme.paddingMedium
            PageHeader { title: "GPX-Tracks" }
            SectionHeader { text: "Strecke aufzeichnen" }
            Button {
                anchors.horizontalCenter: parent.horizontalCenter
                text: page.navigation.trackRecording.active ? "Pause"
                    : page.navigation.trackRecording.pending ? "Fortsetzen" : "Aufzeichnen"
                enabled: page.navigation.trackRecorderReady && !page.navigation.trackCommandBusy
                onClicked: page.navigation.manageTrack(page.navigation.trackRecording.active ? "pause" : "record")
            }
            Button {
                anchors.horizontalCenter: parent.horizontalCenter
                text: "Speichern unter …"
                visible: !!page.navigation.trackRecording.pending
                enabled: !page.navigation.trackCommandBusy && page.navigation.trackRecording.count > 0
                onClicked: pageStack.push(saveRecording)
            }
            Button {
                anchors.horizontalCenter: parent.horizontalCenter
                text: "Aufzeichnung abbrechen"
                visible: !!page.navigation.trackRecording.pending
                enabled: !page.navigation.trackCommandBusy
                onClicked: pageStack.push(discardRecording)
            }
            Label {
                x: Theme.horizontalPageMargin
                width: parent.width - 2 * x
                wrapMode: Text.Wrap
                visible: text !== ""
                text: page.navigation.trackMessage || (page.navigation.trackRecording.pending
                    ? (page.navigation.trackRecording.active ? "Aufzeichnung läuft" : "Aufzeichnung pausiert")
                                      + " · " + page.navigation.trackRecording.count + " GPS-Punkte" : "")
            }
            SectionHeader { text: "GPX importieren und exportieren" }
            Button {
                anchors.horizontalCenter: parent.horizontalCenter
                text: "GPX-Datei öffnen"
                enabled: page.ready && !page.busy
                onClicked: pageStack.push(filePicker)
            }
            Button {
                anchors.horizontalCenter: parent.horizontalCenter
                text: "Aktuelle Route exportieren"
                enabled: page.ready && !page.busy && !!page.navigation.route
                onClicked: page.exportRoute()
            }
            Label {
                x: Theme.horizontalPageMargin
                width: parent.width - 2 * x
                wrapMode: Text.Wrap
                visible: text !== ""
                text: page.busy ? "GPX-Datei wird verarbeitet …" : page.message
            }
            SectionHeader {
                text: "Tracks und Routen"
                visible: page.tracks.length > 0
            }
            Repeater {
                model: page.tracks
                BackgroundItem {
                    width: contents.width
                    height: trackInfo.height + 2 * Theme.paddingSmall
                    onClicked: {
                        page.navigation.loadGpxTrack(modelData)
                        pageStack.pop()
                    }
                    Column {
                        id: trackInfo
                        x: Theme.horizontalPageMargin
                        y: Theme.paddingSmall
                        width: parent.width - 2 * x
                        Label {
                            width: parent.width
                            wrapMode: Text.Wrap
                            textFormat: Text.PlainText
                            text: modelData.name
                        }
                        Label {
                            color: Theme.secondaryColor
                            text: (modelData.distance / 1000).toLocaleString(Qt.locale("de_DE"), "f", 1) + " km"
                                + " · " + (modelData.profile === "bike" ? "Fahrrad" : modelData.profile === "car" ? "Auto" : "Zu Fuß")
                        }
                    }
                }
            }
        }
    }
}
