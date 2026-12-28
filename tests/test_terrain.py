from collections import defaultdict
from pathlib import Path
import struct
import sys
import tempfile
import unittest
import zlib
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "python"))
import terrain
from map_geometry import project


class TerrainTest(unittest.TestCase):
    def test_adjacent_shade_tiles_cover_both_sides_of_border(self):
        with patch.object(terrain, "frame", return_value={"shade": [(-4, [0, 0, 128])]}) as sample:
            for x in (17174, 17175):
                png = terrain.shade_png(15, x, 11274)
                pixels = zlib.decompress(png[41:-16])
                self.assertEqual(len(pixels), 128 * 513)
                self.assertEqual(pixels[4], pixels[512])
                self.assertGreater(pixels[4], 0)
            left, right = sample.call_args_list
            self.assertEqual(right.args[0] - left.args[0], terrain.WORLD / 32768)


    def test_3d_buildings_default_off_and_preserve_saved_choice(self):
        with tempfile.TemporaryDirectory() as temp:
            preferences = Path(temp) / "terrain.json"
            preferences.write_text('{"contours": true, "hillshade": false, "angle": 45}')
            with patch.object(terrain, "PREFERENCES", preferences):
                self.assertFalse(terrain.settings()["buildings"])
                self.assertEqual(terrain.save(True, False, 45, True), {"ok": True})
                self.assertEqual(terrain.save(False, True, 60), {"ok": True})
                self.assertEqual(terrain.settings(), {"contours": False, "hillshade": True,
                                                     "angle": 60, "buildings": True})

    def test_region_catalog_and_download_reuse_existing_tiles(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(terrain, "map_folder", return_value=Path(temp)):
            path = terrain.tile_path(52, 13)
            path.parent.mkdir()
            with path.open("wb") as stream:
                stream.truncate(min(terrain.SIZES))
            catalog = {entry["name"]: entry for entry in terrain.region_catalog()}
            from terrain_regions import REGIONS
            self.assertTrue(set(REGIONS).issubset(catalog))
            self.assertEqual(catalog["Berlin"]["present"], catalog["Berlin"]["total"])
            self.assertGreater(catalog["Brandenburg"]["present"], 0)
            with patch.object(terrain, "urlopen") as request:
                self.assertEqual(terrain.download_region("Berlin"), {"count": 1})
                request.assert_not_called()

    def test_interpolates_contour_on_both_edges(self):
        points = ((0, 0), (1, 0), (1, 1), (0, 1))
        lines = defaultdict(list)
        terrain.contours_at(points, (5, 15, 15, 5), 10, lines)
        self.assertEqual(lines, {10: [0.5, 0, 0.5, 1]})

    def test_relief_preserves_signed_elevations_and_uses_reference_for_missing_samples(self):
        grid = terrain.relief_grid([[-10, 342], [None, 450]], 0, 0, 1, 1)
        self.assertEqual(grid["heights"], [-10, 342, 450, 450])
        self.assertEqual(grid["base"], 450)

    def test_offline_layers_can_be_enabled_separately(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(terrain, "map_folder", return_value=Path(temp)):
            path = terrain.tile_path(48, 8)
            path.parent.mkdir()
            # Elevation rises by twelve meters per sample towards the east.
            path.write_bytes(struct.pack(">1201h", *(12 * i for i in range(1201))) * 1201)
            x, y = project(48.5, 8.5)
            params = x, y, 15, 480, 720
            contours = terrain.frame(*params, True, False)
            shaded = terrain.frame(*params, False, True)
            self.assertTrue(contours["contours"])
            self.assertFalse(contours["shade"])
            self.assertTrue(shaded["shade"])
            self.assertFalse(shaded["contours"])
            self.assertEqual(terrain.frame(*params, False, False), {})
            grid = terrain.frame(*params, False, False, True)["relief"]
            self.assertGreater(max(grid["heights"]), min(grid["heights"]))
            self.assertLessEqual(max(grid["rows"], grid["columns"]), 130)
            self.assertEqual(terrain.frame(*project(50, 9), 15, 480, 720, True, True), {})
