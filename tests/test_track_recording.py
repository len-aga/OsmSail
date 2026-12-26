from datetime import datetime
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "python"))
import track_recording as track
from gpx_tracks import GPX


class TrackRecordingTest(unittest.TestCase):
    def test_persists_track_and_preserves_a_pause_as_a_new_gpx_segment(self):
        stamp = datetime(2026, 12, 7).timestamp()
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            with patch.object(track, "ROOT", home / "app"), \
                    patch.object(track, "PENDING", home / "app" / "recording.jsonl"), \
                    patch.object(track, "_session", None), patch.object(track, "_last_seen", 0), \
                    patch("gpx_tracks.Path.home", return_value=home):
                self.assertTrue(track.control("record", "bike", stamp)["active"])
                track.record_fix(49, 8, stamp, 113)
                track.record_fix(49.00001, 8, stamp + 1)
                track.record_fix(49.001, 8, stamp + 4)
                self.assertFalse(track.control("pause")["active"])
                track._session = None
                self.assertEqual(track.status(), {"pending": True, "active": False, "count": 2})
                track.control("record", "bike", stamp + 20)
                track.record_fix(49.002, 8, stamp + 21)
                track.record_fix(49.003, 8, stamp + 25)
                result = track.control("save", filename="Radtour am Rhein.gpx")
                self.assertEqual(Path(result["path"]).name, "Radtour am Rhein.gpx")
                self.assertFalse(track.PENDING.exists())
                root = ET.parse(result["path"])
                segments = root.findall(f".//{{{GPX}}}trkseg")
                self.assertEqual([len(segment) for segment in segments], [2, 2])
                self.assertEqual(segments[0][0].findtext(f"{{{GPX}}}ele"), "113")


    def test_discard_removes_only_the_pending_recording(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            existing = home / "Tour.gpx"
            existing.write_text("bestehend", encoding="utf-8")
            with patch.object(track, "ROOT", home), patch.object(track, "PENDING", home / "recording.jsonl"), \
                    patch.object(track, "_session", None), patch.object(track, "_last_seen", 0):
                track.control("record", "foot", 1234567)
                track.record_fix(49, 8, 1234568)
                self.assertTrue(track.control("discard")["discarded"])
                self.assertFalse(track.PENDING.exists())
                self.assertEqual(existing.read_text(encoding="utf-8"), "bestehend")
