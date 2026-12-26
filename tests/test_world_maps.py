from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "python"))
import world_maps


class WorldMapsTest(unittest.TestCase):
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
