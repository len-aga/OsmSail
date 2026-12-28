"""Serve local PMTiles v3 vector archives as XYZ tiles to Qt MapLibre."""
from functools import lru_cache
import gzip
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
from pathlib import Path
from contextlib import closing
import sqlite3
import struct
from threading import Thread
import secrets

from map_storage import map_folder
from map_geometry import Reader, parking_details
from poi_search import fuel_details
from poi_catalog import GROUPS as POI_GROUPS, glyph, selected, selection_key

archives = {}
server = None


def directory(data):
    def number():
        value = shift = 0
        while shift < 70:
            byte = next(data)
            value |= (byte & 127) << shift
            if byte < 128:
                return value
            shift += 7
        raise ValueError("Invalid varint")

    count = number()
    ids = []
    previous = 0
    for _ in range(count):
        previous += number()
        ids.append(previous)
    runs = [number() for _ in ids]
    sizes = [number() for _ in ids]
    offsets = []
    for size in sizes:
        offset = number()
        offsets.append(offset - 1 if offset else previous_end if offsets else 0)
        previous_end = offsets[-1] + size
    return dict(zip(ids, zip(runs, sizes, offsets))), ids


def tile_id(z, x, y):
    distance = 0
    side = 1 << (z - 1) if z else 0
    while side:
        rx, ry = bool(x & side), bool(y & side)
        distance += side * side * ((3 * rx) ^ ry)
        if not ry:
            if rx:
                x, y = side - 1 - x, side - 1 - y
            x, y = y, x
        side >>= 1
    return ((1 << (2 * z)) - 1) // 3 + distance


class Archive:
    def __init__(self, path):
        self.path = path
        with path.open("rb") as file:
            header = file.read(127)
            if len(header) != 127 or header[:8] != b"PMTiles\x03" or header[99] != 1:
                raise ValueError("PMTiles v3 vector archive required")
            root, length, meta, meta_length, self.leaf, _, self.tiles = struct.unpack_from("<7Q", header, 8)
            self.internal, self.compression = header[97:99]
            self.minimum, self.maximum = header[100:102]
            self.bounds = [n / 1e7 for n in struct.unpack_from("<4i", header, 102)]
            self.root = self.read_directory(file, root, length)
            file.seek(meta)
            self.metadata = json.loads(self.unpack(file.read(meta_length)))

    def unpack(self, data):
        if self.internal == 1:
            return data
        if self.internal == 2:
            return gzip.decompress(data)
        raise ValueError("Unsupported PMTiles directory compression")

    def read_directory(self, file, offset, length):
        file.seek(offset)
        return directory(iter(self.unpack(file.read(length))))

    @lru_cache(maxsize=64)
    def leaf_directory(self, offset, length):
        with self.path.open("rb") as file:
            return self.read_directory(file, self.leaf + offset, length)

    def tile(self, z, x, y):
        from bisect import bisect_right
        key = tile_id(z, x, y)
        entries, ids = self.root
        for _ in range(4):
            index = bisect_right(ids, key) - 1
            if index < 0:
                return None
            first = ids[index]
            run, size, offset = entries[first]
            if run:
                if key >= first + run:
                    return None
                with self.path.open("rb") as file:
                    file.seek(self.tiles + offset)
                    data = file.read(size)
                    return gzip.decompress(data) if self.compression == 2 else data
            entries, ids = self.leaf_directory(offset, size)
        return None


def project_poi(lat, lon, scale):
    lat = math.radians(max(-85.051128, min(85.051128, lat)))
    return (lon + 180) * scale / 360, (1 - math.asinh(math.tan(lat)) / math.pi) * scale / 2


