"""Location and safe moves for installed offline maps."""

import errno
import json
import os
from pathlib import Path
import shutil
import tempfile


SETTINGS = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "osmsail-maplibre" / "map-folder.json"

VIEW_SETTINGS = SETTINGS.with_name("map-view.json")


def map_view():
    try:
        data = json.loads(VIEW_SETTINGS.read_text(encoding="utf-8"))
        path = data.get("map", "")
        if not isinstance(path, str) or not valid_map_path(path):
            path = ""
        return {"map": path, "details": data.get("details") is True}
    except (OSError, ValueError, TypeError, AttributeError):
        return {"map": "", "details": False}


def valid_map_path(path):
    candidate = Path(path)
    return candidate.is_absolute() and candidate.suffix.lower() in (".obf", ".pmtiles") and candidate.is_file()


def save_map_view(path, details):
    try:
        if path and not valid_map_path(path):
            raise ValueError("Die gewählte Karte ist nicht verfügbar.")
        write_setting(VIEW_SETTINGS, {"map": path, "details": details is True})
        return {"ok": True}
    except (OSError, ValueError, TypeError):
        return {"error": "Die Kartenauswahl konnte nicht gespeichert werden."}


def write_setting(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as pending:
        temp = Path(pending.name)
        try:
            json.dump(value, pending)
            pending.flush()
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)


def default_folder():
    return Path.home() / "OsmSail_maps"


def map_folder():
    try:
        path = Path(json.loads(SETTINGS.read_text(encoding="utf-8")))
        if path.is_absolute():
            return path
    except (OSError, ValueError, TypeError):
        pass
    return default_folder()


def set_folder(value):
    try:
        folder = Path(value.strip()).expanduser() if value.strip() else default_folder()
        if not folder.is_absolute():
            folder = Path.home() / "Documents" / folder
        folder = folder.resolve()
        folder.mkdir(parents=True, exist_ok=True)
        # Creating a temporary file verifies that the app can actually write here.
        with tempfile.TemporaryFile(dir=folder):
            pass
        write_setting(SETTINGS, str(folder))
        return {"folder": str(folder)}
    except (OSError, RuntimeError, ValueError):
        return {"error": "Der Kartenordner konnte nicht angelegt oder beschrieben werden."}


def move_map(value):
    try:
        source = Path(value).expanduser().resolve(strict=True)
        if source.suffix.lower() != ".obf" or not source.is_file():
            raise ValueError("Keine OBF-Karte ausgewählt.")
        folder = map_folder()
        folder.mkdir(parents=True, exist_ok=True)
        target = folder.resolve() / source.name
        if target == source:
            return {"path": str(source)}
        # Reserve the name exclusively so an existing map cannot be overwritten.
        with target.open("xb"):
            pass
        try:
            try:
                os.replace(source, target)
            except OSError as error:
                if error.errno != errno.EXDEV:
                    raise
                before = source.stat()
                with tempfile.TemporaryDirectory(prefix=".osmsail-move-", dir=folder) as temp:
                    staged = Path(temp) / source.name
                    shutil.copy2(source, staged)
                    after = source.stat()
                    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
                        raise OSError("Die Karte wurde während des Verschiebens verändert.")
                    os.replace(staged, target)
                source.unlink()
        except BaseException:
            target.unlink(missing_ok=True)
            raise
        return {"path": str(target), "old_path": str(source)}
    except FileExistsError:
        return {"error": "Im Kartenordner liegt bereits eine Datei mit diesem Namen."}
    except (OSError, RuntimeError, ValueError) as error:
        return {"error": "Karte konnte nicht verschoben werden. " + str(error)}
