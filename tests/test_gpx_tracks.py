from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "python"))
from gpx_tracks import export_track, load_caches, load_tracks


class GpxTracksTest(unittest.TestCase):
    def test_imports_namespaced_cache_and_plain_waypoint(self):
        with tempfile.TemporaryDirectory() as directory:
            src = Path(directory) / "Caches.gpx"
            src.write_text("""<gpx xmlns="http://www.topografix.com/GPX/1/1" xmlns:gs="urn:groundspeak">
<wpt lat="49" lon="8"><name>GC123</name><extensions><gs:cache>
<gs:name>Waldcache</gs:name><gs:type>Traditional Cache</gs:type>
<gs:long_description>&lt;p&gt;Am Baum&lt;/p&gt;</gs:long_description>
<gs:encoded_hints>Unter dem Stein</gs:encoded_hints>
</gs:cache></extensions></wpt><wpt lat="49.01" lon="8"><name>Parkplatz</name></wpt>
</gpx>""", encoding="utf-8")
            caches = load_caches(str(src))["caches"]
            self.assertEqual([entry["name"] for entry in caches], ["Waldcache", "Parkplatz"])
            self.assertEqual(caches[0]["description"].strip(), "Am Baum")
            self.assertEqual(caches[0]["hint"], "Unter dem Stein")
            self.assertEqual(caches[0]["kind"], "Traditional Cache")

    def test_selects_separate_segments_and_preserves_recorded_fields(self):
        with tempfile.TemporaryDirectory() as directory:
            src = Path(directory) / "Tour.gpx"
            src.write_text("""<gpx xmlns="http://www.topografix.com/GPX/1/1">
<trk><name>Testfahrt</name><type>cycling</type>
<trkseg><trkpt lat="49" lon="8"><ele>121</ele><time>2026-12-01T10:00:00Z</time></trkpt>
<trkpt lat="49.01" lon="8"/></trkseg>
<trkseg><trkpt lat="50" lon="9"/><trkpt lat="50.01" lon="9"/></trkseg>
</trk></gpx>""", encoding="utf-8")
            tracks = load_tracks(str(src))["tracks"]
            self.assertEqual(len(tracks), 2)
            self.assertEqual(tracks[0]["profile"], "bike")
            self.assertLess(tracks[0]["distance"], 2000)
            with patch("gpx_tracks.Path.home", return_value=Path(directory)):
                first = export_track(tracks[0])
                second = export_track(tracks[0])
            self.assertNotEqual(first["path"], second["path"])
            restored = load_tracks(first["path"])["tracks"][0]
            self.assertEqual(restored["gpx_points"][0], {"ele": 121.0, "time": "2026-12-01T10:00:00Z"})
            self.assertAlmostEqual(restored["distance"], tracks[0]["distance"], delta=0.1)

    def test_imports_route_points_using_selected_profile(self):
        with tempfile.TemporaryDirectory() as directory:
            src = Path(directory) / "Wanderung.gpx"
            src.write_text("""<gpx><rte><rtept lat="49" lon="8"/><rtept lat="49.01" lon="8"/></rte></gpx>""",
                           encoding="utf-8")
            self.assertEqual(load_tracks(str(src), "foot")["tracks"][0]["profile"], "foot")
