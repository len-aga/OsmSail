"""Download and query DKV's official navigation POIs."""

from contextlib import closing
from datetime import datetime, timezone
from io import BytesIO
import math
import os
from pathlib import Path
import re
import sqlite3
from tempfile import NamedTemporaryFile
import xml.etree.ElementTree as ET
from zipfile import BadZipFile, ZipFile

from http_request import get
from map_storage import SETTINGS

DOWNLOAD = ("https://my.dkv-mobility.com/apidnext/geo-static-content-service/v1/"
            "station-network,zip/dkv_standard_gpx.zip")
DATABASE = SETTINGS.with_name("dkv-stations.sqlite")
GPX = "{http://www.topografix.com/GPX/1/1}"
MAX_ZIP = 12 * 1024 * 1024
MAX_GPX = 32 * 1024 * 1024
MAX_STATIONS = 200_000
EARTH_RADIUS = 6371008.8


def connect_readonly():
    return sqlite3.connect(DATABASE.resolve().as_uri() + "?mode=ro", uri=True)


def status():
    try:
        with closing(connect_readonly()) as db:
            date, updated, count = db.execute("SELECT date, updated, count FROM metadata").fetchone()
        return {"date": date, "updated": updated, "count": count}
    except (OSError, sqlite3.Error, TypeError):
        return {"count": 0}


def read_archive(blob):
    with ZipFile(BytesIO(blob)) as archive:
        item = archive.getinfo("DKV.gpx")
        if not 0 < item.file_size <= MAX_GPX:
            raise ValueError("Die GPX-Datei ist zu groß.")
        with archive.open(item) as stream:
            raw = stream.read(MAX_GPX + 1)
    if len(raw) > MAX_GPX or re.search(rb"<!\s*(DOCTYPE|ENTITY)", raw.replace(b"\0", b""), re.I):
        raise ValueError("Ungültige GPX-Datei.")
    root = ET.fromstring(raw)
    if root.tag != GPX + "gpx":
        raise ValueError("Ungültige GPX-Datei.")
    metadata = root.findtext(f"{GPX}metadata/{GPX}time", "")
    try:
        date = datetime.fromisoformat(metadata.replace("Z", "+00:00")).date().isoformat()
    except ValueError:
        date = ""
    entries = []
    for waypoint in root.iterfind(GPX + "wpt"):
        lat, lon = float(waypoint.attrib["lat"]), float(waypoint.attrib["lon"])
        name = (waypoint.findtext(GPX + "name") or "").strip().strip('"').strip()
        if not name or not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError("Ungültiger Tankstelleneintrag.")
        name = re.sub(r"^DKV\s*-\s*(?:Station\s+)?", "", name, flags=re.I).strip() or name
        entries.append((lat, lon, name[:240], name.casefold()[:240]))
        if len(entries) > MAX_STATIONS:
            raise ValueError("Zu viele Tankstelleneinträge.")
    if not entries:
        raise ValueError("Keine Tankstellen in der DKV-Datei gefunden.")
    return date, entries


def update():
    temporary = None
    try:
        with get(DOWNLOAD, timeout=20) as response:
            blob = response.read(MAX_ZIP + 1)
        if len(blob) > MAX_ZIP:
            return {"error": "Die DKV-Datei ist zu groß."}
        date, entries = read_archive(blob)
        installed = status()
        if date and installed.get("date", "") > date:
            return {"error": "Die bereitgestellte DKV-Liste ist älter als die vorhandene Liste."}
        updated = datetime.now(timezone.utc).date().isoformat()
        DATABASE.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=DATABASE.parent, prefix=".dkv-", suffix=".sqlite", delete=False) as pending:
            temporary = Path(pending.name)
        db = sqlite3.connect(temporary)
        try:
            with db:
                db.execute("CREATE TABLE stations (lat REAL, lon REAL, name TEXT, search_name TEXT)")
                db.executemany("INSERT INTO stations VALUES (?, ?, ?, ?)", entries)
                db.execute("CREATE INDEX station_latitudes ON stations (lat)")
                db.execute("CREATE TABLE metadata (date TEXT, updated TEXT, count INTEGER)")
                db.execute("INSERT INTO metadata VALUES (?, ?, ?)", (date, updated, len(entries)))
        finally:
            db.close()
        os.replace(temporary, DATABASE)
        return {"date": date, "updated": updated, "count": len(entries)}
    except (OSError, ValueError, KeyError, TypeError, ET.ParseError, sqlite3.Error, BadZipFile):
        return {"error": "Die DKV-Liste konnte nicht aktualisiert werden."}
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def distance_m(a_lat, a_lon, b_lat, b_lon):
    lat1, lat2 = math.radians(a_lat), math.radians(b_lat)
    dlat = lat2 - lat1
    dlon = math.radians((b_lon - a_lon + 180) % 360 - 180)
    term = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * EARTH_RADIUS * math.asin(math.sqrt(min(1, term)))


def nearby(lat, lon, radius, query="", limit=12):
    delta = math.degrees(radius / EARTH_RADIUS)
    lon_delta = delta / max(0.01, math.cos(math.radians(lat)))
    try:
        with closing(connect_readonly()) as db:
            rows = db.execute("SELECT lat, lon, name, search_name FROM stations WHERE lat BETWEEN ? AND ?",
                              (lat - delta, lat + delta)).fetchall()
    except (OSError, sqlite3.Error):
        return []
    tokens = query.casefold().split()
    results = []
    for lat2, lon2, name, search_name in rows:
        if abs((lon2 - lon + 180) % 360 - 180) > lon_delta:
            continue
        if not all(token in search_name for token in tokens):
            continue
        metres = distance_m(lat, lon, lat2, lon2)
        if metres <= radius:
            results.append((metres, lat2, lon2, name))
    return sorted(results)[:limit]


def matching_station(lat, lon):
    candidates = nearby(lat, lon, 12, limit=2)
    if not candidates or (len(candidates) > 1 and candidates[1][0] - candidates[0][0] < 6):
        return None
    return candidates[0]
