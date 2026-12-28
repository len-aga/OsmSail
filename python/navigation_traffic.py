"""Ask TomTom to compare the remaining route with a live-traffic alternative."""

from base64 import b64encode
from bisect import bisect_left
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
from secrets import token_urlsafe
from threading import BoundedSemaphore, Lock, Thread
from time import monotonic
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from navigation_preferences import traffic_key
from map_geometry import WORLD, project, unproject


def request_route(origin, target, supporting_points, key):
    query = urlencode([
        ("key", key), ("traffic", "true"), ("routeType", "fastest"), ("travelMode", "car"),
        ("maxAlternatives", 1), ("alternativeType", "betterRoute"), ("instructionsType", "text"),
        ("language", "de-DE"), ("sectionType", "traffic"), ("sectionType", "lanes"),
    ])
    url = ("https://api.tomtom.com/routing/1/calculateRoute/"
           f"{origin[0]:.6f},{origin[1]:.6f}:{target[0]:.6f},{target[1]:.6f}/json?{query}")
    body = {"supportingPoints": [{"latitude": lat, "longitude": lon} for lat, lon in supporting_points]}
    request = Request(url, data=json.dumps(body).encode(), headers={
        "Content-Type": "application/json", "User-Agent": "SailfishNavigationPreview/0.1",
    })
    with urlopen(request, timeout=12) as response:
        payload = response.read(8 * 1024 ** 2 + 1)
    if len(payload) > 8 * 1024 ** 2:
        raise ValueError("Verkehrsantwort zu groß")
    return json.loads(payload)


def traffic_sections(route):
    sections = [section for section in route.get("sections", []) if section.get("sectionType") == "TRAFFIC"]
    if not sections:
        return []
    points, offsets = _route_geometry(route)
    result = []
    labels = {"JAM": "Stau", "ROAD_WORK": "Baustelle", "ROAD_CLOSURE": "Sperrung"}
    for section in sections:
        first, last = section.get("startPointIndex"), section.get("endPointIndex")
        if not (isinstance(first, int) and isinstance(last, int) and 0 <= first <= last < len(points)):
            continue
        category = section.get("simpleCategory")
        causes = section.get("tec", {}).get("causes", [])
        kind = "Unfall" if any(item.get("mainCauseCode") == 1 for item in causes) else labels.get(
            category, "Verkehrsstörung")
        result.append({"kind": kind, "path": points[first:last + 1], "distance": round(offsets[first])})
    result.sort(key=lambda entry: entry["distance"])
    return result


def _route_geometry(route):
    points = []
    offsets = []
    distance = 0.0
    for leg in route.get("legs", []):
        for item in leg["points"]:
            lat, lon = item["latitude"], item["longitude"]
            point = project(lat, lon)
            if points:
                distance += math.hypot(point[0] - points[-1][0], point[1] - points[-1][1]) * (
                    40075016.69 * math.cos(math.radians(lat)) / WORLD)
            points.append(point)
            offsets.append(distance)
    return points, offsets


def route_for_guidance(route):
    points, offsets = _route_geometry(route)
    if len(points) < 2:
        raise ValueError("Umfahrung ohne Geometrie")
    summary = route["summary"]
    scale = offsets[-1] / max(1, summary["lengthInMeters"])
    lane_sections = [section for section in route.get("sections", []) if section.get("sectionType") == "LANES"]
    steps = []
    for instruction in route.get("guidance", {}).get("instructions", []):
        index = min(len(points) - 1, bisect_left(offsets, instruction["routeOffsetInMeters"] * scale))
        if index == 0:
            continue
        maneuver = instruction.get("maneuver", "")
        direction = next((name.lower() for name in ("LEFT", "RIGHT") if name in maneuver), "")
        action = "roundabout" if "ROUNDABOUT" in maneuver else "turn"
        lanes = next((section["lanes"] for section in reversed(lane_sections)
                      if section["startPointIndex"] <= index <= section["endPointIndex"] + 1), [])
        text = instruction.get("message", "").strip()
        if text and index < len(points) - 1:
            steps.append({"index": index, "arrival": False, "text": text, "action": action,
                          "direction": direction, "lanes": [
                              {"directions": [item.lower().replace("_", " ") for item in lane.get("directions", [])],
                               "valid": bool(lane.get("follow"))}
                              for lane in lanes]})
    steps.sort(key=lambda step: step["index"])
    steps.append({"index": len(points) - 1, "arrival": True, "text": "Ziel erreicht", "lanes": []})
    return {"path": points, "offsets": offsets, "steps": steps,
            "distance": summary["lengthInMeters"], "duration": summary["travelTimeInSeconds"]}


