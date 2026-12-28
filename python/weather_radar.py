"""LibreWXR radar images with a bounded offline cache for OsmSail+."""

from concurrent.futures import ThreadPoolExecutor
import json
import math
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import monotonic, time
from urllib.request import Request, urlopen

from map_geometry import WORLD, project, unproject

HOST = "https://api.librewxr.net"
CACHE = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "osmsail-maplibre" / "weather-radar"
MAX_IMAGE = 1024 * 1024
MAX_AGE = 3 * 3600
PNG = b"\x89PNG\r\n\x1a\n"
_manifest_time = -float("inf")
_latest = None


def download(url, limit):
    request = Request(url, headers={"User-Agent": "OsmSail+/weather-radar"})
    with urlopen(request, timeout=5) as response:
        payload = response.read(limit + 1)
    if len(payload) > limit:
        raise ValueError("Radar response too large")
    return payload


def latest_frame():
    global _manifest_time, _latest
    now = monotonic()
    if now - _manifest_time >= 120:
        _manifest_time = now
        try:
            manifest = json.loads(download(HOST + "/public/weather-maps.json", 256 * 1024))
            stamps = [item["time"] for item in manifest["radar"]["past"]
                      if type(item.get("time")) is int and time() - MAX_AGE <= item["time"] <= time() + 300]
            _latest = max(stamps, default=None)
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            _latest = None
    return _latest


def viewport_tiles(latitude, longitude, zoom, width, height):
    center_x, center_y = project(latitude, longitude)
    unit = WORLD / (512 * 2 ** zoom)
    tile_zoom = max(0, min(8, int(zoom)))
    while True:
        size = WORLD / (2 ** tile_zoom)
        last = 2 ** tile_zoom - 1
        left = max(0, math.floor((center_x - width * unit / 2) / size))
        right = min(last, math.floor((center_x + width * unit / 2) / size))
        top = max(0, math.floor((center_y - height * unit / 2) / size))
        bottom = min(last, math.floor((center_y + height * unit / 2) / size))
        if (right - left + 1) * (bottom - top + 1) <= 9 or tile_zoom == 0:
            return [(tile_zoom, x, y) for x in range(left, right + 1) for y in range(top, bottom + 1)]
        tile_zoom -= 1


def tile(stamp, coordinates, online):
    zoom, x, y = coordinates
    path = CACHE / f"{stamp}-{zoom}-{x}-{y}.png"
    if not path.is_file():
        if not online:
            return None
        try:
            url = f"{HOST}/v2/radar/{stamp}/256/{zoom}/{x}/{y}/2/1_1.png"
            payload = download(url, MAX_IMAGE)
            if not payload.startswith(PNG):
                return None
            with NamedTemporaryFile(dir=CACHE, delete=False) as pending:
                temporary = Path(pending.name)
                try:
                    pending.write(payload)
                    pending.close()
                    temporary.replace(path)
                finally:
                    temporary.unlink(missing_ok=True)
        except (OSError, ValueError):
            return None
    size = WORLD / (2 ** zoom)
    left, top = x * size, y * size
    corners = [list(reversed(unproject(px, py))) for px, py in (
        (left, top), (left + size, top), (left + size, top + size), (left, top + size))]
    return {"id": f"{zoom}-{x}-{y}", "url": path.as_uri(), "corners": corners}


def radar_view(latitude, longitude, zoom, width, height):
    coordinates = viewport_tiles(latitude, longitude, zoom, width, height)
    CACHE.mkdir(parents=True, exist_ok=True)
    latest = latest_frame()
    files = sorted(CACHE.glob("*.png"), reverse=True)
    previous = set()
    for path in files:
        stamp_text = path.name.split("-", 1)[0]
        if not stamp_text.isdecimal():
            continue
        stamp = int(stamp_text)
        if time() - stamp > MAX_AGE:
            path.unlink(missing_ok=True)
        else:
            previous.add(stamp)

    if latest:
        with ThreadPoolExecutor(max_workers=4) as pool:
            images = list(pool.map(lambda coords: tile(latest, coords, True), coordinates))
        tiles = [image for image in images if image is not None]
        if tiles:
            for path in sorted(CACHE.glob("*.png"), reverse=True)[72:]:
                path.unlink(missing_ok=True)
            return {"tiles": tiles, "time": latest, "stale": time() - latest > 900,
                    "partial": len(tiles) != len(coordinates)}

    for stamp in sorted(previous - {latest}, reverse=True):
        tiles = [result for coords in coordinates if (result := tile(stamp, coords, False)) is not None]
        if tiles:
            return {"tiles": tiles, "time": stamp, "stale": True, "partial": len(tiles) != len(coordinates)}
    return {"error": "Wetterradar zurzeit nicht verfügbar"}
