"""Find the road at a GPS fix in the offline OBF routing index."""

import math
import mmap
import re

from obf_map import MapFile, Reader, WORLD, coverage, map_paths, overlap, road_type, unproject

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


def road_segments(data, viewport):
    for field, bounds in Reader(data).fields():
        if field != 9:
            continue
        index = Reader(data, *bounds)
        rules, roots = {}, []
        for field, value in index.fields():
            if field == 2:
                rule = dict(index.section(value).fields())
                if 3 in rule and 5 in rule:
                    rules[rule.get(7, len(rules) + 1)] = index.text(rule[3]), index.text(rule[5])
            elif field == 3:
                roots.append(value)
        for root in roots:
            for offset, box, _ in MapFile.boxes(data, root, (0, 0, 0, 0), viewport, bounds):
                reader = Reader(data, offset, bounds[1])
                block = reader.section(reader.take(reader.number()))
                roads, strings = [], []
                for field, value in block.fields():
                    if field == 6:
                        roads.append(value)
                    elif field == 8:
                        strings = [block.text(item) for tag, item in block.section(value).fields() if tag == 1]
                for road in roads:
                    obj = dict(block.section(road).fields())
                    if 1 not in obj or 7 not in obj:
                        continue
                    types = block.section(obj[7])
                    tags = {}
                    while types.pos < types.end:
                        key, value = rules.get(types.number(), ("", ""))
                        if key:
                            tags[key] = value
                    if tags.get("highway") not in DRIVABLE:
                        continue
                    reference = tags.get("ref", "")
                    if 14 in obj:
                        names = block.section(obj[14])
                        while names.pos < names.end:
                            key, _ = rules.get(names.number(), ("", ""))
                            number = names.number()
                            if key == "ref" and number < len(strings):
                                reference = strings[number]
                    points = block.section(obj[1])
                    px, py = box[0] >> 4, box[2] >> 4
                    line = []
                    while points.pos < points.end:
                        px += points.signed()
                        py += points.signed()
                        line.append((px << 4, py << 4))
                    yield tags, reference, line


def find_road(preferred, x, y, latitude, heading=-1):
    if preferred.lower().endswith(".pmtiles"):
        from pmtiles_map import road_at
        return road_at(preferred, x, y, latitude, heading)
    radius = 30 / (40075016.69 * max(0.08, math.cos(math.radians(latitude))) / WORLD)
    viewport = (x - radius, x + radius, y - radius, y + radius)
    angle = math.radians(heading)
    direction = (math.sin(angle), -math.cos(angle)) if heading >= 0 else None
    nearest, detail = radius ** 2, {}
    for path in map_paths(preferred):
        try:
            stat = path.stat()
            if not overlap(viewport, coverage(path, stat.st_mtime_ns, stat.st_size)):
                continue
            with path.open("rb") as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
                for tags, ref, points in road_segments(data, viewport):
                    for (ax, ay), (bx, by) in zip(points, points[1:]):
                        dx, dy = bx - ax, by - ay
                        length = dx * dx + dy * dy
                        if not length:
                            continue
                        forward = None
                        if direction:
                            dot = dx * direction[0] + dy * direction[1]
                            if dot * dot < 0.36 * length:
                                continue
                            forward = dot > 0
                            oneway = tags.get("oneway", "yes" if tags.get("highway") == "motorway" else "")
                            if (oneway in ("yes", "1") and not forward) or (oneway == "-1" and forward):
                                continue
                        part = max(0, min(1, ((x - ax) * dx + (y - ay) * dy) / length))
                        distance = (x - (ax + part * dx)) ** 2 + (y - (ay + part * dy)) ** 2
                        if distance < nearest:
                            nearest = distance
                            detail = road_details(tags, ref.split(";", 1)[0].strip(), forward)
        except (OSError, ValueError):
            continue
    return detail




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
    radius = 52 / metres_per_unit
    viewport = (x - radius, x + radius, y - radius, y + radius)
    for path in map_paths(preferred):
        try:
            stat = path.stat()
            if not overlap(viewport, coverage(path, stat.st_mtime_ns, stat.st_size)):
                continue
            with path.open("rb") as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
                if opposite_carriageway(x, y, route_match, road_segments(data, viewport), metres_per_unit):
                    return True
        except (OSError, ValueError):
            continue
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
