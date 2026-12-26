"""Private, explicitly saved sighting drafts."""

from contextlib import closing
import json
import sqlite3
from threading import RLock
from uuid import uuid4

from navigation_preferences import SETTINGS
from navigation_incident_types import PROVIDER_TYPES

LOCK = RLock()
PROVIDERS = {"OpenBlitzer", "Roadstr", "Lufop"}


def _connect():
    path = SETTINGS.with_name("camera-drafts.sqlite")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch(mode=0o600, exist_ok=True)
    db = sqlite3.connect(path, timeout=3)
    db.row_factory = sqlite3.Row
    db.execute("""CREATE TABLE IF NOT EXISTS drafts (
        id TEXT PRIMARY KEY, lat REAL NOT NULL, lon REAL NOT NULL, observed INTEGER NOT NULL,
        police INTEGER NOT NULL, actions TEXT NOT NULL)""")
    return db


def _actions(actions):
    selected = {}
    for item in actions:
        if not isinstance(item, dict) or item.get("provider") not in PROVIDERS:
            continue
        provider = item["provider"]
        action = {"provider": provider, "id": item.get("id") or ""}
        if "kind" in item:
            if item["kind"] not in PROVIDER_TYPES[provider]:
                continue
            action["kind"] = item["kind"]
        selected[provider] = action
    return list(selected.values())


def _draft(row):
    return dict(row, actions=json.loads(row["actions"]), police=bool(row["police"]))


def list_drafts():
    try:
        with closing(_connect()) as db:
            return {"drafts": [_draft(row) for row in db.execute("SELECT * FROM drafts ORDER BY observed DESC")]}
    except (OSError, sqlite3.Error):
        return {"error": "Entwürfe konnten nicht geladen werden."}


def save(draft, actions):
    try:
        lat = float(draft["lat"])
        lon = float(draft["lon"])
        observed = int(draft["observed"])
        police = bool(draft.get("police"))
        if not (-90 <= lat <= 90 and -180 <= lon <= 180 and observed > 0):
            raise ValueError("Invalid sighting")
        actions = _actions(actions)
        if not actions:
            return {"error": "Wähle mindestens einen Empfänger aus."}
        identifier = draft.get("id")
        with LOCK, closing(_connect()) as db, db:
            if identifier:
                changed = db.execute("UPDATE drafts SET actions = ? WHERE id = ?", (json.dumps(actions), identifier))
                if not changed.rowcount:
                    return {"error": "Dieser Entwurf ist nicht mehr vorhanden."}
            else:
                identifier = uuid4().hex
                db.execute("INSERT INTO drafts VALUES (?,?,?,?,?,?)",
                           (identifier, lat, lon, observed, police, json.dumps(actions)))
            return {"draft": _draft(db.execute("SELECT * FROM drafts WHERE id = ?", (identifier,)).fetchone())}
    except (KeyError, TypeError, ValueError, OSError, sqlite3.Error):
        return {"error": "Entwurf konnte nicht gespeichert werden."}


def delete(identifier):
    try:
        with LOCK, closing(_connect()) as db, db:
            db.execute("DELETE FROM drafts WHERE id = ?", (identifier,))
        return {"deleted": True}
    except (OSError, sqlite3.Error):
        return {"error": "Entwurf konnte nicht gelöscht werden."}


def send(identifier, submit):
    with LOCK:
        try:
            with closing(_connect()) as db:
                row = db.execute("SELECT * FROM drafts WHERE id = ?", (identifier,)).fetchone()
            if row is None:
                return {"error": "Dieser Entwurf ist nicht mehr vorhanden."}
            draft = _draft(row)
            if not draft["actions"]:
                return {"error": "Wähle mindestens einen Empfänger aus."}
            results = submit(draft["lat"], draft["lon"], draft["actions"])
            sent = {result["provider"] for result in results if "provider" in result and result.get("status")
                    and not result.get("error")}
            pending = [action for action in draft["actions"] if action["provider"] not in sent]
            with closing(_connect()) as db, db:
                if pending:
                    db.execute("UPDATE drafts SET actions = ? WHERE id = ?", (json.dumps(pending), identifier))
                else:
                    db.execute("DELETE FROM drafts WHERE id = ?", (identifier,))
            draft["actions"] = pending
            return {"results": results, "draft": draft if pending else None,
                    "sent": list(sent)}
        except (OSError, sqlite3.Error):
            return {"error": "Der Entwurf konnte beim Senden nicht aktualisiert werden. Ergebnisse bitte prüfen."}
