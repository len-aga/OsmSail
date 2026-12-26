from collections import Counter
import json
import math
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "python"))
from obf_map import building_height, InvalidObf, MapFile, Reader, camera_nearby, map_header, preview, preview_selection, project

KARLSRUHE = PROJECT / "maps/Germany_baden-wuerttemberg_karlsruhe_europe.obf"


class PreviewTest(unittest.TestCase):
    def test_variable_length_numbers_respect_section_boundaries(self):
        reader = Reader(b"\x00\x7f\x80\x01\xff\xff\x01")
        self.assertEqual([reader.number() for _ in range(4)], [0, 127, 128, 32767])
        with self.assertRaisesRegex(InvalidObf, "Unvollständiger"):
            Reader(b"\x80\x01", end=1).number()
        with self.assertRaisesRegex(InvalidObf, "Ungültige"):
            Reader(b"\x80" * 10 + b"\x01").number()

    def test_fixed_length_fields(self):
        self.assertEqual(Reader(b"\x00\x00\x01\x02").fixed(), 258)
        self.assertEqual(Reader(b"\x80\x00\x00\x01\x00\x00\x00\x02").fixed(), (1 << 32) + 2)
        with self.assertRaises(InvalidObf):
            Reader(b"\x80\x00").fixed()

    def test_truncated_file_has_user_visible_error(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "truncated.obf"
            path.write_bytes(b"\x08\x02\x36\x00\x00\x01\x00")
            result = preview(str(path), *project(49.0094, 8.4044), 16, 420, 720)
        self.assertIn("error", result)
        self.assertEqual(result["features"], [])

    def test_building_height_prefers_meters_then_levels(self):
        self.assertEqual(building_height([], {"height": "12.5 m", "building:levels": "2"}), 12.5)
        self.assertEqual(building_height([], {"height": "unknown", "building:levels": "4"}), 12)
        self.assertEqual(building_height([("building", "garage")], {}), 3)

    def test_map_selection_persists_and_pinned_reader_uses_only_that_map(self):
        from map_storage import map_view, save_map_view

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            chosen = root / "Region.obf"
            chosen.touch()
            with patch("map_storage.VIEW_SETTINGS", root / "view.json"):
                self.assertEqual(save_map_view(str(chosen), True), {"ok": True})
                self.assertEqual(map_view(), {"map": str(chosen), "details": True})
                with patch("obf_map.preview", return_value={"features": []}) as reader, \
                        patch("obf_map.preview_auto") as auto:
                    result = preview_selection(str(chosen), 1, 2, 15, 400, 800, True, True)
                    reader.assert_called_once_with(str(chosen), 1, 2, 15, 400, 800,
                                                   include_road_type=True, details=True, tiled=True)
                    auto.assert_not_called()
                    self.assertEqual(result["path"], str(chosen))
                chosen.unlink()
                self.assertEqual(map_view(), {"map": "", "details": True})

    @unittest.skipUnless(KARLSRUHE.exists(), "Lokale Karlsruhe-Karte fehlt")
    def test_maplibre_keeps_full_extent_when_the_city_map_is_too_dense(self):
        from maplibre_preview import viewport

        lat, lon, zoom, size = 49.0094, 8.4044, 15, 4400
        detail = preview(str(KARLSRUHE), *project(lat, lon), zoom, size, size, details=True)
        self.assertTrue(detail["limited"])
        result = viewport(str(KARLSRUHE), True, True, lat, lon, zoom, size, size)
        self.assertEqual((result["width"], result["height"]), (size, size))
        self.assertTrue(result["count"] > 0)
        features = json.loads(result["data"])["features"]
        self.assertIn("main", {feature["properties"]["kind"] for feature in features})

    @unittest.skipUnless(KARLSRUHE.exists(), "Lokale Karlsruhe-Karte fehlt")
    def test_maplibre_overview_prioritizes_city_names_over_neighbourhoods(self):
        from maplibre_preview import viewport

        result = viewport(str(KARLSRUHE), True, True, 48.891, 8.70, 13, 4400, 4400)
        features = json.loads(result["data"])["features"]
        places = [feature["properties"] for feature in features if feature["properties"]["kind"] == "place"]
        self.assertIn({"kind": "place", "name": "Pforzheim", "rank": 0}, places)
        self.assertLessEqual({place["rank"] for place in places}, {0, 1, 2})
        self.assertEqual((result["width"], result["height"]), (4400, 4400))

    def test_maplibre_automatic_mode_reads_neighbours_outside_the_viewport_center(self):
        from maplibre_preview import viewport

        x, y = project(49, 8)
        with tempfile.TemporaryDirectory() as directory:
            south, north = (Path(directory) / name for name in ("south.obf", "north.obf"))
            south.touch()
            north.touch()
            extents = {south: (x - 1000, x + 1000, y - 1000, y + 1000),
                       north: (x - 1000, x + 1000, y - 6000, y - 2000)}
            rows = {str(south): ["place", [0.5, 0.6], "Südstadt", "city"],
                    str(north): ["place", [0.5, 0.2], "Nordstadt", "city"]}
            with patch("maplibre_preview.map_paths", return_value=[south, north]), \
                    patch("maplibre_preview.coverage", side_effect=lambda path, *_: extents[path]), \
                    patch("maplibre_preview.preview", side_effect=lambda path, *args, **kwargs: {
                        "features": [rows[path]], "limited": False}):
                automatic = viewport("", False, True, 49, 8, 13, 4400, 4400)
                pinned = viewport(str(south), True, True, 49, 8, 13, 4400, 4400)
            self.assertEqual(len(json.loads(automatic["data"])["features"]), 2)
            self.assertEqual(len(json.loads(pinned["data"])["features"]), 1)

    @unittest.skipUnless(KARLSRUHE.exists(), "Lokale Karlsruhe-Karte fehlt")
    def test_road_features_include_motorway_and_rural_shield_references(self):
        result = preview(str(KARLSRUHE), *project(48.918, 8.788), 17, 4400, 4400,
                         include_road_type=True, details=True)
        road_refs = {(feature[3], feature[4].replace(" ", ""))
                     for feature in result["features"] if feature[0] in ("main", "road")}
        self.assertIn(("motorway", "A8"), road_refs)
        self.assertIn(("rural", "B10"), road_refs)
        self.assertIn(("rural", "L1125"), road_refs)

    @unittest.skipUnless(KARLSRUHE.exists(), "Lokale Karlsruhe-Karte fehlt")
    def test_detail_mode_exposes_buildings_one_zoom_step_earlier(self):
        x, y = project(49.0094, 8.4044)
        normal = preview(str(KARLSRUHE), x, y, 15, 420, 720)
        detailed = preview(str(KARLSRUHE), x, y, 15, 420, 720, details=True)
        self.assertNotIn("building", {item[0] for item in normal["features"]})
        self.assertIn("building", {item[0] for item in detailed["features"]})

    @unittest.skipUnless(KARLSRUHE.exists(), "Lokale Karlsruhe-Karte fehlt")
    def test_panning_and_zooming_reuse_the_map_header(self):
        map_header.cache_clear()
        x, y = project(48.8549, 8.7172)
        first = preview(str(KARLSRUHE), x, y, 16, 500, 700)
        second = preview(str(KARLSRUHE), x + 500, y, 17, 500, 700)
        self.assertTrue(first["features"] and second["features"])
        self.assertEqual(map_header.cache_info().misses, 1)
        self.assertEqual(map_header.cache_info().hits, 1)

    @unittest.skipUnless(KARLSRUHE.exists(), "Lokale Karlsruhe-Karte fehlt")
    def test_huchenfeld_distinguishes_forest_fields_and_settlement(self):
        result = preview(str(KARLSRUHE), *project(48.8549, 8.7172), 15, 930, 1500)
        styles = {style for style, _, _ in result["features"]}
        self.assertTrue({"forest", "fields", "meadow", "orchard", "settlement", "water"} <= styles)

    @unittest.skipUnless(KARLSRUHE.exists(), "Lokale Karlsruhe-Karte fehlt")
    def test_actual_karlsruhe_map_contains_roads_water_and_buildings(self):
        result = preview(str(KARLSRUHE), *project(49.0094, 8.4044), 16, 420, 720)
        self.assertNotIn("error", result)
        self.assertEqual(result["version"], 2)
        self.assertIn("karlsruhe", result["name"])
        styles = Counter(style for style, _, _ in result["features"])
        self.assertTrue({"road", "main", "water", "building"} <= set(styles))
        for _, line, _ in result["features"]:
            self.assertTrue(all(math.isfinite(value) for value in line))

    @unittest.skipUnless(KARLSRUHE.exists(), "Lokale Karlsruhe-Karte fehlt")
    def test_niefern_detail_shows_named_roads_and_points_of_interest(self):
        result = preview(str(KARLSRUHE), *project(48.91694, 8.78419), 19, 1032, 1835)
        self.assertNotIn("error", result)
        features = result["features"]
        self.assertTrue(any(label and style in ("road", "main") for style, _, label in features))
        self.assertTrue(any(style in ("parking", "transit", "food") for style, _, _ in features))
        self.assertTrue(any(style == "building" for style, _, _ in features))
        deeper = preview(str(KARLSRUHE), *project(48.91694, 8.78419), 21, 1032, 1835)
        self.assertTrue(deeper["features"])
        self.assertNotEqual(deeper["features"], features)

    @unittest.skipUnless(KARLSRUHE.exists(), "Lokale Karlsruhe-Karte fehlt")
    def test_world_tiles_reuse_geometry_without_tile_edge_duplicates(self):
        x, y = project(49.0069, 8.4037)
        path = str(KARLSRUHE)
        direct = preview(path, x, y, 17, 780, 1400, True, True)
        tiled = preview(path, x, y, 17, 780, 1400, True, True, tiled=True)
        self.assertEqual(tiled, direct)
        # Reopening the exact same viewport uses the tile data, even in a new MapFile.
        with patch.object(MapFile, "world_features", side_effect=AssertionError("Tile cache was bypassed")):
            self.assertEqual(preview(path, x, y, 17, 780, 1400, True, True, tiled=True), direct)
        shifted = preview(path, x + 12000, y, 17, 780, 1400, True, True)
        self.assertEqual(preview(path, x + 12000, y, 17, 780, 1400, True, True, tiled=True), shifted)

    @unittest.skipUnless(KARLSRUHE.exists(), "Lokale Karlsruhe-Karte fehlt")
    def test_fractional_zoom_changes_the_visible_geometry(self):
        x, y = project(48.91694, 8.78419)
        normal = preview(str(KARLSRUHE), x, y, 18, 1080, 1920)
        closer = preview(str(KARLSRUHE), x, y, 18.5, 1080, 1920)
        self.assertTrue(normal["features"] and closer["features"])
        self.assertNotEqual(normal["features"], closer["features"])
        self.assertIn("error", preview(str(KARLSRUHE), x, y, float("nan"), 1080, 1920))

    @unittest.skipUnless(KARLSRUHE.exists(), "Lokale Karlsruhe-Karte fehlt")
    def test_fixed_camera_pois_are_read_from_niefern(self):
        x, y = project(48.913, 8.786)
        cameras = camera_nearby(str(KARLSRUHE), x, y, 90000)
        self.assertTrue(cameras)
        for cx, cy in cameras:
            self.assertLessEqual(max(abs(cx - x), abs(cy - y)), 90000)

    @unittest.skipUnless(KARLSRUHE.exists(), "Lokale Karlsruhe-Karte fehlt")
    def test_outside_region_returns_no_features(self):
        result = preview(str(KARLSRUHE), *project(52.52, 13.405), 16, 420, 720)
        self.assertNotIn("error", result)
        self.assertEqual(result["features"], [])


if __name__ == "__main__":
    unittest.main()
