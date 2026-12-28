"""Directed OSM street graph shared by the map builder and offline router."""
from pathlib import Path
import math
import json
import sqlite3

CAR, BIKE, FOOT = 1, 2, 4
MODES = {"car": CAR, "bike": BIKE, "foot": FOOT}
SPEED = dict(motorway=110, trunk=85, primary=65, secondary=55, tertiary=45,
             unclassified=35, residential=28, service=15, living_street=7, road=25)
DENIED = {"no", "private", "customers", "delivery", "agricultural", "forestry", "use_sidepath"}
ALLOWED = {"yes", "designated", "permissive", "official"}
ACCESS = {CAR: ("motorcar", "motor_vehicle", "vehicle", "access"),
          BIKE: ("bicycle", "vehicle", "access"), FOOT: ("foot", "access")}


def distance(a, b):
    lat1, lon1 = a
    lat2, lon2 = b
    return 111195 * math.hypot(lat1 - lat2, (lon1 - lon2) * math.cos(math.radians((lat1 + lat2) / 2)))


def permits(tags, mode, default, direction=""):
    for key in ACCESS[mode]:
        for field in ([key + ":" + direction, key] if direction else [key]):
            value = tags.get(field)
            if value in DENIED or tags.get(field + ":conditional"):
                return False
            if value in ALLOWED:
                return True
    return default


def speeds(tags, reverse):
    kind = tags.get("highway", "")
    base = kind.removesuffix("_link")
    if base not in SPEED and base not in {"cycleway", "footway", "pedestrian", "path", "track", "steps", "bridleway"}:
        return (0, 0, 0)
    direction = "backward" if reverse else "forward"
    fast = base in ("motorway", "trunk") or tags.get("motorroad") == "yes"
    default = "yes" if tags.get("junction") == "roundabout" or base == "motorway" else "no"
    one = tags.get("oneway", default)
    def allows(mode, normal, key):
        limit = tags.get("oneway:" + key, "no" if mode == FOOT else one)
        if limit in ("reversible", "alternating") or (reverse and limit in ("yes", "true", "1")) or (not reverse and limit == "-1"):
            return False
        return permits(tags, mode, normal, direction)
    car = SPEED.get(base, 12) if allows(CAR, base in SPEED, "motorcar") else 0
    if kind.endswith("_link"):
        car = min(car, 40)
    limit = tags.get("maxspeed:" + direction, tags.get("maxspeed", ""))
    if limit.split() and limit.split()[0].isdigit():
        car = min(car, int(limit.split()[0]) * (1.609 if "mph" in limit else 1))
    if tags.get("access") == "destination" or tags.get("motor_vehicle") == "destination":
        car = min(car, 5)
    bike = (18 if base == "cycleway" else 10 if base in ("primary", "secondary", "track", "path") else 15)
    if not allows(BIKE, not fast and base not in ("steps", "footway", "pedestrian", "bridleway"), "bicycle"):
        bike = 0
    foot = (3 if base == "steps" else 4.8) if allows(FOOT, not fast and base not in ("cycleway", "bridleway"), "foot") else 0
    if tags.get("sidewalk") == "no" and base in ("primary", "secondary"):
        foot *= 0.4
    return car, bike, foot


def restrictions(tags, members):
    """Keep ordered via ways and mode-specific overrides, including no_entry/no_exit."""
    sources = [ref for role, kind, ref in members if role == "from" and kind == "w"]
    targets = [ref for role, kind, ref in members if role == "to" and kind == "w"]
    via = [(kind, ref) for role, kind, ref in members if role == "via"]
    if not via or (any(k != "w" for k, _ in via) and not (len(via) == 1 and via[0][0] == "n")):
        return
    exceptions = {key.strip() for key in tags.get("except", "").split(";")}
    for mode, keys in ACCESS.items():
        if exceptions.intersection(keys[:-1]):
            continue
        fields = ["restriction:" + k for k in keys[:-1]]
        if mode != FOOT:
            fields.append("restriction")
        for field in fields:
            rule = tags.get(field, "")
            conditional = tags.get(field + ":conditional", "")
            if not rule and not conditional:
                continue
            for src in sources:
                for dst in targets:
                    yield src, dst, via, mode, rule, conditional
            break


def store_rules(db, relations):
    # Each pair in a chain specifies the junction and the required next way.
    # Joining by node also works for split via ways with intermediate shape points.
    for src, dst, via, mode, rule, conditional in relations:
        if via[0][0] == "n":
            chain = [via[0][1], dst]
        else:
            ways = [src, *(ref for _, ref in via), dst]
            chain = []
            for left, right in zip(ways, ways[1:]):
                nodes = db.execute("""SELECT DISTINCT l.b FROM via_edges l JOIN via_edges r ON l.b=r.a
                                      WHERE l.w=? AND r.w=?""", (left, right)).fetchall()
                if len(nodes) != 1:
                    break
                chain.extend((nodes[0][0], right))
            else:
                db.execute("INSERT INTO rules VALUES (?,?,?,?,?,?)",
                           (chain[0], src, mode, rule, conditional, json.dumps(chain[1:])))
            continue
        db.execute("INSERT INTO rules VALUES (?,?,?,?,?,?)",
                   (chain[0], src, mode, rule, conditional, str(dst)))


