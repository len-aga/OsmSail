import QtQuick 2.0
import Sailfish.Silica 1.0
import io.thp.pyotherside 1.5

Page {
    id: page
    property var navigation
    function localized(de, en) { return navigation ? navigation.tr(de, en) : de }
    signal destinationSelected(var destination, bool fromMap, bool previewOnly)
    property string preferredMap: ""
    readonly property bool regionalArchive: /\.pmtiles$/i.test(preferredMap)
    readonly property bool useOnlineSearch: onlineSearch.checked
    property var searchCenter
    property bool plannerSearch: false
    property bool plannerStartSearch: false
    property bool poiMode: false
    function changeSearchMode(mode) {
        poiMode = mode === 1
        poiEdited()
    }

    function poiEdited() {
        clearSuggestions()
        matches.clear()
        status = ""
        if (ready && poiMode && (dkvOnly.checked || poiQuery.text.trim().length >= 3))
            poiTimer.restart()
    }

    function searchPois() {
        if (!ready || !poiMode || searching || !searchCenter || (!dkvOnly.checked && poiQuery.text.trim().length < 3))
            return
        var revision = suggestionRevision
        searching = true
        python.call("poi_search.search",
                    [poiQuery.text, page.useOnlineSearch, searchCenter.lat, searchCenter.lon, preferredMap, dkvOnly.checked],
                    function(result) {
            page.searching = false
            if (revision !== page.suggestionRevision) {
                if (page.poiMode && (dkvOnly.checked || poiQuery.text.trim().length >= 3))
                    poiTimer.restart()
                return
            }
            if (!result || result.error) {
                page.status = result && result.error ? page.navigation.translatedError(result.error) : page.navigation.tr("Ortssuche fehlgeschlagen.", "Place search failed.")
                return
            }
            page.suggestions = result.results
            page.status = result.results.length ? "" : page.navigation.tr("Keine passenden Orte gefunden.", "No matching places found.")
        })
    }

    Timer {
        id: poiTimer
        interval: 400
        onTriggered: page.searchPois()
    }
    property bool ready: false
    property bool searching: false
    property string status: ""

    property string suggestionField: ""
    property int suggestionRevision: 0
    property bool suggestionLoading: false
    property bool acceptingSuggestion: false
    property var suggestions: []
    property var placeChoice: null
    property var streetChoice: null

    function clearSuggestions() {
        suggestionRevision++
        suggestionTimer.stop()
        poiTimer.stop()
        suggestions = []
    }

    function requestSuggestions(field, edited) {
        if (acceptingSuggestion)
            return
        if (edited && field === "place") {
            placeChoice = null
            streetChoice = null
        } else if (edited && field === "street") {
            streetChoice = null
        }
        clearSuggestions()
        suggestionField = field
        matches.clear()
        status = ""
        if (ready && !searching && !page.useOnlineSearch)
            suggestionTimer.restart()
    }

    function showDestination(entry, previewOnly) {
        page.destinationSelected({label: entry.name || entry.label, lat: entry.lat, lon: entry.lon},
                                 useMapCenter.checked, previewOnly)
        pageStack.pop()
    }

    function acceptSuggestion(field, entry) {
        var target = entry.destination
        var choice = {suggestion: entry.suggestion, label: entry.label, lat: entry.lat, lon: entry.lon}
        clearSuggestions()
        if (target) {
            showDestination(target, true)
            return
        }
        acceptingSuggestion = true
        if (field === "place") {
            place.text = choice.suggestion
            street.text = ""
            number.text = ""
            placeChoice = choice
            streetChoice = null
            street.forceActiveFocus()
        } else if (field === "street") {
            street.text = choice.suggestion
            number.text = ""
            streetChoice = choice
            number.forceActiveFocus()
        } else {
            number.text = choice.suggestion
        }
        acceptingSuggestion = false
        if (field === "number")
            showDestination(choice, true)
        else
            requestSuggestions(field === "place" ? "street" : "number", false)
    }

    Timer {
        id: suggestionTimer
        interval: 270
        onTriggered: {
            if (page.poiMode || page.suggestionLoading || page.searching || page.useOnlineSearch)
                return
            var field = page.suggestionField
            var selected = field === "street" && street.text.trim() === "" ? page.placeChoice
                         : field === "number" && number.text.trim() === "" ? page.streetChoice : null
            if (selected) {
                page.suggestions = [{label: selected.label + page.navigation.tr(" auf Karte anzeigen", " show on map"), destination: selected}]
                return
            }
            var revision = page.suggestionRevision
            page.suggestionLoading = true
            var args = [place.text, street.text, number.text, page.preferredMap, field]
            var center = page.searchCenter || {lat: 48.7, lon: 9.1}
            args.push(center.lat, center.lon)
            python.call("pmtiles_search.suggest_installed",
                        args,
                        function(result) {
                page.suggestionLoading = false
                if (revision !== page.suggestionRevision) {
                    if (!page.searching && !page.useOnlineSearch && page.suggestionField !== "")
                        suggestionTimer.restart()
                    return
                }
                page.suggestions = result && result.results ? result.results : []
            })
        }
    }

    Python {
        id: python
        Component.onCompleted: {
            addImportPath(Qt.resolvedUrl("../python"))
            importModule("pmtiles_search", function() {
                importModule("navigation", function() {
                    importModule("poi_search", function() {
                        page.ready = true
                        if (page.poiMode)
                            page.poiEdited()
                        else if (page.suggestionField !== "" && !page.useOnlineSearch)
                            suggestionTimer.restart()
                    })
                })
            })
        }
        onError: {
            page.searching = false
            page.suggestionLoading = false
            page.status = page.navigation.tr("Adresssuche konnte nicht gestartet werden.", "Could not start address search.")
        }
    }

    SilicaFlickable {
        anchors.fill: parent
        clip: true
        contentHeight: fields.height

        Column {
            id: fields
            width: parent.width
            spacing: Theme.paddingSmall
            PageHeader {
                title: !page.plannerSearch ? page.localized("Ziel suchen", "Find destination")
                     : page.plannerStartSearch ? page.localized("Start suchen", "Find start")
                     : page.localized("Routenpunkt suchen", "Find route point")
            }
            ComboBox {
                label: page.localized("Suche nach", "Search for")
                currentIndex: page.poiMode ? 1 : 0
                enabled: !page.searching
                menu: ContextMenu {
                    MenuItem { text: page.localized("Adresse", "Address"); onClicked: page.changeSearchMode(0) }
                    MenuItem { text: page.localized("Ort oder Betrieb", "Place or business"); onClicked: page.changeSearchMode(1) }
                }
            }
            TextSwitch {
                id: onlineSearch
                text: page.localized("Online suchen", "Search online")
                description: page.poiMode ? page.navigation.tr("Namen und Kategorien über Photon suchen", "Search names and categories using Photon") : page.navigation.tr("Suche außerhalb heruntergeladener Regionen", "Search outside downloaded regions")
                enabled: !page.searching && (!page.poiMode || !dkvOnly.checked)
                onCheckedChanged: {
                    matches.clear()
                    page.clearSuggestions()
                    page.suggestionField = ""
                    page.status = ""
                    if (page.poiMode)
                        page.poiEdited()
                }
            }
            TextSwitch {
                id: dkvOnly
                visible: page.poiMode
                text: page.localized("Nur DKV-Tankstellen", "DKV fuel stations only")
                onClicked: page.poiEdited()
            }
            TextField {
                id: poiQuery
                visible: page.poiMode
                width: parent.width
                label: page.localized("Name oder Kategorie", "Name or category")
                placeholderText: dkvOnly.checked ? page.localized("Tankstellenname oder Ort (optional)", "Fuel station name or town (optional)")
                                                 : page.navigation.tr("z. B. Tankstellen, Aldi oder Würmtal Gaststätte", "For example, fuel stations, Aldi or a restaurant")
                onTextChanged: page.poiEdited()
                EnterKey.enabled: dkvOnly.checked || text.trim().length >= 3
                EnterKey.onClicked: page.searchPois()
            }
            AddressSuggestions {
                x: Theme.horizontalPageMargin
                width: parent.width - 2 * x
                entries: page.poiMode ? page.suggestions : []
                onChosen: page.showDestination(entry, false)
            }
            TextField {
                id: place
                visible: !page.poiMode
                onTextChanged: page.requestSuggestions("place", true)
                onActiveFocusChanged: if (activeFocus) page.requestSuggestions("place", false)
                enabled: !page.searching
                width: parent.width
                label: page.localized("Ort oder PLZ", "Town or postcode")
                placeholderText: label
                EnterKey.onClicked: street.focus = true
            }
            AddressSuggestions {
                x: Theme.horizontalPageMargin
                width: parent.width - 2 * x
                entries: !page.poiMode && page.suggestionField === "place" ? page.suggestions : []
                onChosen: page.acceptSuggestion("place", entry)
            }
            TextField {
                id: street
                visible: !page.poiMode
                onTextChanged: page.requestSuggestions("street", true)
                onActiveFocusChanged: if (activeFocus) page.requestSuggestions("street", false)
                enabled: !page.searching
                width: parent.width
                label: page.localized("Straßenname", "Street name")
                placeholderText: label
                EnterKey.onClicked: number.focus = true
            }
            AddressSuggestions {
                x: Theme.horizontalPageMargin
                width: parent.width - 2 * x
                entries: !page.poiMode && page.suggestionField === "street" ? page.suggestions : []
                onChosen: page.acceptSuggestion("street", entry)
            }
            TextField {
                id: number
                visible: !page.poiMode
                onTextChanged: page.requestSuggestions("number", true)
                onActiveFocusChanged: if (activeFocus) page.requestSuggestions("number", false)
                enabled: !page.searching
                width: parent.width
                label: page.localized("Hausnummer", "House number")
                placeholderText: label
                EnterKey.onClicked: {
                    if (page.useOnlineSearch || !!page.preferredMap)
                        searchButton.clicked()
                }
            }
            AddressSuggestions {
                x: Theme.horizontalPageMargin
                width: parent.width - 2 * x
                entries: !page.poiMode && page.suggestionField === "number" ? page.suggestions : []
                onChosen: page.acceptSuggestion("number", entry)
            }
            TextSwitch {
                id: useMapCenter
                visible: !page.plannerSearch
                text: page.localized("Route ab Kartenmitte testen", "Preview route from map centre")
                description: page.navigation.tr("Vorschau ohne GPS-Fix", "Preview without GPS")
            }
            Button {
                id: searchButton
                anchors.horizontalCenter: parent.horizontalCenter
                text: page.searching ? page.localized("Suche läuft …", "Searching …") : page.localized("Adresse suchen", "Find address")
                visible: !page.poiMode && (page.useOnlineSearch || !!page.preferredMap)
                enabled: page.ready && !page.searching && (!!page.preferredMap && !page.useOnlineSearch ? (street.text.trim() !== "" || place.text.trim() !== "") : place.text.trim() !== "")
                onClicked: {
                    if (!enabled)
                        return
                    page.searching = true
                    page.clearSuggestions()
                    page.suggestionField = ""
                    page.status = ""
                    matches.clear()
                    focus = true
                    var offline = !!page.preferredMap && !page.useOnlineSearch
                    var center = page.searchCenter || {lat: 48.7, lon: 9.1}
                    var args = offline ? [page.preferredMap, place.text, street.text, number.text, center.lat, center.lon]
                                       : [place.text, street.text, number.text]
                    python.call(offline ? "pmtiles_search.search_installed" : "navigation.search", args, function(result) {
                        page.searching = false
                        if (!result || result.error) {
                            page.status = result && result.error ? page.navigation.translatedError(result.error) : page.navigation.tr("Adresssuche fehlgeschlagen.", "Address search failed.")
                            return
                        }
                        for (var i = 0; i < result.results.length; i++)
                            matches.append(result.results[i])
                        if (matches.count === 0)
                            page.status = page.navigation.tr("Keine passende Adresse gefunden.", "No matching address found.")
                    })
                }
            }
            Label {
                x: Theme.horizontalPageMargin
                width: parent.width - 2 * x
                text: page.status !== "" ? page.status
                    : page.poiMode ? (page.searching ? page.localized("Suche läuft …", "Searching …") : dkvOnly.checked ? "DKV-Offline-Liste bis 25 km um die Kartenmitte" : page.useOnlineSearch
                      ? page.navigation.tr("Online-Suche über Photon", "Online search using Photon") : page.navigation.tr("Offline-Suche bis 25 km um die Kartenmitte", "Offline search within 25 km of the map centre"))
                    : page.useOnlineSearch ? page.navigation.tr("Online-Adresssuche über Photon", "Online address search using Photon") : page.navigation.tr("Offline-Suche in den lokalen Karten", "Offline search in local maps")
                wrapMode: Text.Wrap
                color: Theme.secondaryColor
                font.pixelSize: Theme.fontSizeSmall
            }
            Repeater {
                model: matches
                delegate: BackgroundItem {
                    width: fields.width
                    onClicked: page.showDestination(model, false)
                    Label {
                        x: Theme.horizontalPageMargin
                        width: parent.width - 2 * x
                        anchors.verticalCenter: parent.verticalCenter
                        text: model.label + (model.exact ? "" : page.navigation.tr(" · Hausnummer nicht bestätigt", " · house number not confirmed"))
                        elide: Text.ElideRight
                    }
                }
            }
        }
        VerticalScrollDecorator {}
    }

    ListModel { id: matches }
}
