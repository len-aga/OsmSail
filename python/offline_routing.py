"""A* route planning across locally generated regional street graphs."""
from contextlib import ExitStack, closing
from functools import lru_cache
import heapq
import re
import json
from datetime import datetime
import math
from pathlib import Path
import sqlite3
import time

import directions as routing_words
from map_storage import map_folder
from map_geometry import WORLD, project, unproject
from street_graph import MODES, distance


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


def snap(dbs, point, mode, destination=False):
    column = "b" if destination else "a"
    lat, lon = point
    best = None
    for radius in (45, 150, 300):
        dy = radius / 111195
        dx = dy / max(.05, math.cos(math.radians(lat)))
        for db in dbs:
            for n, y, x in db.execute(f"""SELECT n,lat,lon FROM nodes WHERE lat BETWEEN ? AND ?
                    AND lon BETWEEN ? AND ? AND EXISTS (SELECT 1 FROM edges WHERE {column}=n AND {mode}>0)""",
                    (lat-dy, lat+dy, lon-dx, lon+dx)):
                gap = distance(point, (y, x))
                if gap <= radius and (best is None or gap < best[0]):
                    best = gap, n, (y, x)
        if best:
            return best[1:]
        if mode != "car" and radius >= 150:
            break
    raise ValueError("No matching road")


def bearing_of(a, b):
    return math.degrees(math.atan2((b[1]-a[1])*math.cos(math.radians(a[0])), b[0]-a[0]))


def active_rule(rule, conditional, now):
    """Evaluate local weekday/time windows. Unknown bans are treated conservatively."""
    for clause in re.split(r";\s*(?=[a-z_]+\s*@)", conditional):
        value, sep, condition = clause.partition("@")
        if not sep:
            continue
        value = value.strip()
        pattern = r"(?:(Mo|Tu|We|Th|Fr|Sa|Su)(?:-(Mo|Tu|We|Th|Fr|Sa|Su))?)?\s*(?:(\d\d?):(\d\d)-(\d\d?):(\d\d))?"
        match = re.fullmatch(pattern, condition.strip(" ()"))
        if not match:
            if value.startswith(("only_", "no_")):
                return value
            continue
        first, last, h, m, end_h, end_m = match.groups()
        day = now.weekday()
        if h:
            start, end = int(h)*60+int(m), int(end_h)*60+int(end_m)
            minute = now.hour*60 + now.minute
            if end < start and minute < end:
                day = (day-1) % 7
            if not (start <= minute < end if start <= end else minute >= start or minute < end):
                continue
        if first:
            days = "Mo Tu We Th Fr Sa Su".split()
            if (day-days.index(first)) % 7 > (days.index(last or first)-days.index(first)) % 7:
                continue
        return value
    return rule


class Policy:
    def __init__(self, dbs, mode):
        self.dbs = dbs
        self.mode = mode
        self.modern = {db for db in dbs if db.execute("PRAGMA user_version").fetchone()[0] >= 2}
        self.now = datetime.now()
        self.guidance = {}

    def info(self, db, way):
        key = db, way
        if key not in self.guidance:
            row = db.execute("SELECT * FROM guidance WHERE w=?", (way,)).fetchone() if db in self.modern else None
            self.guidance[key] = row[1:] if row else (False, "", "")
        return self.guidance[key]

    def at(self, node, incoming, pending):
        mask = MODES[self.mode]
        rules = list(pending)
        for db in self.dbs:
            if db.execute("SELECT 1 FROM barriers WHERE n=? AND mask & ?", (node, mask)).fetchone():
                return None
            if db not in self.modern:
                for dst, only in db.execute("SELECT dst,only_turn FROM turns WHERE v=? AND src=? AND mode=?",
                                            (node, incoming, mask)):
                    rules.append((node, "only_turn" if only else "no_turn", (dst,)))
                continue
            for base, condition, data in db.execute("SELECT rule,conditional,chain FROM rules WHERE v=? AND src=? AND mode=?",
                                                     (node, incoming, mask)):
                rule = active_rule(base, condition, self.now) if condition else base
                if rule.startswith(("no_", "only_")):
                    rules.append((node, rule, tuple(json.loads(data)) if data.startswith("[") else (int(data),)))
        return rules

    @staticmethod
    def advance(rules, node, incoming, previous, way, other):
        if not rules:
            return () if rules is not None else None
        pending = []
        required = accepted = False
        for junction, rule, chain in rules:
            only = rule.startswith("only_")
            if junction != node:
                if way == incoming and other != previous:
                    pending.append((junction, rule, chain))
                elif only:
                    return None
                continue
            matches = way == chain[0]
            if matches and way == incoming and len(chain) == 1:
                if rule.endswith("u_turn"):
                    matches = other == previous
                elif rule.endswith("straight_on"):
                    matches = other != previous
            if only:
                required = True
                accepted |= matches
            if matches:
                if len(chain) > 1:
                    pending.append((chain[1], rule, chain[2:]))
                elif not only:
                    return None
        return None if required and not accepted else tuple(sorted(set(pending)))


