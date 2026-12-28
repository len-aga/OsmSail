#!/usr/bin/env python3
"""Index POIs from the same OSM extract as the offline map."""
import json
from pathlib import Path
import sqlite3
import sys

import osmium

from regional_pois import classify
from poi_catalog import selected, selection_key


class Points(osmium.SimpleHandler):
    def __init__(self, database, hidden):
        super().__init__()
        self.database = database
        self.hidden = set(hidden)

    def category(self, tags):
        item = classify(tags)
        if item and selected(self.hidden, item[0], selection_key(item[0], item[1], tags.get("parking", ""))):
            return item

    def add(self, tags, category, lat, lon):
        group, kind, icon = category
        self.database.execute("INSERT INTO regional_pois VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", (
            lat, lon, group, kind, icon, tags.get("name", ""), tags.get("brand", ""),
            tags.get("parking", ""), tags.get("fee", ""), tags.get("access", ""),
            tags.get("operator", ""), tags.get("opening_hours", "")))

    def node(self, node):
        category = self.category(node.tags)
        if category and node.location.valid():
            self.add(node.tags, category, node.location.lat, node.location.lon)

    def way(self, way):
        category = self.category(way.tags)
        if not category:
            return
        points = [node.location for node in way.nodes if node.location.valid()]
        if points:
            self.add(way.tags, category, sum(p.lat for p in points) / len(points),
                     sum(p.lon for p in points) / len(points))

    def area(self, area):
        if area.from_way():
            return
        category = self.category(area.tags)
        if not category:
            return
        rings = list(area.outer_rings())
        if not rings:
            return
        points = [node.location for node in max(rings, key=len) if node.location.valid()]
        if points:
            self.add(area.tags, category, sum(p.lat for p in points) / len(points),
                     sum(p.lon for p in points) / len(points))


if __name__ == "__main__":
    with sqlite3.connect(sys.argv[2]) as db:
        db.execute("BEGIN")
        db.execute("DROP TABLE IF EXISTS regional_pois")
        db.execute("CREATE TABLE regional_pois(lat REAL, lon REAL, category TEXT, kind TEXT, "
                   "icon TEXT, name TEXT, brand TEXT, parking TEXT, fee TEXT, access TEXT, "
                   "operator TEXT, opening_hours TEXT)")
        hidden = json.loads(Path(sys.argv[3]).read_text()) if len(sys.argv) > 3 else []
        db.execute("CREATE TABLE IF NOT EXISTS poi_selection(excluded TEXT)")
        db.execute("DELETE FROM poi_selection")
        db.execute("INSERT INTO poi_selection VALUES (?)", (json.dumps(hidden),))
        Points(db, hidden).apply_file(sys.argv[1], locations=True)
        db.execute("CREATE INDEX regional_pois_position ON regional_pois(category, lat, lon)")
        db.execute("DROP TABLE IF EXISTS poi_types")
        db.execute("CREATE TABLE poi_types AS SELECT DISTINCT category, kind FROM regional_pois")
        print(db.execute("SELECT category, COUNT(*) FROM regional_pois GROUP BY category").fetchall())