def build(source, target):
    import osmium
    db = sqlite3.connect(target)
    try:
        db.executescript("""
            PRAGMA journal_mode=OFF;
            PRAGMA synchronous=OFF;
            PRAGMA temp_store=FILE;
            PRAGMA cache_size=-65536;
            CREATE TABLE nodes(n INTEGER PRIMARY KEY, lat REAL, lon REAL);
            -- Store geometry once per segment and speeds once per way. The
            -- directed view keeps old readers and region boundaries compatible.
            CREATE TABLE segments(a INTEGER,b INTEGER,w INTEGER,meters REAL);
            CREATE TABLE speeds(w INTEGER PRIMARY KEY,car REAL,bike REAL,foot REAL,
                                rcar REAL,rbike REAL,rfoot REAL);
            CREATE VIEW edges AS
                SELECT s.a,s.b,s.w,n.lat,n.lon,s.meters,p.car,p.bike,p.foot,0 AS reverse
                FROM segments s JOIN speeds p ON p.w=s.w JOIN nodes n ON n.n=s.b
                WHERE p.car>0 OR p.bike>0 OR p.foot>0
                UNION ALL
                SELECT s.b,s.a,s.w,n.lat,n.lon,s.meters,p.rcar,p.rbike,p.rfoot,1
                FROM segments s JOIN speeds p ON p.w=s.w JOIN nodes n ON n.n=s.a
                WHERE p.rcar>0 OR p.rbike>0 OR p.rfoot>0;
            CREATE TABLE ways(w INTEGER PRIMARY KEY,kind TEXT,ref TEXT,name TEXT);
            PRAGMA user_version=3;
            CREATE TABLE rules(v INTEGER,src INTEGER,mode INTEGER,rule TEXT,conditional TEXT,chain TEXT);
            CREATE TABLE guidance(w INTEGER PRIMARY KEY, circle INTEGER, forward TEXT, backward TEXT);
            CREATE TABLE barriers(n INTEGER PRIMARY KEY,mask INTEGER);
        """)

        relations = []

        class Graph(osmium.SimpleHandler):
            def node(self, node):
                if "barrier" not in node.tags and "access" not in node.tags:
                    return
                tags = dict(node.tags)
                barrier = tags.get("barrier", "")
                blocked = sum(mode for mode in ACCESS if not permits(tags, mode,
                    not barrier or barrier in ("entrance", "cattle_grid", "toll_booth") or
                    (mode != CAR and barrier in ("bollard", "block", "cycle_barrier", "lift_gate", "gate", "swing_gate"))))
                if blocked:
                    db.execute("INSERT OR REPLACE INTO barriers VALUES (?,?)", (node.id, blocked))

            def way(self, way):
                if "highway" not in way.tags or len(way.nodes) < 2:
                    return
                tags = dict(way.tags)
                forward, back = speeds(tags, False), speeds(tags, True)
                if not any(forward + back):
                    return
                db.execute("INSERT INTO ways VALUES (?,?,?,?)", (way.id, tags["highway"], tags.get("ref", ""), tags.get("name", "")))
                db.execute("INSERT INTO speeds VALUES (?,?,?,?,?,?,?)", (way.id, *forward, *back))
                circle = tags.get("junction") in ("roundabout", "circular")
                lanes = tags.get("turn:lanes", "")
                reversed_way = tags.get("oneway") == "-1"
                fwd = tags.get("turn:lanes:forward", "" if reversed_way else lanes)
                rev = tags.get("turn:lanes:backward", lanes if reversed_way else "")
                if circle or fwd or rev:
                    db.execute("INSERT INTO guidance VALUES (?,?,?,?)", (way.id, circle, fwd, rev))
                prev = None
                for n in way.nodes:
                    if not n.location.valid():
                        prev = None
                        continue
                    here = n.ref, n.lat, n.lon
                    db.execute("INSERT OR IGNORE INTO nodes VALUES (?,?,?)", here)
                    if prev and prev[0] != n.ref:
                        length = max(0.1, distance(prev[1:], here[1:]))
                        db.execute("INSERT INTO segments VALUES (?,?,?,?)", (prev[0], n.ref, way.id, length))
                    prev = here

            def relation(self, rel):
                if rel.tags.get("type") != "restriction":
                    return
                relations.extend(restrictions(dict(rel.tags), [(m.role, m.type, m.ref) for m in rel.members]))

        locations = Path(target).with_suffix(".locations")
        try:
            Graph().apply_file(str(source), locations=True, idx="sparse_file_array," + str(locations))
        finally:
            locations.unlink(missing_ok=True)
        if not db.execute("SELECT 1 FROM segments LIMIT 1").fetchone():
            raise ValueError("No routable streets")
        db.executescript("""
            CREATE INDEX outgoing ON segments(a);
            CREATE INDEX restrictions ON rules(v,src,mode);
            CREATE INDEX incoming ON segments(b);
            CREATE INDEX nearby ON nodes(lat);
        """)
        involved = {way for src, dst, via, *_ in relations if via[0][0] == "w"
                    for way in (src, dst, *(ref for _, ref in via))}
        if involved:
            db.execute("CREATE TEMP TABLE via_ways(w INTEGER PRIMARY KEY)")
            db.executemany("INSERT INTO via_ways VALUES (?)", ((way,) for way in involved))
            db.execute("""CREATE TEMP TABLE via_edges AS SELECT s.a,s.b,s.w FROM segments s
                          JOIN speeds p ON p.w=s.w WHERE s.w IN via_ways AND (p.car OR p.bike OR p.foot)
                          UNION ALL SELECT s.b,s.a,s.w FROM segments s JOIN speeds p ON p.w=s.w
                          WHERE s.w IN via_ways AND (p.rcar OR p.rbike OR p.rfoot)""")
            db.execute("CREATE INDEX via_lookup ON via_edges(w,b)")
        store_rules(db, relations)
        db.commit()
    finally:
        db.close()


if __name__ == "__main__":
    import sys
    build(sys.argv[1], sys.argv[2])
