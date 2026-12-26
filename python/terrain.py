"""Offline contours and hillshade from Mapzen Skadi elevation tiles."""

from contextlib import ExitStack
import gzip
from collections import defaultdict
import json
import math
import mmap
import os
import struct
from pathlib import Path
import tempfile
from urllib.request import urlopen

from map_storage import SETTINGS, map_folder, write_setting
from obf_map import WORLD, unproject


PREFERENCES = SETTINGS.with_name("terrain.json")
SOURCE = "https://s3.amazonaws.com/elevation-tiles-prod/skadi"
SIZES = {2 * side ** 2: side for side in (1201, 3601)}
MIN_ZOOM = 10
MAX_TILES = 9


def settings():
    defaults = {"contours": False, "hillshade": False, "angle": 45, "buildings": False}
    try:
        data = json.loads(PREFERENCES.read_text(encoding="utf-8"))
        angle = data.get("angle")
        if type(angle) is int and 20 <= angle <= 75:
            defaults["angle"] = angle
        for key in ("contours", "hillshade"):
            defaults[key] = data.get(key) is True
        defaults["buildings"] = data.get("buildings", False) is True
    except (OSError, ValueError, AttributeError):
        pass
    return defaults


def save(contours, hillshade, angle=45, buildings=None):
    try:
        if not (20 <= angle <= 75):
            raise ValueError("Ungültiger Kippwinkel")
        if buildings is None:
            buildings = settings()["buildings"]
        write_setting(PREFERENCES, {"contours": contours is True, "hillshade": hillshade is True,
                                    "angle": round(angle), "buildings": buildings is True})
        return {"ok": True}
    except (OSError, TypeError, ValueError):
        return {"error": "Geländeeinstellungen konnten nicht gespeichert werden."}


def tile_name(lat, lon):
    return f"{'N' if lat >= 0 else 'S'}{abs(lat):02d}{'E' if lon >= 0 else 'W'}{abs(lon):03d}"


def tile_path(lat, lon):
    return map_folder() / "terrain" / (tile_name(lat, lon) + ".hgt")


def tiles_for(bounds):
    left, top, right, bottom = bounds
    north, west = unproject(left, top)
    south, east = unproject(right, bottom)
    return [(lat, lon) for lat in range(math.floor(south), math.floor(north) + 1)
            for lon in range(math.floor(west), math.floor(east) + 1) if -180 <= lon < 180]


def viewport(x, y, zoom, width, height):
    units = WORLD / (256 * 2 ** zoom)
    return x - width * units / 2, y - height * units / 2, x + width * units / 2, y + height * units / 2


def download(x, y, zoom, width, height):
    if zoom < MIN_ZOOM:
        return {"error": "Zoome in das gewünschte Gebiet hinein und öffne dann erneut die Einstellungen."}
    tiles = tiles_for(viewport(x, y, zoom, width, height))
    if not tiles or len(tiles) > MAX_TILES:
        return {"error": "Der Kartenausschnitt ist zu groß. Bitte weiter hineinzoomen."}
    return download_tiles(tiles)


def region_tiles(region):
    from terrain_regions import REGIONS
    return [(lat, lon) for lat, longitudes in REGIONS.get(region, ()) for lon in longitudes]


def installed_tile(path):
    try:
        return path.stat().st_size in SIZES and path.is_file()
    except OSError:
        return False


def map_region_tiles(region):
    from obf_map import coverage, map_paths
    path = next((path for path in map_paths() if str(path) == region), None)
    if path is None:
        return []
    stat = path.stat()
    left, right, top, bottom = coverage(path, stat.st_mtime_ns, stat.st_size)
    return tiles_for((left, top, right, bottom))


def region_catalog():
    from terrain_regions import REGIONS
    from obf_map import map_paths
    entries = []
    regions = [(name, name, False) for name in REGIONS]
    regions += [(str(path), path.stem.replace("_", " · "), True) for path in map_paths()]
    for key, name, installed_map in regions:
        try:
            tiles = map_region_tiles(key) if installed_map else region_tiles(key)
        except (OSError, ValueError):
            continue
        if not tiles:
            continue
        present = sum(installed_tile(tile_path(lat, lon)) for lat, lon in tiles)
        entries.append({"key": key, "name": name, "total": len(tiles), "present": present,
                        "remaining_mib": math.ceil((len(tiles) - present) * max(SIZES) / 2 ** 20)})
    return entries


def download_region(region):
    try:
        tiles = map_region_tiles(region) if region.startswith("/") else region_tiles(region)
    except (OSError, ValueError):
        tiles = []
    if not tiles:
        return {"error": "Region wurde nicht gefunden."}
    return download_tiles(tiles)


def report_download(current, total):
    try:
        import pyotherside
    except ImportError:
        return
    pyotherside.send("terrainDownloadProgress", current, total)


def download_tiles(tiles):
    try:
        report_download(0, len(tiles))
        for index, (lat, lon) in enumerate(tiles, 1):
            path = tile_path(lat, lon)
            if installed_tile(path):
                report_download(index, len(tiles))
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            name = path.stem
            url = f"{SOURCE}/{name[:3]}/{name}.hgt.gz"
            with tempfile.TemporaryDirectory(dir=path.parent) as temp:
                staged = Path(temp) / name
                with urlopen(url, timeout=30) as response, gzip.GzipFile(fileobj=response) as source:
                    with staged.open("wb") as target:
                        remaining = max(SIZES) + 1
                        while remaining:
                            chunk = source.read(min(remaining, 256 * 1024))
                            if not chunk:
                                break
                            target.write(chunk)
                            remaining -= len(chunk)
                if staged.stat().st_size not in SIZES:
                    raise ValueError(f"Unvollständige Höhendaten für {name}")
                os.replace(staged, path)
            report_download(index, len(tiles))
        return {"count": len(tiles)}
    except (OSError, EOFError, ValueError) as error:
        return {"error": f"Höhendownload fehlgeschlagen: {error}"}


