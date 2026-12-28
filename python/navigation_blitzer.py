"""Experimental Blitzer.de web-map source. See somansch/blitzer and yourdawi/MMM-Blitzer."""
from collections import deque
from datetime import datetime
import json
import math
from time import monotonic
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from navigation_blitzer_categories import COLORS, HAZARD_TYPES, classify_marker, disabled_types, query_codes, selected_groups, type_id
from navigation_camera_log import mobile_freshness
from map_geometry import WORLD, project, unproject
from road_info import nearest_segment, report_on_opposite_motorway

MAX_REQUESTS = 4
MAX_CLUSTER_DEPTH = 2
def _request_box(box, timeout, types):
    query = urlencode({"type": ",".join(types), "box": ",".join(box), "z": 18})
    request = Request(f"https://www.blitzer.de/karte/api/markers?{query}",
                      headers={"Accept": "application/json"})
    with urlopen(request, timeout=timeout) as response:
        payload = json.load(response)
    if not isinstance(payload, dict) or "pois" not in payload:
        raise ValueError("Unexpected response")
    markers = payload["pois"]
    if markers is not None and not isinstance(markers, list):
        raise ValueError("Unexpected markers")
    return markers or []


def mobile_on_route(path, groups=None, disabled=None, preferred=None):
    enabled = selected_groups(groups)
    excluded = set(disabled_types(disabled))
    query_types = query_codes(enabled)
    if not path or not query_types:
        return {"points": []}
    latitudes, longitudes = zip(*(unproject(*point) for point in path))
    padding_lat = 100 / 111320
    padding_lon = padding_lat / max(0.1, math.cos(math.radians(latitudes[0])))
    south, west = min(latitudes) - padding_lat, min(longitudes) - padding_lon
    north, east = max(latitudes) + padding_lat, max(longitudes) + padding_lon

    pending = deque([((south, west, north, east), 0)])
    seen = set()
    points = {}
    timestamps = {}
    received = 0
    deadline = monotonic() + 8
    incomplete = False
    while pending and len(seen) < MAX_REQUESTS:
        bounds, depth = pending.popleft()
        box = tuple(f"{value:.5f}" for value in bounds)
        if box in seen:
            continue
        remaining = deadline - monotonic()
        if remaining <= 0:
            incomplete = True
            break
        seen.add(box)
        for attempt in range(2 if depth == 0 else 1):
            try:
                markers = _request_box(box, min(3.5, remaining) if depth == 0 and attempt == 0 else remaining, query_types)
                break
            except (OSError, ValueError) as error:
                status = error.code if isinstance(error, HTTPError) else None
                remaining = deadline - monotonic()
                if depth == 0 and attempt == 0 and remaining > 1 and (status is None or status >= 500):
                    continue
                print(f"Blitzer.de: {'HTTP ' + str(status) if status else type(error).__name__}", flush=True)
                if depth == 0:
                    return {"error": "Blitzer.de ist gerade nicht erreichbar.", "http_status": status}
                markers = []
                incomplete = True

        received += len(markers)
        for marker in markers:
            if not isinstance(marker, dict):
                continue
            try:
                lat, lon = float(marker["lat"]), float(marker["lng"])
            except (KeyError, TypeError, ValueError):
                continue
            if not (south <= lat <= north and west <= lon <= east):
                continue
            category = str(marker.get("type"))
            kind = classify_marker(category, marker.get("info"))
            if kind:
                group, label, symbol = kind
                if group not in enabled or type_id(group, label) in excluded:
                    continue
                mobile = group in {"mobile", "trailer"}
                hazard = category in HAZARD_TYPES
                can_report = mobile and category in {"0", "1", "2", "7", "ts"}
                police = category in {"4", "5", "117", "vwd"}
                color = "#bc333d" if category == "21" else COLORS[group]
                x, y = project(lat, lon)
                identifier = marker.get("backend") or marker.get("id")
                marker_id = (category, str(identifier) if identifier else (x, y))
                points[marker_id] = [x, y, "Blitzer.de", mobile,
                                     str(identifier) if identifier else "", "police" if police else category,
                                     {"label": label, "symbol": symbol, "color": color, "group": group,
                                      "hazard": hazard, "reportable": can_report,
                                      "speed": marker.get("vmax")}]
                if mobile:
                    timestamp = marker.get("confirm_date") or marker.get("create_date")
                    try:
                        stamp = datetime.fromisoformat(timestamp)
                        timestamps[marker_id] = stamp.astimezone().isoformat()
                    except (TypeError, ValueError):
                        pass
            elif category == "cluster" or (category.isdecimal() and int(category) >= 1000):
                if depth == MAX_CLUSTER_DEPTH:
                    incomplete = True
                    continue
                dy = max(padding_lat, (bounds[2] - bounds[0]) / 4)
                dx = max(padding_lon, (bounds[3] - bounds[1]) / 4)
                smaller = (max(south, lat - dy), max(west, lon - dx),
                           min(north, lat + dy), min(east, lon + dx))
                if tuple(f"{value:.5f}" for value in smaller) == box:
                    incomplete = True
                else:
                    pending.append((smaller, depth + 1))
    if preferred is not None:
        checked = 0
        for point in points.values():
            if point[5] not in {"22", "26", "29"}:
                continue
            x, y = point[:2]
            latitude, _ = unproject(x, y)
            scale = 40075016.69 * max(0.08, math.cos(math.radians(latitude))) / WORLD
            match = nearest_segment(x, y, path)
            if match is None or not 12 <= match[0] * scale <= 40:
                continue
            if match[3] * (y - match[2]) - match[4] * (x - match[1]) >= 0:
                continue
            checked += 1
            if report_on_opposite_motorway(preferred, x, y, match, scale):
                point[6]["opposite_direction"] = True
            if checked >= 16:
                break
    return {"points": list(points.values()), "count": received, "mobile": sum(point[3] for point in points.values()),
            "incomplete": incomplete or bool(pending), **mobile_freshness(timestamps.values())}