@lru_cache(maxsize=24)
def tile_features(archive, z, x, y, layer="pois", geometry_type=1):
    data = archive.tile(z, x, y)
    if not data:
        return []
    tile = Reader(data)
    for field, bounds in tile.fields():
        if field != 3:
            continue
        fields = list(tile.section(bounds).fields())
        if not any(key == 1 and tile.text(value) == layer for key, value in fields):
            continue
        keys = [tile.text(value) for key, value in fields if key == 3]
        values = [next((tile.text(v) for k, v in tile.section(value).fields() if k == 1), "")
                  for key, value in fields if key == 4]
        extent = next((value for key, value in fields if key == 5), 4096)
        points = []
        for key, bounds in fields:
            if key != 2:
                continue
            feature = dict(tile.section(bounds).fields())
            if feature.get(3) != geometry_type or 4 not in feature:
                continue
            tags = {}
            if 2 in feature:
                pairs = tile.section(feature[2])
                while pairs.pos < pairs.end:
                    tag, value = pairs.number(), pairs.number()
                    if tag < len(keys) and value < len(values):
                        tags[keys[tag]] = values[value]
            geometry = tile.section(feature[4])
            dx = dy = 0
            line = []
            while geometry.pos < geometry.end:
                command = geometry.number()
                operation, count = command & 7, command >> 3
                if operation not in (1, 2):
                    break
                if operation == 1 and line:
                    points.append((line, tags))
                    line = []
                for _ in range(count):
                    dx += geometry.signed()
                    dy += geometry.signed()
                    point = (x + dx / extent, y + dy / extent)
                    if geometry_type == 1:
                        points.append((*point, tags))
                    else:
                        line.append(point)
            if line:
                points.append((line, tags))
        return points
    return []


def poi_points(archive, z, x, y):
    return tile_features(archive, z, x, y)


def road_at(path, x, y, latitude, heading):
    archive = next((item for item in archives.values() if str(item.path) == path), None)
    if not archive:
        return {}
    z = min(archive.maximum, 14)
    scale = 1 << z
    px, py = x * scale / (1 << 31), y * scale / (1 << 31)
    metres = 40075016.69 * math.cos(math.radians(latitude)) / scale
    best, road = 35, {}
    for tx in range(max(0, int(px)-1), min(scale, int(px)+2)):
        for ty in range(max(0, int(py)-1), min(scale, int(py)+2)):
            for layer in ("street_labels", "streets"):
                for line, tags in tile_features(archive, z, tx, ty, layer, 2):
                    kind, ref = tags.get("kind", ""), tags.get("ref", "")
                    if kind in ("footway", "path", "steps", "cycleway", "bridleway") or tags.get("rail"):
                        continue
                    for (ax, ay), (bx, by) in zip(line, line[1:]):
                        dx, dy = bx-ax, by-ay
                        length = dx*dx + dy*dy
                        if not length:
                            continue
                        part = max(0, min(1, ((px-ax)*dx+(py-ay)*dy)/length))
                        distance = math.hypot(px-ax-part*dx, py-ay-part*dy) * metres
                        if heading >= 0:
                            bearing = math.degrees(math.atan2(dx, -dy))
                            distance += abs((bearing-heading+90) % 180-90) / 6
                        if not ref:
                            distance += 1
                        if distance >= best:
                            continue
                        best = distance
                        road_type = ("motorway" if kind.startswith(("motorway", "trunk")) or ref.startswith("A")
                                     else "rural" if kind in ("primary", "secondary", "tertiary")
                                     or ref.startswith(("B", "L", "K")) else "urban")
                        road = {"type": road_type, "ref": ref, "tunnel": tags.get("tunnel") == "yes"}
    return road


def poi_database(path):
    path = Path(path)
    index = path.with_suffix(".pois.sqlite")
    return index if index.is_file() else path.with_suffix(".addresses.sqlite")


