"""Find named places and nearby categories in local OBF maps or Photon."""

from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path
import json
import math
import mmap
import os
import re
import unicodedata
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from dkv_stations import distance_m, matching_station, nearby as dkv_nearby, status as dkv_status
from navigation import PHOTON, request_json
from obf_map import Reader, WORLD, coverage, map_paths, overlap, parking_details, project, unproject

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
# Label, text aliases, OBF subcategories and equivalent OSM tags.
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


@lru_cache(maxsize=8)
def poi_tiles(path, mtime_ns, size):
    indexes = []
    with path.open("rb") as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
        for field, bounds in Reader(data).fields():
            if field != 8:
                continue
            index = Reader(data, *bounds)
            categories, tiles, names, payments, parking = {}, [], {}, {}, {}
            ordinal = 0
            for tag, value in index.fields():
                if tag == 3:
                    fields = [(kind, index.text(text)) for kind, text in index.section(value).fields()
                              if kind in (1, 3)]
                    group = next((name for kind, name in fields if kind == 1), "")
                    subtypes = (name for kind, name in fields if kind == 3)
                    categories.update({(number << 7) | ordinal: (name, "@" + group)
                                       for number, name in enumerate(subtypes)})
                    ordinal += 1
                elif tag == 5:
                    tables = (entry for kind, entry in index.section(value).fields() if kind == 4)
                    for number, table in enumerate(tables):
                        name = next((index.text(text) for kind, text in index.section(table).fields()
                                     if kind == 1), "")
                        if name in NAME_TAGS or name in PARKING_TEXT_TAGS:
                            names[number] = name
                        elif name in DKV_FLAGS:
                            payments[number] = DKV_FLAGS[name]
                        elif name in PARKING_FLAGS:
                            parking[number] = PARKING_FLAGS[name]
                elif tag == 9:
                    header = {}
                    for kind, number in index.section(value).fields():
                        if kind in (1, 2, 3):
                            header[kind] = number
                        if len(header) == 3:
                            break
                    if len(header) == 3 and 0 <= header[1] <= 24:
                        unit = 1 << (31 - header[1])
                        tiles.append((header[2] * unit, header[3] * unit, unit, value))
            indexes.append((categories, tiles, names, payments, parking))
    return indexes


def subtype_id(value):
    return (value >> 1) & (32767 if value & 1 else 31)


def signed(value):
    return (value >> 1) ^ -(value & 1)


@lru_cache(maxsize=2)
def local_hits(lat, lon, sources, radius_km=RADIUS_KM, parking_only=False):
    center_x, center_y = project(lat, lon)
    metres_per_unit = 40075016.69 * max(0.01, math.cos(math.radians(lat))) / WORLD
    radius = radius_km * 1000 / metres_per_unit
    viewport = (center_x - radius, center_x + radius, center_y - radius, center_y + radius)
    hits = []
    for path, mtime_ns, size in sources:
        try:
            if not overlap(coverage(path, mtime_ns, size), viewport):
                continue
            indexes = poi_tiles(path, mtime_ns, size)
            with path.open("rb") as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
                for categories, tiles, names, payments, parking in indexes:
                    for left, top, unit, block in tiles:
                        if not overlap((left, left + unit, top, top + unit), viewport):
                            continue
                        for kind, bounds in Reader(data, *block).fields():
                            if kind != 5:
                                continue
                            dx = dy = None
                            name = ""
                            types = set()
                            text_tags = []
                            text_index = 0
                            aliases = {}
                            parking_tags = {}
                            dkv = None
                            reader = Reader(data, *bounds)
                            for field, value in reader.fields():
                                if field == 2:
                                    dx = signed(value)
                                elif field == 3:
                                    dy = signed(value)
                                elif field == 4 and value in categories:
                                    types.update(categories[value])
                                elif field > 4 and parking_only and "parking" not in types:
                                    break
                                elif field == 5:
                                    subtype = subtype_id(value)
                                    payment = payments.get(subtype)
                                    if payment is False or dkv is None:
                                        dkv = payment
                                    if subtype in parking and "parking" in types:
                                        key, attribute = parking[subtype]
                                        parking_tags[key] = attribute
                                elif field == 6 or (field == 7 and not name):
                                    name = reader.text(value)
                                elif field == 14:
                                    text_tags.append(names.get(subtype_id(value)))
                                elif field == 15 and text_index < len(text_tags):
                                    tag = text_tags[text_index]
                                    text_index += 1
                                    if tag in NAME_TAGS:
                                        aliases[tag] = reader.text(value)
                                    elif tag in PARKING_TEXT_TAGS and "parking" in types:
                                        parking_tags[tag] = reader.text(value)
                            name = aliases.get("name:de") or aliases.get("name") or name or next(iter(aliases.values()), "")
                            if (dx is None or dy is None or not (name or types)
                                    or (parking_only and "parking" not in types)):
                                continue
                            x, y = left + dx * 128, top + dy * 128
                            distance = math.hypot(x - center_x, y - center_y) * metres_per_unit
                            if distance <= radius_km * 1000:
                                key = normalized(name)
                                words = set(key.split())
                                for alias in aliases.values():
                                    words.update(normalized(alias).split())
                                hits.append((name, key, tuple(words), types, x, y, distance, aliases.get("brand", ""), dkv, parking_tags))
        except (OSError, ValueError, TypeError):
            continue
    return hits


