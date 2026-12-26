import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "python"))
import opencaching


class OpencachingTest(unittest.TestCase):
    def test_search_uses_map_bounds_and_preserves_cache_details(self):
        data = {"results": {"OC123": {"name": "Waldcache", "location": "48.9|8.7", "type": "Traditional",
                                     "description": "<p>Am Waldrand</p>", "hint2": "Unter dem Stein",
                                     "attribution_note": "Opencaching.de · Autor"}}, "more": False}
        with patch.object(opencaching, "key", return_value="example-test-key"), patch.object(
            opencaching, "urlopen", return_value=io.BytesIO(json.dumps(data).encode())
        ) as request:
            result = opencaching.search([48.8, 8.6, 49.0, 8.8])
        query = parse_qs(urlsplit(request.call_args.args[0].full_url).query)
        self.assertEqual(json.loads(query["search_params"][0])["bbox"], "48.80000|8.60000|49.00000|8.80000")
        self.assertFalse(result["more"])
        entry = result["caches"][0]
        self.assertEqual(entry["description"], "Am Waldrand")
        self.assertEqual(entry["hint"], "Unter dem Stein")
        self.assertEqual(entry["attribution"], "Opencaching.de · Autor")

    def test_radius_uses_map_center_and_fetches_following_pages(self):
        def response(code, more):
            return io.BytesIO(json.dumps({"results": {code: {"location": "48.9|8.7"}},
                                          "more": more}).encode())

        with patch.object(opencaching, "key", return_value="example-test-key"), patch.object(
            opencaching, "urlopen", side_effect=[response("OC123", True), response("OC124", False)]
        ) as request:
            result = opencaching.search([48.8, 8.6, 49.0, 8.8], 2)
        first, second = [parse_qs(urlsplit(call.args[0].full_url).query) for call in request.call_args_list]
        self.assertEqual(first["search_method"], ["services/caches/search/nearest"])
        self.assertEqual(json.loads(first["search_params"][0])["center"], "48.900000|8.700000")
        self.assertEqual(json.loads(first["search_params"][0])["radius"], 2)
        self.assertEqual(json.loads(second["search_params"][0])["offset"], 100)
        self.assertEqual([entry["code"] for entry in result["caches"]], ["OC123", "OC124"])

    def test_offline_entries_are_replaced_and_removed_by_code(self):
        with tempfile.TemporaryDirectory() as root, patch.object(
            opencaching, "OFFLINE_FILE", Path(root) / "offline.json"
        ):
            entry = {"source": "opencaching.de", "code": "OC123", "name": "Original"}
            opencaching.set_offline(entry, True)
            edited = dict(entry, name="Aktuell")
            opencaching.set_offline(edited, True)
            self.assertEqual(opencaching.offline_entries(), [edited])
            opencaching.set_offline(entry, False)
            self.assertEqual(opencaching.offline_entries(), [])

    def test_missing_key_and_large_bounds_do_not_request_network(self):
        bounds = [45, 5, 50, 10]
        with patch.object(opencaching, "key", side_effect=["", "example-test-key"]), patch.object(
            opencaching, "urlopen"
        ) as request:
            self.assertIn("Schlüssel", opencaching.search(bounds)["error"])
            self.assertIn("näher", opencaching.search(bounds)["error"])
            request.assert_not_called()
