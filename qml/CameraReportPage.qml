import QtQuick 2.0
import Sailfish.Silica 1.0

Page {
    id: page
    property var navigation
    property var sighting: null
    property var recipients: []
    property var reportDone: null
    readonly property bool saved: !!sighting && !!sighting.id
    readonly property string reportKind: !sighting ? "" : sighting.kind ||
        (saved && sighting.actions.length && sighting.actions[0].kind) ||
        (sighting.police ? "police" : "mobile_camera")
    readonly property var offered: saved ? sighting.actions : recipients
    property bool sending: false
    property bool submitted: false
    property string resultText: ""

    property var deselected: ({})
    readonly property bool hasRecipients: actions().length > 0

    function actions() {
        return offered.filter(function(entry) { return !deselected[entry.provider] }).map(function(entry) {
            return page.saved ? entry : {provider: entry.provider, kind: page.reportKind}
        })
    }

    function showResults(results) {
        if (reportDone) reportDone(results)
        resultText = results && results.length
            ? results.map(function(result) {
                var message = result.status || result.error || "Keine Rückmeldung."
                return result.provider && message.indexOf(result.provider) !== 0
                    ? result.provider + " · " + message : message
            }).join("\n")
            : "Keine Antwort beim Senden."
    }

    function sendNow() {
        sending = true
        var selected = actions()
        if (!saved) {
            navigation.contribute(sighting, selected, function(results) {
                page.sending = false
                page.recipients = page.recipients.filter(function(entry) {
                    return !results || !results.some(function(result) {
                        return result.provider === entry.provider && result.status && !result.error
                    })
                })
                page.submitted = !page.recipients.length
                page.showResults(results)
            })
            return
        }
        page.navigation.saveCameraDraft(sighting, selected, function(update) {
            if (!update || update.error) {
                page.sending = false
                page.resultText = update && update.error ? update.error : "Entwurf konnte nicht gespeichert werden."
                return
            }
            page.sighting = update.draft
            page.navigation.sendCameraDraft(update.draft.id, function(result) {
                page.sending = false
                if (!result || result.error) {
                    page.resultText = result && result.error ? result.error : "Keine Antwort beim Senden."
                    return
                }
                page.submitted = !result.draft
                if (result.draft) page.sighting = result.draft
                page.showResults(result.results)
            })
        })
    }

    Component {
        id: draftsPage
        CameraDraftsPage {
            navigation: page.navigation
            allowedOrientations: page.allowedOrientations
        }
    }

    RemorsePopup { id: remorse }

    SilicaFlickable {
        anchors.fill: parent
        contentHeight: reportContents.height
        Column {
            id: reportContents
            width: parent.width
            spacing: Theme.paddingMedium

            PageHeader { title: page.navigation.reportLabel(page.reportKind) }
            Label {
                x: Theme.horizontalPageMargin
                width: parent.width - 2 * x
                wrapMode: Text.Wrap
                text: !page.sighting
                    ? "Für eine neue Meldung ist ein genauer GPS-Standort am Sichtungsort erforderlich."
                    : "Sichtung vom " + new Date(page.sighting.observed).toLocaleString()
                      + "\n" + page.sighting.lat.toFixed(5) + ", " + page.sighting.lon.toFixed(5)
                      + (page.saved ? "\nSende den Entwurf nur, wenn die Sichtung noch aktuell ist."
                                    : "\nMelde nur selbst geprüfte Sichtungen. Neue Meldungen veröffentlichen die Position.")
            }
            Repeater {
                model: page.offered
                TextSwitch {
                    enabled: !page.sending && !page.submitted
                    text: modelData.provider
                    description: modelData.id ? "Vorhandene Meldung bestätigen" :
                                 modelData.provider === "Lufop" ? "Wird zur Prüfung eingereicht." : ""
                    checked: !page.deselected[modelData.provider]
                    onClicked: {
                        var next = {}
                        Object.keys(page.deselected).forEach(function(key) { next[key] = page.deselected[key] })
                        next[modelData.provider] = !checked
                        page.deselected = next
                    }
                }
            }
            Button {
                anchors.horizontalCenter: parent.horizontalCenter
                enabled: !!page.sighting && !page.sending && !page.submitted && page.hasRecipients
                text: page.sending ? "Wird gesendet …" : "Senden"
                onClicked: page.sendNow()
            }
            Button {
                anchors.horizontalCenter: parent.horizontalCenter
                enabled: !!page.sighting && !page.sending && !page.submitted && page.hasRecipients
                text: page.saved ? "Entwurf aktualisieren" : "Entwurf speichern"
                onClicked: {
                    page.sending = true
                    page.navigation.saveCameraDraft(page.sighting, page.actions(), function(result) {
                        page.sending = false
                        if (!result || result.error)
                            page.resultText = result && result.error ? result.error : "Entwurf konnte nicht gespeichert werden."
                        else {
                            page.sighting = result.draft
                            page.resultText = "Entwurf gespeichert."
                        }
                    })
                }
            }
            Button {
                anchors.horizontalCenter: parent.horizontalCenter
                visible: page.saved && !page.submitted
                enabled: !page.sending
                text: "Entwurf löschen"
                onClicked: {
                    var identifier = page.sighting.id
                    remorse.execute("Entwurf löschen", function() {
                        page.navigation.deleteCameraDraft(identifier, function(result) {
                            if (result && result.deleted)
                                pageStack.pop()
                            else
                                page.resultText = result && result.error ? result.error : "Entwurf konnte nicht gelöscht werden."
                        })
                    })
                }
            }
            Button {
                anchors.horizontalCenter: parent.horizontalCenter
                enabled: !page.sending
                text: "Gespeicherte Sichtungen"
                onClicked: pageStack.push(draftsPage)
            }
            Label {
                x: Theme.horizontalPageMargin
                width: parent.width - 2 * x
                wrapMode: Text.Wrap
                visible: text !== ""
                text: page.resultText
            }
        }
        VerticalScrollDecorator {}
    }
}
