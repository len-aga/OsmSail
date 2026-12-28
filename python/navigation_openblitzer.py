"""Read active road reports and fixed cameras from the public OpenBlitzer API."""

from datetime import datetime, timezone
from functools import lru_cache
import json
import math
from urllib.parse import urlencode
from urllib.request import urlopen

from navigation_camera_log import mobile_freshness
from navigation_incident_types import OPENBLITZER_TYPES
from map_geometry import project, unproject

BASE = "https://api.openblitzer.codext.de/v1/"


def get_json(path, limit=1024 ** 2):
    with urlopen(BASE + path, timeout=8) as response:
        payload = response.read(limit + 1)
    if len(payload) > limit:
        raise ValueError("Response too large")
    return json.loads(payload)


@lru_cache(maxsize=1)
def fixed_cameras(version):
    data = get_json("fixed", 12 * 1024 ** 2)
    if data["version"] != version:
        raise ValueError("Fixed data version changed")
    return [(float(row[1]), float(row[2])) for row in data["cameras"]]


def has_report(lat, lon, kind):
    def nearby(y, x):
        return math.hypot((float(y) - lat) * 111320,
                          (float(x) - lon) * 111320 * math.cos(math.radians(lat))) <= 100

    query = urlencode({"lat": f"{lat:.5f}", "lon": f"{lon:.5f}", "radius": 1})
    for item in get_json("reports?" + query)["reports"]:
        if item.get("type") == kind and nearby(item["lat"], item["lon"]):
            return True
    if kind == "fixed_camera":
        return any(nearby(y, x) for y, x in fixed_cameras(get_json("fixed/meta")["version"]))
    return False


REPORT_MARKERS = {
    "fixed_camera": ("Stationärer Blitzer", "F"),
    "traffic_jam": ("Stau", "S"),
    "accident": ("Unfall", "U"),
    "roadworks": ("Baustelle", "B"),
    "hazard": ("Gefahrenstelle", "!"),
    "closure": ("Straßensperrung", "×"),
    "visibility": ("Schlechte Sicht", "S"),
}


def report_point(lat, lon, kind, identifier=""):
    if kind == "mobile_camera":
        return [*project(lat, lon), "OpenBlitzer", True, identifier]
    label, symbol = REPORT_MARKERS[kind]
    return [*project(lat, lon), "OpenBlitzer", False, identifier, kind,
            {"reportKind": kind, "label": label, "symbol": symbol,
             "hazard": kind != "fixed_camera", "color": "#a43339"}]


def mobile_on_route(path):
    return reports_on_route(path, include_all=False)


def reports_on_route(path, include_all=True):
    if not path:
        return {"points": [], "count": 0, "mobile": 0}
    coordinates = [unproject(*point) for point in path]
    latitudes, longitudes = zip(*coordinates)
    lat = (min(latitudes) + max(latitudes)) / 2
    lon = (min(longitudes) + max(longitudes)) / 2
    radius = max(math.hypot((y - lat) * 111.32, (x - lon) * 111.32 * math.cos(math.radians(lat)))
                 for y, x in coordinates)
    query = urlencode({"lat": f"{lat:.5f}", "lon": f"{lon:.5f}", "radius": math.ceil(radius + 0.2)})
    try:
        data = get_json("reports?" + query)
        reports = data.get("reports") if isinstance(data, dict) else None
        if not isinstance(reports, list):
            raise ValueError("Missing reports")
    except (OSError, ValueError):
        return {"error": "OpenBlitzer ist gerade nicht erreichbar."}
    now = datetime.now(timezone.utc)
    mobiles = [item for item in reports if isinstance(item, dict) and item.get("type") == "mobile_camera"]
    points = {}
    for item in reports if include_all else mobiles:
        if not isinstance(item, dict) or item.get("type") not in OPENBLITZER_TYPES:
            continue
        kind = item["type"]
        try:
            expiry = datetime.fromisoformat(item["expiresAt"].replace("Z", "+00:00"))
            y, x = float(item["lat"]), float(item["lon"])
            if expiry <= now or not (-90 <= y <= 90 and -180 <= x <= 180):
                continue
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
        point = project(y, x)
        identifier = str(item["id"]) if item.get("id") else ""
        points[kind, identifier or point] = report_point(y, x, kind, identifier)
    incomplete = False
    if include_all:
        try:
            fixed = fixed_cameras(get_json("fixed/meta")["version"])
            longitude_scale = 111.32 * math.cos(math.radians(lat))
            fixed_reports = [point[:2] for point in points.values()
                             if len(point) > 5 and point[5] == "fixed_camera"]
            for y, x in fixed:
                if math.hypot((y - lat) * 111.32, (x - lon) * longitude_scale) > radius + 0.2:
                    continue
                point = report_point(y, x, "fixed_camera")
                if point[:2] not in fixed_reports:
                    points["fixed_camera", tuple(point[:2])] = point
        except (OSError, ValueError, TypeError, KeyError):
            incomplete = True
    stats = mobile_freshness((item.get("confirmedAt") or item.get("createdAt") for item in mobiles), now)
    return {"points": list(points.values()), "count": len(reports), "mobile": len(mobiles), "incomplete": incomplete, **stats}


def contribute(lat, lon, confirmation, kind="mobile_camera", *, gone=False):
    from secrets import token_hex
    from urllib.error import HTTPError
    from urllib.parse import quote

    from navigation_contributions import identity, post

    if kind not in OPENBLITZER_TYPES:
        return {"error": "OpenBlitzer unterstützt diesen Meldungstyp nicht."}
    if gone and not confirmation:
        return {"error": "OpenBlitzer: Meldungs-ID fehlt."}
    try:
        device = identity("openblitzer", lambda: token_hex(16))
        if confirmation:
            endpoint = "reports/" + quote(confirmation, safe="") + "/votes"
            body = {"device": device, "vote": "down" if gone else "up"}
        else:
            endpoint = "reports"
            body = {"type": kind, "lat": lat, "lon": lon, "device": device}
        result = post(BASE + endpoint, body)
        if "report" not in result or result.get("error"):
            return {"error": "OpenBlitzer hat die Meldung abgelehnt."}
        if gone:
            return {"status": "OpenBlitzer: Meldung entfernt." if result["report"] is None
                    else "OpenBlitzer: „Nicht mehr da“ wurde gezählt."}
        return {"status": "OpenBlitzer: " + ("bestätigt." if confirmation or result.get("merged") else "gemeldet.")}
    except HTTPError as error:
        if error.code == 404 and confirmation:
            return {"error": "OpenBlitzer: Die Meldung ist abgelaufen."}
        if error.code == 429:
            return {"error": "OpenBlitzer: Das Meldelimit ist erreicht."}
        return {"error": "OpenBlitzer hat die Anfrage abgelehnt."}
    except (OSError, ValueError):
        return {"error": "OpenBlitzer ist beim Senden nicht erreichbar."}
