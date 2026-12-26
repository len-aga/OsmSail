"""Extract named settlements and neighbourhoods from an OSM PBF."""
import sqlite3
import sys
from pathlib import Path

import osmium
from pmtiles_search import normalized


class Places(osmium.SimpleHandler):
    def __init__(self, database):
        super().__init__()
        self.database = database

    def node(self, node):
        kind = node.tags.get("place")
        name = node.tags.get("name")
        if kind in {"city", "town", "village", "hamlet", "suburb", "quarter", "neighbourhood", "locality"} and name and node.location.valid():
            self.database.execute("INSERT INTO places VALUES (?,?,?,?,?)",
                                  (name, normalized(name), kind, node.location.lat, node.location.lon))


def build(extract, database):
    with sqlite3.connect(database) as db:
        db.execute("DROP TABLE IF EXISTS places")
        db.execute("CREATE TABLE places(name TEXT, key TEXT, kind TEXT, lat REAL, lon REAL)")
        Places(db).apply_file(extract)
        db.execute("CREATE INDEX place_name ON places(key)")


if __name__ == "__main__":
    build(sys.argv[1], Path(sys.argv[2]))