def elevation(lat, lon, tiles):
    south, west = math.floor(lat), math.floor(lon)
    tile = tiles.get((south, west))
    if tile is None:
        return None
    data, side = tile
    col = (lon - west) * (side - 1)
    row = (south + 1 - lat) * (side - 1)
    x = min(side - 2, int(col))
    y = min(side - 2, int(row))
    offset = 2 * (y * side + x)
    a, b = struct.unpack_from(">hh", data, offset)
    c, d = struct.unpack_from(">hh", data, offset + 2 * side)
    if min(a, b, c, d) == -32768:
        return None
    u, v = col - x, row - y
    return (a + (b - a) * u) * (1 - v) + (c + (d - c) * u) * v


def contours_at(points, corners, interval, groups):
    low, high = min(corners), max(corners)
    for level in range((math.floor(low / interval) + 1) * interval, math.floor(high) + 1, interval):
        crossings = []
        for i, a in enumerate(corners):
            j = (i + 1) % 4
            b = corners[j]
            if min(a, b) < level <= max(a, b):
                ratio = (level - a) / (b - a)
                crossings.append(tuple(p + (q - p) * ratio for p, q in zip(points[i], points[j])))
        if len(crossings) == 4 and (sum(corners) / 4 >= level) == (corners[0] >= level):
            crossings = crossings[1:] + crossings[:1]
        for i in range(0, len(crossings) - 1, 2):
            groups[level].extend(crossings[i] + crossings[i + 1])


def relief_grid(heights, left, top, dx, dy):
    """Prepare the shared elevation grid for map geometry and navigation overlays."""
    valid = [height for row in heights for height in row if height is not None]
    if not valid:
        return None
    center = heights[len(heights) // 2][len(heights[0]) // 2]
    base = round(center if center is not None else sum(valid) / len(valid))
    values = [round(height) if height is not None else base for row in heights for height in row]
    width, height = len(heights[0]), len(heights)
    return {"columns": width, "rows": height, "left": left, "top": top,
            "dx": dx, "dy": dy, "base": base, "heights": values}


def frame(x, y, zoom, width, height, contours, hillshade, relief=False):
    if zoom < MIN_ZOOM or not (contours or hillshade or relief):
        return {}

    left, top, right, bottom = viewport(x, y, zoom, width, height)
    # Anchor sampling to the world grid so nearby frames reuse the same contour positions.
    step = WORLD / (32 * 2 ** int(zoom))
    # Bound drawing work on high resolution screens while keeping the grid world-aligned.
    while max(right - left, bottom - top) / step > 128:
        step *= 2
    cols = range(math.floor(left / step), math.ceil(right / step) + 1)
    rows = range(math.floor(top / step), math.ceil(bottom / step) + 1)
    shade = defaultdict(list)
    lines = defaultdict(list)
    interval = 20 if zoom >= 15 else 50 if zoom >= 13 else 100
    with ExitStack() as stack:
        tiles = {}
        for lat, lon in tiles_for((cols.start * step, rows.start * step,
                                   (cols.stop - 1) * step, (rows.stop - 1) * step)):
            path = tile_path(lat, lon)
            try:
                stream = stack.enter_context(path.open("rb"))
                side = SIZES.get(os.fstat(stream.fileno()).st_size)
                if side:
                    data = stack.enter_context(mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ))
                    tiles[lat, lon] = data, side
            except OSError:
                continue
        if not tiles:
            return {}
        lon_values = [unproject(col * step, 0)[1] for col in cols]
        lat_values = [unproject(0, row * step)[0] for row in rows]
        heights = [[elevation(lat, lon, tiles) for lon in lon_values] for lat in lat_values]
    dx = step / (right - left)
    dy = step / (bottom - top)
    grid = relief_grid(heights, (cols.start * step - left) / (right - left),
                       (rows.start * step - top) / (bottom - top), dx, dy) if relief else None
    for j in range(len(rows) - 1) if contours or hillshade else ():
        ya = (rows[j] * step - top) / (bottom - top)
        meters = step / WORLD * 40075016.7 * math.cos(math.radians(lat_values[j]))
        previous_tone = 0
        for i in range(len(cols) - 1):
            a, b = heights[j][i:i + 2]
            d, c = heights[j + 1][i:i + 2]
            if None in (a, b, c, d):
                previous_tone = 0
                continue
            xa = (cols[i] * step - left) / (right - left)
            if hillshade:
                east = (b + c - a - d) / (2 * meters)
                south = (d + c - a - b) / (2 * meters)
                # Lambertian illumination, 45° above the horizon from the northwest.
                light = (0.7071 + 0.5 * (east + south)) / math.sqrt(1 + east ** 2 + south ** 2)
                tone = max(-8, min(5, round((max(0, light) - 0.7071) * 15)))
                if tone:
                    if tone == previous_tone:
                        shade[tone][-1] += 1
                    else:
                        shade[tone].extend((xa, ya, 1))
                previous_tone = tone
            if contours:
                points = ((xa, ya), (xa + dx, ya), (xa + dx, ya + dy), (xa, ya + dy))
                contours_at(points, (a, b, c, d), interval, lines)
    return {"cell": [dx, dy], "shade": sorted(shade.items()), "relief": grid,
            "contours": [[level, level % (interval * 5) == 0, points] for level, points in sorted(lines.items())]}
