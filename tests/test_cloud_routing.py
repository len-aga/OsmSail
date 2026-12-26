"""Verify cloud adapters without network access or credentials."""
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "python"))
import cloud_routing
import navigation_preferences


class CloudRoutingTest(unittest.TestCase):
    def test_graphhopper_request_and_conversion(self):
        points = [[8, 49], [8.001, 49]]
        data = {"paths": [{"points": {"coordinates": points}, "distance": 75, "time": 9000,
                          "instructions": [{"interval": [1, 1], "text": "Ziel erreicht", "sign": 4}]}]}
        with patch.object(cloud_routing, "read", return_value={"graphhopper_key": "test-key"}), \
             patch.object(cloud_routing, "urlopen", return_value=io.BytesIO(json.dumps(data).encode())) as send:
            result = cloud_routing.plan("graphhopper", "bike", [(49, 8), (49, 8.001)], 8)
        request = send.call_args.args[0]
        self.assertEqual(json.loads(request.data)["points"], points)
        self.assertEqual(json.loads(request.data)["profile"], "bike")
        self.assertEqual(result["duration"], 9)
        self.assertTrue(result["steps"][-1]["arrival"])

    def test_openrouteservice_intermediate_arrival(self):
        points = [[8, 49], [8.001, 49], [8.002, 49]]
        data = {"features": [{"geometry": {"coordinates": points}, "properties": {
            "summary": {"distance": 150, "duration": 30},
            "segments": [{"steps": [{"type": 10, "way_points": [index, index],
                                     "instruction": "Ziel erreicht"}]} for index in (1, 2)],
        }}]}
        result = cloud_routing.convert("openrouteservice", "foot", data)
        self.assertEqual(result["steps"][0]["action"], "via")
        self.assertEqual(result["via_offsets"], [result["offsets"][1]])
        self.assertTrue(result["steps"][1]["arrival"])

    def test_keys_remain_private_and_voice_defaults_on(self):
        with tempfile.TemporaryDirectory() as directory, \
             patch.object(navigation_preferences, "SETTINGS", Path(directory) / "settings.json"):
            self.assertTrue(navigation_preferences.settings()["freedrive_camera_voice"])
            result = navigation_preferences.update_extra("graphhopper_key", "test-key")
            self.assertTrue(result["graphhopper_key_set"])
            self.assertNotIn("graphhopper_key", result)
            self.assertFalse(navigation_preferences.update_extra(
                "freedrive_camera_voice", False)["freedrive_camera_voice"])
            self.assertEqual(navigation_preferences.read()["graphhopper_key"], "test-key")
