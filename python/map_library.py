"""Installed maps, their OBF timestamps and matching catalogue entries."""

from pathlib import Path

from map_download import download_catalog, download_map, date_status, matches_archive, read_catalog, update_map
from map_storage import map_folder, move_map, set_folder
from obf_map import map_info, map_paths


def list_maps(preferred="", online=False):
    items = []
    folder = map_folder().resolve()
    published = {}
    entries = published.get("entries", [])
    by_filename = {entry["filename"].casefold(): entry for entry in entries}
    for path in map_paths(preferred):
        try:
            info = map_info(path)
        except (OSError, ValueError):
            info = {"date": "", "version": None}
        stem = path.stem.casefold()
        entry = by_filename.get(stem + "_2.obf.zip") or by_filename.get(stem + ".obf.zip")
        if entry and matches_archive(path, entry["filename"]):
            online_date = entry["date"]
            archive = entry["filename"]
        else:
            online_date = archive = ""
        items.append({
            "path": str(path), "filename": path.name, "version": info["version"],
            "date": info["date"], "online_date": online_date, "archive": archive,
            "update_status": date_status(info["date"], online_date),
            "can_update": bool(archive and online_date and (not info["date"] or online_date > info["date"])),
            "can_move": path.parent != folder and not (folder / path.name).exists(),
        })
    for path in sorted(folder.glob("*.pmtiles")):
        if path.is_file() and path.resolve().parent == folder:
            items.append(dict(path=str(path), filename=path.name, version=None, date="", online_date="",
                              archive="", update_status="", can_update=False, can_move=False,
                              format="PMTiles"))
    return {"folder": str(folder), "maps": items, "online_error": published.get("error", "")}


def delete_map(filename, preferred=""):
    """Delete an exact file shown by the library."""
    path = Path(filename)
    try:
        if not (path in map_paths(preferred) or (path.suffix.lower() == ".pmtiles"
                and path.parent.resolve() == map_folder().resolve() and path.is_file())):
            return {"error": "Karte wurde nicht gefunden."}
        if path.suffix.lower() == ".pmtiles":
            path.with_suffix(".addresses.sqlite").unlink(missing_ok=True)
            path.with_suffix(".pois.sqlite").unlink(missing_ok=True)
        path.unlink()
    except OSError:
        return {"error": "Karte konnte nicht gelöscht werden."}
    return {"deleted": str(path)}