def lane_hints(raw, modifier):
    aliases = {"through": "straight", "reverse": "uturn", "": "none"}
    arrows = {"left", "right", "slight left", "slight right", "sharp left", "sharp right", "straight", "uturn"}
    lanes = []
    for lane in raw.split("|"):
        directions = []
        for tag in lane.split(";"):
            tag = tag.strip()
            direction = aliases.get(tag, tag.replace("_", " "))
            directions.append(direction if direction in arrows else "none")
        lanes.append(dict(directions=directions, valid=modifier in directions))
    if not any(l["valid"] for l in lanes) and " " in modifier:
        for lane in lanes:
            lane["valid"] = modifier.split()[-1] in lane["directions"]
    return lanes if any(l["valid"] for l in lanes) else []


def direction(angle):
    side = "left" if angle < 0 else "right"
    if abs(angle) < 25:
        return "straight"
    if abs(angle) > 155:
        return "uturn"
    if abs(angle) < 55:
        return "slight " + side
    return "sharp " + side if abs(angle) > 120 else side


def has_exit(policy, node, incoming, previous, pending):
    rules = policy.at(node, incoming, pending)
    for db in policy.dbs:
        for other, way in db.execute(f"SELECT b,w FROM edges WHERE a=? AND {policy.mode}>0", (node,)):
            if other != previous and not policy.info(db, way)[0] and policy.advance(
                    rules, node, incoming, previous, way, other) is not None:
                return True
    return False


def route_leg(dbs, start, end, mode, bearing, deadline, policy=None, approach=None):
    origin, here = start
    target, goal = end
    policy = policy or Policy(dbs, mode)
    initial = approach or (origin, 0, 0, ())
    queue = [(0, 0, initial, here)]
    costs = {initial: 0}
    parents = {}
    speed = {"car": 110, "bike": 18, "foot": 4.8}[mode]
    # Prefer new indexes in overlapping regions so legacy segments cannot
    # hide lane and roundabout metadata on the same OSM way.
    dbs = sorted(dbs, key=lambda db: db not in policy.modern)
    queries = {db: f"SELECT b,w,lat,lon,meters,{mode}," + ("reverse" if db in policy.modern else "0")
               + f" FROM edges WHERE a=? AND {mode}>0" for db in dbs}
    # A junction can be reached from multiple directions. Cache only the
    # geometry, never the incoming-way-dependent turn decisions.
    @lru_cache(maxsize=4096)
    def outgoing(db, node):
        return db.execute(queries[db], (node,)).fetchall()

    while queue:
        _, elapsed, state, point = heapq.heappop(queue)
        if elapsed != costs[state]:
            continue
        node, incoming, previous, pending = state
        if node == target:
            path = []
            while state != initial:
                state, segment = parents[state]
                path.append(segment)
            return list(reversed(path))
        if time.monotonic() > deadline or len(costs) > 400000:
            raise TimeoutError
        rules = policy.at(node, incoming, pending)
        if rules is None:
            continue
        for db in dbs:
            for other, way, lat, lon, length, velocity, reverse in outgoing(db, node):
                following = policy.advance(rules, node, incoming, previous, way, other)
                if following is None:
                    continue
                pos = (lat, lon)
                penalty = 30 if previous == other and mode == "car" else 0
                if state == initial and bearing is not None and math.isfinite(bearing):
                    if abs((bearing_of(point, pos) - bearing + 180) % 360 - 180) > 110:
                        penalty = 25
                seconds = length * 3.6 / velocity
                candidate = elapsed + seconds + penalty
                key = (other, way, node, following)
                if candidate >= costs.get(key, math.inf):
                    continue
                costs[key] = candidate
                parents[key] = (state, (pos, way, db, length, seconds, reverse, key))
                heapq.heappush(queue, (candidate + distance(pos, goal)*3.6/speed, candidate, key, pos))
    raise ValueError("Disconnected")