def services(path, lat, lon, zoom, width, height, hidden, only=None):
    if zoom < 14:
        return []
    hidden = set(hidden)
    db_path = poi_database(path)
    if not db_path.is_file():
        return []
    degrees = 360 / (512 * 2 ** zoom)
    dy = height * degrees * math.cos(math.radians(lat)) * 0.9
    dx = width * degrees * 0.9
    bounds = (lat - dy, lat + dy, lon - dx, lon + dx)
    try:
        with closing(sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True, timeout=0.1)) as db:
            tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "regional_pois" in tables:
                from regional_pois import GROUPS
                enabled = [key for key in (*GROUPS, "fuel", "parking", "other_poi", "camera")
                           if key not in hidden and (only is None or key == only)
                           and (zoom >= 16 or key != "small_amenities")]
                if not enabled:
                    return []
                placeholders = ",".join("?" for _ in enabled)
                # Filter before the limit, even when a dense area contains thousands of trees.
                db.create_function("poi_visible", 3, lambda g, k, p:
                                   selected(hidden, g, selection_key(g, k, p)))
                rows = db.execute(
                    "SELECT lat,lon,category,kind,icon,name,brand,parking,fee,access,operator,opening_hours "
                    "FROM regional_pois WHERE lat BETWEEN ? AND ? AND lon BETWEEN ? AND ? "
                    f"AND category IN ({placeholders}) AND poi_visible(category,kind,parking) LIMIT 5000", (*bounds, *enabled)).fetchall()
            elif "service_pois" in tables:
                rows = db.execute(
                    "SELECT lat,lon,kind,kind,'',name,brand,parking,fee,access,'','' FROM service_pois "
                    "WHERE lat BETWEEN ? AND ? AND lon BETWEEN ? AND ?", bounds).fetchall()
            else:
                return []
    except sqlite3.Error:
        return []
    points = []
    for y, x, group, kind, icon, name, brand, parking, fee, access, operator, hours in rows:
        if group in hidden or (only is not None and group != only):
            continue
        attributes = {}
        if group == "parking":
            attributes = parking_details({"parking": parking, "fee": fee, "access": access})
            if "parking_" + attributes["parking_type"] in hidden:
                continue
        elif group == "fuel":
            attributes = fuel_details(name, brand)
        points.append({"kind": group, "category": kind, "point": [x, y], "icon": glyph(group, kind) if group in POI_GROUPS else icon,
                       "name": name or brand, "opening_hours": hours, "operator": operator,
                       "fee": fee, "access": access, **attributes})
    return points


MINOR_AMENITIES = ("bench", "waste_basket", "hunting_stand")

def pick_poi(path, zoom, lat, lon, pin_lat, pin_lon, hidden):
    if zoom < 14 or "other_poi" in hidden:
        return None
    archive = next((item for item in archives.values() if str(item.path) == path), None)
    if archive is None:
        return None
    z = min(archive.maximum, int(zoom))
    scale = 1 << z
    x, y = project_poi(lat, lon, scale)
    hx, hy = project_poi(pin_lat, pin_lon, scale)
    pixel = 2 ** (z - zoom) / 512
    radius = 46 * pixel
    best = None
    candidates = ((tx, ty) for tx in range(math.floor(min(x, hx) - radius), math.floor(max(x, hx) + radius) + 1)
                  for ty in range(math.floor(min(y, hy) - radius), math.floor(max(y, hy) + radius) + 1)
                  if 0 <= tx < scale and 0 <= ty < scale)
    for tx, ty in candidates:
        for px, py, tags in poi_points(archive, z, tx, ty):
            amenity = tags.get("amenity")
            kind = amenity if amenity in ("fuel", "parking") else "poi"
            if kind in hidden or amenity in MINOR_AMENITIES:
                continue
            gap = math.hypot(px - x, py - y)
            if kind == "poi":
                gap = min(gap, math.hypot(px - hx, py - hy))
            if gap < radius:
                radius = gap
                category = next((tags[k] for k in ("amenity", "shop", "tourism", "leisure", "historic", "office", "sport", "emergency", "highway", "man_made") if tags.get(k)), "")
                best = {"kind": kind, "name": tags.get("name", ""), "category": category,
                        "point": [px / scale * 360 - 180,
                                  math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * py / scale))))]}
    return best


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *_):
        pass

    def do_GET(self):
        try:
            token, z, x, y = self.path.strip("/").split("/")
            archive = archives[token]
            shade = y.endswith(".png")
            z, x, y = int(z), int(x), int(y[:-4] if shade else y.removesuffix(".pbf"))
            if shade:
                if not (9 <= z <= 15 and 0 <= x < 1 << z and 0 <= y < 1 << z):
                    raise ValueError()
                from terrain import shade_png
                data = shade_png(z, x, y)
            else:
                if not (0 <= z <= archive.maximum and 0 <= x < 1 << z and 0 <= y < 1 << z):
                    raise ValueError()
                data = archive.tile(z, x, y)
        except (KeyError, ValueError, OSError, StopIteration):
            self.send_error(404)
            return
        self.send_response(200 if data else 204)
        self.send_header("Content-Type", "image/png" if shade else "application/vnd.mapbox-vector-tile")
        self.send_header("Content-Length", str(len(data or b"")))
        self.end_headers()
        if data:
            try:
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError):
                pass


