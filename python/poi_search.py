"""Find named places and nearby categories in regional POI indexes or Photon."""

from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path
import json
import math
from contextlib import closing
import sqlite3
from map_storage import map_folder
import os
import re
import unicodedata
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from dkv_stations import distance_m, matching_station, nearby as dkv_nearby, status as dkv_status
from navigation import PHOTON, request_json
from map_geometry import WORLD, parking_details, project, unproject

LIMIT = 12
RADIUS_KM = 25
NAME_TAGS = {"name", "name:de", "alt_name", "official_name", "brand", "operator"}
FUEL_TYPES = {"fuel", "shop_fuel"}
FUEL_LOGOS = {"aral", "esso", "agip", "eni"}
DKV_FLAGS = {"payment_dkv_yes": True, "payment_dkv_no": False}
PARKING_TEXT_TAGS = {"parking", "fee", "parking:fee", "access"}
PARKING_FLAGS = {
    **{"parking_" + value.replace("-", "_"): ("parking", value)
       for value in ("surface", "underground", "multi-storey", "garage_boxes", "garages", "sheds",
                     "carports", "rooftop", "layby", "street_side", "lane", "shoulder")},
    **{"fee_" + value: ("fee", value) for value in ("yes", "no")},
    **{"parking_fee_" + value: ("parking:fee", value) for value in ("yes", "no")},
    **{"access_" + value: ("access", value)
       for value in ("yes", "no", "private", "customers", "permit", "permissive", "destination", "delivery")},
}
OSM_ELEMENTS = {"N": "node", "W": "way", "R": "relation"}
OVERPASS = "https://overpass.openstreetmap.fr/api/interpreter"
# Label, text aliases, POI types and equivalent OSM tags.
CATEGORIES = [
    ("Tankstelle", "tankstelle tankstellen tanken", FUEL_TYPES, ("amenity:fuel",)),
    ("Restaurant", "restaurant restaurants gaststätte gaststätten gaststaette gaststaetten gasthaus",
     {"restaurant", "pub", "biergarten"}, ("amenity:restaurant", "amenity:pub", "amenity:biergarten")),
    ("Café", "café cafés cafe cafes", {"cafe"}, ("amenity:cafe",)),
    ("Supermarkt", "supermarkt supermärkte supermaerkte discounter lebensmittel",
     {"supermarket"}, ("shop:supermarket",)),
    ("Sehenswürdigkeit", "sehenswürdigkeit sehenswürdigkeiten sehenswuerdigkeit sehenswürdigheit",
     {"attraction", "museum", "viewpoint"}, ("tourism:attraction", "tourism:museum", "tourism:viewpoint")),
    ("Museum", "museum museen", {"museum"}, ("tourism:museum",)),
    ("Apotheke", "apotheke apotheken", {"pharmacy"}, ("amenity:pharmacy",)),
    ("Parkplatz", "parkplatz parkplätze parkplaetze parken", {"parking"}, ("amenity:parking",)),
    ("Hotel", "hotel hotels", {"hotel"}, ("tourism:hotel",)),
    ("Ladestation", "ladestation ladestationen ladesäule ladesäulen",
     {"charging_station"}, ("amenity:charging_station",)),
]


def normalized(value):
    letters = unicodedata.normalize("NFKD", value.casefold())
    return " ".join(re.findall(r"[^\W_]+", "".join(c for c in letters if not unicodedata.combining(c))))


def fuel_details(name, brand="", dkv=None):
    value = normalized(brand or name)
    words = value.split()
    if words and words[0] == "tankstelle":
        words = words[1:]
    logo = words[0] if words and words[0] in FUEL_LOGOS else ""
    return {"fuel": True, "fuel_logo": logo, "dkv": dkv is True}


def category_for(query):
    if not query or " " in query:
        return None
    closest, category = 0.84, None
    for entry in CATEGORIES:
        for word in entry[1].split():
            alias = normalized(word)
            if alias == query:
                return entry
            if len(query) >= 5 and abs(len(query) - len(alias)) <= 2:
                score = SequenceMatcher(None, query, alias, autojunk=False).ratio()
                if score > closest:
                    closest, category = score, entry
    return category


