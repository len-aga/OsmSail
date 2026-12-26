import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "python"))
import weather_radar


class WeatherRadarTest(unittest.TestCase):
    def test_publishes_last_cached_frame_when_offline(self):
        stamp = 1800000000
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(weather_radar, "CACHE", Path(directory)), \
                    patch.object(weather_radar, "time", return_value=stamp + 300), \
                    patch.object(weather_radar, "latest_frame", side_effect=[stamp, None]), \
                    patch.object(weather_radar, "download", return_value=weather_radar.PNG) as download:
                online = weather_radar.radar_view(49.41, 8.69, 16, 1080, 2250)
                self.assertFalse(online["stale"])
                self.assertTrue(online["tiles"])
                count = download.call_count
                offline = weather_radar.radar_view(49.41, 8.69, 16, 1080, 2250)
                self.assertEqual(offline["tiles"], online["tiles"])
                self.assertTrue(offline["stale"])
                self.assertEqual(download.call_count, count)

    def test_broad_view_has_bounded_number_of_radar_images(self):
        tiles = weather_radar.viewport_tiles(49, 8, 2, 20000, 20000)
        self.assertTrue(1 <= len(tiles) <= 9)
