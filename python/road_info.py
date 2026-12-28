"""Find the road at a GPS fix in the PMTiles map."""

import math
import re

from map_geometry import WORLD, road_type, unproject

DRIVABLE = {
    "motorway", "motorway_link", "trunk", "trunk_link", "primary", "primary_link",
    "secondary", "secondary_link", "tertiary", "tertiary_link", "residential",
    "unclassified", "living_street", "service", "road", "track",
}


def numeric_limit(value):
    match = re.fullmatch(r"([0-9]{1,3})(?:\s*(mph|km/h|kph))?", value.strip())
    if not match:
        return None
    limit = int(match[1])
    if match[2] == "mph":
        limit = round(limit * 1.609344)
    return limit if 0 < limit <= 200 else None


def road_details(tags, reference, forward):
    # A conditional limit requires additional context. Omit the sign rather than
    # showing an unconditional number when a restriction could be in effect.
    direction = "forward" if forward else "backward"
    directional = "maxspeed:" + direction
    if forward is None and (tags.get("maxspeed:forward") != tags.get("maxspeed:backward")
                            or any(key.startswith("maxspeed:") and key.endswith(":conditional") for key in tags)):
        limit = None
    elif tags.get("maxspeed:conditional") or tags.get(directional + ":conditional"):
        limit = None
    else:
        limit = numeric_limit(tags.get(directional, tags.get("maxspeed", "")))
    result = {"limit": limit, "ref": reference, "type": road_type(tags.items(), reference)}
    if tags.get("tunnel") in {"yes", "avalanche_protector"}:
        result["tunnel"] = True
    return result


def find_road(preferred, x, y, latitude, heading=-1):
    from pmtiles_map import road_at
    return road_at(preferred, x, y, latitude, heading)


def nearest_segment(x, y, points):
    best = None
    for (ax, ay), (bx, by) in zip(points, points[1:]):
        dx, dy = bx - ax, by - ay
        length = math.hypot(dx, dy)
        if length == 0:
            continue
        vx, vy = dx / length, dy / length
        along = max(0, min(length, (x - ax) * vx + (y - ay) * vy))
        px, py = ax + along * vx, ay + along * vy
        distance = math.hypot(x - px, y - py)
        if best is None or distance < best[0]:
            best = distance, px, py, vx, vy
    return best


def opposite_carriageway(x, y, route_match, roads, metres_per_unit):
    distance, px, py, vx, vy = route_match
    # World Y increases southwards. The left side of travel has a negative cross product.
    if not 12 <= distance * metres_per_unit <= 40 or vx * (y - py) - vy * (x - px) >= 0:
        return False

    current = {}
    opposite = {}
    for tags, reference, points in roads:
        if tags.get("highway") != "motorway" or not reference:
            continue
        oneway = tags.get("oneway", "yes")
        if oneway not in {"yes", "1", "-1"}:
            continue
        match = nearest_segment(x, y, points)
        if match is None:
            continue
        gap, _, _, dx, dy = match
        dot = (vx * dx + vy * dy) * (-1 if oneway == "-1" else 1)
        if abs(dot) < 0.85:
            continue
        refs = {ref.replace(" ", "") for ref in reference.split(";") if ref.strip()}
        if dot > 0:
            along_route = nearest_segment(px, py, points)
            if along_route[0] * metres_per_unit <= 7:
                for ref in refs:
                    current[ref] = min(current.get(ref, math.inf), gap * metres_per_unit)
        else:
            for ref in refs:
                opposite[ref] = min(opposite.get(ref, math.inf), gap * metres_per_unit)
    return any(gap <= 9 and current.get(ref, -math.inf) - gap >= 9
               for ref, gap in opposite.items())


def report_on_opposite_motorway(preferred, x, y, route_match, metres_per_unit):
    from contextlib import closing
    from pathlib import Path
    import sqlite3
    from map_geometry import project
    from map_storage import map_folder

    if not preferred:
        return False
    path = Path(preferred).with_suffix(".routing.sqlite").resolve()
    if path.parent != map_folder().resolve() or not path.is_file():
        return False
    lat, lon = unproject(x, y)
    try:
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            rows = db.execute("""SELECT ref,n.lat,n.lon,e.lat,e.lon FROM nodes n
                JOIN edges e ON e.a=n.n JOIN ways w ON w.w=e.w
                WHERE n.lat BETWEEN ? AND ? AND n.lon BETWEEN ? AND ?
                AND w.kind='motorway' AND e.car>0""", (lat-.002, lat+.002, lon-.004, lon+.004))
            roads = (({"highway": "motorway"}, ref, [project(a,b), project(c,d)]) for ref,a,b,c,d in rows)
            return opposite_carriageway(x, y, route_match, roads, metres_per_unit)
    except sqlite3.Error:
        return False


def tunnel_end(preferred, samples):
    """Return the last confirmed tunnel sample within the upcoming route."""
    end = None
    consecutive = 0
    for current, following in zip(samples, samples[1:]):
        distance, x, y = current
        if end is None and distance - samples[0][0] > 70:
            break
        latitude, _ = unproject(x, y)
        heading = math.degrees(math.atan2(following[1] - x, y - following[2])) % 360
        road = find_road(preferred, x, y, latitude, heading)
        if road.get("tunnel"):
            end = distance
            consecutive += 1
        elif end is not None:
            break
    return end if consecutive >= 2 else None
