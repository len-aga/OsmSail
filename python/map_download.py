"""List and download standard offline maps from OsmAnd's public catalogue."""

from datetime import datetime
from html.parser import HTMLParser
import os
from pathlib import Path
import re
import shutil
import tempfile
import time
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request, urlopen
import zipfile

from map_storage import map_folder
from obf_map import map_info, map_paths

CATALOG = "https://download.osmand.net/list"
DOWNLOAD = "https://download.osmand.net/download"
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*_2\.obf\.zip\Z")
MAX_BYTES = 16 * 1024 ** 3


class CatalogParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.entries = {}
        self.row_entry = None
        self.cell = None
        self.cells = []

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.row_entry = None
            self.cells = []
        elif tag == "td":
            self.cell = []
        if tag != "a":
            return
        target = urlsplit(dict(attrs).get("href") or "")
        if target.path != "/download" or target.netloc not in ("", "download.osmand.net"):
            return
        query = parse_qs(target.query)
        name = query.get("file", [""])[0]
        if query.get("standard") != ["yes"] or not NAME.fullmatch(name):
            return
        title = name[:-len("_2.obf.zip")].replace("_", " · ").replace("-", " ")
        self.row_entry = self.entries.setdefault(name, {"filename": name, "title": title, "date": ""})

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag):
        if tag == "td" and self.cell is not None:
            self.cells.append("".join(self.cell).strip())
            self.cell = None
        elif tag == "tr" and self.row_entry and len(self.cells) >= 2:
            try:
                self.row_entry["date"] = datetime.strptime(self.cells[1], "%d.%m.%Y").date().isoformat()
            except ValueError:
                pass


def read_catalog():
    try:
        with get(CATALOG) as response:
            html = response.read(4 * 1024 ** 2 + 1)
        if len(html) > 4 * 1024 ** 2:
            raise ValueError("Die OsmAnd-Kartenliste ist zu groß.")
        parser = CatalogParser()
        parser.feed(html.decode("utf-8", errors="replace"))
        if not parser.entries:
            raise ValueError("OsmAnd hat keine Karten in der Liste geliefert.")
        return {"entries": sorted(parser.entries.values(), key=lambda entry: entry["title"].casefold())}
    except (OSError, ValueError) as error:
        return {"error": str(error)}


COUNTRY_LABELS = {
    "Austria": "Österreich", "Belgium": "Belgien", "Czech-republic": "Tschechien",
    "Denmark": "Dänemark", "France": "Frankreich", "Gb": "Vereinigtes Königreich",
    "Germany": "Deutschland", "Greece": "Griechenland", "Hungary": "Ungarn",
    "Italy": "Italien", "Luxembourg": "Luxemburg", "Netherlands": "Niederlande",
    "Norway": "Norwegen", "Poland": "Polen", "Spain": "Spanien",
    "Sweden": "Schweden", "Switzerland": "Schweiz", "Us": "USA", "World": "Welt",
}


def download_catalog(preferred=""):
    result = read_catalog()
    if "error" in result:
        return result

    installed = {}
    for path in map_paths(preferred):
        installed.setdefault(path.stem.casefold(), str(path))

    entries = []
    for entry in result["entries"]:
        stem = entry["filename"][:-len("_2.obf.zip")]
        country, _, region = stem.partition("_")
        country_label = COUNTRY_LABELS.get(country, country.replace("-", " "))
        region_parts = region.split("_")
        if region_parts[-1] in ("africa", "asia", "australia", "centralamerica",
                               "europe", "northamerica", "oceania", "southamerica"):
            region_parts.pop()
        region_label = " · ".join(part.replace("-", " ") for part in region_parts)
        installed_path = installed.get(stem.casefold(), "") or installed.get(stem.casefold() + "_2", "")
        local_date = ""
        if installed_path:
            try:
                local_date = map_info(Path(installed_path))["date"]
            except (OSError, ValueError):
                pass
        status = date_status(local_date, entry["date"])
        entries.append(dict(entry, country=country_label, label=region_label or country_label,
                            installed_path=installed_path, update_status=status))
    return {"entries": sorted(entries, key=lambda entry: (entry["country"].casefold(),
                                                          entry["label"].casefold()))}


def date_status(local_date, online_date):
    if not local_date or not online_date:
        return ""
    if local_date < online_date:
        return "outdated"
    if local_date == online_date:
        return "current"
    return "newer"


