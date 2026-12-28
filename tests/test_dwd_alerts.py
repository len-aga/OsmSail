import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "python"))
import dwd_alerts
from map_geometry import project


class DwdAlertsTest(unittest.TestCase):
    def test_alert_crosses_route_even_when_both_endpoints_are_outside(self):
        polygon = [(8.6, 49.4), (8.7, 49.4), (8.7, 49.5), (8.6, 49.5), (8.6, 49.4)]
        warning = {"title": "Amtliche Warnung vor Gewitter", "description": "Test",
                   "instruction": "", "start": 1100, "end": 1300, "severity": "Severe",
                   "polygons": [(dwd_alerts.bounds(polygon), polygon)]}
        route = [project(49.45, 8.5), project(49.45, 8.8)]
        with patch.object(dwd_alerts, "latest_alerts", return_value=[warning, {**warning, "end": 1150}]), \
                patch.object(dwd_alerts, "time", return_value=1200), \
                patch.object(dwd_alerts, "_last_success", 1190):
            result = dwd_alerts.alerts_view(49.45, 8.65, 12, 1080, 2250, route)
        self.assertEqual(result["onRoute"], 1)
        self.assertEqual(len(result["warnings"]), 1)
        self.assertTrue(json.loads(result["data"])["features"][0]["properties"]["onRoute"])

    def test_expired_cached_snapshot_is_unavailable(self):
        with patch.object(dwd_alerts, "latest_alerts", return_value=[]), \
                patch.object(dwd_alerts, "time", return_value=5000), \
                patch.object(dwd_alerts, "_last_success", 1000), \
                patch.object(dwd_alerts, "_offline", True):
            self.assertEqual(dwd_alerts.alerts_view(49, 8, 12, 1080, 2250)["time"], 0)
