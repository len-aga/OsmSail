import QtQuick 2.6
import Sailfish.Silica 1.0

Dialog {
    property var poi: ({})
    property var navigation
    function localized(de, en) { return navigation ? navigation.tr(de, en) : de }
    canAccept: !!navigation && !!poi && poi.kind !== "camera" && poi.kind !== "report"
    onAccepted: navigation.selectDestination({
        lat: poi.point[1], lon: poi.point[0], label: title.text
    }, null)
    DialogHeader {
        id: titleHeader
        acceptText: localized("Als Ziel", "Set as destination")
        cancelText: localized("Schließen", "Close")
    }
    readonly property string parkingLabel: ({"surface": localized("Parkplatz im Freien", "Outdoor parking"),
        "garage": localized("Parkhaus oder Garage", "Parking garage"), "underground": localized("Tiefgarage", "Underground parking")})[poi.parking_type] || localized("Parkplatz", "Parking")
    readonly property string parkingDetailsLabel: parkingLabel + " (" + (poi.parking_code || "P?") + ")"
    readonly property string categoryLabel: ({
        restaurant: localized("Restaurant", "Restaurant"), cafe: localized("Café", "Café"), fast_food: localized("Imbiss", "Fast food"),
        bar: localized("Bar", "Bar"), pharmacy: localized("Apotheke", "Pharmacy"), supermarket: localized("Supermarkt", "Supermarket"),
        bakery: localized("Bäckerei", "Bakery"), hotel: localized("Hotel", "Hotel"), museum: localized("Museum", "Museum"),
        viewpoint: localized("Aussichtspunkt", "Viewpoint"), charging_station: localized("Ladestation", "Charging station"),
        playground: localized("Spielplatz", "Playground"), fuel: localized("Tankstelle", "Fuel station"), parking: localized("Parkplatz", "Parking")
    })[poi.category] || (poi.category || "").replace(/_/g, " ")
    Label {
        id: title
        anchors.top: titleHeader.bottom
        anchors.horizontalCenter: parent.horizontalCenter
        width: parent.width - 2 * Theme.horizontalPageMargin
        wrapMode: Text.Wrap
        text: poi.name || (poi.kind !== "parking" ? categoryLabel : "") || ({"parking": parkingDetailsLabel, "food": localized("Gastronomie", "Food and drink"),
               "fuel": localized("Tankstelle", "Fuel station"), "pharmacy": localized("Apotheke", "Pharmacy"), "transit": localized("Haltestelle", "Transit stop"),
               "culture": localized("Sehenswürdigkeit", "Attraction"), "camera": localized("Fester Blitzer", "Fixed speed camera")})[poi.kind] || localized("Kartenpunkt", "Point of interest")
    }
    Label {
        anchors.top: title.bottom
        anchors.left: title.left
        width: title.width
        visible: text !== ""
        color: Theme.highlightColor
        wrapMode: Text.Wrap
        text: {
            if (poi.kind === "fuel" && poi.dkv === true)
                return localized("DKV-Karte wird akzeptiert", "DKV card accepted")
            if (poi.kind !== "parking")
                return [poi.name ? categoryLabel : "", poi.opening_hours, poi.operator].filter(function(value) { return !!value }).join(" · ")
            var fee = ({"yes": localized("Kostenpflichtig", "Paid"), "no": localized("Kostenlos", "Free")})[poi.fee]
            var access = ({"yes": localized("Öffentlich", "Public"), "private": localized("Privat", "Private"), "no": localized("Kein öffentlicher Zugang", "No public access"),
                           "customers": localized("Nur für Kunden", "Customers only"), "permit": localized("Nur mit Berechtigung", "Permit required"),
                           "permissive": localized("Zugang gestattet", "Access permitted"), "destination": localized("Nur Anlieger", "Local access only"),
                           "delivery": localized("Nur Lieferverkehr", "Deliveries only")})[poi.access]
            return [poi.name ? parkingDetailsLabel : "", fee, access, poi.opening_hours, poi.operator].filter(function(value) {
                return !!value
            }).join(" · ")
        }
    }
}
