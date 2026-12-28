import json
from pathlib import Path
import re
from contextlib import closing
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "python"))
import directions
import navigation
import navigation_voice
import map_library
import pmtiles_map
import poi_catalog
import world_maps


class SelectionTest(unittest.TestCase):
    def test_installed_pmtiles_and_region_preferences(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(map_library, "map_folder", return_value=Path(tmp)):
            path = Path(tmp) / "baden-wuerttemberg.pmtiles"
            path.write_bytes(b"map")
            path.with_suffix(".addresses.sqlite").write_bytes(b"index")
            item, = map_library.list_maps()["maps"]
            self.assertEqual(item["format"], "PMTiles")
            self.assertEqual(item["title"], "Baden-Württemberg")
            self.assertEqual(item["bytes"], 8)
            self.assertEqual(item["poi_date"], "")
            self.assertNotIn("version", item)
            with closing(sqlite3.connect(path.with_suffix(".pois.sqlite"))) as db:
                db.execute("CREATE TABLE poi_selection(excluded TEXT)")
                db.execute("INSERT INTO poi_selection VALUES (?)", (json.dumps(["health"]),))
                db.commit()
            self.assertEqual(map_library.poi_selection(item["region"]), ["health"])
            self.assertTrue(map_library.list_maps()["maps"][0]["poi_date"])
            self.assertIsNone(map_library.poi_selection("../unsafe"))

    def test_build_defaults_and_whitelist(self):
        excluded = {"other_poi:tree", "other_poi:fire_hydrant"}
        self.assertFalse(poi_catalog.selected(excluded, "other_poi", "tree"))
        self.assertFalse(poi_catalog.selected(excluded, "other_poi", "fire_hydrant"))
        self.assertTrue(poi_catalog.selected(excluded, "other_poi", "tower"))
        only = {"shopping:*", "shopping:+bakery"}
        self.assertFalse(poi_catalog.selected(only, "shopping", "supermarket"))
        self.assertTrue(poi_catalog.selected(only, "shopping", "bakery"))
        self.assertFalse(poi_catalog.selected(only | {"shopping"}, "shopping", "bakery"))
        self.assertEqual(poi_catalog.selection_key("parking", "parking", "multi-storey"), "garage")

    def test_catalogue_and_legacy_index(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(poi_catalog, "map_folder", return_value=Path(tmp)):
            path = Path(tmp) / "area.pmtiles"
            with closing(sqlite3.connect(path.with_suffix(".pois.sqlite"))) as db:
                db.execute("CREATE TABLE regional_pois(lat,lon,category,kind,icon,name,brand,parking,fee,access,operator,opening_hours)")
                for k in ("bakery", "rare_shop", "supermarket"):
                    db.execute("INSERT INTO regional_pois VALUES(48,8,'shopping',?,'shop','','','','','','','')", (k,))
                db.commit()
            self.assertEqual({r["key"] for r in poi_catalog.catalogue("shopping", False)}, {"bakery", "rare_shop", "supermarket"})
            points = pmtiles_map.services(path, 48, 8, 15, 800, 900, ["shopping:*", "shopping:+bakery"])
            self.assertEqual([p["icon"] for p in points], ["shopping-bakery"])
            self.assertEqual(pmtiles_map.services(path, 48, 8, 15, 800, 900, ["shopping"]), [])

    def test_all_badges_exist(self):
        for group, types in poi_catalog.TYPES.items():
            for kind in [*types, "unlisted"]:
                badge = poi_catalog.glyph(group, kind)
                self.assertTrue((ROOT / "qml/poi-icons/badges" / (badge + ".png")).is_file(), badge)

    def test_rebuild_keeps_existing_files_on_failure(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(world_maps, "map_folder", return_value=Path(tmp)), \
                patch.object(world_maps, "catalog", return_value={"entries": [{"key":"area", "url":"test"}]}), \
                patch.object(world_maps, "ensure_runtime", return_value=Path(tmp)), \
                patch.object(world_maps, "urlopen", side_effect=OSError("test")):
            for ext in ("pmtiles", "addresses.sqlite", "pois.sqlite"):
                (Path(tmp) / ("area." + ext)).write_bytes(b"old")
            self.assertIn("error", world_maps.build("area", rebuild=True))
            self.assertEqual([p.read_bytes() for p in Path(tmp).iterdir()], [b"old"] * 3)

    def test_all_languages(self):
        source = (ROOT / "qml/Translations.js").read_text()
        translations, _ = json.JSONDecoder().raw_decode(source.split("var messages = ")[1])
        self.assertEqual(set(translations), set(directions.PHRASES))
        labels = {row[1] for row in poi_catalog.GROUPS.values()}
        labels.update(v[1] for group in poi_catalog.TYPES.values() for v in group.values())
        for path in (ROOT / "qml").glob("*.qml"):
            for value in re.findall(r'(?:\btr|localized)\(\s*"(?:[^"\\]|\\.)*"\s*,\s*("(?:[^"\\]|\\.)*")', path.read_text()):
                labels.add(json.loads(value))
        for code, table in translations.items():
            self.assertFalse(labels - table.keys(), code)
            for key, value in table.items():
                self.assertTrue(value.strip())
                self.assertEqual(key.count("%1"), value.count("%1"), key)
            self.assertIn("Waldweg", navigation.maneuver_text("turn", "left", "Waldweg", None, code))
            self.assertIn("3", navigation.maneuver_text("roundabout", "", "", 3, code))
            with patch.object(navigation_voice, "property_value", return_value=f"'{code}_piper_demo': <['voice', 'Demo']>"):
                self.assertEqual(navigation_voice.voice_models(code)[0]["id"], code + "_piper_demo")
