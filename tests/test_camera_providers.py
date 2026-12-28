import csv
from datetime import datetime, timedelta, timezone
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "python"))
import navigation_camera_log as camera_log
import navigation_openblitzer as openblitzer
from map_geometry import project


class CameraProvidersTest(unittest.TestCase):
    def test_mobile_reports_expire_and_are_counted_separately(self):
        now = datetime.now(timezone.utc)
        event = {"id": "test", "lat": 49, "lon": 8.4, "type": "mobile_camera",
                 "confirmedAt": (now - timedelta(minutes=5)).isoformat(),
                 "expiresAt": (now + timedelta(minutes=30)).isoformat()}
        expired = dict(event, id="expired", expiresAt=(now - timedelta(minutes=1)).isoformat())
        payload = {"reports": [event, expired, dict(event, id="work", type="roadworks")]}
        with patch.object(openblitzer, "urlopen", return_value=io.BytesIO(json.dumps(payload).encode())):
            result = openblitzer.mobile_on_route([project(49, 8.4), project(49.02, 8.4)])
        self.assertEqual(result["points"], [[*project(49, 8.4), "OpenBlitzer", True, "test"]])
        self.assertEqual(result["count"], 3)
        self.assertEqual(result["mobile"], 2)
        self.assertEqual(result["youngest_minutes"], 5)

    def test_openblitzer_lookup_includes_incidents_and_fixed_catalog(self):
        now = datetime.now(timezone.utc)
        accident = {"id": "accident-1", "lat": 49, "lon": 8.4, "type": "accident",
                    "expiresAt": (now + timedelta(hours=1)).isoformat()}

        with patch.object(openblitzer, "get_json", side_effect=[{"reports": [accident]}, {"version": "test"}]), \
                patch.object(openblitzer, "fixed_cameras", return_value=[(49, 8.4), (50, 9)]):
            result = openblitzer.reports_on_route([project(49, 8.4)])

        self.assertFalse(result["incomplete"])
        self.assertEqual({point[6]["reportKind"] for point in result["points"]}, {"accident", "fixed_camera"})

    def test_roadstr_preserves_report_types_in_combined_route_lookup(self):
        import navigation_roadstr as roadstr

        now = 10000000
        reports = [
            {"id": category, "created_at": now - age,
             "tags": [["t", category], ["lat", "49"], ["lon", "8.4"],
                      ["expiration", str(now + 600)]]}
            for category, age in [("police", 10), ("accident", 20),
                                  ("speed_camera", 50000), ("traffic_jam", 4000)]
        ]
        with patch.object(roadstr, "time", return_value=now), \
                patch.object(roadstr, "_read_relay", return_value=(reports, [], True)) as reader:
            result = roadstr.on_route([project(49, 8.4)], kind=None)
        points = {point[5]: point for point in result["points"]}
        self.assertEqual(set(points), {"police", "accident", "speed_camera"})
        self.assertEqual(points["accident"][6]["label"], "Unfall")
        self.assertTrue(points["accident"][6]["hazard"])
        self.assertFalse(points["speed_camera"][3])
        self.assertIn("accident", reader.call_args.args[3])

    def test_openblitzer_gone_vote_can_remove_report(self):
        import navigation_contributions as contributions

        with patch.object(contributions, "identity", return_value="device"), \
                patch.object(contributions, "post", return_value={"report": None}) as post:
            result = openblitzer.contribute(49, 8.4, "42", gone=True)

        post.assert_called_once_with(openblitzer.BASE + "reports/42/votes",
                                     {"device": "device", "vote": "down"})
        self.assertIn("entfernt", result["status"])

    def test_roadstr_signs_report_and_confirmation(self):
        import navigation_roadstr as roadstr

        secret = (1).to_bytes(32, "big")
        now = 1761552000
        report = roadstr.signed_event(secret, 48.856614, 2.352222, "", now)
        self.assertTrue(roadstr.verified(report, 1315, now))
        self.assertEqual(report["tags"][2:5], [["g", "u09t"], ["g", "u09tv"], ["g", "u09tvw"]])
        self.assertFalse(roadstr.verified(dict(report, content="changed"), 1315, now))
        confirm = roadstr.signed_event(secret, 48.856614, 2.352222, report["id"], now + 60)
        self.assertTrue(roadstr.verified(confirm, 1316, now + 60))
        self.assertEqual(confirm["tags"], [["e", report["id"]], ["status", "still_there"]])
        gone = roadstr.signed_event(secret, 48.856614, 2.352222, report["id"], now + 60, gone=True)
        self.assertTrue(roadstr.verified(gone, 1316, now + 60))
        self.assertEqual(gone["tags"], [["e", report["id"]], ["status", "no_longer_there"]])
        with patch.object(roadstr, "identity", return_value=secret.hex()), \
                patch.object(roadstr, "_publish", return_value=True) as publish:
            result = roadstr.contribute(48.856614, 2.352222, report["id"])
        self.assertEqual(publish.call_count, len(roadstr.RELAYS))
        self.assertIn("angenommen", result["status"])

    def test_openblitzer_confirmation_uses_the_matching_report_id(self):
        with patch("navigation_contributions.identity", return_value="example"), \
                patch("navigation_contributions.post", return_value={"report": {}}) as send:
            result = openblitzer.contribute(49, 8.4, "42")
        self.assertIn("bestätigt", result["status"])
        send.assert_called_once_with("https://api.openblitzer.codext.de/v1/reports/42/votes",
                                     {"device": "example", "vote": "up"})

    def test_existing_reports_match_category_and_distance(self):
        data = {"reports": [{"lat": 49, "lon": 8.4, "type": "accident"},
                            {"lat": 49.02, "lon": 8.4, "type": "roadworks"}]}
        with patch.object(openblitzer, "get_json", return_value=data):
            self.assertTrue(openblitzer.has_report(49, 8.4, "accident"))
            self.assertFalse(openblitzer.has_report(49, 8.4, "roadworks"))
        with patch.object(openblitzer, "get_json", side_effect=[data, {"version": "test"}]), \
                patch.object(openblitzer, "fixed_cameras", return_value=[(49.0002, 8.4)]):
            self.assertTrue(openblitzer.has_report(49, 8.4, "fixed_camera"))

    def test_only_supported_and_missing_destinations_can_send(self):
        import navigation
        import navigation_roadstr as roadstr

        with patch.object(navigation, "read_preferences", return_value={}), \
                patch.object(openblitzer, "has_report", return_value=True), \
                patch.object(roadstr, "on_route", return_value={"points": [], "incomplete": True}), \
                patch.object(openblitzer, "contribute") as posted, \
                patch.object(roadstr, "contribute") as relayed:
            results = navigation.camera_contribute(49, 8.4, [
                {"provider": "OpenBlitzer", "kind": "accident"},
                {"provider": "Roadstr", "kind": "accident"},
                {"provider": "Lufop", "kind": "accident"},
            ])
        self.assertTrue(results[0]["existing"])
        self.assertIn("konnten nicht geprüft werden", results[1]["error"])
        self.assertIn("nicht unterstützt", results[2]["error"])
        posted.assert_not_called()
        relayed.assert_not_called()

    def test_new_categories_are_sent_with_the_provider_type(self):
        import navigation_roadstr as roadstr

        with patch("navigation_contributions.identity", return_value="example"), \
                patch("navigation_contributions.post", return_value={"report": {}}) as send:
            result = openblitzer.contribute(49, 8.4, "", "visibility")
        self.assertIn("gemeldet", result["status"])
        self.assertEqual(send.call_args.args[1]["type"], "visibility")
        event = roadstr.signed_event((1).to_bytes(32, "big"), 49, 8.4, "", 1761552000, "roadworks")
        self.assertIn(["t", "construction"], event["tags"])
        self.assertIn(["expiration", str(1761552000 + 15 * 86400)], event["tags"])

    def test_camera_draft_keeps_original_position_and_only_retries_failed_recipients(self):
        import navigation_camera_drafts as drafts

        with tempfile.TemporaryDirectory() as directory:
            with patch.object(drafts, "SETTINGS", Path(directory) / "settings.json"):
                first = drafts.save({"lat": 49, "lon": 8.4, "observed": 1765035123456},
                                    [{"provider": "OpenBlitzer", "id": "42"}, {"provider": "Roadstr"}])["draft"]
                # Revising recipients cannot overwrite where or when the sighting was captured.
                changed = dict(first, lat=52, lon=13, observed=1765039999999)
                self.assertEqual(drafts.save(changed, first["actions"])["draft"], first)
                calls = []
                def submit(lat, lon, actions):
                    calls.append((lat, lon, actions))
                    return [{"provider": "OpenBlitzer", "status": "bestätigt"},
                            {"provider": "Roadstr", "error": "offline"}]

                sending = drafts.send(first["id"], submit)
                self.assertEqual(calls, [(49, 8.4, first["actions"])])
                self.assertEqual(sending["draft"]["actions"], [{"provider": "Roadstr", "id": ""}])
                self.assertEqual(drafts.list_drafts()["drafts"], [sending["draft"]])
                self.assertTrue(drafts.delete(first["id"])["deleted"])
                self.assertFalse(drafts.list_drafts()["drafts"])
                typed = drafts.save(dict(first, id=""), [
                    {"provider": "OpenBlitzer", "kind": "visibility"}])["draft"]
                self.assertEqual(typed["actions"][0]["kind"], "visibility")

    def test_log_separates_provider_failures_and_manual_tests(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            with patch.object(camera_log, "SETTINGS", home / "settings.json"), \
                    patch.object(camera_log.Path, "home", return_value=home):
                self.assertIsNone(camera_log.record("OpenBlitzer", "Zielführung", "ok",
                                                    {"near_route": 1, "dated_mobile": 1, "fresh_mobile": 1,
                                                     "youngest_minutes": 5, "coordinates": [49, 8]}))
                camera_log.record("OpenBlitzer", "Zielführung", "error", {})
                camera_log.record("OpenBlitzer", "Test", "ok", {"near_route": 2})
                camera_log.record("Lufop", "Test", "ok",
                                  {"received": 42.0, "mobile": 0.0, "dated_mobile": 0.0,
                                   "fresh_mobile": 0.0, "dated_hits": 40.0, "fresh_hits": 2.0,
                                   "youngest_hit_minutes": 5.0, "oldest_mobile_minutes": 1.5})

                rows = camera_log.report()["summary"]
                provider = next(row for row in rows if row["provider"] == "OpenBlitzer")
                self.assertEqual((provider["polls"], provider["errors"], provider["near"]), (2, 1, 1))
                path = Path(camera_log.report(export=True)["path"])
                with path.open(newline="") as file:
                    exported = list(csv.DictReader(file, delimiter=";"))
                freshness = next(row["last_freshness"] for row in rows if row["provider"] == "Lufop")
                self.assertEqual((freshness["received"], freshness["dated_hits"], freshness["fresh_hits"]), (42, 40, 2))
                self.assertIsNone(freshness["oldest_mobile_minutes"])
                self.assertEqual(len(exported), 4)
                self.assertNotIn("coordinates", exported[-1])
                self.assertEqual(exported[-1]["youngest_minutes"], "5")
