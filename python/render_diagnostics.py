"""Opt-in local timings with no locations, map paths or route information."""

import json
import os
from pathlib import Path
from threading import Lock


ROOT = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "osmsail-maplibre"
FLAG = ROOT / "render-diagnostics.enabled"
LOG = ROOT / "render-diagnostics.jsonl"
NUMERIC_FIELDS = ("read_ms", "ready_ms", "paint_ms", "tiles_ms", "projection_ms",
                  "terrain_ms", "geometry_ms", "labels_ms", "canvas_wait_ms", "zoom",
                  "frame_width", "frame_height", "tiles")
FIELDS = ("mode", *NUMERIC_FIELDS, "reused", "on_route")
LOCK = Lock()


def enabled():
    return FLAG.is_file()


def save(serialized):
    if not enabled() or not isinstance(serialized, str) or len(serialized) > 16000:
        return 0
    try:
        samples = json.loads(serialized)
    except ValueError:
        return 0
    if not isinstance(samples, list):
        return 0
    clean = []
    for sample in samples[:30]:
        if not isinstance(sample, dict) or sample.get("mode") not in ("2D", "3D"):
            continue
        row = {field: sample.get(field) for field in FIELDS}
        values = [row[key] for key in NUMERIC_FIELDS]
        if (all(type(value) in (int, float) and -1 <= value <= 30000 and value == int(value)
                for value in values)
                and type(row["reused"]) is bool and type(row["on_route"]) is bool):
            row.update(zip(NUMERIC_FIELDS, map(int, values)))
            row["schema"] = 3
            clean.append(json.dumps(row, separators=(",", ":")))
    if not clean:
        return 0
    with LOCK:
        try:
            previous = LOG.read_text(encoding="utf-8").splitlines() if LOG.is_file() else []
            temp = LOG.with_suffix(".tmp")
            temp.write_text("\n".join((previous + clean)[-160:]) + "\n", encoding="utf-8")
            os.replace(temp, LOG)
            return len(clean)
        except OSError:
            return 0
