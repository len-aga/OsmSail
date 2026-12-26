"""Look up addresses stored in the sequential city and street blocks of OBF."""

from functools import lru_cache
import mmap
import re
import unicodedata

from obf_map import Reader, map_paths, unproject


def normalize(text):
    text = unicodedata.normalize("NFKD", text.casefold())
    return "".join(char for char in text if char.isalnum())


def signed(value):
    return (value >> 1) ^ -(value & 1)


def city_headers(data, postcode):
    root = Reader(data)
    for field, part in root.fields():
        if field != 7:
            continue
        address = root.section(part)
        for tag, group_limits in address.fields():
            if tag != 6:
                continue
            group = address.section(group_limits)
            kind = None
            headers = []
            blocks = []
            for key, value in group.fields():
                if key == 2:
                    kind = value
                    if postcode != (kind == 2):
                        break
                elif key == 5:
                    headers.append(value)
                elif key == 7:
                    blocks.append(value)
            if postcode != (kind == 2) or (not postcode and kind not in (0, 1, 3)):
                continue
            for header, block in zip(headers, blocks):
                city = dict(group.section(header).fields())
                if not all(key in city for key in (2, 5, 6)):
                    continue
                name = group.text(city[2])
                yield normalize(name), name, city[5], city[6], block


@lru_cache(maxsize=12)
def address_index(path, mtime_ns, size, postcode):
    # Store only city metadata and OBF offsets, never an open map or mmap.
    with open(path, "rb") as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
        return tuple(city_headers(data, postcode))


def result(label, x, y, score, suggestion=""):
    lat, lon = unproject(x, y)
    return score, {"label": label, "lat": lat, "lon": lon, "exact": True, "suggestion": suggestion}


def find_in_file(path, place, postcode, street, number, completion):
    stat = path.stat()
    cities = address_index(path, stat.st_mtime_ns, stat.st_size, postcode)
    with open(path, "rb") as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
        for key, city, cx, cy, limits in cities:
            if key != place and not (completion == "place" and key.startswith(place)) and (postcode or place not in key):
                continue
            city_score = 2 if key == place else 1 if key.startswith(place) else 0
            block = Reader(data, *limits)
            if not street:
                yield result(city, cx, cy, city_score, city)
                continue
            for field, limits in block.fields():
                if field != 12:
                    continue
                road = block.section(limits)
                title = ""
                dx, dy = 0, 0
                houses = []
                for key, value in road.fields():
                    if key == 1:
                        title = road.text(value)
                        if street not in normalize(title):
                            break
                    elif key == 3:
                        dx = signed(value)
                    elif key == 4:
                        dy = signed(value)
                    elif key == 12 and number:
                        houses.append(value)
                normalized_title = normalize(title)
                if street not in normalized_title:
                    continue
                score = city_score + (4 if normalized_title == street else 2 if normalized_title.startswith(street) else 0)
                sx, sy = (cx >> 7) + dx, (cy >> 7) + dy
                if not number:
                    yield result(f"{title}, {city}", sx << 7, sy << 7, score, title)
                    continue
                for house in houses:
                    props = dict(road.section(house).fields())
                    if 1 not in props or 7 not in props or 8 not in props:
                        continue
                    house_numbers = re.split(r"[;,]", road.text(props[1]))
                    if postcode and 14 in props and normalize(road.text(props[14])) != place:
                        continue
                    x, y = sx + signed(props[7]), sy + signed(props[8])
                    for house_number in house_numbers:
                        key = normalize(house_number)
                        if key == number or (completion == "number" and key.startswith(number)):
                            yield result(f"{title} {house_number.strip()}, {city}", x << 7, y << 7,
                                         score + (2 if key == number else 0), house_number.strip())


def search(place, street, number, preferred="", completion=""):
    place, street, number = map(normalize, (place, street, number))
    if not place or (number and not street):
        return {"error": "Bitte Ort oder PLZ und für eine Hausnummer auch die Straße eingeben."}
    maps = map_paths(preferred)
    if not maps:
        return {"error": "Für die Offline-Suche zuerst eine Region herunterladen oder eine OBF-Karte öffnen."}
    results = {}
    read_any = False
    for path in maps:
        try:
            for score, hit in find_in_file(path, place, place.isdecimal(), street, number, completion):
                result_key = (normalize(hit["label"]), round(hit["lat"], 4), round(hit["lon"], 4))
                if completion:
                    result_key = normalize(hit["suggestion"])
                existing = results.get(result_key)
                if existing is None or score > existing[0]:
                    results[result_key] = (score, hit)
                if len(results) >= 500:
                    break
            read_any = True
        except (OSError, ValueError, TypeError):
            continue
        if len(results) >= 500:
            break
    if not read_any:
        return {"error": "Die lokalen Karten konnten nicht durchsucht werden."}
    ranked = sorted(results.values(), key=lambda item: (-item[0], item[1]["label"].casefold()))
    return {"results": [hit for _, hit in ranked[:6 if completion else 20]]}


def suggest(place, street, number, preferred, field):
    if field == "place" and len(normalize(place)) >= 2:
        return search(place, "", "", preferred, field)
    if field == "street" and len(normalize(street)) >= 2:
        return search(place, street, "", preferred, field)
    if field == "number" and normalize(number):
        return search(place, street, number, preferred, field)
    return {"results": []}
