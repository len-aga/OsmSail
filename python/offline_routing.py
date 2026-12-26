"""Plan a route locally with OsmAnd's OBF routing index."""

from base64 import b64decode
import math
import os
from pathlib import Path
import subprocess

from obf_map import WORLD, map_paths, project, unproject

PROFILES = {"car": "car", "bike": "bicycle", "foot": "pedestrian"}
TURNS = {
    "TL": ("turn", "left"), "TR": ("turn", "right"),
    "TSLL": ("turn", "slight left"), "TSLR": ("turn", "slight right"),
    "TSHL": ("turn", "sharp left"), "TSHR": ("turn", "sharp right"),
    "KL": ("fork", "slight left"), "KR": ("fork", "slight right"),
    "TU": ("turn", "uturn"), "TRU": ("turn", "uturn"),
    "OFFR": ("off ramp", "slight right"), "roundabout": ("roundabout", ""),
}


def internet_route_available():
    """Detect an available default route without sending a network probe."""
    try:
        for row in Path("/proc/net/route").read_text().splitlines()[1:]:
            fields = row.split()
            if fields[1] == "00000000" and int(fields[3], 16) & 1 and fields[0] != "lo":
                return True
        ipv6_routes = Path("/proc/net/ipv6_route")
        if not ipv6_routes.exists():
            return False
        for row in ipv6_routes.read_text().splitlines():
            fields = row.split()
            flags = int(fields[-2], 16)
            if fields[:2] == ["0" * 32, "00"] and fields[-1] != "lo" and flags & 1 and not flags & 0x200:
                return True
        return False
    except (OSError, ValueError, IndexError):
        return True


def metres_between(first, second):
    latitude, _ = unproject(*second)
    return math.hypot(first[0] - second[0], first[1] - second[1]) * (
        40075016.69 * math.cos(math.radians(latitude)) / WORLD)


def parse_route(output, coordinates, profile, language="de"):
    from navigation import maneuver_text

    path, offsets, time_offsets, steps, road_sections, via_offsets = [], [], [], [], [], []
    distance = duration = 0.0
    via_indices = []
    segment = None
    leg_count = 0

    def append_segment():
        nonlocal distance, duration
        if not segment:
            return
        highway, reference, name, turn, exit_no, seconds, points = segment
        if not points:
            raise ValueError("Leerer Streckenabschnitt")
        start = len(path) - 1 if path and path[-1] == points[0] else len(path)
        if path and start == len(path) and metres_between(path[-1], points[0]) > 50:
            raise ValueError("Unterbrechung in der Offline-Route")
        if turn in TURNS and path:
            action, direction = TURNS[turn]
            steps.append({"index": start, "arrival": False, "action": action, "direction": direction,
                          "text": maneuver_text(action, direction, name or reference, exit_no, language), "lanes": []})
        original_distance = distance
        first = len(path)
        for point in points:
            if path and path[-1] == point:
                continue
            if path:
                distance += metres_between(path[-1], point)
            path.append(point)
            offsets.append(round(distance, 1))
        length = distance - original_distance
        for offset in offsets[first:]:
            fraction = (offset - original_distance) / length if length else 0
            time_offsets.append(round(duration + seconds * min(1, max(0, fraction)), 1))
        duration += seconds
        road_sections.append((start, len(path) - 1, highway, reference.replace(" ", "")))

    for line in output.splitlines():
        if line.startswith("OSMSAIL_SEG\t"):
            append_segment()
            _, highway, reference, name, turn, exit_no, seconds = line.split("\t")
            segment = (*[b64decode(value).decode() for value in (highway, reference, name)],
                       turn, int(exit_no), float(seconds), [])
        elif line.startswith("OSMSAIL_PT\t"):
            _, x, y = line.split("\t")
            segment[-1].append((int(x), int(y)))
        elif line == "OSMSAIL_LEG":
            append_segment()
            segment = None
            leg_count += 1
            if leg_count < len(coordinates) - 1:
                via_offsets.append(round(distance, 1))
                via_indices.append(len(path) - 1)
                steps.append({"index": len(path) - 1, "arrival": False, "action": "via", "direction": "",
                              "text": f"{'Waypoint' if language == 'en' else 'Zwischenziel'} {leg_count}", "lanes": []})

    if leg_count != len(coordinates) - 1 or not 2 <= len(path) <= 150000 or not math.isfinite(duration):
        raise ValueError("Unvollständige Offline-Route")
    tolerance = 350 if profile == "car" else 200
    if (metres_between(path[0], project(*coordinates[0])) > tolerance
            or metres_between(path[-1], project(*coordinates[-1])) > tolerance
            or any(metres_between(path[index], project(*coordinate)) > tolerance
                   for index, coordinate in zip(via_indices, coordinates[1:-1]))):
        raise ValueError("Ein Routenpunkt liegt außerhalb der verfügbaren Offline-Straßen")
    steps.append({"index": len(path) - 1, "arrival": True, "action": "arrive", "direction": "",
                  "text": maneuver_text("arrive", "", "", None, language), "lanes": []})
    return {"path": path, "offsets": offsets, "time_offsets": time_offsets, "road_sections": road_sections,
            "steps": steps, "distance": round(distance, 1), "duration": round(duration, 1),
            "via_offsets": via_offsets, "profile": profile, "source": "offline"}


