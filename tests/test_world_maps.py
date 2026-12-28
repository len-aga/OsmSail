from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "python"))
import world_maps


class WorldMapsTest(unittest.TestCase):
    def test_world_tree_and_build_guard(self):
        items = [("europe", None), ("germany", "europe"), ("baden-wuerttemberg", "germany"),
                 ("karlsruhe-regbez", "baden-wuerttemberg")]
        entries = world_maps.regions({"features": [{"properties": {
            "id": key, "name": key, "parent": parent,
            "urls": {"pbf": f"https://download.geofabrik.de/{key}.osm.pbf"}
        }} for key, parent in items]})
        self.assertEqual([x["key"] for x in entries if not x["branch"]], ["karlsruhe-regbez"])
        with tempfile.TemporaryDirectory() as folder, patch.object(world_maps, "map_folder", return_value=Path(folder)), \
                patch.object(world_maps, "catalog", return_value={"entries": entries}), \
                patch.object(world_maps, "ensure_runtime") as runtime:
            self.assertIn("error", world_maps.build("europe"))
            runtime.assert_not_called()

    def test_checklist_per_region_and_failure(self):
        job = dict(key="b", results=[dict(key="a", path="a.pmtiles")], stage="OSM-Daten einlesen")
        def states():
            return [s["state"] for s in world_maps.build_steps(job)]
        self.assertEqual(states(), ["done", "done", "active"] + ["waiting"] * 4)
        job["error"] = "cancelled"
        self.assertEqual(states()[2], "failed")
        job.update(error="", rebuild=True, stage="Offline-POIs indexieren")
        self.assertEqual(states(), ["done", "active"])
        job.update(routing_only=True, stage="Routingindex erstellen")
        self.assertEqual(states(), ["done", "active"])
        job["results"].append(dict(key="b", path="b.pmtiles"))
        self.assertEqual(states(), ["done", "done"])

    def test_optional_routing_and_later_install(self):
        import io
        job = dict(key="sample", stage="Karte erzeugen", include_routing=False)
        steps = world_maps.build_steps(job)
        self.assertEqual(len(steps), 6)
        self.assertEqual(steps[1], {"label": "Karte erzeugen", "state": "active"})
        entries = [{"key": "sample", "url": "https://example.org/sample.osm.pbf"}]
        def download(*args, **kwargs):
            stream = io.BytesIO(b"data")
            stream.headers = {}
            return stream

        def index(args, **kwargs):
            Path(args[3]).touch()

        with tempfile.TemporaryDirectory() as folder, patch.object(world_maps, "map_folder", return_value=Path(folder)), \
                patch.object(world_maps, "catalog", return_value={"entries": entries}), \
                patch.object(world_maps, "ensure_runtime", return_value=Path(folder)), \
                patch.object(world_maps, "urlopen", side_effect=download), \
                patch.object(world_maps.subprocess, "Popen") as process, \
                patch.object(world_maps.subprocess, "run", side_effect=index) as scripts:
            def generate(args, **kwargs):
                Path(args[3].split("=", 1)[1]).touch()
                return process.return_value
            process.side_effect = generate
            process.return_value.__enter__.return_value.wait.return_value = 0
            result = world_maps.build("sample", include_routing=False)
            self.assertIn("path", result)
            self.assertEqual(scripts.call_count, 3)
            path = Path(result["path"])
            for suffix in [".pmtiles", ".addresses.sqlite", ".pois.sqlite"]:
                self.assertTrue(path.with_suffix(suffix).exists())
            self.assertFalse(path.with_suffix(".routing.sqlite").exists())
            self.assertIn("path", world_maps.build("sample", routing_only=True, include_routing=False))
            self.assertTrue(path.with_suffix(".routing.sqlite").exists())
            self.assertEqual(process.call_count, 1)

    def test_worker_persists_queue_progress_and_results(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with patch.object(world_maps, "JOB_DIR", root), \
                    patch.object(world_maps, "JOB_FILE", root / "job.json"):
                world_maps.write_job({"running": True, "keys": ["one", "two"], "results": []})

                def build(key, report):
                    report("Download", 10, 20)
                    status = world_maps.read_job()
                    self.assertEqual(status["key"], key)
                    self.assertEqual(status["received"], 10)
                    self.assertTrue(status["running"])
                    return {"path": key + ".pmtiles"}

                with patch.object(world_maps, "build", side_effect=build):
                    world_maps.run_job()
                status = world_maps.read_job()
                import json
                history = json.loads((root / "map-build-times.json").read_text())
                self.assertEqual(set(history), {"one", "two"})
                self.assertIn("Download", history["one"])
                self.assertFalse(status["running"])
                self.assertEqual([result["key"] for result in status["results"]], ["one", "two"])


if __name__ == "__main__":
    unittest.main()
