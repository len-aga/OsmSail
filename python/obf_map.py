"""Read the vector map sections of an OsmAnd OBF file for the preview."""

from collections import OrderedDict
from datetime import datetime, timezone
from functools import lru_cache
from itertools import chain
import math
import mmap
import os
from pathlib import Path
from threading import Lock

from map_storage import map_folder, map_view, save_map_view

WORLD = 1 << 31
MAX_FEATURES = 6000
MAX_POINTS = 100000
BLOCK_CACHE_POINTS = 220000
BLOCK_CACHE_ENTRIES = 192
decoded_blocks = OrderedDict()
decoded_blocks_lock = Lock()
decoded_blocks_points = 0
TILE_CACHE_POINTS = 240000
TILE_CACHE_ENTRIES = 96
feature_tiles = OrderedDict()
feature_tiles_lock = Lock()
feature_tiles_points = 0
POI_TYPES = {
    ("amenity", "parking"): "parking",
    ("highway", "speed_camera"): "camera",
    ("amenity", "restaurant"): "food",
    ("amenity", "cafe"): "food",
    ("amenity", "fast_food"): "food",
    ("amenity", "fuel"): "fuel",
    ("amenity", "pharmacy"): "pharmacy",
    ("public_transport", "platform"): "transit",
    ("highway", "bus_stop"): "transit",
    ("tourism", "museum"): "culture",
    ("tourism", "attraction"): "culture",
}
MARKERS = set(POI_TYPES.values()) | {"place", "number"}


class InvalidObf(ValueError):
    pass


class Reader:
    def __init__(self, data, start=0, end=None):
        self.data = data
        self.pos = start
        self.end = len(data) if end is None else end

    def take(self, length):
        start = self.pos
        if length < 0 or length > self.end - start:
            raise InvalidObf("Unvollständiger OBF-Datenblock")
        self.pos += length
        return start, self.pos

    def number(self):
        data = self.data
        pos = self.pos
        end = self.end
        if pos >= end:
            raise InvalidObf("Unvollständiger OBF-Datenblock")
        byte = data[pos]
        pos += 1
        if byte < 128:
            self.pos = pos
            return byte

        value = byte & 127
        for shift in range(7, 70, 7):
            if pos >= end:
                self.pos = pos
                raise InvalidObf("Unvollständiger OBF-Datenblock")
            byte = data[pos]
            pos += 1
            value |= (byte & 127) << shift
            if byte < 128:
                self.pos = pos
                return value
        self.pos = pos
        raise InvalidObf("Ungültige OBF-Zahl")

    def signed(self):
        value = self.number()
        return (value >> 1) ^ -(value & 1)

    def fixed(self):
        start = self.pos
        if start >= self.end:
            raise InvalidObf("Fehlende OBF-Blocklänge")
        width = 8 if self.data[start] & 128 else 4
        start, end = self.take(width)
        return int.from_bytes(self.data[start:end], "big") & ((1 << (width * 8 - 1)) - 1)

    def fields(self):
        while self.pos < self.end:
            key = self.number()
            field, wire = key >> 3, key & 7
            if not field:
                raise InvalidObf("Ungültiges OBF-Feld")
            if wire == 0:
                value = self.number()
            elif wire == 2:
                value = self.take(self.number())
            elif wire == 6:
                value = self.take(self.fixed())
            elif wire == 1 or wire == 5:
                value = self.take(8 if wire == 1 else 4)
            else:
                raise InvalidObf("Unbekanntes OBF-Feldformat")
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


def map_paths(preferred=""):
    folder = map_folder().resolve()
    candidates = sorted(folder.glob("*.obf"))
    if preferred:
        path = Path(preferred).expanduser().resolve()
        if path in candidates:
            candidates.remove(path)
            candidates.insert(0, path)
    result = []
    seen = set()
    for path in candidates:
        try:
            path = path.resolve()
            if path.parent == folder and path not in seen and path.is_file() and path.stat().st_size > 0:
                seen.add(path)
                result.append(path)
        except (OSError, RuntimeError):
            continue
    return result


@lru_cache(maxsize=16)
def map_header(path, mtime_ns, size):
    """Reuse the parsed index without retaining an open map file."""
    with path.open("rb") as stream:
        stat = os.fstat(stream.fileno())
        if (stat.st_mtime_ns, stat.st_size) != (mtime_ns, size):
            raise InvalidObf("Die Kartendatei wurde aktualisiert")
        with mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
            index = MapFile(data)
            return index.levels, index.version, index.created, index.name


