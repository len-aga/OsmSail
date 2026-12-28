import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "python"))
from map_geometry import project
from road_info import find_road, road_details, tunnel_end




class RoadInfoTest(unittest.TestCase):
    def test_numeric_directional_limit_and_conditional(self):
        tags = {"highway": "motorway", "maxspeed": "100", "maxspeed:forward": "80"}
        self.assertEqual(road_details(tags, "A 8", True), {"type": "motorway", "limit": 80, "ref": "A 8"})
        self.assertEqual(road_details(tags, "A 8", False)["limit"], 100)
        self.assertIsNone(road_details(tags, "A 8", None)["limit"])
        tags["maxspeed:conditional"] = "60 @ (wet)"
        self.assertIsNone(road_details(tags, "A 8", True)["limit"])

    def test_tunnel_end_stops_before_surface_road(self):
        samples = [[i * 30, *project(49.4073, 8.6970 + i * 0.0004)] for i in range(6)]
        with patch("road_info.find_road", side_effect=[{}, {"tunnel": True}, {"tunnel": True}, {}]):
            self.assertEqual(tunnel_end("", samples), 60)
        with patch("road_info.find_road", side_effect=[{"tunnel": True}, {}]):
            self.assertIsNone(tunnel_end("", samples))