def calculate(dbs, coordinates, profile, bearing, language):
    from navigation import maneuver_text
    snapped = [snap(dbs, point, profile, i == len(coordinates)-1) for i, point in enumerate(coordinates)]
    path = [project(*snapped[0][1])]
    offsets, times, turns, sections, via = [0.0], [0.0], [], [], []
    deadline = time.monotonic() + 55
    policy = Policy(dbs, profile)
    approach = previous = None
    circle = False
    entry = None
    exit_count = 0
    lanes = ""
    last_heading = None
    for i, (start, end) in enumerate(zip(snapped, snapped[1:])):
        leg = route_leg(dbs, start, end, profile, bearing if not i else None, deadline, policy, approach)
        if not leg:
            raise ValueError("Same start and destination")
        point = start[1]
        for pos, way, db, length, seconds, reverse, state in leg:
            heading = bearing_of(point, pos)
            index = len(path) - 1
            next_circle, forward, backward = policy.info(db, way)
            if way != previous or (approach and approach[2] == state[0]):
                highway, ref, name = db.execute("SELECT kind,ref,name FROM ways WHERE w=?", (way,)).fetchone()
                sections.append([index, index, highway, ref.replace(" ", "")])
            if last_heading is not None:
                modifier = direction((heading - last_heading + 180) % 360 - 180)
                if next_circle and not circle:
                    entry = dict(index=index, arrival=False, action="roundabout", direction="", lanes=[],
                                 text=maneuver_text("roundabout", "", "", None, language))
                    turns.append(entry)
                    exit_count = 0
                elif circle and not next_circle:
                    if entry is not None:
                        entry["exit"] = exit_count + 1
                        entry["text"] = maneuver_text("roundabout", "", "", exit_count + 1, language)
                    turns.append(dict(index=index, arrival=False, action="exit roundabout", direction="",
                                      text=maneuver_text("exit roundabout", "", "", None, language), lanes=[]))
                    entry = None
                elif circle:
                    if has_exit(policy, *approach):
                        exit_count += 1
                elif way != previous or approach[2] == state[0]:
                    hints = lane_hints(lanes, modifier) if lanes and profile != "foot" else []
                    if modifier != "straight" or hints:
                        turns.append(dict(index=index, arrival=False, action="turn", direction=modifier,
                                          text=maneuver_text("turn", modifier, name or ref, None, language), lanes=hints))
            circle = next_circle
            lanes = backward if reverse else forward
            approach = state
            sections[-1][1] = index + 1
            path.append(project(*pos))
            offsets.append(offsets[-1] + length)
            times.append(times[-1] + seconds)
            previous, last_heading, point = way, heading, pos
        if i < len(coordinates)-2:
            via.append(offsets[-1])
            turns.append(dict(index=len(path)-1, arrival=False, action="via", direction="", lanes=[],
                              text=f"{routing_words.WAYPOINT.get(language, 'Waypoint')} {i+1}"))
    turns.append(dict(index=len(path)-1, arrival=True, action="arrive", direction="", lanes=[],
                      text=maneuver_text("arrive", "", "", None, language)))
    return dict(path=path, offsets=offsets, time_offsets=times, road_sections=sections, steps=turns,
                distance=offsets[-1], duration=times[-1], via_offsets=via, profile=profile, source="offline")


def plan(coordinates, profile, bearing=None, preferred="", language="de"):
    try:
        with ExitStack() as stack:
            dbs = []
            for path in sorted(map_folder().resolve().glob("*.pmtiles"), key=lambda p: str(p) != preferred):
                index = path.with_suffix(".routing.sqlite")
                if not index.is_file() or index.is_symlink():
                    continue
                dbs.append(stack.enter_context(closing(sqlite3.connect(index.as_uri() + "?mode=ro", uri=True))))
            if not dbs:
                return {"error": "Routingindex fehlt. Unter Installierte Karten erstellen."}
            return calculate(dbs, coordinates, profile, bearing, language)
    except (OSError, sqlite3.Error, ValueError, TypeError, KeyError):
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
