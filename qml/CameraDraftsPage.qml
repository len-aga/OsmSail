import QtQuick 2.0
import Sailfish.Silica 1.0

Page {
    id: page
    property var navigation
    property var drafts: []
    property string error: ""
    property bool loading: true

    onStatusChanged: if (status === PageStatus.Active) {
        loading = true
        navigation.cameraDrafts(function(result) {
            page.loading = false
            page.error = result && result.error ? result.error : !result ? "Entwürfe konnten nicht geladen werden." : ""
            page.drafts = result && result.drafts ? result.drafts : []
        })
    }

    SilicaListView {
        anchors.fill: parent
        model: page.drafts
        header: PageHeader { title: "Gespeicherte Sichtungen" }
        delegate: ListItem {
            width: ListView.view.width
            contentHeight: details.height + 2 * Theme.paddingMedium
            onClicked: pageStack.push(Qt.resolvedUrl("CameraReportPage.qml"), {
                sighting: modelData, navigation: page.navigation, allowedOrientations: page.allowedOrientations
            })
            Label {
                id: details
                x: Theme.horizontalPageMargin
                y: Theme.paddingMedium
                width: parent.width - 2 * x
                wrapMode: Text.Wrap
                text: page.navigation.reportLabel((modelData.actions.length && modelData.actions[0].kind) ||
                                                   (modelData.police ? "police" : "mobile_camera"))
                    + " · " + new Date(modelData.observed).toLocaleString()
                    + "\n" + modelData.lat.toFixed(5) + ", " + modelData.lon.toFixed(5)
            }
        }
        ViewPlaceholder {
            enabled: page.drafts.length === 0
            text: page.error || (page.loading ? "Wird geladen …" : "Keine gespeicherten Sichtungen")
        }
        VerticalScrollDecorator {}
    }
}
