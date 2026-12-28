"""Shared Web Mercator coordinates, vector-tile protobuf reader and map labels."""
import math
import os
from map_storage import map_folder, map_view, save_map_view

WORLD = 1 << 31
MARKERS = {"food", "fuel", "parking", "pharmacy", "camera", "transit", "culture"} | {"place", "number"}


class InvalidTile(ValueError):
    pass


class Reader:
    def __init__(self, data, start=0, end=None):
        self.data = data
        self.pos = start
        self.end = len(data) if end is None else end

    def take(self, length):
        start = self.pos
        if length < 0 or length > self.end - start:
            raise InvalidTile("Unvollständiger Protobuf-Datenblock")
        self.pos += length
        return start, self.pos

    def number(self):
        data = self.data
        pos = self.pos
        end = self.end
        if pos >= end:
            raise InvalidTile("Unvollständiger Protobuf-Datenblock")
        byte = data[pos]
        pos += 1
        if byte < 128:
            self.pos = pos
            return byte

        value = byte & 127
        for shift in range(7, 70, 7):
            if pos >= end:
                self.pos = pos
                raise InvalidTile("Unvollständiger Protobuf-Datenblock")
            byte = data[pos]
            pos += 1
            value |= (byte & 127) << shift
            if byte < 128:
                self.pos = pos
                return value
        self.pos = pos
        raise InvalidTile("Ungültige Protobuf-Zahl")

    def signed(self):
        value = self.number()
        return (value >> 1) ^ -(value & 1)

    def fields(self):
        while self.pos < self.end:
            key = self.number()
            field, wire = key >> 3, key & 7
            if not field:
                raise InvalidTile("Ungültiges Protobuf-Feld")
            if wire == 0:
                value = self.number()
            elif wire == 2:
                value = self.take(self.number())
            elif wire == 1 or wire == 5:
                value = self.take(8 if wire == 1 else 4)
            else:
                raise InvalidTile("Unbekanntes Protobuf-Feldformat")
            yield field, value

    def section(self, bounds):
        return Reader(self.data, *bounds)

    def text(self, bounds):
        return self.data[bounds[0]:bounds[1]].decode("utf-8", errors="replace")


def overlap(a, b):
    return not (a[0] > b[1] or a[1] < b[0] or a[2] > b[3] or a[3] < b[2])


def project(latitude, longitude):
    radians = math.radians(max(-85.05112878, min(85.05112878, latitude)))
    return (longitude + 180) * WORLD / 360, (1 - math.asinh(math.tan(radians)) / math.pi) * WORLD / 2


def unproject(x, y):
    return (math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / WORLD)))),
            x * 360 / WORLD - 180)


PARKING_CODES = {"surface": "P", "garage": "PH", "underground": "TG", "unknown": "P?"}


def parking_details(tags):
    parking = tags.get("parking", "")
    if parking == "underground":
        kind = "underground"
    elif parking in {"multi-storey", "garage_boxes", "garages", "shed", "sheds", "carports"}:
        kind = "garage"
    elif parking in {"surface", "street_side", "lane", "layby", "shoulder", "rooftop"}:
        kind = "surface"
    else:
        kind = "unknown"
    return {"parking_type": kind, "parking_code": PARKING_CODES[kind], "fee": tags.get("parking:fee") or tags.get("fee", ""),
            "access": tags.get("access", "")}


def road_type(tags, reference):
    highway = next((value for key, value in tags if key == "highway"), "")
    if highway in ("motorway", "motorway_link"):
        return "motorway"
    if highway in ("trunk", "trunk_link", "primary", "secondary", "tertiary"):
        prefix = reference.split(";", 1)[0].strip()
        for marker in ("St", "B", "L", "K", "S"):
            if prefix.startswith(marker) and prefix[len(marker):].lstrip()[:1].isdigit():
                return "rural"
    return ""


def startup():
    view = map_view()
    available = sorted(path for path in map_folder().resolve().glob("*.pmtiles") if path.is_file())
    return {"map_path": view["map"] or (str(available[0]) if available else ""),
            "map_pinned": bool(view["map"]), "details": view["details"],
            "car_mode": os.environ.get("SAILFISH_NAVIGATION_CAR_MODE") == "1",
            "car_display": bool(os.environ.get("SAILPLAY_RENDERER_SERVICE"))}