def check(lat, lon, target_lat, target_lon, remaining_path):
    key = traffic_key()
    if not key:
        return {"error": "TomTom-Schlüssel fehlt."}
    try:
        # Keep the original route shape for a like-for-like comparison.
        if len(remaining_path) > 12000:
            return {"error": "Verkehrsprüfung für diese lange Route derzeit nicht verfügbar."}
        origin, target = (lat, lon), (target_lat, target_lon)
        supporting = [origin] + [unproject(x, y) for x, y in remaining_path] + [target]
        data = request_route(origin, target, supporting, key)
        reference, *alternatives = data["routes"]
        summary = reference["summary"]
        sections = traffic_sections(reference)
        result = {"delay": summary.get("trafficDelayInSeconds", 0),
                  "duration": summary["travelTimeInSeconds"], "sections": sections}
        for route in sorted(alternatives, key=lambda route: route["summary"]["travelTimeInSeconds"]):
            estimate = summary["travelTimeInSeconds"] - route["summary"]["travelTimeInSeconds"]
            blockage = route["summary"].get("planningReason") == "Blockage"
            if estimate >= 60 or blockage:
                result.update(offer=route_for_guidance(route), savings=max(0, estimate), blockage=blockage)
                break
        return result
    except HTTPError as error:
        print(f"TomTom Routenverkehr: HTTP {error.code}", flush=True)
        if error.code in (401, 403):
            return {"error": "TomTom hat den Zugriff verweigert. Schlüssel prüfen."}
        if error.code == 429:
            return {"error": "TomTom-Anfragelimit erreicht."}
        return {"error": "TomTom-Routenverkehr vorübergehend nicht verfügbar.",
                "retryable": error.code >= 500}
    except (URLError, TimeoutError, ConnectionError) as error:
        print(f"TomTom Routenverkehr: {network_reason(error)}", flush=True)
        return {"error": "Live-Verkehr wegen eines Verbindungsfehlers nicht erreichbar.", "retryable": True}
    except (OSError, ValueError, KeyError, TypeError, IndexError) as error:
        print(f"TomTom Routenverkehr: {type(error).__name__}", flush=True)
        return {"error": "Live-Verkehr derzeit nicht verfügbar."}


_flow_log_lock = Lock()
_flow_last_errors = {}


def network_reason(error):
    if isinstance(error, HTTPError):
        return f"HTTP {error.code}"
    if isinstance(error, URLError) and isinstance(error.reason, BaseException):
        return type(error.reason).__name__
    return type(error).__name__


def log_flow_error(error):
    reason = network_reason(error)
    now = monotonic()
    with _flow_log_lock:
        if now - _flow_last_errors.get(reason, -120) >= 120:
            _flow_last_errors[reason] = now
            print(f"TomTom Verkehrskacheln: {reason}", flush=True)


@lru_cache(maxsize=96)
def _flow_tile(key, zoom, column, row, thickness, period, tile_size=256):
    query = urlencode({"key": key, "tileSize": tile_size, "thickness": thickness})
    url = f"https://api.tomtom.com/traffic/map/4/tile/flow/relative/{zoom}/{column}/{row}.png?{query}"
    limit = tile_size * 1024
    for attempt in range(2):
        try:
            with urlopen(url, timeout=4) as response:
                payload = response.read(limit + 1)
            if len(payload) > limit or not payload.startswith(b"\x89PNG\r\n\x1a\n"):
                raise ValueError("Invalid traffic tile")
            break
        except (OSError, ValueError) as error:
            if attempt == 0 and not (isinstance(error, HTTPError) and error.code < 500):
                continue
            log_flow_error(error)
            raise
    return "data:image/png;base64," + b64encode(payload).decode("ascii")


def flow_tiles(x, y, zoom, width, height):
    key = traffic_key()
    if not key:
        return {"error": "TomTom-Schlüssel fehlt."}
    units = WORLD / (256 * 2 ** zoom)
    tile_zoom = max(0, min(18, math.floor(zoom)))
    while True:
        size = WORLD / 2 ** tile_zoom
        start_x = max(0, math.floor((x - width * units / 2) / size))
        end_x = min(2 ** tile_zoom - 1, math.floor((x + width * units / 2) / size))
        start_y = max(0, math.floor((y - height * units / 2) / size))
        end_y = min(2 ** tile_zoom - 1, math.floor((y + height * units / 2) / size))
        if (end_x - start_x + 1) * (end_y - start_y + 1) <= 16 or tile_zoom == 0:
            break
        tile_zoom -= 1

    # Keep tiles thinner when a lower-resolution tile is expanded to cover the viewport.
    thickness = max(1, round(16 / 2 ** max(0, zoom - tile_zoom)))
    period = int(monotonic() / 120)
    with ThreadPoolExecutor(max_workers=4) as pool:
        requests = {(column, row): pool.submit(_flow_tile, key, tile_zoom, column, row, thickness, period)
                    for column in range(start_x, end_x + 1) for row in range(start_y, end_y + 1)}
        tiles = []
        partial = False
        for (column, row), request in requests.items():
            try:
                source = request.result()
            except (OSError, ValueError):
                partial = True
                continue
            tiles.append({"x": column * size, "y": row * size, "size": size, "source": source})
    return {"tiles": tiles, "partial": partial}


