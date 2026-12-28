"""Offline POI catalogue. Unknown OSM values remain individually selectable."""
from functools import lru_cache
from pathlib import Path
from contextlib import closing
import sqlite3

from map_storage import map_folder

# Key, German, English, fallback Maki glyph, badge colour.
GROUPS = {}
TYPES = {}
for line in """
@fuel|Tankstellen|Fuel stations|fuel|2266ac
@parking|Parkplätze|Parking|parking|2266ac
surface|Parkplätze im Freien|Outdoor parking|parking
garage|Parkhäuser und Garagen|Parking garages|parking-garage
underground|Tiefgaragen|Underground parking|parking-garage
unknown|Ohne Typangabe|Unspecified parking|parking
@charging|Ladestationen|Charging stations|charging-station|2266ac
@camera|Blitzer|Speed cameras|information|863bad
@food|Gastronomie|Food and drink|restaurant|bf5609
restaurant|Restaurants
cafe|Cafés|Cafés
fast_food|Schnellrestaurants|Fast food
bar|Bars
pub|Kneipen|Pubs|beer
biergarten|Biergärten|Beer gardens|beer
food_court|Gastronomiebereiche|Food courts
ice_cream|Eisdielen|Ice cream
@shopping|Einkaufen|Shopping|shop|bf8500
supermarket|Supermärkte|Supermarkets|grocery
bakery|Bäckereien|Bakeries
butcher|Metzgereien|Butchers|slaughterhouse
beverages|Getränkemärkte|Beverage stores|alcohol-shop
chemist|Drogerien|Drugstores
clothes|Bekleidung|Clothing|clothing-store
shoes|Schuhe|Shoes|shoe
doityourself|Baumärkte|DIY stores|hardware
furniture|Möbelhäuser|Furniture
electronics|Elektronik|Electronics
bicycle|Fahrradgeschäfte|Bicycle stores
car|Autohäuser|Car dealers
car_repair|Autowerkstätten|Car repair
florist|Blumenläden|Florists
hairdresser|Friseure|Hairdressers
optician|Optiker|Opticians
books|Buchhandlungen|Bookshops|library
marketplace|Wochenmärkte|Markets
vending_machine|Verkaufsautomaten|Vending machines
convenience|Lebensmittelgeschäfte|Convenience stores
kiosk|Kioske|Kiosks
confectionery|Süßwaren|Confectionery
alcohol|Wein und Spirituosen|Wine and spirits|alcohol-shop
jewelry|Schmuck|Jewellery|jewelry-store
mobile_phone|Mobilfunk|Mobile phones
garden_centre|Gartencenter|Garden centres
hardware|Eisenwaren|Hardware
laundry|Wäschereien|Laundries
gift|Geschenke|Gifts
farm|Hofläden|Farm shops
sports|Sportgeschäfte|Sports shops
pet|Tierbedarf|Pet supplies
@pharmacy|Apotheken|Pharmacies|pharmacy|bd313d
@health|Gesundheit|Healthcare|hospital|bd313d
hospital|Krankenhäuser|Hospitals
clinic|Kliniken|Clinics
doctors|Arztpraxen|Doctors|doctor
doctor|Ärzte|Doctors
dentist|Zahnärzte|Dentists
veterinary|Tierärzte|Veterinarians
nursing_home|Pflegeheime|Nursing homes
physiotherapist|Physiotherapie|Physiotherapy
psychotherapist|Psychotherapie|Psychotherapy
defibrillator|Defibrillatoren|Defibrillators
@transit|Haltestellen|Transit stops|bus|2266ac
platform|Bahnsteige|Platforms|rail
station|Bahnhöfe|Stations|rail
stop_position|Haltepositionen|Stop positions
bus_stop|Bushaltestellen|Bus stops
halt|Bahnhaltepunkte|Rail stops|rail
tram_stop|Straßenbahnhaltestellen|Tram stops|rail-light
subway_entrance|U-Bahn-Eingänge|Subway entrances|rail-metro
bus_station|Busbahnhöfe|Bus stations
ferry_terminal|Fähranleger|Ferry terminals|ferry
@culture|Kultur und Sehenswürdigkeiten|Culture and attractions|museum|855434
museum|Museen|Museums
gallery|Galerien|Galleries|art-gallery
artwork|Kunstwerke|Artworks|art-gallery
attraction|Sehenswürdigkeiten|Attractions
viewpoint|Aussichtspunkte|Viewpoints
theatre|Theater|Theatres
cinema|Kinos|Cinemas
arts_centre|Kulturzentren|Arts centres|art-gallery
place_of_worship|Gotteshäuser|Places of worship
castle|Burgen und Schlösser|Castles
ruins|Ruinen|Ruins|historic
memorial|Gedenkstätten|Memorials|monument
monument|Denkmäler|Monuments
wayside_cross|Wegkreuze|Wayside crosses|cross
wayside_shrine|Bildstöcke|Wayside shrines|place-of-worship
boundary_stone|Grenzsteine|Boundary stones|historic
archaeological_site|Ausgrabungen|Archaeological sites|historic
@tourism|Tourismus und Unterkünfte|Tourism and lodging|lodging|087e78
hotel|Hotels
motel|Motels
guest_house|Pensionen|Guest houses
apartment|Ferienwohnungen|Holiday apartments|home
hostel|Herbergen|Hostels
camp_site|Campingplätze|Campsites|campsite
caravan_site|Wohnmobilstellplätze|Motorhome sites|caravan
alpine_hut|Berghütten|Alpine huts|shelter
picnic_site|Picknickplätze|Picnic sites
information|Touristeninformationen|Tourist information
zoo|Zoos
aquarium|Aquarien|Aquariums
theme_park|Freizeitparks|Theme parks|amusement-park
@leisure|Freizeit und Sport|Leisure and sports|park|26834a
playground|Spielplätze|Playgrounds
pitch|Sportplätze|Sports pitches
sports_centre|Sportzentren|Sports centres|stadium
swimming_pool|Schwimmbäder|Swimming pools|swimming
golf_course|Golfplätze|Golf courses|golf
fitness_centre|Fitnessstudios|Fitness centres
park|Parks
garden|Gärten|Gardens
peak|Berggipfel|Peaks|mountain
spring|Quellen|Springs|water
cave_entrance|Höhleneingänge|Cave entrances|mountain
picnic_table|Picknicktische|Picnic tables|picnic-site
nature_reserve|Naturschutzgebiete|Nature reserves
track|Laufbahnen|Tracks|racetrack
dog_park|Hundewiesen|Dog parks
stadium|Stadien|Stadiums
tennis|Tennis
soccer|Fußball|Football
horse_riding|Reiten|Horse riding
table_tennis|Tischtennis|Table tennis
@public_services|Öffentliche Einrichtungen|Public services|information|466590
townhall|Rathäuser|Town halls|town-hall
school|Schulen|Schools
university|Universitäten|Universities|college
college|Hochschulen|Colleges
kindergarten|Kindergärten|Kindergartens|school
post_office|Postfilialen|Post offices|post
bank|Banken|Banks
atm|Geldautomaten|ATMs|bank
library|Bibliotheken|Libraries
police|Polizei|Police
fire_station|Feuerwehr|Fire stations
community_centre|Gemeindezentren|Community centres|town-hall
@small_amenities|Kleine Kartenpunkte|Small amenities|marker|505965
bench|Sitzbänke|Benches|bench
waste_basket|Abfalleimer|Waste baskets
recycling|Recyclingcontainer|Recycling
toilets|Öffentliche Toiletten|Public toilets|toilet
drinking_water|Trinkwasser|Drinking water
post_box|Briefkästen|Post boxes|post
shelter|Schutzhütten|Shelters
hunting_stand|Hochsitze|Hunting stands|observation-tower
@other_poi|Weitere Offline-POIs|Other offline POIs|marker|505965
tree|Einzelne Bäume|Individual trees|park
fire_hydrant|Hydranten|Fire hydrants|hydrant
crossing|Straßenquerungen|Crossings
parking_space|Einzelne Stellplätze|Individual parking spaces|parking
bicycle_parking|Fahrradstellplätze|Bicycle parking|bicycle
traffic_signals|Ampeln|Traffic lights
level_crossing|Bahnübergänge|Level crossings|rail
services|Autobahnraststätten|Motorway services|highway-rest-area
rest_area|Rastplätze|Rest areas|highway-rest-area
waterfall|Wasserfälle|Waterfalls
tower|Türme|Towers|observation-tower
lighthouse|Leuchttürme|Lighthouses
water_tower|Wassertürme|Water towers|water
windmill|Windmühlen|Windmills
works|Industrieanlagen|Industrial facilities|industry
aerodrome|Flugplätze|Airfields|airport
terminal|Terminals
helipad|Hubschrauberlandeplätze|Helipads|heliport
gate|Flugsteige|Gates
bbq|Grillplätze|Barbecues
taxi|Taxistände|Taxi ranks
car_wash|Waschanlagen|Car washes|car
car_rental|Autovermietungen|Car rental
bicycle_rental|Fahrradverleih|Bicycle rental|bicycle-share
fountain|Brunnen|Fountains|water
telephone|Telefone|Telephones
""".strip().splitlines():
    key, de, *extra = line.split("|")
    if key.startswith("@"):
        group = key[1:]
        GROUPS[group] = (de, *extra)
        TYPES[group] = {}
    else:
        TYPES[group][key] = (de, extra[0] if extra else de, extra[1] if len(extra) > 1 else key.replace("_", "-"))


