import QtQuick 2.0
import Sailfish.Silica 1.0

Page {
    id: page
    property var navigation
    property var camera: null
    property var sighting: null
    property var providers: []
    property string reportKind: ""
    property bool loading: true
    property int request: 0
    property bool sendingGone: false
    property bool goneSent: false
    property string goneResult: ""
    readonly property bool canMarkGone: !!(sighting && camera && camera[4])
                                        && ["Roadstr", "OpenBlitzer"].indexOf(camera[2]) !== -1
    readonly property var candidates: providers.filter(function(entry) { return entry.state === "missing" })
    readonly property var statusLabels: ({
        present: "Meldung vorhanden", missing: "Keine passende Meldung gefunden",
        unsupported: "Meldetyp wird hier nicht unterstützt", no_key: "API-Schlüssel fehlt",
        disabled: "In den Einstellungen deaktiviert", unknown: "Aktueller Stand nicht prüfbar", read_only: "Nur Anzeige · hier kein Treffer bekannt",
        submitted: "Gesendet"
    })

    Component.onCompleted: {
        reportKind = navigation.reportKind(camera)
        refresh()
    }

    function refresh() {
        var token = ++request
        loading = true
        providers = []
        var location = camera ? navigation.startForMap(camera[0], camera[1]) : sighting
        navigation.reportStatus(location, reportKind, camera, function(rows) {
            if (token !== request) return
            providers = rows
            loading = false
        })
    }

    function sent(results) {
        if (!results) return
        providers = providers.map(function(entry) {
            var successful = results.filter(function(result) {
                return result.provider === entry.provider && result.status && !result.error
            })
            return successful.length
                ? {provider: entry.provider, state: successful[0].existing ? "present" : "submitted"}
                : entry
        })
    }

    RemorsePopup { id: goneRemorse }

    SilicaFlickable {
        anchors.fill: parent
        contentHeight: contents.height + Theme.paddingLarge
        Column {
            id: contents
            width: parent.width
            spacing: Theme.paddingMedium

            PageHeader {
                title: page.camera && page.camera[6] ? page.camera[6].label :
                       page.camera ? page.navigation.reportLabel(page.reportKind) : "Sichtung melden"
            }
            ComboBox {
                width: parent.width
                visible: !page.camera
                label: "Meldetyp"
                menu: ContextMenu {
                    Repeater {
                        model: page.navigation.reportKinds
                        MenuItem { text: modelData.label }
                    }
                }
                onCurrentIndexChanged: {
                    if (currentIndex < 0 || !page.navigation || !page.reportKind) return
                    var kind = page.navigation.reportKinds[currentIndex].id
                    if (kind === page.reportKind) return
                    page.reportKind = kind
                    page.refresh()
                }
            }
            DetailItem {
                visible: !!(page.camera && page.camera[6] && page.camera[6].speedLimit)
                label: "Gemeldetes Tempolimit"
                value: visible ? page.camera[6].speedLimit + " km/h" : ""
            }
            SectionHeader { text: "Anbieter" }
            BusyIndicator {
                anchors.horizontalCenter: parent.horizontalCenter
                running: page.loading
                visible: running
            }
            Repeater {
                model: page.providers
                delegate: DetailItem {
                    label: modelData.provider
                    value: page.statusLabels[modelData.state]
                }
            }
            Label {
                x: Theme.horizontalPageMargin
                width: parent.width - 2 * x
                wrapMode: Text.Wrap
                visible: !page.loading && (!page.sighting || !page.candidates.length)
                text: !page.sighting ? "Zum Melden ist ein genauer GPS-Standort nahe der Sichtung nötig."
                                     : "Aktuell ist kein weiterer Empfänger für diese Meldung verfügbar."
            }
            Button {
                anchors.horizontalCenter: parent.horizontalCenter
                text: "An alle verfügbaren Anbieter melden"
                enabled: !page.loading && !page.sendingGone && !page.goneSent
                         && !!page.sighting && page.candidates.length > 0
                onClicked: {
                    var location = {lat: page.sighting.lat, lon: page.sighting.lon,
                                    observed: page.sighting.observed, kind: page.reportKind}
                    pageStack.push(Qt.resolvedUrl("CameraReportPage.qml"), {
                        navigation: page.navigation, allowedOrientations: page.allowedOrientations,
                        sighting: location, recipients: page.candidates,
                        reportDone: function(results) { page.sent(results) }
                    })
                }
            }
            Button {
                anchors.horizontalCenter: parent.horizontalCenter
                visible: page.canMarkGone
                enabled: !page.sendingGone && !page.goneSent
                text: page.sendingGone ? "Wird gesendet …" : "Nicht mehr da"
                onClicked: goneRemorse.execute("Als nicht mehr da melden", function() {
                    page.sendingGone = true
                    var action = {provider: page.camera[2], id: page.camera[4],
                                  kind: page.reportKind, gone: true}
                    page.navigation.contribute(page.sighting, [action], function(results) {
                        page.sendingGone = false
                        var result = results && results[0]
                        page.goneSent = !!(result && result.status && !result.error)
                        page.goneResult = result ? result.error || result.status : "Keine Antwort beim Senden."
                    })
                })
            }
            Label {
                x: Theme.horizontalPageMargin
                width: parent.width - 2 * x
                wrapMode: Text.Wrap
                visible: text !== ""
                text: page.goneResult
            }
            Button {
                anchors.horizontalCenter: parent.horizontalCenter
                text: "Gespeicherte Sichtungen"
                onClicked: pageStack.push(Qt.resolvedUrl("CameraDraftsPage.qml"), {
                    navigation: page.navigation, allowedOrientations: page.allowedOrientations
                })
            }
        }
        VerticalScrollDecorator {}
    }
}
