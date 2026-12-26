"""Search an address sidecar without network access."""
from pathlib import Path
import sqlite3
import unicodedata


def normalized(value):
    return "".join(char for char in unicodedata.normalize("NFKD", value.strip().casefold())
                   if not unicodedata.combining(char))


def street_prefix(value):
    return normalized(value).rstrip(".")


def addresses_near_place(db, place, street, number, lat, lon):
    if not place or place.isdecimal():
        return []
    try:
        center = db.execute(
            "SELECT lat,lon,kind FROM places WHERE key=? "
            "ORDER BY (lat-?)*(lat-?) + (lon-?)*(lon-?) LIMIT 1",
            (place, lat, lat, lon, lon)).fetchone()
    except sqlite3.OperationalError:
        return []
    if not center:
        return []
    y, x, kind = center
    district = kind in ("village", "suburb", "quarter", "neighbourhood", "hamlet")
    latitude_radius = .025 if district else .045
    longitude_radius = .038 if district else .065
    return db.execute(
        "SELECT DISTINCT street,number,city,postcode,lat,lon FROM addresses "
        "WHERE street_key>=? AND street_key<? AND (?='' OR number_key=?) "
        "AND (? OR (city_key='' AND postcode='')) AND lat BETWEEN ? AND ? AND lon BETWEEN ? AND ? "
        "ORDER BY (lat-?)*(lat-?) + (lon-?)*(lon-?) LIMIT 25",
        (street, street+"\U0010ffff", number, number, district,
         y-latitude_radius, y+latitude_radius, x-longitude_radius, x+longitude_radius, y, y, x, x)).fetchall()


def search(path, place, street, number, lat, lon):
    index = Path(path).with_suffix(".addresses.sqlite")
    if not index.is_file():
        return {"error": "Für diese Karte fehlt der Offline-Adressindex."}
    street, number, place = street_prefix(street), normalized(number), normalized(place)
    approximate = False
    if not street:
        if not place:
            return {"error": "Bitte einen Ort, eine PLZ oder einen Straßennamen eingeben."}
        return search_place(index, place, lat, lon)
    clauses = ["street_key >= ?", "street_key < ?"]
    args = [street, street + "\U0010ffff"]
    if number:
        clauses.append("number_key = ?")
        args.append(number)
    if place:
        clauses.append("(city_key = ? OR postcode = ?)")
        args.extend((place, place))
    sql = """SELECT DISTINCT street, number, city, postcode, lat, lon FROM addresses WHERE """
    sql += " AND ".join(clauses)
    sql += """ ORDER BY CASE WHEN city = '' THEN 1 ELSE 0 END,
                 (lat-?)*(lat-?) + (lon-?)*(lon-?) LIMIT 25"""
    try:
        with sqlite3.connect(index.resolve().as_uri() + "?mode=ro", uri=True) as db:
            rows = db.execute(sql, [*args, lat, lat, lon, lon]).fetchall()
            if not rows and place:
                rows = addresses_near_place(db, place, street, number, lat, lon)
                approximate = bool(rows)
    except sqlite3.Error:
        return {"error": "Der Offline-Adressindex konnte nicht gelesen werden."}
    return {"results": [
        {"label": ", ".join(filter(None, (f"{street} {number}", " ".join(filter(None, (postcode, city)))))),
         "lat": lat, "lon": lon, "exact": not approximate}
        for street, number, city, postcode, lat, lon in rows
    ]}

def search_place(index, place, lat, lon):
    try:
        with sqlite3.connect(index.resolve().as_uri() + "?mode=ro", uri=True) as db:
            if not place.isdecimal() and db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='places'"
            ).fetchone():
                rows = db.execute(
                    "SELECT name, lat, lon FROM places WHERE key >= ? AND key < ? "
                    "ORDER BY key != ?, (lat-?)*(lat-?) + (lon-?)*(lon-?) LIMIT 25",
                    (place, place + "\U0010ffff", place, lat, lat, lon, lon),
                ).fetchall()
                if rows:
                    return {"results": [{"label": name, "lat": y, "lon": x, "exact": True}
                                        for name, y, x in rows]}
            rows = db.execute(
                "SELECT CASE WHEN city='' THEN postcode ELSE city END, avg(lat), avg(lon) "
                "FROM addresses WHERE city_key = ? OR postcode = ? GROUP BY 1 LIMIT 25",
                (place, place),
            ).fetchall()
    except sqlite3.Error:
        return {"error": "Der Offline-Ortsindex konnte nicht gelesen werden."}
    return {"results": [{"label": name, "lat": y, "lon": x, "exact": True}
                        for name, y, x in rows]}


