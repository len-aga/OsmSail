from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "python"))
from maplibre_preview import live_style


class MapLibrePreviewTest(unittest.TestCase):
    def test_marker_and_leading_segment_move_together_without_redrawing_route(self):
        style = live_style(48.9)
        layers = {layer["id"]: layer for layer in style["layers"]}
        leading = layers["route-leading-segment"]
        self.assertEqual(leading["source"], layers["gps"]["source"])
        self.assertNotEqual(leading["source"], layers["active-route"]["source"])
        self.assertEqual(leading["paint"], layers["active-route"]["paint"])
        self.assertIn(leading["source"], style["sources"])

    def test_contours_update_independently_of_pois(self):
        style = live_style(48.9)
        layers = {layer["id"]: layer for layer in style["layers"]}
        source = layers["terrain-contours"]["source"]
        self.assertNotEqual(source, layers["poi"]["source"])
        self.assertEqual(style["sources"][source]["type"], "geojson")

    def test_live_style_uses_geojson_for_the_offline_map(self):
        style = live_style(48.9)
        self.assertEqual(style["sources"]["overlays"]["type"], "geojson")
        self.assertEqual({layer["id"] for layer in style["layers"] if "fill-pattern" in layer.get("paint", {})},
                         {"forest-pattern", "fields-pattern"})

    def test_regional_style_includes_readable_shortbread_layers(self):
        path = Path("/maps/regional.pmtiles")
        with patch("pmtiles_map.map_folder", return_value=path.parent), \
                patch("pmtiles_map.Archive") as archive, patch("pmtiles_map.server"), \
                patch("pmtiles_map.archives", {}):
            archive.return_value.minimum = 0
            archive.return_value.maximum = 14
            archive.return_value.bounds = [7, 47, 11, 50]
            layers = {layer["id"]: layer for layer in live_style(48.9, str(path))["layers"]}

        order = list(layers)
        for label in ("regional-street_labels", "regional-road-shields-motorway", "regional-road-shields-rural"):
            for line in ("active-route", "route-leading-segment"):
                self.assertLess(order.index(line), order.index(label))
            self.assertLess(order.index(label), order.index("gps"))
        for kind, prefixes in (("motorway", ["A"]), ("rural", ["B", "L"])):
            shield = layers["regional-road-shields-" + kind]
            self.assertEqual(shield["filter"][2], prefixes)
            self.assertGreaterEqual(shield["layout"]["symbol-spacing"], 1000)
        buildings = layers["buildings-3d"]
        self.assertAlmostEqual(layers["regional-maki"]["layout"]["icon-size"] * 48,
                               layers["poi-signs"]["layout"]["icon-size"] * 46, delta=2)
        self.assertEqual(buildings["source"], "regional")
        self.assertEqual(buildings["source-layer"], "buildings")
        self.assertEqual(buildings["paint"]["fill-extrusion-height"], 9)
        self.assertEqual(buildings["layout"]["visibility"], "none")
        self.assertEqual(layers["regional-buildings"]["type"], "fill")
        self.assertEqual(layers["regional-forest-pattern"]["paint"]["fill-pattern"], "forest-pattern")
        self.assertEqual(layers["regional-fields-pattern"]["paint"]["fill-pattern"], "fields-pattern")
        self.assertGreater(layers["regional-road-0"]["paint"]["line-width"][-1],
                           layers["regional-road-3"]["paint"]["line-width"][-1])
        self.assertEqual(layers["regional-street_labels"]["layout"]["text-size"], 32)
        self.assertEqual(layers["regional-addresses"]["layout"]["text-size"], 28)
        self.assertEqual(layers["regional-pois"]["minzoom"], 14)
        self.assertEqual(layers["regional-pois"]["layout"]["icon-anchor"], "bottom")
        self.assertIn("poi-fuel-aral", layers["regional-fuel"]["layout"]["icon-image"])
        self.assertEqual(layers["regional-parking"]["layout"]["icon-image"], "poi-parking-unknown")
        self.assertEqual(layers["regional-addresses"]["layout"]["text-font"], ["Noto Sans Bold"])

    def test_regional_poi_can_be_picked_at_pin_head(self):
        from pmtiles_map import pick_poi, project_poi
        from types import SimpleNamespace

        path = "/maps/regional.pmtiles"
        archive = SimpleNamespace(path=path, maximum=14)
        x, y = project_poi(48.9, 8.7, 1 << 14)
        with patch("pmtiles_map.archives", {"region": archive}), \
                patch("pmtiles_map.poi_points", return_value=[
                    (x, y, {"amenity": "cafe", "name": "Test Café"})]):
            hit = pick_poi(path, 16, 48.9003, 8.7, 48.9, 8.7, [])
        self.assertEqual(hit["category"], "cafe")
        self.assertEqual(hit["name"], "Test Café")

    def test_regional_poi_catalog_classifies_osm_tags(self):
        from regional_pois import classify

        self.assertEqual(classify({"amenity": "cafe"}), ("food", "cafe", "cafe"))
        self.assertEqual(classify({"highway": "bus_stop"}), ("transit", "bus_stop", "bus"))
        self.assertEqual(classify({"amenity": "parking"}), ("parking", "parking", "parking"))
        self.assertEqual(classify({"craft": "shoemaker"}), ("other_poi", "shoemaker", "marker"))
        self.assertIsNone(classify({"highway": "residential"}))

    def test_poi_icons_and_pins_do_not_hide_other_symbols(self):
        layers = {layer["id"]: layer for layer in live_style(48.9)["layers"]}
        for name in ("poi-signs", "dkv-badges", "fixed-camera-symbol",
                     "blitzer-de-pins", "geocache-pins"):
            with self.subTest(layer=name):
                self.assertTrue(layers[name]["layout"]["icon-allow-overlap"])
                self.assertTrue(layers[name]["layout"]["icon-ignore-placement"])

    def test_traffic_band_is_wider_than_route_and_under_street_names(self):
        style = live_style(48.9)
        layers = {layer["id"]: layer for layer in style["layers"]}
        order = list(layers)
        route = layers["active-route"]["paint"]
        traffic = layers["incident-lines"]["paint"]
        self.assertNotIn("line-offset", route)
        self.assertNotIn("line-offset", traffic)
        self.assertGreater(traffic["line-width"][-1], route["line-width"][-1])
        self.assertLess(order.index("incident-outline"), order.index("incident-lines"))
        self.assertLess(order.index("incident-lines"), order.index("active-route"))
        self.assertLess(order.index("active-route"), order.index("street-names"))

    def test_hidden_pois_filter_symbols_without_changing_original_rows(self):
        from maplibre_preview import visible_poi_rows

        rows = [["fuel", [0.2, 0.3], "Esso", {"dkv": True}],
                ["fuel", [0.3, 0.4], "DKV", {"dkv": True, "dkv_only": True}],
                ["parking", [0.2, 0.3], "Parkplatz"],
                ["place", [0.2, 0.3], "Ort"]]
        filtered = visible_poi_rows(rows, {"dkv", "parking"})
        self.assertEqual([row[2] for row in filtered], ["Esso", "Ort"])
        self.assertFalse(filtered[0][3]["dkv"])
        self.assertTrue(rows[0][3]["dkv"])

    def test_parking_types_can_be_hidden_independently(self):
        from map_geometry import parking_details
        from maplibre_preview import visible_poi_rows

        surface = parking_details({"parking": "surface", "fee": "no"})
        garage = parking_details({"parking": "multi-storey", "access": "customers"})
        underground = parking_details({"parking": "underground", "parking:fee": "yes"})
        rows = [["parking", [0.2, 0.3], "Platz", surface],
                ["parking", [0.3, 0.4], "Parkhaus", garage],
                ["parking", [0.4, 0.5], "Tiefgarage", underground]]
        self.assertEqual([row[2] for row in visible_poi_rows(rows, {"parking_garage"})],
                         ["Platz", "Tiefgarage"])
        self.assertEqual(visible_poi_rows(rows, {"parking"}), [])
        self.assertEqual(surface["fee"], "no")
        self.assertEqual(garage["access"], "customers")
        self.assertEqual(underground["fee"], "yes")

    def test_address_on_building_has_a_separate_label_point(self):
        from maplibre_preview import to_features

        rows = [("building", [0.2, 0.2, 0.4, 0.2, 0.4, 0.4], "12a", 8)]
        features = to_features(rows, 1_000_000_000, 700_000_000, 19, 600, 600,
                               building_numbers=True)
        self.assertEqual(features[0]["geometry"]["type"], "Polygon")
        self.assertEqual(features[1]["geometry"]["type"], "Point")
        self.assertEqual(features[1]["properties"], {"kind": "number", "name": "12a"})
