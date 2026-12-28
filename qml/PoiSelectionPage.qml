import QtQuick 2.6
import Sailfish.Silica 1.0
import io.thp.pyotherside 1.5

Page {
    id: page
    property var navigation
    property var regionEditor: null
    property bool buildMode: false
    property string groupKey: ""
    property string heading: ""
    property var rows: []
    property string query: ""
    property bool loading: true
    property bool failed: false
    readonly property var hidden: regionEditor ? regionEditor.excluded : buildMode ? navigation.buildExclusions : navigation.hiddenMapPois
    function tr(de, en) { return navigation.tr(de, en) }
    function label(row) { return tr(row.de, row.en) }
    function visibleKey(key) {
        if (!groupKey) return hidden.indexOf(key) < 0
        if (hidden.indexOf(groupKey) >= 0) return false
        if (!buildMode && groupKey === "parking" && hidden.indexOf("parking_" + key) >= 0) return false
        if (hidden.indexOf(groupKey + ":*") >= 0) return hidden.indexOf(groupKey + ":+" + key) >= 0
        return hidden.indexOf(groupKey + ":" + key) < 0
    }
    function save(values) {
        if (regionEditor) regionEditor.excluded = values
        else navigation.savePoiSelection(buildMode, values)
    }
    function clearGroup(values, group) {
        return values.filter(function(v) {
            return v !== group && v.indexOf(group + ":") !== 0 &&
                    !(group === "parking" && v.indexOf("parking_") === 0)
        })
    }
    function change(key, enabled) {
        var next = hidden.slice()
        if (!groupKey) {
            next = next.filter(function(v) { return v !== key })
            if (!enabled) next.push(key)
        } else {
            if (next.indexOf(groupKey) >= 0) {
                next = clearGroup(next, groupKey)
                next.push(groupKey + ":*")
            }
            var only = next.indexOf(groupKey + ":*") >= 0
            var id = groupKey + (only ? ":+" : ":") + key
            next = next.filter(function(v) {
                return v !== id && !(groupKey === "parking" && v === "parking_" + key)
            })
            if (enabled === only) next.push(id)
            if (only && !next.some(function(v) { return v.indexOf(groupKey + ":+") === 0 })) {
                next = clearGroup(next, groupKey)
                next.push(groupKey)
            }
        }
        save(next)
    }
    function bulk(mode) {
        var next = hidden.slice()
        var defaults = buildMode ? navigation.defaultBuildExclusions : JSON.parse(navigation.defaultHiddenMapPois)
        var groups = groupKey ? [groupKey] : rows.map(function(row) { return row.key })
        groups.forEach(function(g) {
            next = clearGroup(next, g)
            if (mode === "none") next.push(g)
            if (mode === "reset") next = next.concat(defaults.filter(function(v) {
                return v === g || v.indexOf(g + ":") === 0
            }))
        })
        save(next)
    }
    Python {
        id: backend
        Component.onCompleted: {
            addImportPath(Qt.resolvedUrl("../python"))
            importModule("poi_catalog", function(ok) {
                if (!ok) { page.failed = true; page.loading = false; return }
                backend.call("poi_catalog.catalogue", [page.groupKey, page.buildMode], function(data) {
                    page.rows = (data || []).filter(function(r) {
                        return page.groupKey || r.key !== "camera" || (page.buildMode && !page.navigation.cameraFeatureDisabled)
                    })
                    page.loading = false
                })
            })
        }
        onError: { page.failed = true; page.loading = false }
    }
    // Keep the focused editor alive when typing replaces the result model.
    Column {
        id: controls
        width: parent.width
        PageHeader { title: page.heading || (page.buildMode ? page.tr("POIs speichern", "POIs to store") : page.tr("POIs anzeigen", "POIs to display")) }
        Label {
            x: Theme.horizontalPageMargin
            width: parent.width - 2*x
            visible: !search.activeFocus
            wrapMode: Text.Wrap
            color: Theme.secondaryColor
            font.pixelSize: Theme.fontSizeSmall
            text: page.regionEditor ? page.tr("Auswahl nur für diese Karte. Anschließend den POI-Index aktualisieren.", "Selection for this map only. Update the POI index afterwards.") : page.buildMode
                ? page.tr("Die Auswahl wird für alle künftigen Karten gespeichert. Über den Pfeil wählst du einzelne Typen aus.", "Your selection is saved for all future maps. Tap the arrow to select individual types.")
                : page.tr("Die Auswahl ändert nur die Anzeige. Blitzer werden separat eingestellt.", "This only changes map visibility. Speed cameras have a separate setting.")
        }
        SearchField {
            id: search
            width: parent.width
            placeholderText: page.groupKey ? page.tr("POI-Typ suchen", "Find POI type") : page.tr("Kategorie suchen", "Find category")
            onTextChanged: page.query = text.trim().toLowerCase()
        }
        BusyIndicator { anchors.horizontalCenter: parent.horizontalCenter; running: page.loading; visible: running }
        Label {
            x: Theme.horizontalPageMargin
            visible: !page.loading && !list.count
            text: page.failed ? page.tr("Katalog nicht verfügbar", "Catalogue unavailable") : page.tr("Keine Treffer", "No matches")
        }
    }
    SilicaListView {
        id: list
        anchors { top: controls.bottom; left: parent.left; right: parent.right; bottom: parent.bottom }
        clip: true
        PullDownMenu {
            visible: !page.loading && !page.failed
            MenuItem { text: page.tr("Standardauswahl wiederherstellen", "Restore defaults"); onClicked: page.bulk("reset") }
            MenuItem { text: page.tr("Alle abwählen", "Deselect all"); onClicked: page.bulk("none") }
            MenuItem { text: page.tr("Alle auswählen", "Select all"); onClicked: page.bulk("all") }
        }
        model: page.rows.filter(function(r) {
            return !page.query || (page.label(r) + " " + r.key + " " + r.de + " " + r.en).toLowerCase().indexOf(page.query) >= 0
        })
        delegate: Row {
            width: list.width
            TextSwitch {
                id: toggle
                width: parent.width - badge.width - arrow.width - Theme.horizontalPageMargin
                text: page.label(modelData)
                automaticCheck: false
                checked: page.visibleKey(modelData.key)
                description: !page.groupKey && checked && page.hidden.some(function(v) {
                    return v.indexOf(modelData.key + ":") === 0 || (modelData.key === "parking" && v.indexOf("parking_") === 0)
                }) ? page.tr("Teilauswahl", "Partial selection") : ""
                onClicked: page.change(modelData.key, !checked)
            }
            Image {
                id: badge
                anchors.verticalCenter: toggle.verticalCenter
                width: Theme.iconSizeSmall
                height: width
                source: "poi-icons/badges/" + modelData.icon + ".png"
            }
            BackgroundItem {
                id: arrow
                visible: !page.groupKey && !!modelData.children
                width: visible ? Theme.itemSizeSmall : 0
                anchors.verticalCenter: toggle.verticalCenter
                height: toggle.height
                Label {
                    anchors.centerIn: parent
                    text: "›"
                    color: Theme.highlightColor
                    font.pixelSize: Theme.fontSizeExtraLarge
                }
                onClicked: pageStack.push(Qt.resolvedUrl("PoiSelectionPage.qml"),
                    {navigation: page.navigation, regionEditor: page.regionEditor, buildMode: page.buildMode, groupKey: modelData.key, heading: page.label(modelData)})
            }
        }
        VerticalScrollDecorator {}
    }
}