@lru_cache(maxsize=8192)
def similar(token, word):
    return abs(len(token) - len(word)) <= 2 and SequenceMatcher(None, token, word, autojunk=False).ratio() >= 0.72


def relevance(query, name, words):
    if name == query:
        return 0
    if name.startswith(query):
        return 1
    if query in name:
        return 2
    for token in query.split():
        if any(word.startswith(token) for word in words):
            continue
        if len(token) < 4 or not any(similar(token, word) for word in words):
            return None
    return 3


def local_hits(lat, lon):
    dy = RADIUS_KM / 111.195
    dx = dy / max(.05, math.cos(math.radians(lat)))
    for path in map_folder().resolve().glob("*.pmtiles"):
        index = path.with_suffix(".pois.sqlite")
        if not index.is_file() or index.is_symlink():
            continue
        try:
            with closing(sqlite3.connect(index.as_uri() + "?mode=ro", uri=True)) as db:
                rows = db.execute("""SELECT lat,lon,kind,name,brand,parking,fee,access,category
                    FROM regional_pois WHERE lat BETWEEN ? AND ? AND lon BETWEEN ? AND ?
                    AND (name != '' OR brand != '' OR category NOT IN ('other_poi','small_amenities'))""",
                    (lat-dy, lat+dy, lon-dx, lon+dx))
                for y, x, kind, name, brand, parking, fee, access, group in rows:
                    gap = distance_m(lat, lon, y, x)
                    if gap > RADIUS_KM * 1000:
                        continue
                    key = normalized(name or brand)
                    types = {kind, "@shop" if group == "shopping" else group}
                    yield (name or brand, key, tuple(key.split()), types, *project(y,x), gap, brand, None,
                           dict(parking=parking, fee=fee, access=access))
        except sqlite3.Error:
            continue


def offline(query, category, lat, lon, preferred, company_only=False):
    matches = []
    seen = set()
    category_words = [(types, set(query.split()).intersection(normalized(aliases).split()))
                      for _, aliases, types, _ in CATEGORIES]
    wanted_categories = [(types, words) for types, words in category_words if words]
    for name, key, words, types, x, y, distance, brand, dkv, parking_tags in local_hits(lat, lon):
        if company_only and not types.intersection({"@office", "@shop", "@craft", "@service"}):
            continue
        if category and types.intersection(category[2]):
            rank = 0
            name = name or category[0]
        elif not category and name:
            for category_types, aliases in wanted_categories:
                if types.intersection(category_types):
                    words += tuple(aliases)
            rank = relevance(query, key, words)
        else:
            continue
        if rank is None or (name, x, y) in seen:
            continue
        seen.add((name, x, y))
        parking = parking_details(parking_tags) if "parking" in types else None
        matches.append((rank, distance, name, x, y, brand, dkv, bool(types & FUEL_TYPES), parking))
    result = []
    displayed = {}
    nearby = 75 * WORLD / (40075016.69 * max(0.01, math.cos(math.radians(lat))))
    for _, distance, name, x, y, brand, dkv, fuel, parking in sorted(matches, key=lambda match: match[:5]):
        key = normalized(name)
        if any(math.hypot(x - other_x, y - other_y) < nearby for other_x, other_y in displayed.get(key, ())):
            continue
        displayed.setdefault(key, []).append((x, y))
        latitude, longitude = unproject(x, y)
        away = f"{distance / 1000:.1f}".replace(".", ",") + " km"
        item = {"label": f"{name} · {away}", "name": name, "lat": latitude, "lon": longitude}
        if fuel:
            item.update(fuel_details(name, brand, dkv))
        if parking:
            item.update(parking)
            item["label"] = f'{name} ({parking["parking_code"]}) · {away}'
        result.append(item)
        if len(result) == LIMIT:
            break
    return result