def get(url, timeout=30):
    request = Request(url, headers={"User-Agent": "SailfishNavigationPreview/0.1"})
    return urlopen(request, timeout=timeout)


def report(stage, current, total):
    try:
        import pyotherside
    except ImportError:
        return
    pyotherside.send("mapDownloadProgress", stage, current, total)


def copy_stream(source, target, total, stage, limit=MAX_BYTES):
    current = 0
    last_report = 0
    report(stage, 0, total)
    while True:
        chunk = source.read(1024 ** 2)
        if not chunk:
            break
        current += len(chunk)
        if current > limit:
            raise ValueError("Kartendatei überschreitet das Größenlimit.")
        target.write(chunk)
        now = time.monotonic()
        if now - last_report >= 0.3:
            report(stage, current, total)
            last_report = now
    if total > 0 and current != total:
        raise ValueError("Die Kartendatei wurde unvollständig übertragen.")
    report(stage, current, total)


def update_map(path, filename):
    target = Path(path).expanduser()
    if not target.is_file() or target.suffix.lower() != ".obf":
        return {"error": "Die zu aktualisierende Karte wurde nicht gefunden."}
    if not matches_archive(target, filename):
        return {"error": "Die Kartendatei passt nicht zu diesem Download."}
    return download_map(filename, target.parent, target)


def matches_archive(path, filename):
    if not isinstance(filename, str) or not NAME.fullmatch(filename):
        return False
    stem = filename[:-len("_2.obf.zip")].casefold()
    return path.stem.casefold() in (stem, stem + "_2")


def download_map(filename, folder=None, replacement=None):
    if not NAME.fullmatch(filename):
        return {"error": "Ungültiger Kartenname."}
    folder = Path(folder) if folder is not None else map_folder()
    target = replacement or folder / (filename[:-len("_2.obf.zip")] + ".obf")
    try:
        folder.mkdir(parents=True, exist_ok=True)
        if replacement is None and target.is_file() and target.stat().st_size:
            return {"path": str(target)}
        expected = target.stat() if replacement is not None else None
        with tempfile.TemporaryDirectory(prefix=".osmand-", dir=folder) as temp:
            archive = Path(temp) / "download.zip"
            extracted = Path(temp) / "map.obf"
            url = DOWNLOAD + "?" + urlencode({"standard": "yes", "file": filename})
            with get(url) as response, archive.open("wb") as stream:
                size = int(response.headers.get("Content-Length", "0"))
                if size > MAX_BYTES or size > shutil.disk_usage(folder).free:
                    raise ValueError("Die Karte ist zu groß für den verfügbaren Speicher.")
                copy_stream(response, stream, size, "Download")
            with zipfile.ZipFile(archive) as package:
                maps = [item for item in package.infolist()
                        if not item.is_dir() and item.filename.lower().endswith(".obf")]
                if len(maps) != 1 or not 0 < maps[0].file_size <= MAX_BYTES:
                    raise ValueError("Das OsmAnd-Archiv enthält keine einzelne gültige OBF-Datei.")
                if maps[0].file_size > shutil.disk_usage(folder).free:
                    raise ValueError("Zu wenig Speicher zum Entpacken der Karte.")
                with package.open(maps[0]) as source, extracted.open("wb") as stream:
                    copy_stream(source, stream, maps[0].file_size, "Entpacken")
            downloaded = map_info(extracted)
            if expected is not None:
                current = target.stat()
                if (current.st_ino, current.st_mtime_ns, current.st_size) != (
                        expected.st_ino, expected.st_mtime_ns, expected.st_size):
                    raise ValueError("Die installierte Karte wurde inzwischen verändert.")
                try:
                    installed = map_info(target)
                except (OSError, ValueError):
                    installed = {"date": ""}
                if installed["date"] and (not downloaded["date"] or downloaded["date"] < installed["date"]):
                    raise ValueError("Der Download ist älter als die installierte Karte oder enthält keinen Datenstand.")
                os.replace(extracted, target)
            else:
                try:
                    os.link(extracted, target)
                except FileExistsError:
                    if not target.is_file() or not target.stat().st_size:
                        raise
        return {"path": str(target)}
    except (OSError, ValueError, zipfile.BadZipFile, RuntimeError) as error:
        return {"error": str(error)}