def coverage(path, mtime_ns, size):
    levels, *_ = map_header(path, mtime_ns, size)
    return max(levels, key=lambda level: level[1])[2]


def preview_selection(preferred, x, y, zoom, width, height, pinned=False, details=False,
                      contours=False, hillshade=False, relief=False):
    options = {"buildings_3d": True} if relief else {"tiled": True}
    if pinned:
        result = preview(preferred, x, y, zoom, width, height, include_road_type=True, details=details, **options)
        if "error" not in result:
            result["path"] = preferred
    else:
        result = preview_auto(preferred, x, y, zoom, width, height, details, **options)
    if "error" not in result and zoom >= 15:
        from poi_search import map_fuel_rows, map_parking_rows
        source = result.get("path") or preferred
        rows = map_parking_rows(result["features"], x, y, zoom, width, height, [source] if source else [])
        result["features"] = map_fuel_rows(rows, x, y, zoom, width, height)
    if "error" not in result and (contours or hillshade or relief):
        from terrain import frame
        result["terrain"] = frame(x, y, zoom, width, height, contours, hillshade, relief)
    return result


def preview_auto(preferred, x, y, zoom, width, height, details=False, **options):
    matches = []
    for path in map_paths(preferred):
        try:
            stat = path.stat()
            left, right, top, bottom = coverage(path, stat.st_mtime_ns, stat.st_size)
        except (OSError, ValueError, TypeError):
            continue
        if left <= x <= right and top <= y <= bottom:
            area = (right - left) * (bottom - top)
            matches.append((area, path))
    for _, path in sorted(matches, key=lambda match: match[0]):
        result = preview(str(path), x, y, zoom, width, height, include_road_type=True, details=details, **options)
        if result["features"]:
            result["path"] = str(path)
            return result
    if preferred and Path(preferred).is_file():
        return preview(preferred, x, y, zoom, width, height, include_road_type=True, details=details, **options)
    return {"features": [], "name": "", "path": ""}


AREA_TYPES = {
    ("natural", "wood"): "forest",
    ("landuse", "forest"): "forest",
    ("landuse", "farmland"): "fields",
    ("landuse", "farmyard"): "fields",
    ("landuse", "orchard"): "orchard",
    ("landuse", "vineyard"): "orchard",
    ("landuse", "grass"): "meadow",
    ("landuse", "meadow"): "meadow",
    ("natural", "grassland"): "meadow",
    ("landuse", "recreation_ground"): "green",
    ("leisure", "park"): "green",
    ("leisure", "garden"): "green",
    ("leisure", "pitch"): "sports",
    ("leisure", "sports_centre"): "sports",
    ("natural", "scrub"): "scrub",
    ("natural", "heath"): "scrub",
    ("natural", "wetland"): "wetland",
    ("landuse", "residential"): "settlement",
    ("landuse", "commercial"): "business",
    ("landuse", "industrial"): "business",
    ("landuse", "retail"): "business",
}


def classify(tags, area, zoom):
    if zoom >= 17:
        for pair in tags:
            if pair in POI_TYPES:
                return POI_TYPES[pair]
    for tag, value in tags:
        if tag == "building" and value != "no" and zoom >= 16:
            return "building"
        if not area and tag == "place" and value in (
                "city", "town", "village", "suburb", "neighbourhood", "hamlet", "quarter", "square"):
            return "place"
        if not area and tag == "addr:housenumber" and zoom >= 19:
            return "number"
        if area:
            if (tag == "natural" and value == "water") or tag == "water":
                return "water"
            if (tag, value) in AREA_TYPES:
                return AREA_TYPES[tag, value]
        else:
            if tag == "highway":
                if value in ("motorway", "trunk", "primary", "secondary", "tertiary",
                             "motorway_link", "trunk_link", "primary_link", "secondary_link"):
                    return "main"
                if value in ("residential", "unclassified", "living_street", "service", "road"):
                    return "road"
                if zoom >= 14 and value in ("path", "footway", "cycleway", "track", "steps", "pedestrian"):
                    return "path"
            if tag == "waterway" and value in ("river", "canal", "stream"):
                return "river"
            if tag == "railway" and value in ("rail", "light_rail", "tram"):
                return "rail"
    return None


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


