"""Installed PMTiles maps and their local indexes."""

from pathlib import Path
from contextlib import closing
from datetime import datetime
import json
import sqlite3

from map_storage import map_folder, set_folder


def needs_routing_update(path):
    if not path.is_file() or path.is_symlink():
        return False
    try:
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            return db.execute("PRAGMA user_version").fetchone()[0] < 2
    except sqlite3.Error:
        return True


def list_maps(preferred="", online=False):
    items = []
    folder = map_folder().resolve()
    for path in sorted(folder.glob("*.pmtiles")):
        if path.is_file() and path.resolve().parent == folder:
            pois = path.with_suffix(".pois.sqlite")
            router = path.with_suffix(".routing.sqlite")
            addresses = path.with_suffix(".addresses.sqlite")
            try:
                info = pois.stat() if pois.is_file() else None
                size = sum(f.stat().st_size for f in (path, addresses, pois, router) if f.is_file())
                modified = datetime.fromtimestamp(path.stat().st_mtime).date().isoformat()
            except OSError:
                continue
            title = path.stem.replace("_", " ").replace("-", " ").title()
            if path.stem == "baden-wuerttemberg":
                title = "Baden-Württemberg"
            items.append(dict(path=str(path), filename=path.name, region=path.stem, title=title,
                              bytes=size, routing=router.is_file(), routing_update=needs_routing_update(router),
                              poi_date=datetime.fromtimestamp(info.st_mtime).date().isoformat() if info else "",
                              date=modified, online_date="",
                              archive="", update_status="", can_update=False, can_move=False,
                              format="PMTiles"))
    return {"folder": str(folder), "maps": items, "online_error": ""}


def delete_map(filename, preferred=""):
    """Delete an exact file shown by the library."""
    path = Path(filename)
    try:
        if path.suffix != ".pmtiles" or path.parent.resolve() != map_folder().resolve() or not path.is_file():
            return {"error": "Karte wurde nicht gefunden."}
        if path.suffix.lower() == ".pmtiles":
            path.with_suffix(".addresses.sqlite").unlink(missing_ok=True)
            path.with_suffix(".pois.sqlite").unlink(missing_ok=True)
            path.with_suffix(".routing.sqlite").unlink(missing_ok=True)
        path.unlink()
    except OSError:
        return {"error": "Karte konnte nicht gelöscht werden."}
    return {"deleted": str(path)}


def poi_selection(region):
    """Use the last successful selection for this region, including legacy builds."""
    from world_maps import read_job
    if not region or Path(region).name != region:
        return None
    path = (map_folder() / (region + ".pois.sqlite")).resolve()
    if path.parent != map_folder().resolve() or not path.is_file():
        return None
    try:
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='poi_selection'").fetchone():
                return json.loads(db.execute("SELECT excluded FROM poi_selection").fetchone()[0])
            job = read_job()
            if any(row.get("key") == region and row.get("path") for row in job.get("results", [])):
                return job.get("excluded", [])
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='poi_types'").fetchone():
                from poi_catalog import GROUPS
                kinds = set(db.execute("SELECT category, kind FROM poi_types"))
                present = {group for group, _ in kinds}
                missing = [g for g in GROUPS if g not in present]
                for kind in ("tree", "fire_hydrant"):
                    if ("other_poi", kind) not in kinds:
                        missing.append("other_poi:" + kind)
                return missing
            # Earlier indexers stored all types.
            return []
    except (OSError, sqlite3.Error, ValueError, TypeError):
        return None
