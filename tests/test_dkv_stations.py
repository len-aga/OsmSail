import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "python"))
import dkv_stations
from map_geometry import project
import poi_search


def export(date):
    xml = f"""<gpx xmlns="http://www.topografix.com/GPX/1/1">
<metadata><time>{date}T00:00:00Z</time></metadata>
<wpt lat="49" lon="8.4"><name>"DKV - Station Esso Karlsruhe"</name></wpt>
<wpt lat="48.85" lon="2.35"><name>DKV - Station AVIA Paris</name></wpt>
</gpx>"""
    archive = io.BytesIO()
    with ZipFile(archive, "w") as package:
        package.writestr("DKV.gpx", xml)
    return io.BytesIO(archive.getvalue())


class DkvStationsTest(unittest.TestCase):
    def test_map_marks_matched_and_standalone_dkv_stations(self):
        x, y = project(49, 8.4)
        rows = [["fuel", [0.5, 0.5], "Esso"], ["fuel", [0.35, 0.35], "Aral"]]
        directory = [(0, 49, 8.4, "Esso Karlsruhe"), (42, 49.0002, 8.4005, "Agip Karlsruhe")]
        with patch.object(poi_search, "dkv_nearby", return_value=directory):
            pins = poi_search.map_fuel_rows(rows, x, y, 17, 1000, 1000)
        self.assertEqual(len(pins), 3)
        self.assertEqual([(pin[3]["fuel_logo"], pin[3]["dkv"]) for pin in pins],
                         [("esso", True), ("aral", False), ("agip", True)])

    def test_import_update_and_search_foreign_stations_without_network(self):
        with tempfile.TemporaryDirectory() as root, patch.object(
            dkv_stations, "DATABASE", Path(root) / "dkv.sqlite"
        ), patch.object(dkv_stations, "get", side_effect=[
            export("2026-12-10"), io.BytesIO(b"corrupt"), export("2026-12-08")
        ]):
            self.assertEqual(dkv_stations.update()["count"], 2)
            self.assertIn("error", dkv_stations.update())
            self.assertIn("error", dkv_stations.update())
            self.assertEqual(dkv_stations.status()["date"], "2026-12-10")
            with patch.object(poi_search, "online") as online:
                paris = poi_search.search("", True, 48.85, 2.35, dkv_only=True)["results"]
                online.assert_not_called()
            self.assertEqual(paris[0]["name"], "AVIA Paris")
            self.assertTrue(paris[0]["dkv"])
            self.assertEqual(dkv_stations.matching_station(49, 8.4)[3], "Esso Karlsruhe")
            self.assertEqual(dkv_stations.nearby(49, 8.4, 25000, "Aral"), [])