def offline(query, category, lat, lon, preferred, company_only=False):
    matches = []
    seen = set()
    sources = []
    for path in map_paths(preferred):
        try:
            stat = path.stat()
            sources.append((path, stat.st_mtime_ns, stat.st_size))
        except OSError:
            continue
    category_words = [(types, set(query.split()).intersection(normalized(aliases).split()))
                      for _, aliases, types, _ in CATEGORIES]
    wanted_categories = [(types, words) for types, words in category_words if words]
    for name, key, words, types, x, y, distance, brand, dkv, parking_tags in local_hits(round(lat, 4), round(lon, 4), tuple(sources)):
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


@lru_cache(maxsize=12)
def parking_pois(lat, lon, radius_km, sources):
    return [(name, x, y, parking_details(tags)) for name, _, _, _, x, y, _, _, _, tags
            in local_hits(lat, lon, sources, radius_km, True) if tags]


def map_parking_rows(rows, x, y, zoom, width, height, paths):
    if not any(row[0] == "parking" for row in rows):
        return rows
    sources = []
    for path in paths:
        try:
            location = Path(path)
            stat = location.stat()
            sources.append((location, stat.st_mtime_ns, stat.st_size))
        except OSError:
            continue
    units = WORLD / (256 * 2 ** zoom)
    span_x, span_y = width * units, height * units
    left, top = x - span_x / 2, y - span_y / 2
    lat, lon = unproject(x, y)
    scale = 40075016.69 * max(0.01, math.cos(math.radians(lat))) / WORLD
    # Snap the lookup centre to reuse the parking index while panning.
    radius_km = max(2, math.ceil(math.hypot(span_x, span_y) * scale / 2000 + 1))
    records = parking_pois(round(lat, 2), round(lon, 2), radius_km, tuple(sources))
    features = []
    for row in rows:
        kind, point, name, *extra = row
        if kind != "parking":
            features.append(row)
            continue
        attributes = extra[0] if extra else parking_details({})
        px, py = left + point[0] * span_x, top + point[1] * span_y
        norm_name = normalized(name)
        candidates = sorted((distance, index) for index, (candidate, nx, ny, _) in enumerate(records)
                            if (distance := math.hypot(px - nx, py - ny) * scale) <= 8
                            or (distance <= 30 and norm_name and norm_name == normalized(candidate)))
        if candidates and (len(candidates) == 1 or candidates[1][0] - candidates[0][0] >= 5):
            details = records[candidates[0][1]][3]
            known_type = attributes["parking_type"]
            attributes = {key: value or details[key] for key, value in attributes.items()}
            if known_type == "unknown":
                attributes["parking_type"] = details["parking_type"]
                attributes["parking_code"] = details["parking_code"]
        features.append([kind, point, name, attributes])
    return features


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
