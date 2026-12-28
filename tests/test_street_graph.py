from contextlib import closing
from pathlib import Path
import sqlite3
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "python"))
import offline_routing as router
from street_graph import speeds


class StreetTest(unittest.TestCase):
    def test_profile_and_access(self):
        self.assertEqual(speeds({"highway":"motorway"}, False), (110, 0, 0))
        self.assertEqual(speeds({"highway":"primary", "access":"private"}, False), (0, 0, 0))
        self.assertEqual(speeds({"highway":"residential", "oneway":"yes"}, True), (0, 0, 4.8))
        self.assertEqual(speeds({"highway":"footway"}, False), (0, 0, 4.8))
        self.assertEqual(speeds({"highway":"cycleway"}, False), (0, 18, 0))
        self.assertEqual(speeds({"highway":"residential", "oneway":"-1"}, False)[0], 0)
        self.assertEqual(speeds({"highway":"residential", "oneway":"yes", "oneway:bicycle":"no"}, True)[1], 15)

    def test_regions_restrictions_and_barriers(self):
        with closing(sqlite3.connect(":memory:")) as first, closing(sqlite3.connect(":memory:")) as second:
            for db in (first, second):
                db.executescript("""CREATE TABLE edges(a,b,w,lat,lon,meters,car,bike,foot);
                    CREATE TABLE barriers(n,mask);
                    CREATE TABLE turns(v,src,dst,only_turn,mode);""")
            first.execute("INSERT INTO edges VALUES(1,2,11,48,8.001,74,25,15,4)")
            second.execute("INSERT INTO edges VALUES(2,3,12,48,8.002,74,25,15,4)")
            def leg(profile):
                return router.route_leg([first,second], (1,(48,8)), (3,(48,8.002)), profile, None, time.monotonic()+1)
            self.assertEqual(len(leg("car")), 2)
            first.execute("INSERT INTO turns VALUES(2,11,12,0,1)")
            with self.assertRaises(ValueError):
                leg("car")
            self.assertEqual(len(leg("bike")), 2)
            second.execute("INSERT INTO barriers VALUES(2,2)")
            with self.assertRaises(ValueError):
                leg("bike")
            self.assertEqual(len(leg("foot")), 2)

    def test_missing_index(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(router, "map_folder", return_value=Path(tmp)):
            (Path(tmp) / "region.pmtiles").touch()
            self.assertIn("Routingindex", router.plan([(48,8),(48,9)], "car")["error"])
