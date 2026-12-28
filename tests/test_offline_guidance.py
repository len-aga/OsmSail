from contextlib import closing
from datetime import datetime
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "python"))
import offline_routing as router
from street_graph import build, restrictions

try:
    import osmium
except ImportError:
    osmium = None


class RulesTest(unittest.TestCase):
    def test_time_window(self):
        conditional = "no_left_turn @ (Mo-Fr 22:00-06:00)"
        self.assertEqual(router.active_rule("", conditional, datetime(2026, 12, 26, 4)), "no_left_turn")
        self.assertEqual(router.active_rule("", conditional, datetime(2026, 12, 26, 23)), "")

    def test_vehicle_exceptions(self):
        members = [("from", "w", 1), ("via", "n", 2), ("to", "w", 3)]
        rows = list(restrictions({"restriction": "no_right_turn", "except": "bus; bicycle"}, members))
        self.assertEqual([row[3] for row in rows], [1])

    def test_only_and_same_way(self):
        advance = router.Policy.advance
        self.assertIsNone(advance([(2, "no_u_turn", (10,))], 2, 10, 1, 10, 1))
        self.assertEqual(advance([(2, "no_u_turn", (10,))], 2, 10, 1, 10, 3), ())
        pending = advance([(2, "only_right_turn", (20, 4, 30))], 2, 10, 1, 20, 3)
        self.assertIsNone(advance(pending, 3, 20, 2, 40, 6))
        self.assertEqual(advance(pending, 3, 20, 2, 20, 4), pending)
        self.assertEqual(advance(pending, 4, 20, 3, 30, 5), ())

    def test_lanes(self):
        lanes = router.lane_hints("left|through;right|right", "slight right")
        self.assertEqual([lane["valid"] for lane in lanes], [False, True, True])
        self.assertEqual(router.lane_hints("none|through", "left"), [])


@unittest.skipUnless(osmium, "OSM import requires pyosmium")
class ImportTest(unittest.TestCase):
    def graph(self, positions, ways, relation=""):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        source = Path(tmp.name) / "fixture.osm"
        nodes = "".join(f'<node id="{n}" lat="{lat}" lon="{lon}"/>' for n, (lat, lon) in positions.items())
        xml = ""
        for way, refs, tags in ways:
            xml += f'<way id="{way}">' + "".join(f'<nd ref="{n}"/>' for n in refs)
            xml += '<tag k="highway" v="residential"/>'
            xml += "".join(f'<tag k="{k}" v="{v}"/>' for k, v in tags.items()) + "</way>"
        source.write_text('<osm version="0.6">' + nodes + xml + relation + "</osm>")
        target = source.with_suffix(".sqlite")
        build(source, target)
        return closing(sqlite3.connect(target))

    def test_multiple_via_ways_and_waypoint(self):
        pos = {n: (48, 8+n*.001) for n in range(1, 7)}
        ways = [(w, refs, {"oneway": "yes"}) for w, refs in
                [(10, [1, 2]), (20, [2, 3, 4]), (30, [4, 5]), (40, [5, 6])]]
        rel = """<relation id="1"><member type="way" ref="10" role="from"/>
          <member type="way" ref="20" role="via"/><member type="way" ref="30" role="via"/>
          <member type="way" ref="40" role="to"/><tag k="type" v="restriction"/>
          <tag k="restriction:motor_vehicle" v="no_straight_on"/></relation>"""
        with self.graph(pos, ways, rel) as db:
            with self.assertRaisesRegex(ValueError, "Disconnected"):
                router.calculate([db], [pos[1], pos[3], pos[6]], "car", None, "de")
            self.assertTrue(router.calculate([db], [pos[1], pos[6]], "bike", None, "de"))
            self.assertTrue(router.calculate([db], [pos[2], pos[6]], "car", None, "de"))

    def test_circle_skips_inbound_only_and_counts_once(self):
        pos = {i: (48+i*.001, 8) for i in range(1, 10)}
        ways = [(10, [1, 2], {}), (20, [2, 3, 4], {"junction": "roundabout"}),
                (21, [4, 5, 2], {"junction": "roundabout"}), (30, [6, 3], {"oneway": "yes"}),
                (40, [4, 7], {}), (41, [4, 8], {}), (50, [5, 9], {})]
        with self.graph(pos, ways) as db:
            steps = router.calculate([db], [pos[1], pos[9]], "car", None, "de")["steps"]
            self.assertEqual([s["action"] for s in steps], ["roundabout", "exit roundabout", "arrive"])
            self.assertEqual(steps[0]["exit"], 2)
            self.assertIn("Ausfahrt 2", steps[0]["text"])

    def test_compact_segments_keep_oneway_access_and_coordinates(self):
        pos = {1: (48.1234567, 8), 2: (48.1235567, 8.001), 3: (48.124, 8.002)}
        ways = [(10, [1, 2, 3], {"oneway": "yes", "oneway:bicycle": "no"})]
        with self.graph(pos, ways) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM segments").fetchone()[0], 2)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM speeds").fetchone()[0], 1)
            rows = db.execute("SELECT b,lat,lon,car,bike,reverse FROM edges WHERE a=2 ORDER BY b").fetchall()
            self.assertEqual(rows, [(1, *pos[1], 0, 15, 1), (3, *pos[3], 28, 15, 0)])
            self.assertEqual(router.snap([db], pos[1], "car", True)[0], 2)

    def test_reverse_direction_lanes(self):
        pos = {1: (48, 8), 2: (48.001, 8), 3: (48.001, 8.001)}
        ways = [(10, [2, 1], {"turn:lanes:forward": "left", "turn:lanes:backward": "through|right"}),
                (20, [2, 3], {})]
        with self.graph(pos, ways) as db:
            for profile in ("car", "foot"):
                step = router.calculate([db], [pos[1], pos[3]], profile, None, "en")["steps"][0]
                self.assertEqual([l["valid"] for l in step["lanes"]], [False, True] if profile == "car" else [])