def feature_names(reader, item, rules, strings):
    found = {}
    if 10 in item:
        names = reader.section(item[10])
        while names.pos < names.end:
            tag, _ = rules.get(names.number(), ("", ""))
            index = names.number()
            if index < len(strings) and tag in ("name", "addr:housenumber", "ref", "height", "building:levels", "brand", "payment:dkv"):
                found[tag] = strings[index]
    return found


def building_height(tags, names):
    attributes = dict(tags)
    attributes.update(names)
    for key, factor in (("height", 1), ("building:levels", 3)):
        raw = attributes.get(key, "").strip().lower().replace(",", ".")
        if key == "height" and raw.endswith("m"):
            raw = raw[:-1].strip()
        try:
            meters = float(raw) * factor
        except ValueError:
            continue
        if math.isfinite(meters) and 0 < meters <= 1200:
            return meters
    # Older maps commonly provide the outline alone.
    return 3 if attributes.get("building") in {"garage", "garages", "shed", "hut"} else 8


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


class MapFile:
    def __init__(self, data, header=None, signature=None):
        self.data = data
        self.signature = signature
        if header is not None:
            self.levels, self.version, self.created, self.name = header
            return
        self.levels = []
        self.version = None
        self.created = None
        self.name = ""
        confirm = None
        reader = Reader(data)
        for field, value in reader.fields():
            if field == 1:
                self.version = value
            elif field == 18 and isinstance(value, int):
                if 0 < value <= 253402300799000:
                    self.created = datetime.fromtimestamp(value / 1000, timezone.utc).date().isoformat()
            elif field == 6:
                self.read_index(reader.section(value))
            elif field == 32:
                confirm = value
        if not isinstance(self.version, int) or self.version != confirm or not self.levels:
            raise InvalidObf("Keine vollständige OBF-Vektorkarte gefunden")

    def read_index(self, index):
        rules = {}
        roots = []
        for field, value in index.fields():
            if field == 2:
                self.name = index.text(value)
            elif field == 4:
                item = dict(index.section(value).fields())
                if 3 in item:
                    rule_id = item.get(7, len(rules) + 1)
                    rules[rule_id] = (index.text(item[3]), index.text(item[5]) if 5 in item else "")
            elif field == 5:
                roots.append(value)
        for root in roots:
            meta = {}
            boxes = []
            for field, value in index.section(root).fields():
                if field in (1, 2, 3, 4, 5, 6):
                    meta[field] = value
                elif field == 7:
                    boxes.append(value)
            if set(meta) == {1, 2, 3, 4, 5, 6}:
                bounds = tuple(meta[key] for key in (3, 4, 5, 6))
                self.levels.append((meta[2], meta[1], bounds, boxes, rules, root))

    @staticmethod
    def boxes(data, limits, parent, viewport, root, depth=0, order=()):
        if depth >= 32:
            raise InvalidObf("OBF-Kartenbaum ist zu tief")
        reader = Reader(data, *limits)
        bounds = list(parent)
        children = []
        block = None
        while reader.pos < reader.end:
            key = reader.number()
            field, wire = key >> 3, key & 7
            if field in (1, 2, 3, 4) and wire == 0:
                bounds[field - 1] += reader.signed()
            elif field == 5 and wire in (5, 6):
                block = limits[0] + reader.fixed()
            elif field == 7 and wire == 6:
                children.append(reader.take(reader.fixed()))
            elif wire == 0:
                reader.number()
            elif wire == 2:
                reader.take(reader.number())
            elif wire == 6:
                reader.take(reader.fixed())
            elif wire in (1, 5):
                reader.take(8 if wire == 1 else 4)
            else:
                raise InvalidObf("Ungültiger OBF-Kartenbaum")
        if not overlap(bounds, viewport):
            return
        if block is not None:
            if not root[0] <= block < root[1]:
                raise InvalidObf("Ungültiger OBF-Blockverweis")
            yield block, bounds, order
        for position, child in enumerate(children, 1):
            yield from MapFile.boxes(data, child, bounds, viewport, root, depth + 1, order + (position,))

    def decode_block(self, block, box_bounds, rules, root, zoom):
        reader = Reader(self.data, block, root[1])
        content = reader.section(reader.take(reader.number()))
        objects = []
        strings = []
        for field, value in content.fields():
            if field == 12:
                objects.append(value)
            elif field == 15:
                strings = [content.text(text) for tag, text in content.section(value).fields() if tag == 1]

        for value in objects:
            item = dict(content.section(value).fields())
            area = 2 in item
            geometry = item.get(2 if area else 1)
            if geometry is None or 7 not in item:
                continue
            types = content.section(item[7])
            tags = []
            while types.pos < types.end:
                tags.append(rules.get(types.number(), ("", "")))
            style = classify(tags, area, zoom)
            if style is None:
                continue

            coords = content.section(geometry)
            x, y = box_bounds[0] & ~31, box_bounds[2] & ~31
            line = []
            min_x, max_x, min_y, max_y = WORLD, 0, WORLD, 0
            while coords.pos < coords.end:
                x += coords.signed() * 32
                y += coords.signed() * 32
                min_x, max_x = min(min_x, x), max(max_x, x)
                min_y, max_y = min(min_y, y), max(max_y, y)
                line.extend((x, y))
                if len(line) > 2 * MAX_POINTS:
                    raise InvalidObf("OBF-Geometrie überschreitet das Vorschau-Limit")
            minimum = 2 if style in MARKERS else 6 if area or style == "building" else 4
            if len(line) < minimum or (style == "building" and not area and line[:2] != line[-2:]):
                continue

            names = feature_names(content, item, rules, strings)
            label_key = "addr:housenumber" if style == "number" or (style == "building" and zoom >= 19) else "name"
            label = names.get(label_key, "")
            if style in ("place", "number") and not label:
                continue
            if style in MARKERS:
                line = [(min_x + max_x) / 2, (min_y + max_y) / 2]
            extra = None
            if style in ("main", "road"):
                reference = names.get("ref", "").split(";", 1)[0].strip()
                extra = road_type(tags, reference), reference
            elif style == "building":
                extra = building_height(tags, names)
            elif style in {"parking", "fuel"}:
                values = dict(tags)
                if 6 in item:
                    additional = content.section(item[6])
                    while additional.pos < additional.end:
                        key, value = rules.get(additional.number(), ("", ""))
                        if key:
                            values[key] = value
                if style == "parking":
                    extra = parking_details(values)
                else:
                    extra = {"brand": names.get("brand") or values.get("brand", ""),
                             "dkv": (names.get("payment:dkv") or values.get("payment:dkv")) == "yes"}
            elif style == "place":
                extra = next((value for tag, value in tags if tag == "place"), "")
            yield (min_x, max_x, min_y, max_y), style, line, label, extra

    def block_features(self, block, box_bounds, rules, root, zoom):
        global decoded_blocks_points
        if self.signature is None:
            return self.decode_block(block, box_bounds, rules, root, zoom)
        key = self.signature, block, zoom
        with decoded_blocks_lock:
            cached = decoded_blocks.get(key)
            if cached is not None:
                decoded_blocks.move_to_end(key)
                return cached[0]

        features = []
        count = 0
        decoded = self.decode_block(block, box_bounds, rules, root, zoom)
        for feature in decoded:
            count += len(feature[2]) // 2
            features.append(feature)
            if count > BLOCK_CACHE_POINTS:
                return chain(features, decoded)
        with decoded_blocks_lock:
            if key not in decoded_blocks:
                while decoded_blocks and (decoded_blocks_points + count > BLOCK_CACHE_POINTS
                                          or len(decoded_blocks) >= BLOCK_CACHE_ENTRIES):
                    _, (_, removed) = decoded_blocks.popitem(last=False)
                    decoded_blocks_points -= removed
                decoded_blocks[key] = features, count
                decoded_blocks_points += count
        return features

    def world_features(self, viewport, zoom):
        # The highest level may end at 22; prefer the closest available level.
        distance = min(max(lower - zoom, zoom - upper, 0) for lower, upper, *_ in self.levels)
        for level, (lower, upper, bounds, boxes, rules, root) in enumerate(self.levels):
            if max(lower - zoom, zoom - upper, 0) != distance or not overlap(bounds, viewport):
                continue
            for position, box in enumerate(boxes):
                for block, box_bounds, order in self.boxes(self.data, box, bounds, viewport, root, order=(level, position)):
                    for index, feature in enumerate(self.block_features(block, box_bounds, rules, root, zoom)):
                        if overlap(feature[0], viewport):
                            yield (order, index), feature

    def tiled_features(self, viewport, zoom, tile_zoom):
        global feature_tiles_points
        if self.signature is None or tile_zoom < 16:
            return self.world_features(viewport, zoom)
        size = WORLD // (2 ** tile_zoom)
        left, right, top, bottom = viewport
        first_x, last_x = math.floor(left / size), math.floor(right / size)
        first_y, last_y = math.floor(top / size), math.floor(bottom / size)
        if (last_x - first_x + 1) * (last_y - first_y + 1) > 48:
            return self.world_features(viewport, zoom)

        tiles = {}
        missing = {}
        prefix = self.signature, zoom, tile_zoom
        with feature_tiles_lock:
            for row in range(first_y, last_y + 1):
                for column in range(first_x, last_x + 1):
                    cell = column, row
                    key = prefix + cell
                    cached = feature_tiles.get(key)
                    if cached is None:
                        missing[cell] = []
                    else:
                        feature_tiles.move_to_end(key)
                        tiles[cell] = cached[0]
        if missing:
            cols, rows = zip(*missing)
            x0, x1, y0, y1 = min(cols), max(cols), min(rows), max(rows)
            region = x0 * size, (x1 + 1) * size, y0 * size, (y1 + 1) * size
            # Decode all missing tiles in one traversal. A straight pan normally reads only a strip.
            loaded_points = 0
            for order, feature in self.world_features(region, zoom):
                loaded_points += len(feature[2]) // 2
                if loaded_points > TILE_CACHE_POINTS:
                    return self.world_features(viewport, zoom)
                fx0, fx1, fy0, fy1 = (math.floor(value / size) for value in feature[0])
                for row in range(max(y0, fy0), min(y1, fy1) + 1):
                    for column in range(max(x0, fx0), min(x1, fx1) + 1):
                        cell = column, row
                        if cell in missing:
                            missing[cell].append((order, feature))
            with feature_tiles_lock:
                for cell, entries in missing.items():
                    key = prefix + cell
                    count = sum(len(feature[2]) // 2 for _, feature in entries)
                    if key in feature_tiles or count > TILE_CACHE_POINTS:
                        continue
                    while feature_tiles and (feature_tiles_points + count > TILE_CACHE_POINTS
                                             or len(feature_tiles) >= TILE_CACHE_ENTRIES):
                        _, (_, removed) = feature_tiles.popitem(last=False)
                        feature_tiles_points -= removed
                    feature_tiles[key] = entries, count
                    feature_tiles_points += count
            tiles.update(missing)
        # Roads and areas can touch several tiles. Assemble them once in original OBF order.
        merged = {order: feature for entries in tiles.values() for order, feature in entries
                  if overlap(feature[0], viewport)}
        return sorted(merged.items())

    def features(self, viewport, zoom, include_road_type=False, buildings_3d=False, tile_zoom=None, styles=None, place_types=None):
        left, right, top, bottom = viewport
        scale_x = right - left
        scale_y = bottom - top
        features = []
        points = 0
        source = self.world_features(viewport, zoom) if tile_zoom is None else self.tiled_features(viewport, zoom, tile_zoom)
        for _, (_, style, line, label, extra) in source:
            if styles is not None and style not in styles:
                continue
            if style == "place" and place_types is not None and extra not in place_types:
                continue
            points += len(line) // 2
            if len(features) >= MAX_FEATURES or points > MAX_POINTS:
                return features, True
            scaled = [(coord - left) / scale_x if i % 2 == 0 else (coord - top) / scale_y
                      for i, coord in enumerate(line)]
            feature = [style, scaled, label]
            if include_road_type and style in ("main", "road"):
                feature.extend(extra)
            elif extra and (style == "fuel" or (style == "parking" and include_road_type)):
                feature.append(extra)
            elif style == "place" and styles is not None:
                feature.append(extra)
            elif buildings_3d and style == "building":
                feature.append(extra)
            features.append(feature)
        return features, False


def map_info(path):
    path = Path(path).resolve()
    stat = path.stat()
    _, version, created, name = map_header(path, stat.st_mtime_ns, stat.st_size)
    return {"version": version, "date": created or "", "name": name}


def startup():
    maps = map_paths(os.environ.get("SAILFISH_NAVIGATION_MAP", ""))
    view = map_view()
    regional = sorted(path for path in map_folder().resolve().glob("*.pmtiles") if path.is_file())
    available = regional or maps
    return {"map_path": view["map"] or (str(available[0]) if available else ""),
            "map_pinned": bool(view["map"]), "details": view["details"],
            "car_mode": os.environ.get("SAILFISH_NAVIGATION_CAR_MODE") == "1",
            "car_display": bool(os.environ.get("SAILPLAY_RENDERER_SERVICE"))}


def map_position(filename, width, height):
    try:
        path = Path(filename).expanduser().resolve()
        stat = path.stat()
        bounds = coverage(path, stat.st_mtime_ns, stat.st_size)
        left, right, top, bottom = bounds
        scale = max((right - left) / max(240, width), (bottom - top) / max(240, height), 1)
        zoom = int(math.log2(WORLD / (256 * scale * 1.15)))
        return {"x": (left + right) / 2, "y": (top + bottom) / 2, "zoom": max(6, min(17, zoom))}
    except (OSError, ValueError, TypeError) as error:
        return {"error": str(error)}


def preview(filename, x, y, zoom, width, height, include_road_type=False, details=False,
            buildings_3d=False, tiled=False, styles=None, place_types=None):
    try:
        zoom = float(zoom)
        if not math.isfinite(zoom):
            raise InvalidObf("Ungültige Zoomstufe")
        zoom = max(6, min(21, zoom))
        width, height = max(1, float(width)), max(1, float(height))
        units = WORLD / (256 * (2 ** zoom))
        viewport = (x - width * units / 2, x + width * units / 2,
                    y - height * units / 2, y + height * units / 2)
        path = Path(filename).expanduser().resolve()
        with path.open("rb") as stream:
            stat = os.fstat(stream.fileno())
            if not stat.st_size:
                raise InvalidObf("Die Kartendatei ist leer")
            header = map_header(path, stat.st_mtime_ns, stat.st_size)
            with mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
                index = MapFile(data, header, (path, stat.st_mtime_ns, stat.st_size))
                detail_zoom = min(21, int(zoom) + int(bool(details)))
                features, limited = index.features(viewport, detail_zoom, include_road_type,
                                                   buildings_3d and zoom >= 17, int(zoom) if tiled else None,
                                                   styles, place_types)
                return {"name": index.name, "version": index.version, "features": features, "limited": limited}
    except (OSError, ValueError, TypeError) as error:
        return {"error": str(error), "features": []}


@lru_cache(maxsize=8)
def camera_tiles(path, mtime_ns, size):
    """Index only POI tile headers and retain the category IDs for fixed cameras."""
    indexes = []
    with path.open("rb") as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
        for field, bounds in Reader(data).fields():
            if field != 8:
                continue
            index = Reader(data, *bounds)
            categories = set()
            tiles = []
            category = 0
            for tag, value in index.fields():
                if tag == 3:
                    subtypes = (index.text(text) for kind, text in index.section(value).fields() if kind == 3)
                    for number, name in enumerate(subtypes):
                        if name == "speed_camera":
                            categories.add((number << 7) | category)
                    category += 1
                elif tag == 9 and categories:
                    header = {}
                    for kind, number in index.section(value).fields():
                        if kind in (1, 2, 3):
                            header[kind] = number
                        if len(header) == 3:
                            break
                    if len(header) == 3 and 0 <= header[1] <= 24:
                        zoom, tile_x, tile_y = (header[item] for item in (1, 2, 3))
                        unit = 1 << (31 - zoom)
                        tiles.append((tile_x * unit, tile_y * unit, unit, value))
            if tiles:
                indexes.append((categories, tiles))
    return indexes


def camera_nearby(preferred, x, y, radius):
    viewport = (x - radius, x + radius, y - radius, y + radius)
    result = set()
    for path in map_paths(preferred):
        try:
            stat = path.stat()
            if not overlap(coverage(path, stat.st_mtime_ns, stat.st_size), viewport):
                continue
            indexes = camera_tiles(path, stat.st_mtime_ns, stat.st_size)
            with path.open("rb") as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
                for categories, tiles in indexes:
                    for left, top, unit, block in tiles:
                        if not overlap((left, left + unit, top, top + unit), viewport):
                            continue
                        for kind, bounds in Reader(data, *block).fields():
                            if kind != 5:
                                continue
                            dx = dy = None
                            is_camera = False
                            for field, value in Reader(data, *bounds).fields():
                                if field == 2:
                                    dx = (value >> 1) ^ -(value & 1)
                                elif field == 3:
                                    dy = (value >> 1) ^ -(value & 1)
                                elif field == 4:
                                    is_camera |= value in categories
                            if is_camera and dx is not None and dy is not None:
                                point_x, point_y = left + dx * 128, top + dy * 128
                                if viewport[0] <= point_x <= viewport[1] and viewport[2] <= point_y <= viewport[3]:
                                    result.add((point_x, point_y))
        except (OSError, ValueError, TypeError):
            continue
    return sorted(result)
