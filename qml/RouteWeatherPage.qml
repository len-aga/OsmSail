import QtQuick 2.6
import Sailfish.Silica 1.0
import io.thp.pyotherside 1.5

Page {
    id: page
    property var navigation
    property bool loading: false
    property bool ready: false
    property var forecasts: []
    property string message: ""
    property double downloaded: 0

    function refresh() {
        if (!ready || loading) return
        if (!navigation || !navigation.route) {
            forecasts = []
            message = "Plane zuerst eine Route."
            return
        }
        loading = true
        message = ""
        var route = navigation.route
        var progress = navigation.guiding ? navigation.routeProgress : 0
        weather.call("route_weather.predict", [route, progress], function(result) {
            page.loading = false
            if (page.navigation.route !== route) {
                page.refresh()
                return
            }
            if (!result || result.error) {
                page.message = result && result.error ? result.error : "Fahrtwetter zurzeit nicht verfügbar."
                page.forecasts = []
                page.downloaded = 0
                return
            }
            page.forecasts = result.points || []
            page.downloaded = result.downloaded
            page.message = page.forecasts.length ? "" : "Keine Vorhersage für die gewählte Route verfügbar."
        })
    }

    Python {
        id: weather
        Component.onCompleted: {
            addImportPath(Qt.resolvedUrl("../python"))
            importModule("route_weather", function() {
                page.ready = true
                page.refresh()
            })
        }
        onError: {
            page.loading = false
            page.message = "Fahrtwetter konnte nicht geladen werden."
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

            PageHeader { title: "Fahrtwetter" }
            Button {
                anchors.horizontalCenter: parent.horizontalCenter
                text: "Aktualisieren"
                enabled: page.ready && !page.loading && !!page.navigation && !!page.navigation.route
                onClicked: page.refresh()
            }
            Label {
                x: Theme.horizontalPageMargin
                width: parent.width - 2 * x
                wrapMode: Text.Wrap
                visible: text !== ""
                text: page.loading ? "Vorhersage wird geladen …" : page.message
            }
            Repeater {
                model: page.forecasts
                Column {
                    x: Theme.horizontalPageMargin
                    width: contents.width - 2 * x
                    spacing: Theme.paddingSmall
                    Label {
                        width: parent.width
                        font.bold: true
                        color: Theme.highlightColor
                        wrapMode: Text.Wrap
                        text: Qt.formatDateTime(new Date(modelData.arrival * 1000), "dd.MM. hh:mm")
                            + " · " + (modelData.position === "Start" && page.navigation.guiding
                                       ? "Aktuell" : modelData.position || Math.round(modelData.distance / 1000) + " km")
                    }
                    Label {
                        width: parent.width
                        wrapMode: Text.Wrap
                        text: modelData.summary + (modelData.temperature === null ? ""
                              : " · " + Math.round(modelData.temperature) + " °C")
                    }
                    Label {
                        width: parent.width
                        color: Theme.secondaryColor
                        wrapMode: Text.Wrap
                        text: [
                            modelData.probability === null ? "" : "Niederschlagswahrscheinlichkeit " + modelData.probability + " %",
                            modelData.rain === null ? "" : modelData.rain.toLocaleString(Qt.locale("de_DE"), "f", 1) + " mm Niederschlag",
                            modelData.gusts === null ? "" : "Böen bis " + Math.round(modelData.gusts) + " km/h"
                        ].filter(function(value) { return value !== "" }).join(" · ")
                    }
                }
            }
            Label {
                x: Theme.horizontalPageMargin
                width: parent.width - 2 * x
                wrapMode: Text.Wrap
                color: Theme.secondaryColor
                visible: page.downloaded > 0
                text: "Geschätzte Durchfahrtszeiten. Stündliche Wettervorhersage."
            }
            Button {
                anchors.horizontalCenter: parent.horizontalCenter
                text: "Wetterdaten · Open-Meteo"
                onClicked: Qt.openUrlExternally("https://open-meteo.com/")
            }
        }
    }
}
