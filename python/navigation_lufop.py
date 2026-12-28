"""Lufop coverage checks and regional camera downloads."""

from datetime import datetime, timezone
import json
import math
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from navigation_camera_log import mobile_freshness, timestamp_ages
from map_geometry import project

BASE = "https://api.lufop.net/api"


def fetch(key, **params):
    url = BASE + "?" + urlencode(dict(params, key=key))
    request = Request(url, headers={"User-Agent": "OsmSail+/1.0", "Accept": "application/json"})
    with urlopen(request, timeout=8) as response:
        payload = response.read(1024 ** 2 + 1)
    if len(payload) > 1024 ** 2:
        raise ValueError("Antwort zu groß")
    return json.loads(payload)


def api_error(error):
    if isinstance(error, HTTPError):
        if error.code == 429:
            return {"error": "Lufop-Abruflimit erreicht."}
        if error.code in (401, 403):
            return {"error": "Lufop verweigert den Zugriff. Schlüssel und Länderfreigabe prüfen."}
    return {"error": "Lufop-Abfrage fehlgeschlagen. Verbindung und Schlüssel prüfen."}


def check_key(key, country="de"):
    if not key:
        return {"error": "Lufop-Schlüssel fehlt."}
    try:
        data = fetch(key, format="meta")
        if not isinstance(data, dict) or not isinstance(data.get("pays"), list):
            return {"error": "Lufop hat keine Länderfreigaben für den Schlüssel geliefert."}
        allowed = any(str(item.get("code", "")).casefold() == country and item.get("accessible") is True
                      for item in data["pays"] if isinstance(item, dict))
        usage = data.get("usage")
        remaining = usage.get("calls_remaining_today") if isinstance(usage, dict) else None
        return {"allowed": allowed, "remaining": remaining}
    except (OSError, ValueError, TypeError) as error:
        return api_error(error)


def cameras(key, lat, lon, country="de"):
    if not key:
        return {"error": "Lufop-Schlüssel fehlt."}
    try:
        data = fetch(key, format="json", pays=country, q=f"{lat:.5f},{lon:.5f}", m=160, nbr=200)
        if not isinstance(data, list):
            return {"error": "Lufop liefert keine Trefferliste. Länderfreigabe und Kontingent prüfen."}
        points, mobiles, newest, recent = [], 0, "", 0
        now = datetime.now(timezone.utc)
        hit_timestamps, mobile_timestamps = [], []
        for item in data:
            if not isinstance(item, dict):
                continue
            category = " ".join(str(item.get(field) or "") for field in ("name", "typeradar")).casefold()
            mobile = "mobil" in category and not any(word in category for word in ("zone", "hotspot", "potentiel"))
            fixed = any(word in category for word in ("fixe", "fixed", "stationär", "stationaer"))
            date = str(item.get("update") or "").strip()
            try:
                # The API also returns timestamps without a timezone. Use device local time then.
                updated = datetime.fromisoformat(date.replace("Z", "+00:00")).astimezone(timezone.utc)
                age = (now - updated).total_seconds()
                hit_timestamps.append(updated.isoformat())
            except ValueError:
                updated = None
            if mobile:
                mobiles += 1
                if updated is None:
                    continue
                mobile_timestamps.append(updated.isoformat())
                newest = max(newest, updated.astimezone().isoformat(sep=" ", timespec="minutes"))
                if not -3600 <= age <= 7200:
                    continue
                recent += 1
            if not (mobile or fixed):
                continue
            try:
                y, x = float(item["lat"]), float(item["lng"])
                if not (math.isfinite(y) and math.isfinite(x) and abs(y) <= 90 and abs(x) <= 180):
                    continue
            except (KeyError, TypeError, ValueError):
                continue
            points.append([*project(y, x), "Lufop", mobile])
        ages = timestamp_ages(hit_timestamps, now)
        mobile_ages = timestamp_ages(mobile_timestamps, now)
        return {"dated_hits": len(ages), "fresh_hits": sum(age <= 120 for age in ages),
                "youngest_hit_minutes": int(min(ages)) if ages else None,
                "oldest_mobile_minutes": int(max(mobile_ages)) if mobile_ages else None,
                "points": points, "count": len(data), "mobile": mobiles, "recent": recent,
                "latest": newest, **mobile_freshness(mobile_timestamps, now)}
    except (OSError, ValueError, TypeError) as error:
        return api_error(error)


def submit_mobile(key, lat, lon):
    from uuid import uuid4

    from navigation_contributions import identity, post

    if not key:
        return {"error": "Lufop-Schlüssel fehlt."}
    try:
        user = identity("lufop", lambda: str(uuid4()))
        result = post("https://api.lufop.net/api_in.php?" + urlencode({"key": key}),
                      {"lat": lat, "lng": lon, "type": "mobile", "user": user})
        if result.get("status") != "success":
            return {"error": "Lufop hat die Meldung abgelehnt. Schreibfreigabe prüfen."}
        return {"status": "Lufop: zur Prüfung eingereicht."}
    except (OSError, ValueError):
        return {"error": "Lufop-Meldung konnte nicht gesendet werden."}
