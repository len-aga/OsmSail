"""Opencaching.de search and local storage for selected listings."""

from html import unescape
import json
import re
from threading import Lock
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from map_storage import SETTINGS, write_setting

KEY_FILE = SETTINGS.with_name("opencaching-key.json")
OFFLINE_FILE = SETTINGS.with_name("opencaching-offline.json")
ENDPOINT = "https://www.opencaching.de/okapi/services/caches/shortcuts/search_and_retrieve"
PAGE_SIZE = 100
MAX_RESULTS = 500
MAX_RESPONSE = 4 * 1024 * 1024
OFFLINE_LOCK = Lock()


def key():
    try:
        value = json.loads(KEY_FILE.read_text(encoding="utf-8"))
        return value if isinstance(value, str) else ""
    except (OSError, ValueError):
        return ""


def has_key():
    return bool(key())


def save_key(value):
    value = value.strip()
    if not re.fullmatch(r"[a-zA-Z0-9_-]{6,128}", value):
        return {"error": "Der Opencaching-Schlüssel hat ein ungültiges Format."}
    try:
        write_setting(KEY_FILE, value)
        return {"ok": True}
    except OSError:
        return {"error": "Der Opencaching-Schlüssel konnte nicht gespeichert werden."}


def plain_text(value, limit=12000):
    return unescape(re.sub(r"<[^>]*>", " ", value or ""))[:limit].strip()


def cache_entry(code, data):
    if not re.fullmatch(r"OC[A-Z0-9]+", code):
        raise ValueError("Ungültiger Cache-Code.")
    lat, lon = map(float, data["location"].split("|"))
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError("Ungültige Cache-Koordinaten.")
    return {"lat": lat, "lon": lon, "code": code, "name": plain_text(data.get("name"), 160) or code,
            "kind": plain_text(data.get("type"), 80), "description": plain_text(data.get("description")),
            "hint": (data.get("hint2") or "")[:2000], "source": "opencaching.de",
            "attribution": plain_text(data.get("attribution_note"), 2000),
            "url": "https://www.opencaching.de/viewcache.php?wp=" + code}


def search(bounds, radius=0):
    consumer_key = key()
    if not consumer_key:
        return {"error": "Hinterlege zuerst einen Opencaching-API-Schlüssel."}
    try:
        south, west, north, east = map(float, bounds)
    except (ValueError, TypeError):
        return {"error": "Der Kartenausschnitt ist ungültig."}
    if not (-90 <= south < north <= 90 and -180 <= west < east <= 180):
        return {"error": "Der Kartenausschnitt ist ungültig."}
    method = "services/caches/search/bbox"
    params = {"status": "Available", "limit": PAGE_SIZE}
    if radius in (1, 2, 5, 10):
        method = "services/caches/search/nearest"
        params.update(center=f"{(south + north) / 2:.6f}|{(west + east) / 2:.6f}", radius=radius)
    elif radius != 0:
        return {"error": "Der Suchradius ist ungültig."}
    elif north - south > 2 or east - west > 3:
        return {"error": "Zoome für die Cache-Suche näher in die Karte hinein."}
    else:
        params["bbox"] = "|".join(f"{value:.5f}" for value in (south, west, north, east))

    caches = {}
    try:
        for offset in range(0, MAX_RESULTS, PAGE_SIZE):
            params["offset"] = offset
            query = urlencode({
                "consumer_key": consumer_key,
                "search_method": method,
                "search_params": json.dumps(params),
                "retr_method": "services/caches/geocaches",
                "retr_params": json.dumps({"fields": "name|location|type|description|hint2|attribution_note",
                                           "langpref": "de|en", "attribution_append": "none"}),
                "wrap": "true",
            })
            request = Request(ENDPOINT + "?" + query, headers={"Accept": "application/json",
                                                              "User-Agent": "OsmSail+ Geocaching"})
            with urlopen(request, timeout=15) as response:
                payload = response.read(MAX_RESPONSE + 1)
            if len(payload) > MAX_RESPONSE:
                return {"error": "Zu viele Daten. Wähle einen kleineren Suchbereich."}
            result = json.loads(payload)
            entries = result.get("results")
            if not isinstance(entries, dict):
                return {"error": "Opencaching hat keine gültige Trefferliste geliefert."}
            caches.update((code, cache_entry(code, data)) for code, data in entries.items() if data)
            if result.get("more") is not True:
                return {"caches": list(caches.values()), "more": False}
        return {"caches": list(caches.values()), "more": True}
    except HTTPError as error:
        if error.code in (400, 401, 403):
            return {"error": "Opencaching hat die Anfrage abgelehnt. Prüfe den API-Schlüssel."}
        if error.code == 429:
            return {"error": "Zu viele Anfragen. Versuche es später erneut."}
        return {"error": "Opencaching ist zurzeit nicht verfügbar."}
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return {"error": "Die Cache-Suche konnte nicht abgeschlossen werden."}


def offline_entries():
    try:
        entries = json.loads(OFFLINE_FILE.read_text(encoding="utf-8"))
        return entries if isinstance(entries, list) else []
    except (OSError, ValueError):
        return []


def set_offline(entry, save):
    code = entry.get("code", "")
    if entry.get("source") != "opencaching.de" or not re.fullmatch(r"OC[A-Z0-9]+", code):
        return {"error": "Dieser Eintrag stammt nicht aus Opencaching.de."}
    with OFFLINE_LOCK:
        entries = [item for item in offline_entries() if item.get("code") != code]
        if save:
            entries.append(entry)
        try:
            write_setting(OFFLINE_FILE, entries)
        except OSError:
            return {"error": "Der Offline-Bestand konnte nicht gespeichert werden."}
    return {"caches": entries}
