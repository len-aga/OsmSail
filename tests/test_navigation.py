import io
import json
from pathlib import Path
import sys
import unittest
from urllib.error import HTTPError
from urllib.request import urlopen
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "python"))
import navigation
import navigation_traffic
import poi_search


class NavigationTest(unittest.TestCase):
    def test_maplibre_traffic_source_serves_requested_xyz_vector_tile(self):
        payload = b"vector tile"
        with patch.object(navigation_traffic, "_flow_server", None), \
                patch.object(navigation_traffic, "traffic_key", return_value="provider-key"), \
                patch.object(navigation_traffic, "maplibre_flow_tile", return_value=(payload, False)) as tile:
            source = navigation_traffic.traffic_tile_source()["source"]
            server = navigation_traffic._flow_server
            try:
                template = source["tiles"][0]
                self.assertEqual(source["type"], "vector")
                self.assertEqual(source["maxzoom"], 17)
                self.assertNotIn("provider-key", template)
                with urlopen(template.format(z=15, x=17145, y=11263), timeout=2) as response:
                    self.assertEqual(response.headers["Content-Type"], "application/vnd.mapbox-vector-tile")
                    self.assertEqual(response.read(), payload)
                tile.assert_called_once_with("provider-key", 15, 17145, 11263)
                for coords in ({"z": 15, "x": 32768, "y": 11263}, {"z": 18, "x": 1, "y": 2}):
                    with self.assertRaises(HTTPError) as error:
                        urlopen(template.format(**coords), timeout=2)
                    self.assertEqual(error.exception.code, 404)
                    error.exception.close()
                tile.assert_called_once()
            finally:
                server.shutdown()
                server.server_close()

    def test_maplibre_reuses_a_recent_tile_during_disconnect(self):
        with patch.object(navigation_traffic, "_maplibre_tiles", navigation_traffic.OrderedDict()), \
                patch.object(navigation_traffic, "_fetch_vector_flow_tile",
                             side_effect=[b"tile", TimeoutError(), TimeoutError()]) as fetch, \
                patch.object(navigation_traffic, "log_flow_error"), \
                patch.object(navigation_traffic, "monotonic", side_effect=[0, 60, 121, 121, 301, 301]):
            self.assertEqual(navigation_traffic.maplibre_flow_tile("key", 17, 1, 2), (b"tile", False))
            self.assertEqual(navigation_traffic.maplibre_flow_tile("key", 17, 1, 2), (b"tile", False))
            fetch.assert_called_once()
            self.assertEqual(navigation_traffic.maplibre_flow_tile("key", 17, 1, 2), (b"tile", True))
            with self.assertRaises(TimeoutError):
                navigation_traffic.maplibre_flow_tile("key", 17, 1, 2)

    def test_flow_tile_retries_a_timeout_without_retrying_rate_limits(self):
        png = b"\x89PNG\r\n\x1a\n"
        with patch.object(navigation_traffic, "urlopen", side_effect=[TimeoutError(), io.BytesIO(png)]) as request:
            self.assertTrue(navigation_traffic._flow_tile("retry-test", 15, 1, 2, 8, 1).startswith("data:"))
        self.assertEqual(request.call_count, 2)
        rate_limit = HTTPError("", 429, "", {}, None)
        with patch.object(navigation_traffic, "urlopen", side_effect=rate_limit) as request:
            with self.assertRaises(HTTPError):
                navigation_traffic._flow_tile("rate-test", 15, 1, 2, 8, 1)
        request.assert_called_once()

    def test_planner_skips_online_when_no_default_route_exists(self):
        offline = {"path": [(1, 2), (3, 4)], "source": "offline", "road_sections": []}
        with patch("offline_routing.internet_route_available", return_value=False), \
                patch("offline_routing.plan", return_value=offline), \
                patch.object(navigation, "plan") as online:
            result = navigation.plan_checked(49, 8.4, 49.4, 8.7)
        online.assert_not_called()
        self.assertEqual(result["source"], "offline")
        self.assertNotIn("road_sections", result)

    def test_offline_selection_never_calls_an_online_router(self):
        offline = {"path": [(1, 2), (3, 4)], "source": "offline", "road_sections": []}
        with patch("offline_routing.internet_route_available") as connection, \
                patch("offline_routing.plan", return_value=offline), \
                patch.object(navigation, "plan") as online:
            result = navigation.plan_checked(49, 8.4, 49.4, 8.7, provider="offline")
        connection.assert_not_called()
        online.assert_not_called()
        self.assertEqual(result["source"], "offline")

    def test_valhalla_uses_profile_and_keeps_intermediate_stops(self):
        a, b, c = [8.4, 49.0], [8.42, 49.02], [8.45, 49.05]
        legs = [{"steps": [
            {"maneuver": {"type": "depart"}, "geometry": {"coordinates": [start, end]}},
            {"maneuver": {"type": "arrive"}, "geometry": {"coordinates": [end]}}
        ]} for start, end in [(a, b), (b, c)]]
        payload = {"routes": [{"legs": legs, "distance": 6000, "duration": 1200}]}
        with patch("offline_routing.internet_route_available", return_value=True), \
                patch("offline_routing.plan", return_value={"error": "Keine Offline-Route"}), \
                patch.object(navigation, "request_json", return_value=payload) as request:
            result = navigation.plan_checked(49, 8.4, 49.05, 8.45, "bike",
                                             intermediate=[{"lat": 49.02, "lon": 8.42}],
                                             provider="valhalla")
        url = urlsplit(request.call_args.args[0])
        self.assertEqual(url.netloc, "valhalla1.openstreetmap.de")
        options = json.loads(parse_qs(url.query)["json"][0])
        self.assertEqual(options["costing"], "bicycle")
        self.assertEqual(options["locations"][1], {"lat": 49.02, "lon": 8.42, "type": "break"})
        self.assertEqual(result["provider"], "valhalla")
        self.assertEqual(len(result["via_offsets"]), 1)
        self.assertEqual(result["steps"][0]["action"], "via")

    def test_online_route_remains_selected_and_offline_bypass_is_offered(self):
        from obf_map import project

        a, b, c = (project(49 + offset, 8.4) for offset in (0, 0.003, 0.006))
        online = {"path": [a, b, c], "offsets": [0, 350, 700], "steps": [
            {"action": "off ramp", "index": 0, "previous_ref": "A5"},
            {"action": "fork", "index": 2, "ref": "A5"},
        ]}
        offline = {"path": [a, b, c], "road_sections": [(0, 2, "motorway", "A5")],
                   "source": "offline"}
        with patch("offline_routing.internet_route_available", return_value=True), \
                patch("offline_routing.plan", return_value=offline), \
                patch.object(navigation, "plan", return_value=online):
            result = navigation.plan_checked(49, 8.4, 49.006, 8.4)
        self.assertEqual(result["source"], "online")
        self.assertEqual(result["routing_reference"], "A5")
        self.assertEqual(result["offline_alternative"]["source"], "offline")

    def test_poi_matching_accepts_misspelled_names_and_categories(self):
        self.assertEqual(poi_search.relevance("kauflnad", "kaufland", ("kaufland",)), 3)
        self.assertEqual(poi_search.relevance("aldi", "aldi", ("aldi",)), 0)
        self.assertIsNone(poi_search.relevance("weber elektro", "weber", ("weber",)))
        self.assertEqual(poi_search.category_for("tankstelen")[0], "Tankstelle")

    def test_poi_category_uses_photon_nearby_search(self):
        poi_search.online.cache_clear()
        with patch.object(poi_search, "request_json", return_value={"features": []}) as request:
            self.assertEqual(poi_search.search("Tankstellen", True, 49, 8.4), {"results": []})
        url = request.call_args.args[0]
        self.assertIn("/reverse?", url)
        self.assertIn("osm_tag=amenity%3Afuel", url)

    def test_tankstellen_match_logo_and_dkv_by_osm_station(self):
        poi_search.online.cache_clear()
        poi_search.online_fuel_tags.cache_clear()
        stations = {"features": [
            {"geometry": {"coordinates": [8.4, 49.0]}, "properties": {
                "osm_key": "amenity", "osm_value": "fuel", "osm_type": "W", "osm_id": 45, "name": "Esso"}},
            {"geometry": {"coordinates": [8.41, 49.0]}, "properties": {
                "osm_key": "amenity", "osm_value": "fuel", "osm_type": "W", "osm_id": 46, "name": "Esso"}},
        ]}
        attributes = {"elements": [
            {"type": "way", "id": 45, "tags": {"amenity": "fuel", "payment:dkv": "yes"}},
        ]}
        with patch.object(poi_search, "request_json", return_value=stations), patch.object(
            poi_search, "urlopen", return_value=io.BytesIO(json.dumps(attributes).encode())
        ) as request:
            result = poi_search.search("Tankstellen", True, 49, 8.4)["results"]
        self.assertEqual([entry["fuel_logo"] for entry in result], ["esso", "esso"])
        self.assertEqual([entry["dkv"] for entry in result], [True, False])
        query = parse_qs(urlsplit(request.call_args.args[0].full_url).query)["data"][0]
        self.assertIn("way(id:45,46)[amenity=fuel]", query)
        self.assertEqual(poi_search.subtype_id((2079 << 1) | 1), 2079)

    def test_address_fields_make_structured_request(self):
        mocked = {"features": [{"geometry": {"coordinates": [8.4, 49.0]}, "properties": {
            "street": "Kaiserstraße", "housenumber": "90", "postcode": "76133", "city": "Karlsruhe"}}]}
        with patch.object(navigation, "request_json", return_value=mocked) as request:
            result = navigation.search("76133", "Kaiserstraße", "90")
            self.assertIn("postcode=76133", request.call_args.args[0])
            self.assertIn("housenumber=90", request.call_args.args[0])
        self.assertTrue(result["results"][0]["exact"])

    def test_route_attaches_maneuvers_to_geometry(self):
        a, b, c = [8.4, 49.0], [8.401, 49.0], [8.401, 49.001]
        steps = [
            {"maneuver": {"type": "depart"}, "geometry": {"coordinates": [a, b]}},
            {"maneuver": {"type": "turn", "modifier": "left"}, "name": "Kaiserstraße",
             "geometry": {"coordinates": [b, c]}},
            {"maneuver": {"type": "arrive"}, "geometry": {"coordinates": [c]}}
        ]
        data = {"routes": [{"distance": 185.0, "duration": 30.0, "legs": [{"steps": steps}]}]}
        with patch.object(navigation, "request_json", return_value=data):
            route = navigation.plan(49, 8.4, 49.001, 8.401)
        self.assertEqual(len(route["path"]), 3)
        self.assertEqual([step["index"] for step in route["steps"]], [1, 2])
        self.assertEqual(route["steps"][0]["text"], "Links abbiegen auf Kaiserstraße")
        self.assertTrue(route["steps"][-1]["arrival"])
        self.assertGreater(route["offsets"][2], route["offsets"][1])

    def test_multi_point_route_only_finishes_at_the_last_point(self):
        points = [[8.4, 49], [8.405, 49.005], [8.41, 49.01]]
        legs = []
        for start, end in zip(points, points[1:]):
            legs.append({"steps": [
                {"maneuver": {"type": "depart"}, "geometry": {"coordinates": [start, end]}},
                {"maneuver": {"type": "arrive"}, "geometry": {"coordinates": [end]}},
            ]})
        raw = {"routes": [{"distance": 1400, "duration": 120, "legs": legs}]}
        with patch.object(navigation, "request_json", return_value=raw) as request:
            route = navigation.plan(49, 8.4, 49.01, 8.41, "bike",
                                    intermediate=[{"lat": 49.005, "lon": 8.405}])
        self.assertIn("8.405000,49.005000", request.call_args.args[0])
        self.assertEqual([step["arrival"] for step in route["steps"]], [False, True])
        self.assertEqual(route["via_offsets"], [route["offsets"][1]])

    def test_motorway_recalculation_sets_direction_only_for_the_start(self):
        with patch.object(navigation, "request_json", return_value={"routes": []}) as request:
            navigation.plan(49, 8.4, 49.1, 8.5, "car", 25, 30)
        query = parse_qs(urlsplit(request.call_args.args[0]).query)
        self.assertEqual(query["bearings"], ["25,35;"])
        self.assertEqual(query["radiuses"], ["30;"])

    def test_lane_hints_are_from_maneuver_intersection(self):
        step = {"intersections": [
            {"lanes": [{"indications": ["left", "straight"], "valid": True},
                       {"indications": ["right"], "valid": False}]},
            {"lanes": [{"indications": ["right"], "valid": True}]},
        ]}
        self.assertEqual(navigation.maneuver_lanes(step), [
            {"directions": ["left", "straight"], "valid": True},
            {"directions": ["right"], "valid": False},
        ])
        self.assertEqual(navigation.maneuver_lanes({}), [])

    def test_flow_line_width_compensates_for_tile_scaling(self):
        from navigation_traffic import flow_tiles, WORLD

        for zoom, expected in ((16, 16), (17.5, 11), (19, 8)):
            with self.subTest(zoom=zoom), \
                    patch("navigation_traffic.traffic_key", return_value="test"), \
                    patch("navigation_traffic._flow_tile", return_value="data:image/png;base64,test") as tile:
                result = flow_tiles(WORLD / 2, WORLD / 2, zoom, 250, 400)
                self.assertNotIn("error", result)
                self.assertTrue(tile.call_args_list)
                self.assertEqual({call.args[4] for call in tile.call_args_list}, {expected})

    def test_live_traffic_offers_a_comparable_alternative(self):
        from navigation_traffic import check
        from obf_map import project

        reference = {"summary": {"travelTimeInSeconds": 720, "trafficDelayInSeconds": 140},
                     "legs": [{"points": [{"latitude": 49, "longitude": 8.4},
                                          {"latitude": 49.003, "longitude": 8.4},
                                          {"latitude": 49.009, "longitude": 8.4}]}],
                     "sections": [{"sectionType": "TRAFFIC", "simpleCategory": "JAM",
                                   "startPointIndex": 1, "endPointIndex": 2,
                                   "tec": {"causes": [{"mainCauseCode": 1}]}},
                                  {"sectionType": "TRAFFIC", "simpleCategory": "ROAD_WORK",
                                   "startPointIndex": 0, "endPointIndex": 1},
                                  {"sectionType": "TRAFFIC", "simpleCategory": "JAM",
                                   "startPointIndex": 0, "endPointIndex": 8}]}
        alternative = {"summary": {"travelTimeInSeconds": 480, "lengthInMeters": 1500},
                       "legs": [{"points": [{"latitude": 49, "longitude": 8.4},
                                            {"latitude": 49.005, "longitude": 8.402},
                                            {"latitude": 49.01, "longitude": 8.4}]}],
                       "guidance": {"instructions": [{"routeOffsetInMeters": 700, "maneuver": "TURN_LEFT",
                                                      "message": "Links abbiegen."}]}}
        points = [project(49.003, 8.4), project(49.009, 8.4)]
        with patch("navigation_traffic.traffic_key", return_value="test"), \
                patch("navigation_traffic.request_route", return_value={"routes": [reference, alternative]}) as route:
            result = check(49, 8.4, 49.01, 8.4, points)
        self.assertEqual([entry["kind"] for entry in result["sections"]], ["Baustelle", "Unfall"])
        self.assertEqual(result["sections"][0]["distance"], 0)
        self.assertGreater(result["sections"][1]["distance"], 300)
        self.assertEqual(result["sections"][1]["path"], points)
        self.assertEqual(result["duration"], 720)
        self.assertEqual(result["delay"], 140)
        self.assertEqual(result["savings"], 240)
        self.assertEqual(result["offer"]["steps"][0]["direction"], "left")
        self.assertEqual(len(route.call_args.args[2]), 4)
        self.assertEqual(result["offer"]["duration"], 480)

    def test_voice_prefers_installed_lama_ole_model(self):
        from navigation_voice import speak

        models = "(<{'de_piper_thorsten_medium': <['de']>, 'de_piper_lama_ole_155': <['de']>}>,)"
        with patch("navigation_voice.task", None), patch("navigation_voice.property_value",
                side_effect=[models, "(<-1>,)"]), patch("navigation_voice.call", return_value="(7,)") as call:
            self.assertEqual(speak("In 100 Metern links."), "playing")
            self.assertEqual(call.call_args.args[-1], "de_piper_lama_ole_155")

    def test_navigation_uses_selected_voice(self):
        from navigation_voice import speak

        models = "(<{'de_piper_thorsten_medium': <['de']>, 'de_piper_lama_ole_155': <['de']>}>,)"
        with patch("navigation_voice.task", None), patch("navigation_voice.property_value",
                side_effect=[models, "(<-1>,)"]), patch("navigation_voice.call", return_value="(7,)") as call:
            self.assertEqual(speak("In 100 Metern links.", "de_piper_thorsten_medium"), "playing")
            self.assertEqual(call.call_args.args[-1], "de_piper_thorsten_medium")

    def test_voice_does_not_replace_another_apps_task(self):
        from navigation_voice import speak

        with patch("navigation_voice.task", None), patch("navigation_voice.property_value",
                side_effect=["(<{'de_piper_thorsten_medium': <['de']>}>,)", "(<7>,)"]):
            self.assertEqual(speak("In 100 Metern links."), "busy")

    def test_lufop_checks_germany_and_keeps_recent_mobile_entries(self):
        from datetime import datetime, timedelta
        from navigation_lufop import cameras, check_key

        with patch("navigation_lufop.fetch", return_value={"pays": [{"code": "DE", "accessible": False}],
                                                          "usage": {"calls_remaining_today": 197}}) as get:
            self.assertEqual(check_key("test"), {"allowed": False, "remaining": 197})
            get.assert_called_once_with("test", format="meta")
        current = datetime.now().isoformat()
        old = (datetime.now() - timedelta(days=1)).isoformat()
        reports = [
            {"name": "Radar mobile", "lat": "49", "lng": "8.4", "update": current},
            {"name": "Radar mobile", "lat": "49.01", "lng": "8.4", "update": old},
            {"name": "Radar fixe", "lat": "49.02", "lng": "8.4", "update": old},
            {"name": "Mobile hotspot", "lat": "49.03", "lng": "8.4", "update": current},
        ]
        with patch("navigation_lufop.fetch", return_value=reports):
            result = cameras("test", 49.0, 8.4)
        self.assertEqual((result["count"], result["mobile"], result["recent"]), (4, 2, 1))
        self.assertEqual([point[3] for point in result["points"]], [True, False])
        self.assertEqual((result["dated_hits"], result["fresh_hits"]), (4, 2))
        self.assertEqual((result["dated_mobile"], result["fresh_mobile"]), (2, 1))
        self.assertGreaterEqual(result["oldest_mobile_minutes"], 1440)