def style(path, base):
    global server
    path = Path(path).resolve()
    if path.parent != map_folder().resolve():
        raise ValueError("Karte liegt außerhalb des Kartenordners")
    if server is None:
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        Thread(target=server.serve_forever, daemon=True).start()
    archive = Archive(path)
    token = secrets.token_hex(12)
    archives.clear()
    archives[token] = archive
    badges = Path(__file__).parent.parent / "qml/poi-icons/badges"
    base["osmSailBadges"] = sorted(p.stem for p in badges.glob("*.png"))
    base["sources"]["regional"] = {
        "type": "vector", "scheme": "xyz", "tiles": [f"http://127.0.0.1:{server.server_port}/{token}/{{z}}/{{x}}/{{y}}.pbf"],
        "minzoom": archive.minimum, "maxzoom": archive.maximum,
        "bounds": archive.bounds, "attribution": "© OpenStreetMap contributors",
    }
    # Shortbread buildings provide footprints, so use a nominal height.
    buildings = next(layer for layer in base["layers"] if layer["id"] == "buildings-3d")
    buildings.update({"source": "regional", "source-layer": "buildings"})
    buildings.pop("filter")
    buildings["paint"]["fill-extrusion-height"] = 9

    layers = []
    for name, kind, color in (
        ("land", "fill", "#e7eadb"), ("water_polygons", "fill", "#9acde5"),
        ("water_lines", "line", "#9acde5"), ("buildings", "fill", "#c7b9aa"),
        ("streets", "line", "#fffdfa"),
    ):
        paint = {kind + "-color": color}
        if kind == "line":
            paint["line-width"] = ["interpolate", ["linear"], ["zoom"], 7, 0.6, 18, 5]
        layers.append({"id": "regional-" + name, "type": kind, "source": "regional",
                       "source-layer": name, "paint": paint})
    land = layers[0]
    for pattern, kinds in (
        ("forest", ("forest", "wood")),
        ("fields", ("farmland", "farmyard", "orchard", "vineyard", "allotments")),
    ):
        layers.insert(layers.index(land) + 1, {
            **land, "id": "regional-" + pattern + "-pattern",
            "filter": ["in", "kind", *kinds],
            "paint": {"fill-pattern": pattern + "-pattern"},
        })
    road = next(layer for layer in layers if layer["id"] == "regional-streets")
    road_classes = (
        (("motorway", "trunk", "motorway_link", "trunk_link"), 2.4, "#e2a35a"),
        (("primary", "secondary", "primary_link", "secondary_link"), 1.8, "#f1c877"),
        (("tertiary", "residential", "unclassified", "living_street"), 1.25, "#fffdfa"),
        (("path", "footway", "cycleway", "track", "steps", "bridleway"), 0.55, "#e7d8c1"),
    )
    road_layers = []
    for index, (kinds, factor, color) in enumerate((*road_classes, ((), 0.85, "#fffdfa"))):
        road_filter = ["in", "kind", *kinds] if kinds else [
            "!in", "kind", *(kind for group, _, _ in road_classes for kind in group)]
        width = ["interpolate", ["linear"], ["zoom"],
                 7, round(factor * 0.9, 2), 13, round(factor * 4.5, 2),
                 16, round(factor * 10, 2), 19, round(factor * 20, 2)]
        outline = width.copy()
        outline[4::2] = [value + 2.25 for value in width[4::2]]
        common = {**road, "filter": road_filter,
                  "layout": {"line-cap": "round", "line-join": "round"}}
        road_layers.append({**common, "id": f"regional-road-outline-{index}",
                            "paint": {"line-color": "#9e8d77", "line-width": outline}})
        road_layers.append({**common, "id": f"regional-road-{index}",
                            "paint": {"line-color": color, "line-width": width}})
    start = layers.index(road)
    layers[start:start + 1] = road_layers[::2] + road_layers[1::2]
    for source, field, size, zoom in (("street_labels", "name", 32, 13),
                                      ("addresses", "housenumber", 28, 16)):
        layers.append({
            "id": "regional-" + source, "source": "regional", "source-layer": source,
            "type": "symbol", "minzoom": zoom,
            "filter": ["has", field],
            "layout": {"text-field": "{" + field + "}", "text-size": size,
                       "text-font": ["Noto Sans Bold"],
                       "symbol-placement": "line" if source == "street_labels" else "point"},
            "paint": {"text-color": "#473d32", "text-halo-color": "#fffdfa", "text-halo-width": 2},
        })
    for layer_id, filter_, image, anchor, size in (
        ("pois", ["!in", "amenity", "fuel", "parking", *MINOR_AMENITIES], [
            "case", ["has", "shop"], "blitzer-pin-7f3ab1",
            ["has", "tourism"], "blitzer-pin-d47722",
            "blitzer-pin-2875ad",
        ], "bottom", 1.95),
        ("fuel", ["==", "amenity", "fuel"], [
            "match", ["downcase", ["coalesce", ["get", "name"], ""]],
            ["aral", "aral tankstelle"], "poi-fuel-aral",
            ["esso", "esso station", "esso tankstelle"], "poi-fuel-esso",
            "agip", "poi-fuel-agip", "eni", "poi-fuel-eni", "poi-fuel",
        ], "center", 1.90),
        ("parking", ["==", "amenity", "parking"], "poi-parking-unknown", "center", 1.90),
    ):
        layers.append({
            "id": "regional-" + layer_id, "source": "regional", "source-layer": "pois",
            "type": "symbol", "minzoom": 14, "filter": filter_,
            "layout": {"icon-image": image, "icon-size": size, "icon-anchor": anchor,
                       "icon-pitch-alignment": "viewport", "icon-rotation-alignment": "viewport"},
        })
    general = next(layer for layer in layers if layer["id"] == "regional-pois")
    general["layout"].update({
        "text-field": ["case", ["has", "shop"], "S", ["has", "tourism"], "i",
                       ["has", "leisure"], "L", ["match", ["get", "amenity"],
                        ["restaurant", "cafe", "fast_food", "bar"], "G",
                        "pharmacy", "+", "charging_station", "E", "•"]],
        "text-font": ["Noto Sans Bold"], "text-size": 23, "text-offset": [0, -3.1],
        "text-pitch-alignment": "viewport", "text-rotation-alignment": "viewport",
    })
    general["paint"] = {"text-color": "#ffffff"}
    layers.append({
        "id": "regional-poi-labels", "source": "regional", "source-layer": "pois",
        "type": "symbol", "minzoom": 15,
        "filter": ["all", ["has", "name"], ["!in", "amenity", *MINOR_AMENITIES]],
        "layout": {"text-field": "{name}", "text-font": ["Noto Sans Bold"],
                   "text-size": 21, "text-anchor": "top", "text-offset": [0, 1.7]},
        "paint": {"text-color": "#23475c", "text-halo-color": "#fffdfa", "text-halo-width": 2},
    })
    for kind, prefixes, zoom in (("motorway", ["A"], 10), ("rural", ["B", "L"], 12)):
        template = next(layer for layer in base["layers"] if layer["id"] == "road-shields-" + kind)
        layers.append({
            **template, "id": "regional-road-shields-" + kind,
            "source": "regional", "source-layer": "street_labels", "minzoom": zoom,
            "filter": ["match", ["slice", ["to-string", ["get", "ref"]], 0, 1], prefixes, True, False],
            "layout": {**template["layout"], "symbol-placement": "line",
                       "symbol-spacing": 1100, "text-font": ["Noto Sans Bold"]},
        })
    base["layers"].append({
        "id": "regional-maki", "type": "symbol", "source": "overlays", "minzoom": 14,
        "filter": ["all", ["has", "icon"], ["!in", "kind", "fuel", "parking", "camera"]],
        "layout": {"icon-image": ["concat", "maki-", ["get", "icon"]],
                   "icon-size": 1.80, "icon-padding": 3,
                   "icon-pitch-alignment": "viewport", "icon-rotation-alignment": "viewport"},
    })
    db_path = poi_database(path)
    if db_path.is_file():
        try:
            with closing(sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True, timeout=0.1)) as db:
                indexed = db.execute("SELECT 1 FROM sqlite_master WHERE name='regional_pois'").fetchone()
        except sqlite3.Error:
            indexed = False
        if indexed:
            layers = [layer for layer in layers if layer.get("source-layer") != "pois"]
    base["sources"]["relief"] = {
        "type": "raster", "tileSize": 512, "minzoom": 9, "maxzoom": 15,
        "tiles": [f"http://127.0.0.1:{server.server_port}/{token}/{{z}}/{{x}}/{{y}}.png"],
    }
    terrain_ids = {"terrain-shade", "terrain-contours"}
    terrain_layers = [layer for layer in base["layers"] if layer["id"] in terrain_ids]
    base["layers"] = [layer for layer in base["layers"] if layer["id"] not in terrain_ids]
    road_index = next(i for i, layer in enumerate(layers) if layer["id"] == "regional-road-outline-0")
    layers[road_index:road_index] = [
        {"id": "terrain-shade", "type": "raster", "source": "relief",
         "layout": {"visibility": "none"}, "paint": {"raster-fade-duration": 0}},
        *[layer for layer in terrain_layers if layer["id"] == "terrain-contours"],
    ]
    # Both the moving first segment and the remaining route must be below
    # the PMTiles labels. Keep the vehicle marker and destination on top.
    labels = [layer for layer in layers if layer.get("source-layer") == "street_labels"]
    names = next(layer for layer in labels if layer["id"] == "regional-street_labels")
    names["layout"]["symbol-spacing"] = 600
    names["paint"].update({"text-halo-color": "#ffffff", "text-halo-width": 3})
    base["layers"][1:1] = [layer for layer in layers if layer not in labels]
    route_end = next(i for i, layer in enumerate(base["layers"]) if layer["id"] == "active-route") + 1
    base["layers"][route_end:route_end] = labels
    return base


@lru_cache(maxsize=64)
def archive_bounds(path, modified, size):
    return Archive(path).bounds


def map_at(preferred, latitude, longitude):
    folder = map_folder().resolve()
    candidates = []
    for path in folder.glob("*.pmtiles"):
        try:
            stat = path.stat()
            west, south, east, north = archive_bounds(path, stat.st_mtime_ns, stat.st_size)
        except (OSError, ValueError, StopIteration, struct.error):
            continue
        if west <= longitude <= east and south <= latitude <= north:
            if str(path) == preferred:
                return preferred
            candidates.append(((east - west) * (north - south), str(path)))
    return min(candidates)[1] if candidates else ""