@lru_cache(maxsize=48)
def online_fuel_tags(elements):
    if not elements:
        return {}
    selectors = []
    for kind in OSM_ELEMENTS.values():
        ids = [str(identifier) for element, identifier in elements if element == kind]
        if ids:
            selectors.append(f"{kind}(id:{','.join(ids)})[amenity=fuel];")
    if not selectors:
        return {}
    query = "[out:json][timeout:2];(" + "".join(selectors) + ");out tags;"
    try:
        endpoint = os.environ.get("SAILFISH_NAVIGATION_OVERPASS", OVERPASS)
        request = Request(endpoint + "?" + urlencode({"data": query}),
                          headers={"User-Agent": "OsmSail+ POI preview", "Accept": "application/json"})
        with urlopen(request, timeout=2.5) as response:
            payload = response.read(262145)
        if len(payload) > 262144:
            return {}
        data = json.loads(payload)
        return {(element["type"], element["id"]): element.get("tags", {})
                for element in data.get("elements", [])}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


@lru_cache(maxsize=48)
def online(text, category_tags, category_label, lat, lon):
    params = {"limit": LIMIT, "lang": "de", "lat": lat, "lon": lon}
    if category_tags:
        params.update(radius=RADIUS_KM, osm_tag=category_tags)
        resource = "/reverse?"
    else:
        params.update(q=text, zoom=12)
        resource = "/api?"
    endpoint = os.environ.get("SAILFISH_NAVIGATION_GEOCODER", PHOTON).rstrip("/")
    data = request_json(endpoint + resource + urlencode(params, doseq=True), timeout=5)
    result = []
    stations = []
    for feature in data.get("features", []):
        lon, lat = feature["geometry"]["coordinates"]
        props = feature["properties"]
        name = props.get("name") or category_label or props.get("street") or props.get("city")
        if not name:
            continue
        street = " ".join(part for part in (props.get("street"), props.get("housenumber")) if part)
        area = props.get("city") or props.get("locality")
        label = ", ".join(dict.fromkeys(part for part in (name, street, area) if part))
        item = {"label": label, "name": name, "lat": lat, "lon": lon}
        if props.get("osm_key") == "amenity" and props.get("osm_value") == "fuel":
            extra = props.get("extra")
            tags = extra if isinstance(extra, dict) else {}
            kind, identifier = OSM_ELEMENTS.get(props.get("osm_type")), props.get("osm_id")
            osm_id = (kind, identifier) if kind and type(identifier) is int and identifier > 0 else None
            stations.append((item, tags, osm_id))
        elif props.get("osm_key") == "amenity" and props.get("osm_value") == "parking":
            extra = props.get("extra")
            parking = parking_details(extra if isinstance(extra, dict) else {})
            item.update(parking)
            item["label"] = f'{label} ({parking["parking_code"]})'
        result.append(item)
    pending = tuple(sorted({osm_id for _, tags, osm_id in stations
                            if osm_id and tags.get("payment:dkv") not in {"yes", "no"}}))
    details = online_fuel_tags(pending)
    for item, tags, osm_id in stations:
        tags = {**tags, **details.get(osm_id, {})}
        item.update(fuel_details(item["name"], tags.get("brand", ""), tags.get("payment:dkv") == "yes"))
    return result


def station_match(name, station_name, distance):
    logo = fuel_details(name)["fuel_logo"]
    station_logo = fuel_details(station_name)["fuel_logo"]
    return (bool(logo) and logo == station_logo
            or distance <= 8 and (not logo or not station_logo))