_flow_server = None
_flow_server_lock = Lock()
_flow_requests = BoundedSemaphore(4)
_maplibre_tiles = OrderedDict()
_maplibre_tiles_lock = Lock()
_MAPLIBRE_MAX_ZOOM = 17
_MAPLIBRE_FRESH_SECONDS = 120
_MAPLIBRE_STALE_SECONDS = 300


def _fetch_vector_flow_tile(key, zoom, column, row):
    query = urlencode({"key": key})
    url = f"https://api.tomtom.com/traffic/map/4/tile/flow/relative/{zoom}/{column}/{row}.pbf?{query}"
    limit = 1024 * 1024
    with urlopen(url, timeout=5) as response:
        payload = response.read(limit + 1)
    if len(payload) > limit:
        raise ValueError("Vector traffic tile too large")
    return payload


def maplibre_flow_tile(key, zoom, column, row):
    coordinates = key, zoom, column, row
    with _maplibre_tiles_lock:
        cached = _maplibre_tiles.get(coordinates)
        if cached and monotonic() - cached[0] < _MAPLIBRE_FRESH_SECONDS:
            _maplibre_tiles.move_to_end(coordinates)
            return cached[1], False
    try:
        payload = _fetch_vector_flow_tile(*coordinates)
    except (OSError, ValueError) as error:
        log_flow_error(error)
        if not (isinstance(error, HTTPError) and error.code in (401, 403)):
            if cached and monotonic() - cached[0] < _MAPLIBRE_STALE_SECONDS:
                return cached[1], True
        raise
    with _maplibre_tiles_lock:
        _maplibre_tiles[coordinates] = monotonic(), payload
        _maplibre_tiles.move_to_end(coordinates)
        if len(_maplibre_tiles) > 96:
            _maplibre_tiles.popitem(last=False)
    return payload, False


class TrafficTileHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def do_GET(self):
        parts = self.path.split("/")
        if (len(parts) != 5 or parts[1] != self.server.tile_token
                or not parts[4].endswith(".pbf")):
            self.send_error(404)
            return
        coordinates = (parts[2], parts[3], parts[4][:-4])
        if not all(value.isascii() and value.isdecimal() and len(value) <= 7
                   for value in coordinates):
            self.send_error(404)
            return
        zoom, column, row = map(int, coordinates)
        if zoom > _MAPLIBRE_MAX_ZOOM or max(column, row) >= 2 ** zoom:
            self.send_error(404)
            return
        key = traffic_key()
        if not key:
            self.send_error(503)
            return
        try:
            with _flow_requests:
                payload, stale = maplibre_flow_tile(key, zoom, column, row)
        except (OSError, ValueError) as error:
            try:
                self.send_error(429 if isinstance(error, HTTPError) and error.code == 429 else 502)
            except (BrokenPipeError, ConnectionResetError):
                pass
            return
        try:
            self.send_response(200)
            self.send_header("Content-Type", "application/vnd.mapbox-vector-tile")
            self.send_header("Cache-Control", "max-age=15" if stale else "max-age=120")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        except (BrokenPipeError, ConnectionResetError):
            pass


def traffic_tile_source():
    global _flow_server
    if not traffic_key():
        return {"error": "TomTom-Schlüssel fehlt."}
    with _flow_server_lock:
        if _flow_server is None:
            try:
                server = ThreadingHTTPServer(("127.0.0.1", 0), TrafficTileHandler)
            except OSError:
                return {"error": "Verkehrsebene konnte nicht gestartet werden."}
            server.tile_token = token_urlsafe(16)
            Thread(target=server.serve_forever, daemon=True).start()
            _flow_server = server
        endpoint = f"http://127.0.0.1:{_flow_server.server_port}/{_flow_server.tile_token}"
    return {"source": {"type": "vector", "tiles": [endpoint + "/{z}/{x}/{y}.pbf"],
                       "minzoom": 5, "maxzoom": _MAPLIBRE_MAX_ZOOM}}
