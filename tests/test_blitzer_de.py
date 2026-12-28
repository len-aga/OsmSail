import sys
import unittest
from urllib.error import HTTPError
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "python"))
from navigation_blitzer import mobile_on_route
from map_geometry import project
from road_info import nearest_segment, opposite_carriageway


class BlitzerDeTest(unittest.TestCase):
    def setUp(self):
        self.route = [project(48.918, 8.788), project(48.919, 8.789)]
        self.markers = [
            {"type": 1, "id": "mobile", "lat": 48.918, "lng": 8.788},
            {"type": 1, "id": "trailer", "lat": 48.918, "lng": 8.788, "info": {"partly_fixed": "1"}},
            {"type": 21, "id": "accident", "lat": 48.918, "lng": 8.788, "info": False},
            {"type": 107, "id": "fixed", "lat": 48.918, "lng": 8.788},
        ]

    def test_temporary_blitzer_failure_is_retried(self):
        with patch("navigation_blitzer._request_box", side_effect=[TimeoutError(), self.markers]) as request:
            result = mobile_on_route(self.route)
        self.assertEqual(request.call_count, 2)
        self.assertTrue(result["points"])

    def test_blitzer_rate_limit_is_not_retried(self):
        with patch("navigation_blitzer._request_box", side_effect=HTTPError("", 429, "", {}, None)) as request:
            result = mobile_on_route(self.route)
        request.assert_called_once()
        self.assertEqual(result["http_status"], 429)

    def test_only_confirmed_opposite_motorway_matches(self):
        same = ({"highway": "motorway"}, "A 5", [(0, 0), (100, 0)])
        opposite = ({"highway": "motorway"}, "A 5", [(100, -22), (0, -22)])
        route = same[2]
        for x, y, roads, expected in (
            (35, -22, [same, opposite], True),
            (35, -13, [same, opposite], False),
            (35, -22, [same], False),
            (35, -22, [same, (opposite[0], "A 6", opposite[2])], False),
            (35, 22, [same, opposite], False),
        ):
            with self.subTest(y=y, roads=roads):
                self.assertEqual(opposite_carriageway(x, y, nearest_segment(x, y, route), roads, 1),
                                 expected)

    @patch("navigation_blitzer.report_on_opposite_motorway", return_value=True)
    @patch("navigation_blitzer._request_box")
    def test_opposite_roadwork_remains_visible_but_is_marked_for_silent_display(self, request, match):
        route = [project(49, 8.5), project(49.002, 8.5)]
        request.return_value = [
            {"type": 22, "id": "roadwork", "lat": 49.001, "lng": 8.4997},
            {"type": 21, "id": "accident", "lat": 49.001, "lng": 8.4997},
        ]
        points = {point[4]: point[6] for point in mobile_on_route(route, preferred="map.pmtiles")["points"]}
        self.assertTrue(points["roadwork"]["opposite_direction"])
        self.assertNotIn("opposite_direction", points["accident"])
        match.assert_called_once()

    @patch("navigation_blitzer._request_box")
    def test_selects_types_and_keeps_distinct_points_at_the_same_position(self, request):
        request.return_value = self.markers
        result = mobile_on_route(self.route, ["trailer", "hazard", "fixed"])
        points = {point[4]: point[6] for point in result["points"]}
        self.assertEqual(set(points), {"trailer", "accident", "fixed"})
        self.assertEqual(points["trailer"]["label"], "Blitzeranhänger")
        self.assertTrue(points["accident"]["hazard"])
        self.assertEqual(points["accident"]["group"], "hazard")
        self.assertFalse(points["accident"]["reportable"])
        self.assertEqual(result["mobile"], 1)
        self.assertTrue({"1", "ts", "21", "107"}.issubset(request.call_args.args[2]))

    @patch("navigation_blitzer._request_box")
    def test_disables_only_the_selected_report_within_its_group(self, request):
        request.return_value = self.markers + [
            {"type": 29, "id": "breakdown", "lat": 48.918, "lng": 8.788},
        ]
        result = mobile_on_route(self.route, ["hazard"], ["hazard:Unfall"])
        self.assertEqual([point[6]["label"] for point in result["points"]], ["Pannenfahrzeug"])

    @patch("navigation_blitzer._request_box")
    def test_no_types_disables_requests(self, request):
        self.assertEqual(mobile_on_route(self.route, []), {"points": []})
        request.assert_not_called()