def map_fuel_rows(rows, x, y, zoom, width, height):
    if zoom < 15:
        return rows
    units = WORLD / (256 * 2 ** zoom)
    span_x, span_y = width * units, height * units
    left, top = x - span_x / 2, y - span_y / 2
    lat, lon = unproject(x, y)
    corner_lat, corner_lon = unproject(left, top)
    # Fetch the directory once for the viewport and keep rendering bounded.
    radius = min(45_000, distance_m(lat, lon, corner_lat, corner_lon) * 1.15)
    stations = []
    for _, latitude, longitude, name in dkv_nearby(lat, lon, radius, limit=400):
        px, py = project(latitude, longitude)
        u, v = (px - left) / span_x, (py - top) / span_y
        if 0 <= u <= 1 and 0 <= v <= 1:
            stations.append((u, v, latitude, longitude, name))
    matched = set()
    features = []
    for row in rows:
        kind, point, name, *extra = row
        if kind != "fuel":
            features.append(row)
            continue
        tags = extra[0] if extra and isinstance(extra[0], dict) else {}
        props = fuel_details(name, tags.get("brand", ""), tags.get("dkv"))
        latitude, longitude = unproject(left + point[0] * span_x, top + point[1] * span_y)
        # Compare only the few entries within a conservative coordinate window.
        lon_delta = 0.00015 / max(0.08, math.cos(math.radians(latitude)))
        nearby = sorted((distance_m(latitude, longitude, station[2], station[3]), index)
                        for index, station in enumerate(stations)
                        if abs(latitude - station[2]) <= 0.00015
                        and abs(longitude - station[3]) <= lon_delta)
        if nearby and nearby[0][0] <= 12 and (len(nearby) == 1 or nearby[1][0] - nearby[0][0] >= 6):
            distance, index = nearby[0]
            station_name = stations[index][4]
            if station_match(tags.get("brand") or name, station_name, distance):
                props["dkv"] = True
                props["fuel_logo"] = props["fuel_logo"] or fuel_details(station_name)["fuel_logo"]
                matched.add(index)
        features.append([kind, point, name, props])
    for index, (u, v, _, _, name) in enumerate(stations):
        if index not in matched:
            features.append(["fuel", [u, v], name, {**fuel_details(name, dkv=True), "dkv_only": True}])
    return features


def official_dkv_results(query, lat, lon):
    if not dkv_status()["count"]:
        return {"error": "DKV-Liste fehlt. Lade sie unter Einstellungen → DKV-Tankstellen."}
    category = category_for(query)
    text = "" if not query or (category and category[2] == FUEL_TYPES) else query
    items = []
    for distance, latitude, longitude, name in dkv_nearby(lat, lon, RADIUS_KM * 1000, text, LIMIT):
        away = f"{distance / 1000:.1f}".replace(".", ",") + " km"
        items.append({"label": f"{name} · {away}", "name": name, "lat": latitude, "lon": longitude,
                      **fuel_details(name, dkv=True)})
    return {"results": items}


def with_dkv_directory(items):
    result = []
    for item in items:
        if item.get("fuel") and not item.get("dkv"):
            match = matching_station(item["lat"], item["lon"])
            if match:
                distance, _, _, name = match
                station_logo = fuel_details(name)["fuel_logo"]
                current_logo = item.get("fuel_logo")
                if station_match(current_logo or item["name"], name, distance):
                    item = {**item, "dkv": True, "fuel_logo": current_logo or station_logo}
        result.append(item)
    return result


def search(text, use_online, lat, lon, preferred="", dkv_only=False):
    text = text.strip()[:160]
    company_only = bool(re.match(r"^(?:fa\.|firma)\s+", text, flags=re.I))
    text = re.sub(r"^(?:fa\.|firma)\s+", "", text, flags=re.I)
    query = normalized(text)
    if len(query) < 3 and not dkv_only:
        return {"results": []}
    try:
        lat, lon = float(lat), float(lon)
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError("Invalid search location")
        if dkv_only:
            return official_dkv_results(query, lat, lon)
        category = category_for(query)
        if use_online:
            tags, label = (category[3], category[0]) if category else ((), "")
            items = online(text, tags, label, round(lat, 4), round(lon, 4))
        else:
            items = offline(query, category, lat, lon, preferred, company_only)
        return {"results": with_dkv_directory(items)}
    except (OSError, ValueError, KeyError, TypeError):
        return {"error": "Online-Suche nicht erreichbar." if use_online else "POIs konnten nicht gelesen werden."}
