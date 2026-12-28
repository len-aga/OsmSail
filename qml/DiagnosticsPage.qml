import QtQuick 2.0
import Sailfish.Silica 1.0
import io.thp.pyotherside 1.5

Page {
    id: page
    property var navigation
    property var history: []
    property string level: ""
    property bool ready: false
    property string feedback: ""
    readonly property var levels: ["off", "errors", "standard", "verbose"]

    function tr(de, en) { return navigation.tr(de, en) }

    function refresh() {
        backend.call("diagnostics.status", [], function(result) {
            if (!result) return
            page.level = result.level
            page.history = result.logs
            page.ready = true
        })
    }

    Python {
        id: backend
        Component.onCompleted: {
            addImportPath(Qt.resolvedUrl("../python"))
            importModule("diagnostics", function(ok) {
                if (ok) page.refresh()
            })
        }
    }

    SilicaFlickable {
        anchors.fill: parent
        contentHeight: contents.height + Theme.paddingLarge
        VerticalScrollDecorator {}

        Column {
            id: contents
            width: parent.width
            spacing: Theme.paddingSmall
            PageHeader { title: page.tr("Diagnose", "Diagnostics") }
            SectionHeader { text: page.tr("Protokollstufe", "Logging level") }
            Repeater {
                model: [page.tr("Aus", "Off"), page.tr("Fehler", "Errors"),
                        page.tr("Standard", "Standard"), page.tr("Ausführlich", "Verbose")]
                TextSwitch {
                    text: modelData
                    enabled: page.ready
                    checked: page.level === page.levels[index]
                    automaticCheck: false
                    onClicked: {
                        if (checked) return
                        backend.call("diagnostics.set_level", [page.levels[index]], function(ok) {
                            page.feedback = ok
                                ? page.tr("Gespeichert. OsmSail vollständig schließen und wieder öffnen.",
                                          "Saved. Close OsmSail completely and reopen it.")
                                : page.tr("Speichern fehlgeschlagen.", "Could not save setting.")
                            page.refresh()
                        })
                    }
                }
            }
            Label {
                x: Theme.horizontalPageMargin
                width: parent.width - 2 * x
                wrapMode: Text.Wrap
                text: page.tr("Die Auswahl wird automatisch gespeichert. Schließe OsmSail vollständig und öffne es erneut, damit die neue Stufe gilt. OsmSail speichert bis zu zehn Startprotokolle lokal.",
                              "Your selection is saved automatically. Close OsmSail completely and reopen it to apply the new level. OsmSail keeps up to ten session logs locally.")
            }
            SectionHeader { text: page.tr("Protokollverlauf", "Log history") }
            Label {
                x: Theme.horizontalPageMargin
                width: parent.width - 2 * x
                wrapMode: Text.Wrap
                visible: text.length > 0
                text: page.feedback || (!page.history.length ? page.tr("Noch keine Protokolle.", "No logs yet.") : "")
            }
            Repeater {
                model: page.history
                BackgroundItem {
                    width: parent.width
                    height: Theme.itemSizeMedium
                    Label {
                        anchors.left: parent.left
                        anchors.leftMargin: Theme.horizontalPageMargin
                        anchors.right: parent.right
                        anchors.rightMargin: Theme.horizontalPageMargin
                        anchors.verticalCenter: parent.verticalCenter
                        wrapMode: Text.Wrap
                        text: page.tr("Diagnose speichern", "Save diagnostic log") + "\n" + modelData
                        font.pixelSize: Theme.fontSizeSmall
                    }
                    onClicked: backend.call("diagnostics.export", [modelData], function(path) {
                        page.feedback = path ? page.tr("Gespeichert in Dokumente", "Saved to Documents") + "\n" + path
                                             : page.tr("Speichern fehlgeschlagen.", "Could not save log.")
                    })
                }
            }
        }
    }
}