def plan(coordinates, profile, bearing=None, preferred="", language="de"):
    engine = Path(os.environ.get("OSMSAIL_OFFLINE_ENGINE",
                  Path.home() / ".local/libexec/osmsail-offline-routing")).resolve()
    java = engine / "jre/bin/java"
    if not java.is_file() or not (engine / "ObfRouter.class").is_file():
        return {"error": "Offline-Router ist noch nicht installiert."}
    maps = map_paths(preferred)
    if not maps:
        return {"error": "Keine Offline-Karten installiert."}
    args = [str(java), "-Xmx384m", "-cp", f"{engine}:{engine}/lib/*", "ObfRouter", PROFILES[profile],
            str(bearing) if bearing is not None and math.isfinite(float(bearing)) else "-", str(len(maps))]
    args.extend(str(path) for path in maps)
    args.extend(str(value) for coordinate in coordinates for value in coordinate)
    try:
        result = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                encoding="utf-8", timeout=70, check=True)
        return parse_route(result.stdout, coordinates, profile, language)
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return {"error": "Keine durchgehende Offline-Route verfügbar. Bitte die Karten für die ganze Strecke prüfen."}


def motorway_comparison(online, offline):
    """Find short online exits bypassed by a local route on the same motorway."""
    from bisect import bisect_right

    sections = offline["road_sections"]
    for i, step in enumerate(online["steps"]):
        reference = step.get("previous_ref", "")
        if step["action"] != "off ramp" or not reference.startswith("A") or not reference[1:].isdigit():
            continue
        start = step["index"]
        for later in online["steps"][i + 1:]:
            end = later["index"]
            if later.get("action") in ("via", "arrive") or online["offsets"][end] - online["offsets"][start] > 2500:
                break
            if later.get("ref") != reference:
                continue
            local_positions = []
            for point in (online["path"][start], online["path"][end]):
                best = (100.0, -1, 0.0)
                for first, last, highway, ref in sections:
                    if highway != "motorway" or ref != reference:
                        continue
                    for index in range(first, last):
                        ax, ay = offline["path"][index]
                        bx, by = offline["path"][index + 1]
                        dx, dy = bx - ax, by - ay
                        length = dx * dx + dy * dy
                        if not length:
                            continue
                        t = max(0, min(1, ((point[0] - ax) * dx + (point[1] - ay) * dy) / length))
                        distance = metres_between(point, (ax + t * dx, ay + t * dy))
                        if distance < best[0]:
                            best = distance, index, t
                local_positions.append((best[1], best[2]))
            (first, start_fraction), (last, end_fraction) = local_positions
            if first >= 0 and last + end_fraction > first + start_fraction:
                start_section = max(0, bisect_right(sections, first, key=lambda section: section[0]) - 1)
                if all(highway == "motorway" and ref == reference
                       for lo, hi, highway, ref in sections[start_section:] if lo <= last and hi > first):
                    return reference
            break
    return ""