def edit_distance(a, b):
    row = list(range(len(b) + 1))
    for i, first in enumerate(a, 1):
        next_row = [i]
        for j, second in enumerate(b, 1):
            next_row.append(min(row[j] + 1, next_row[-1] + 1,
                                row[j - 1] + (first != second)))
        row = next_row
    return row[-1]


def suggest(place, street, number, path, field, lat, lon):
    query = {"place": place, "street": street, "number": number}.get(field, "").strip()
    if len(query) < (1 if field == "number" else 2):
        return {"results": []}
    if field == "place":
        result = search(path, place, "", "", lat, lon)
        if not result.get("results") and len(query) >= 4:
            index = Path(path).with_suffix(".addresses.sqlite")
            key = normalized(query)
            try:
                with sqlite3.connect(index.resolve().as_uri() + "?mode=ro", uri=True) as db:
                    db.create_function("edit_distance", 2, edit_distance, deterministic=True)
                    rows = db.execute(
                        "SELECT name, lat, lon, edit_distance(key, ?) AS distance FROM places "
                        "WHERE length(key) BETWEEN ? AND ? AND distance <= ? "
                        "ORDER BY distance, (lat-?)*(lat-?) + (lon-?)*(lon-?) LIMIT 6",
                        (key, len(key)-2, len(key)+2, 1 if len(key)<6 else 2, lat, lat, lon, lon),
                    ).fetchall()
                result = {"results": [{"label": name, "lat": y, "lon": x} for name, y, x, _ in rows]}
            except sqlite3.Error:
                pass
        return {"results": [
            dict(item, suggestion=item["label"]) for item in result.get("results", [])[:8]
        ]}
    if field == "number":
        result = search(path, place, street, number, lat, lon)
        return {"results": [dict(item, suggestion=number, destination=item)
                            for item in result.get("results", [])[:8]]}
    index = Path(path).with_suffix(".addresses.sqlite")
    key, city = street_prefix(street), normalized(place)
    try:
        with sqlite3.connect(index.resolve().as_uri() + "?mode=ro", uri=True) as db:
            rows = db.execute(
                "SELECT street, avg(lat), avg(lon) FROM addresses WHERE street_key >= ? "
                "AND street_key < ? AND (?='' OR city_key=? OR postcode=?) "
                "GROUP BY street ORDER BY (avg(lat)-?)*(avg(lat)-?) + "
                "(avg(lon)-?)*(avg(lon)-?) LIMIT 8",
                (key, key+"\U0010ffff", city, city, city, lat, lat, lon, lon),
            ).fetchall()
            if not rows and city:
                nearby = addresses_near_place(db, city, key, "", lat, lon)
                unique = {}
                for name, _, _, _, y, x in nearby:
                    unique.setdefault(name, (name, y, x))
                rows = list(unique.values())[:8]
    except sqlite3.Error:
        rows = []
    return {"results": [{"label": name, "suggestion": name, "lat": y, "lon": x}
                        for name, y, x in rows]}


def search_installed(path, place, street, number, lat, lon):
    from offline_address import search as search_obf
    return across_maps(path, lat, lon, lambda current: search(current, place, street, number, lat, lon),
                       search_obf(place, street, number, path))


def suggest_installed(place, street, number, path, field, lat, lon):
    from offline_address import suggest as suggest_obf
    return across_maps(path, lat, lon,
                       lambda current: suggest(place, street, number, current, field, lat, lon),
                       suggest_obf(place, street, number, path, field))


def across_maps(preferred, lat, lon, lookup, obf_result):
    from map_storage import map_folder

    maps = sorted(map_folder().resolve().glob("*.pmtiles"), key=lambda path: str(path) != preferred)
    matches = {}
    error = ""
    for result in (*map(lookup, maps), obf_result if not maps or obf_result.get("results") else {}):
        error = error or result.get("error", "")
        for item in result.get("results", []):
            key = (item["label"], round(item["lat"], 5), round(item["lon"], 5))
            previous = matches.get(key)
            if previous is None or item.get("exact") and not previous.get("exact"):
                matches[key] = item
    if not matches and error:
        return {"error": error}
    return {"results": sorted(matches.values(), key=lambda item: (
        not item.get("exact", True), (item["lat"] - lat)**2 + (item["lon"] - lon)**2,
    ))[:25]}
