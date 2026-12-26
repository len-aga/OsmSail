#!/usr/bin/env python3
"""Build a local address index from the OSM extract used for a PMTiles map."""
import argparse
from pathlib import Path
import sqlite3

import osmium

from pmtiles_search import normalized


class Addresses(osmium.SimpleHandler):
    def __init__(self, database):
        super().__init__()
        self.database = database
        self.rows = []

    def address(self, tags, lat, lon):
        street = tags.get("addr:street") or tags.get("addr:place")
        number = tags.get("addr:housenumber")
        if not street or not number:
            return
        city = tags.get("addr:city", "")
        postcode = tags.get("addr:postcode", "")
        self.rows.append((street, number, city, postcode, normalized(street),
                          normalized(number), normalized(city), lat, lon))
        if len(self.rows) >= 4096:
            self.flush()

    def flush(self):
        self.database.executemany("INSERT INTO addresses VALUES (?,?,?,?,?,?,?,?,?)", self.rows)
        self.rows.clear()

    def node(self, node):
        if node.location.valid():
            self.address(node.tags, node.location.lat, node.location.lon)

    def way(self, way):
        if not way.tags.get("addr:housenumber"):
            return
        points = [node.location for node in way.nodes if node.location.valid()]
        if points:
            self.address(way.tags, sum(p.lat for p in points) / len(points),
                         sum(p.lon for p in points) / len(points))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("extract")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    temporary = args.output.with_suffix(".building")
    try:
        with sqlite3.connect(temporary) as db:
            db.execute("CREATE TABLE addresses(street TEXT, number TEXT, city TEXT, postcode TEXT,"
                       " street_key TEXT, number_key TEXT, city_key TEXT, lat REAL, lon REAL)")
            handler = Addresses(db)
            handler.apply_file(args.extract, locations=True)
            handler.flush()
            db.execute("CREATE INDEX address_street ON addresses(street_key, number_key)")
            print(db.execute("SELECT COUNT(*) FROM addresses").fetchone()[0], "Adressen")
        temporary.replace(args.output)
    finally:
        temporary.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
