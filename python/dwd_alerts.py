"""Current German weather alerts from the DWD CAP status archive."""

from datetime import datetime
from io import BytesIO
import json
from time import monotonic, time
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET
from zipfile import BadZipFile, ZipFile

from map_geometry import WORLD, project, unproject

URL = ("https://opendata.dwd.de/weather/alerts/cap/COMMUNEUNION_EVENT_STAT/"
       "Z_CAP_C_EDZW_LATEST_PVW_STATUS_PREMIUMEVENT_COMMUNEUNION_DE.zip")
CAP = "{urn:oasis:names:tc:emergency:cap:1.2}"
COLORS = {"Minor": "#e6b921", "Moderate": "#ed801b", "Severe": "#c42636", "Extreme": "#8f2064"}
MAX_BYTES = 12 * 1024 * 1024
_last_attempt = -float("inf")
_last_success = 0
_cached = []
_offline = False


def timestamp(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()


def ring_from_cap(text):
    ring = []
    for value in text.split():
        try:
            lat, lon = map(float, value.split(","))
        except ValueError:
            return []
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            return []
        ring.append((lon, lat))
    if len(ring) < 3 or len(set(ring)) < 3:
        return []
    if ring[0] != ring[-1]:
        ring.append(ring[0])
    return ring


def bounds(points):
    xs, ys = zip(*points)
    return min(xs), min(ys), max(xs), max(ys)


def intersects(a, b):
    return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]


def inside(point, polygon):
    x, y = point
    crossed = False
    for (ax, ay), (bx, by) in zip(polygon, polygon[1:]):
        if (ay > y) != (by > y) and x < ax + (y - ay) * (bx - ax) / (by - ay):
            crossed = not crossed
    return crossed


def cross(a, b, point):
    return (b[0] - a[0]) * (point[1] - a[1]) - (b[1] - a[1]) * (point[0] - a[0])


def route_intersects(polygon, polygon_bounds, route_segments):
    for start, end, extent in route_segments:
        if not intersects(extent, polygon_bounds):
            continue
        if inside(start, polygon) or inside(end, polygon):
            return True
        for a, b in zip(polygon, polygon[1:]):
            if (intersects(extent, bounds((a, b)))
                    and cross(start, end, a) * cross(start, end, b) <= 0
                    and cross(a, b, start) * cross(a, b, end) <= 0):
                return True
    return False


def read_archive(data):
    alerts = []
    with ZipFile(BytesIO(data)) as archive:
        members = archive.infolist()
        if len(members) > 1000 or sum(item.file_size for item in members) > 48 * 1024 * 1024:
            raise ValueError("DWD-Archiv zu groß")
        for item in members:
            if not item.filename.endswith(".xml"):
                continue
            root = ET.fromstring(archive.read(item))
            if root.findtext(CAP + "status") != "Actual" or root.findtext(CAP + "msgType") not in {"Alert", "Update"}:
                continue
            for info in root.findall(CAP + "info"):
                try:
                    start = timestamp(info.findtext(CAP + "onset") or info.findtext(CAP + "effective", ""))
                    end = timestamp(info.findtext(CAP + "expires", ""))
                except (ValueError, OverflowError):
                    continue
                polygons = []
                for polygon in info.findall(f"{CAP}area/{CAP}polygon"):
                    ring = ring_from_cap(polygon.text or "")
                    if ring:
                        polygons.append((bounds(ring), ring))
                if not polygons or end <= start:
                    continue
                severity = info.findtext(CAP + "severity", "")
                alerts.append({
                    "start": start, "end": end, "severity": severity, "polygons": polygons,
                    "title": info.findtext(CAP + "headline") or info.findtext(CAP + "event", "Wetterwarnung"),
                    "description": info.findtext(CAP + "description", ""),
                    "instruction": info.findtext(CAP + "instruction", ""),
                })
    return alerts


def latest_alerts():
    global _last_attempt, _last_success, _cached, _offline
    now = monotonic()
    if now - _last_attempt >= 300:
        _last_attempt = now
        try:
            request = Request(URL, headers={"User-Agent": "OsmSail+/weather-alerts"})
            with urlopen(request, timeout=7) as reply:
                data = reply.read(MAX_BYTES + 1)
            if len(data) > MAX_BYTES:
                raise ValueError("DWD-Archiv zu groß")
            _cached = read_archive(data)
        except (OSError, ValueError, BadZipFile, ET.ParseError):
            _offline = True
        else:
            _last_success = int(time())
            _offline = False
    return _cached


def map_extent(lat, lon, zoom, width, height):
    x, y = project(lat, lon)
    units = WORLD / (512 * 2 ** zoom)
    bottom, left = unproject(x - width * units / 2, y + height * units / 2)
    top, right = unproject(x + width * units / 2, y - height * units / 2)
    return left, bottom, right, top


def thin_ring(ring, spacing):
    points = [ring[0]]
    for point in ring[1:-1]:
        if max(abs(point[0] - points[-1][0]), abs(point[1] - points[-1][1])) >= spacing:
            points.append(point)
    return points + [points[0]] if len(points) >= 3 else ring


def alerts_view(lat, lon, zoom, width, height, path=None):
    alerts = latest_alerts()
    now = time()
    if not _last_success or (_offline and now - _last_success > 1800):
        return {"error": "DWD-Warnungen zurzeit nicht verfügbar", "time": 0}
    extent = map_extent(lat, lon, zoom, width, height)
    points = [tuple(reversed(unproject(x, y))) for x, y in (path or [])]
    route_bounds = bounds(points) if len(points) > 1 else None
    segments = [(a, b, bounds((a, b))) for a, b in zip(points, points[1:])]
    features, entries = [], []
    for alert in alerts:
        if not alert["start"] <= now < alert["end"]:
            continue
        displayed = []
        on_route = False
        for polygon_bounds, polygon in alert["polygons"]:
            if intersects(extent, polygon_bounds):
                displayed.append([thin_ring(polygon, 180 / (512 * 2 ** zoom))])
            if not on_route and route_bounds and intersects(route_bounds, polygon_bounds):
                on_route = route_intersects(polygon, polygon_bounds, segments)
        if displayed:
            features.append({
                "type": "Feature", "geometry": {"type": "MultiPolygon", "coordinates": displayed},
                "properties": {"color": COLORS.get(alert["severity"], "#b45d24"), "onRoute": on_route},
            })
        if displayed or on_route:
            entry = {key: alert[key] for key in ("title", "description", "instruction", "start", "end", "severity")}
            entry["onRoute"] = on_route
            entries.append(entry)
    entries.sort(key=lambda item: (not item["onRoute"], -list(COLORS).index(item["severity"])
                                   if item["severity"] in COLORS else 0, item["end"]))
    return {"data": json.dumps({"type": "FeatureCollection", "features": features}, separators=(",", ":")),
            "warnings": entries, "onRoute": sum(entry["onRoute"] for entry in entries),
            "time": _last_success, "stale": _offline}
