"""Local provider statistics. Never stores locations, report contents or credentials."""

import csv
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import tempfile
from time import time

from navigation_preferences import SETTINGS

PROVIDERS = {"Blitzer.de", "Lufop", "OpenBlitzer", "OSM", "Roadstr"}
SCOPES = {"Zielführung", "Freifahrt", "Test", "Zugang", "Meldung", "Bestätigung"}
MAX_AGE = 30 * 86400
MAX_ENTRIES = 6000
FIELDS = ("provider", "scope", "status", "received", "mobile", "usable", "near_route",
          "dated_mobile", "fresh_mobile", "youngest_minutes")
LUFOP_FIELDS = ("dated_hits", "fresh_hits", "youngest_hit_minutes", "oldest_mobile_minutes")
FIELDS += LUFOP_FIELDS


def timestamp_ages(timestamps, now=None):
    if now is None:
        now = datetime.now(timezone.utc)
    ages = []
    for value in timestamps:
        try:
            stamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            if stamp.tzinfo is None:
                continue
            minutes = (now - stamp).total_seconds() / 60
            if minutes >= 0:
                ages.append(minutes)
        except (ValueError, TypeError):
            continue
    return ages


def mobile_freshness(timestamps, now=None):
    ages = timestamp_ages(timestamps, now)
    return {"dated_mobile": len(ages), "fresh_mobile": sum(age <= 120 for age in ages),
            "youngest_minutes": int(min(ages)) if ages else None}


def _connect():
    path = SETTINGS.with_name("camera-providers.sqlite")
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=3)
    db.execute("""CREATE TABLE IF NOT EXISTS polls (
        id INTEGER PRIMARY KEY, ts INTEGER NOT NULL, provider TEXT NOT NULL, scope TEXT NOT NULL,
        status TEXT NOT NULL, received INTEGER, mobile INTEGER, usable INTEGER, near_route INTEGER,
        dated_mobile INTEGER, fresh_mobile INTEGER, youngest_minutes INTEGER)""")
    columns = {row[1] for row in db.execute("PRAGMA table_info(polls)")}
    if not set(LUFOP_FIELDS).issubset(columns):
        with db:
            db.execute("BEGIN IMMEDIATE")
            columns = {row[1] for row in db.execute("PRAGMA table_info(polls)")}
            for field in LUFOP_FIELDS:
                if field not in columns:
                    db.execute("ALTER TABLE polls ADD COLUMN " + field + " INTEGER")
    return db


def _count(value):
    # QML numbers can arrive as doubles through PyOtherSide.
    if type(value) in (int, float) and 0 <= value < 2**53 and value == int(value):
        return int(value)
    return None


def record(provider, scope, status, counts):
    if provider not in PROVIDERS or scope not in SCOPES or status not in {"ok", "partial", "error", "denied"}:
        return
    now = int(time())
    values = tuple(_count(counts.get(field)) for field in FIELDS[3:])
    try:
        with closing(_connect()) as db, db:
            placeholders = ",".join("?" for _ in range(len(FIELDS) + 1))
            db.execute("INSERT INTO polls (ts," + ",".join(FIELDS) + ") VALUES (" + placeholders + ")",
                       (now, provider, scope, status, *values))
            db.execute("""DELETE FROM polls WHERE ts < ? OR id <=
                COALESCE((SELECT id FROM polls ORDER BY id DESC LIMIT 1 OFFSET ?), 0)""",
                       (now - MAX_AGE, MAX_ENTRIES))
    except (OSError, sqlite3.Error):
        return {"error": "Anbieterprotokoll konnte nicht gespeichert werden."}


def report(export=False):
    try:
        with closing(_connect()) as db:
            rows = db.execute("SELECT ts," + ",".join(FIELDS)
                              + " FROM polls WHERE ts >= ? ORDER BY id DESC", (int(time()) - MAX_AGE,)).fetchall()
        if export:
            directory = Path.home() / "Downloads"
            directory.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(mode="w", newline="", encoding="utf-8", dir=directory,
                                             prefix="OsmSail+-Blitzerquellen-", suffix=".csv", delete=False) as output:
                writer = csv.writer(output, delimiter=";")
                writer.writerow(("timestamp_utc", *FIELDS))
                writer.writerows((datetime.fromtimestamp(row[0], timezone.utc).isoformat(), *row[1:]) for row in rows)
                return {"path": output.name}

        result = []
        for provider in sorted(PROVIDERS):
            recent = [row for row in rows if row[1] == provider and row[2] == "Zielführung"]
            success = [row for row in recent if row[3] in {"ok", "partial"}]
            latest = recent[0] if recent else None
            youngest = next((row[10] for row in success), None)
            lufop_latest = next((dict(zip(("ts", *FIELDS), row)) for row in rows
                                  if provider == "Lufop" and row[1] == provider
                                  and row[3] in {"ok", "partial"} and row[11] is not None), None)
            result.append({"last_freshness": lufop_latest, "provider": provider, "polls": len(recent), "errors": len(recent) - len(success),
                           "partial": sum(row[3] == "partial" for row in success),
                           "near": sum(bool(row[7]) for row in success), "youngest": youngest,
                           "dated": sum(row[8] or 0 for row in success),
                           "fresh": sum(row[9] or 0 for row in success),
                           "last": latest[0] * 1000 if latest else 0})
        return {"summary": result}
    except (OSError, sqlite3.Error):
        return {"error": "Anbieterprotokoll konnte nicht gelesen oder exportiert werden."}
