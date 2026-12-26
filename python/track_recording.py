"""Persist actual fixes while a GPX recording is active."""

from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
from threading import RLock
import xml.etree.ElementTree as ET

from gpx_tracks import GPX, MAX_POINTS, PROFILE_TYPES, write_track

ROOT = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "osmsail-maplibre"
PENDING = ROOT / "recording.jsonl"
_LOCK = RLock()
_session = None
_last_seen = 0


def _read():
    global _session
    if _session is not None:
        return _session
    if not PENDING.is_file():
        _session = {}
        return _session
    with PENDING.open(encoding="utf-8") as file:
        header = json.loads(file.readline())
        points = []
        last_line = ""
        for line in file:
            last_line = line
            try:
                points.append(json.loads(line))
            except ValueError:
                # An interrupted write can leave one incomplete line.
                continue
    if last_line and not last_line.endswith("\n"):
        with PENDING.open("a", encoding="utf-8") as file:
            file.write("\n")
    _session = {"profile": header["profile"], "start": header["start"], "points": points, "active": False}
    return _session


def _summary(session):
    return {"pending": bool(session), "active": bool(session.get("active")), "count": len(session.get("points", []))}


def status():
    with _LOCK:
        try:
            return _summary(_read())
        except (OSError, ValueError, KeyError, TypeError):
            return {"error": "Die gespeicherte Aufzeichnung konnte nicht geöffnet werden."}


def control(action, profile="car", stamp=0, filename=""):
    global _session, _last_seen
    with _LOCK:
        try:
            session = _read()
            if action == "record":
                if not session:
                    ROOT.mkdir(parents=True, exist_ok=True)
                    header = {"profile": profile if profile in PROFILE_TYPES else "car", "start": stamp}
                    with PENDING.open("x", encoding="utf-8") as file:
                        file.write(json.dumps(header) + "\n")
                    _session = session = {**header, "points": [], "active": False}
                if not session["active"]:
                    _last_seen = 0
                    session["active"] = True
            elif action == "pause" and session:
                session["active"] = False
            elif action == "discard" and session:
                PENDING.unlink()
                _session = {}
                _last_seen = 0
                return {**_summary(_session), "discarded": True}
            elif action == "save" and session:
                session["active"] = False
                result = _save(session, filename)
                if result.get("path"):
                    PENDING.unlink()
                    _session = {}
                return {**_summary(_session), **result}
            return _summary(session)
        except (OSError, ValueError, KeyError, TypeError, OverflowError):
            return {**_summary(_session or {}), "error": "Die Aufzeichnung konnte nicht gespeichert oder geöffnet werden."}


def record_fix(latitude, longitude, stamp, altitude=None):
    global _last_seen
    with _LOCK:
        try:
            session = _read()
            points = session.get("points", [])
            if not session.get("active"):
                return _summary(session)
            if len(points) >= MAX_POINTS:
                session["active"] = False
                return {**_summary(session), "error": "Aufzeichnung voll. Bitte als GPX speichern."}
            if not (-90 <= latitude <= 90 and -180 <= longitude <= 180) or not math.isfinite(stamp):
                return _summary(session)
            if _last_seen and stamp <= _last_seen:
                return _summary(session)
            new_segment = not _last_seen or stamp - _last_seen > 25
            _last_seen = stamp
            if points and not new_segment:
                previous = points[-1]
                metres = 111320 * math.hypot(latitude - previous["lat"],
                                             (longitude - previous["lon"]) * math.cos(math.radians(latitude)))
                if stamp - previous["stamp"] < 3 or metres < 4:
                    return _summary(session)
            point = {"lat": latitude, "lon": longitude, "stamp": stamp, "segment": new_segment}
            if altitude is not None and math.isfinite(altitude):
                point["altitude"] = altitude
            with PENDING.open("a", encoding="utf-8") as file:
                file.write(json.dumps(point, separators=(",", ":")) + "\n")
            points.append(point)
            return _summary(session)
        except (OSError, ValueError, TypeError, KeyError):
            return {"error": "Der GPS-Punkt konnte nicht gespeichert werden."}


def _save(session, filename):
    if not session["points"]:
        return {"error": "Die Aufzeichnung enthält noch keinen GPS-Punkt."}
    label = str(filename or "").strip()[:160]
    if label.casefold().endswith(".gpx"):
        label = label[:-4].strip()
    if not label:
        label = datetime.fromtimestamp(session["start"]).strftime("OsmSail Track %Y-%m-%d %H-%M")
    root = ET.Element("gpx", {"version": "1.1", "creator": "OsmSail+", "xmlns": GPX})
    trk = ET.SubElement(root, "trk")
    ET.SubElement(trk, "name").text = label
    ET.SubElement(trk, "type").text = PROFILE_TYPES[session["profile"]]
    segment = None
    for point in session["points"]:
        if point["segment"] or segment is None:
            segment = ET.SubElement(trk, "trkseg")
        node = ET.SubElement(segment, "trkpt", lat=f'{point["lat"]:.7f}', lon=f'{point["lon"]:.7f}')
        if "altitude" in point:
            ET.SubElement(node, "ele").text = str(round(point["altitude"], 1))
        ET.SubElement(node, "time").text = datetime.fromtimestamp(point["stamp"], timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    return write_track(root, label)