def glyph(group, kind):
    fallback = GROUPS[group][2]
    icon = TYPES[group].get(kind, ("", "", fallback))[2]
    return group + "-" + (icon if icon in AVAILABLE else fallback)


AVAILABLE = {p.stem[len(group)+1:] for group in GROUPS for p in
             (Path(__file__).parent.parent / "qml/poi-icons/badges").glob(group + "-*.png")}


@lru_cache(maxsize=48)
def indexed_types(path, modified, size, group):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='poi_types'").fetchone():
            return {row[0] for row in db.execute("SELECT kind FROM poi_types WHERE category=?", (group,))}
        return {row[0] for row in db.execute("SELECT DISTINCT kind FROM regional_pois WHERE category=?", (group,))}


def catalogue(group="", build=True):
    if not group:
        return [dict(key=k, de=v[0], en=v[1], children=bool(TYPES[k]),
                     icon=glyph(k, "")) for k, v in GROUPS.items()]
    types = TYPES[group]
    known = set(types) if build or group == "parking" else set()
    indexed = False
    if group != "parking":
        for path in map_folder().resolve().glob("*.pois.sqlite"):
            try:
                stat = path.stat()
                known.update(indexed_types(path, stat.st_mtime_ns, stat.st_size, group))
                indexed = True
            except (OSError, sqlite3.Error):
                continue
    if not indexed:
        known.update(types)
    rows = []
    for kind in sorted(known):
        label = kind.replace("_", " ").capitalize()
        de, en, _ = types.get(kind, (label, label, ""))
        rows.append(dict(key=kind, de=de, en=en, icon=glyph(group, kind)))
    return rows


def selected(hidden, group, kind):
    if group in hidden:
        return False
    if group + ":*" in hidden:
        return group + ":+" + kind in hidden
    return group + ":" + kind not in hidden


def selection_key(group, kind, parking):
    if group == "parking":
        from map_geometry import parking_details
        return parking_details({"parking": parking})["parking_type"]
    return kind
