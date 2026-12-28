from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "python"))
from map_geometry import project
from route_weather import predict, sample_route, VARIABLES


class RouteWeatherTest(unittest.TestCase):
    def setUp(self):
        self.route = {
            "path": [project(49, 8), project(49, 8.5), project(49, 9)],
            "offsets": [0, 40000, 80000], "duration": 3600, "time_offsets": [0, 3000, 3600],
        }

    def test_remaining_travel_time_uses_route_timings(self):
        points = sample_route(self.route, 40000)
        self.assertEqual(points[0], (49.0, 8.5, 0, 0))
        self.assertEqual(points[-1], (49.0, 9.0, 40000, 600))

    def test_uses_weather_at_estimated_time_for_each_point(self):
        hourly = {key: [10, 20, 30] for key in VARIABLES}
        hourly.update(time=[0, 3600, 7200], weather_code=[0, 61, 63])
        with patch("route_weather.time", return_value=3000), \
                patch("route_weather.download", return_value=([{"hourly": hourly}] * 4, 3000)):
            result = predict(self.route)
        self.assertEqual(result["points"][0]["temperature"], 20)
        self.assertEqual(result["points"][-1]["temperature"], 30)
        self.assertEqual(result["points"][-1]["arrival"], 6600)
