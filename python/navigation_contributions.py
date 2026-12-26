"""Shared helpers for sending explicitly requested community reports."""

from contextlib import closing
import json
import sqlite3
from urllib.request import Request, urlopen

from navigation_preferences import SETTINGS


def identity(name, generate):
    path = SETTINGS.with_name("community-identities.sqlite")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch(mode=0o600, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=3)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS identities (provider TEXT PRIMARY KEY, value TEXT NOT NULL)")
        saved = db.execute("SELECT value FROM identities WHERE provider = ?", (name,)).fetchone()
        if saved is not None:
            return saved[0]
        db.execute("INSERT OR IGNORE INTO identities VALUES (?, ?)", (name, generate()))
        return db.execute("SELECT value FROM identities WHERE provider = ?", (name,)).fetchone()[0]


def post(url, body):
    request = Request(url, data=json.dumps(body).encode(), headers={
        "Content-Type": "application/json", "Accept": "application/json",
    })
    with urlopen(request, timeout=8) as response:
        payload = response.read(64 * 1024 + 1)
    if len(payload) > 64 * 1024:
        raise ValueError("Response too large")
    result = json.loads(payload)
    if not isinstance(result, dict):
        raise ValueError("Unexpected response")
    return result
