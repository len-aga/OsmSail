from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "python"))
from obf_map import preview_auto, project
from offline_address import search, suggest

KARLSRUHE = PROJECT / "maps/Germany_baden-wuerttemberg_karlsruhe_europe.obf"


@unittest.skipUnless(KARLSRUHE.exists(), "Lokale Karlsruhe-Karte fehlt")
class OfflineAddressTest(unittest.TestCase):
    def test_house_number_by_city_and_postcode_without_network(self):
        with patch("socket.socket", side_effect=AssertionError("Offline search used the network")):
            by_city = search("Karlsruhe", "Kaiserstrasse", "90", str(KARLSRUHE))["results"]
            by_postcode = search("76133", "Kaiserstraße", "90", str(KARLSRUHE))["results"]
        self.assertIn("Kaiserstraße 90, Karlsruhe", [item["label"] for item in by_city])
        self.assertIn("Kaiserstraße 90, 76133", [item["label"] for item in by_postcode])
        self.assertAlmostEqual(by_city[0]["lat"], 49.01, places=2)

    def test_unknown_house_number_is_not_returned_as_exact(self):
        found = search("Niefern", "Hauptstraße", "987654", str(KARLSRUHE))["results"]
        self.assertEqual(found, [])

    def test_suggestions_complete_partial_postcode_place_street_and_number(self):
        queries = [
            ("7613", "", "", "place", "76133"),
            ("Karl", "", "", "place", "Karlsruhe"),
            ("Karlsruhe", "Kaiser", "", "street", "Kaiserstraße"),
            ("76133", "Kaiserstraße", "9", "number", "90"),
        ]
        with patch("socket.socket", side_effect=AssertionError("Suggestions used the network")):
            for place, street, number, field, expected in queries:
                with self.subTest(field=field, expected=expected):
                    hits = suggest(place, street, number, str(KARLSRUHE), field)["results"]
                    self.assertIn(expected, [hit["suggestion"] for hit in hits])

    def test_select_downloaded_map_by_viewport_without_manual_selection(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            downloads = home / "Documents/OsmAnd-Karten"
            downloads.mkdir(parents=True)
            selected = downloads / KARLSRUHE.name
            selected.symlink_to(KARLSRUHE)
            with patch.object(Path, "home", return_value=home):
                near = preview_auto("", *project(49.0094, 8.4044), 17, 450, 700)
                outside = preview_auto("", *project(52.52, 13.405), 17, 450, 700)
        self.assertEqual(near["path"], str(KARLSRUHE))
        self.assertTrue(near["features"])
        self.assertEqual(outside["features"], [])
