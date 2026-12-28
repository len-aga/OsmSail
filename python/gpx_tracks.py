"""Read GPX tracks and routes, and export the active OsmSail+ route."""

from datetime import datetime
from html import unescape
import math
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
import xml.etree.ElementTree as ET

from map_geometry import WORLD, project, unproject

GPX = "http://www.topografix.com/GPX/1/1"
MAX_BYTES = 16 * 1024 * 1024
MAX_POINTS = 150000
SPEEDS = {"car": 50, "bike": 16, "foot": 4.5}
PROFILE_TYPES = {"car": "driving", "bike": "cycling", "foot": "hiking"}


def profile_for(kind, fallback):
    kind = (kind or "").strip().lower()
    if kind in {"hiking", "walking", "foot", "wandern", "zu fuß"}:
        return "foot"
    if kind in {"cycling", "bike", "bicycle", "mtb", "radfahren", "fahrrad"}:
        return "bike"
    if kind in {"driving", "car", "auto"}:
        return "car"
    return fallback if fallback in SPEEDS else "foot"


def track_geometry(elements, label, profile):
    path, offsets, metadata = [], [], []
    distance = 0.0
    for element in elements:
        lat = float(element.attrib["lat"])
        lon = float(element.attrib["lon"])
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError("GPX enthält ungültige Koordinaten")
        point = project(lat, lon)
        if path and point == path[-1]:
            continue
        if path:
            distance += math.hypot(point[0] - path[-1][0], point[1] - path[-1][1]) * (
                40075016.69 * math.cos(math.radians(lat)) / WORLD)
        elevation = element.findtext("ele")
        stamp = element.findtext("time")
        extra = {}
        if elevation is not None:
            metres = float(elevation)
            if math.isfinite(metres):
                extra["ele"] = metres
        if stamp:
            try:
                datetime.fromisoformat(stamp.replace("Z", "+00:00"))
            except ValueError:
                pass
            else:
                extra["time"] = stamp
        path.append(point)
        offsets.append(round(distance, 1))
        metadata.append(extra)
    if len(path) < 2:
        return None
    return {"path": path, "offsets": offsets, "distance": distance, "profile": profile, "name": label,
            "duration": round(distance * 3.6 / SPEEDS[profile]), "gpx": True, "gpx_points": metadata,
            "steps": [{"index": len(path) - 1, "arrival": True, "text": "Ende des GPX-Tracks"}]}


class InvalidGpx(ValueError):
    pass


def read_gpx(path):
    with path.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise InvalidGpx("Die GPX-Datei ist größer als 16 MB.")
    xml_tags = raw.replace(b"\x00", b"").upper()
    if b"<!DOCTYPE" in xml_tags or b"<!ENTITY" in xml_tags:
        raise InvalidGpx("Die GPX-Datei enthält nicht unterstützte XML-Deklarationen.")
    root = ET.fromstring(raw)
    for node in root.iter():
        if isinstance(node.tag, str):
            node.tag = node.tag.rsplit("}", 1)[-1]
    if root.tag != "gpx":
        raise InvalidGpx("Die Datei ist keine GPX-Datei.")
    return root


def load_caches(filename):
    try:
        root = read_gpx(Path(filename).expanduser())
        waypoints = root.findall("wpt")
        if len(waypoints) > 5000:
            return {"error": "Die GPX-Datei enthält mehr als 5000 Wegpunkte."}
        caches = []
        for point in waypoints:
            lat, lon = float(point.attrib["lat"]), float(point.attrib["lon"])
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                return {"error": "GPX enthält ungültige Koordinaten."}
            cache = point.find(".//cache")
            code = (point.findtext("name") or "").strip()[:80]
            name = (cache.findtext("name") if cache is not None else None) or point.findtext("desc") or code
            description = (cache.findtext("long_description") or cache.findtext("short_description")
                           if cache is not None else point.findtext("cmt"))
            caches.append({"lat": lat, "lon": lon, "code": code, "name": (name or "Wegpunkt").strip()[:160],
                           "kind": (cache.findtext("type") or "") if cache is not None else "",
                           "hint": (cache.findtext("encoded_hints") or "")[:2000] if cache is not None else "",
                           "description": unescape(re.sub(r"<[^>]*>", " ", description or ""))[:12000]})
        return {"caches": caches} if caches else {"error": "Keine Wegpunkte in der GPX-Datei gefunden."}
    except InvalidGpx as error:
        return {"error": str(error)}
    except (OSError, ValueError, KeyError, TypeError, ET.ParseError):
        return {"error": "Die GPX-Datei konnte nicht gelesen werden."}


def load_tracks(filename, fallback="foot"):
    try:
        path = Path(filename).expanduser()
        root = read_gpx(path)
        tracks = []
        total_points = 0
        for item in root:
            if item.tag not in {"trk", "rte"}:
                continue
            label = (item.findtext("name") or path.stem).strip()[:160]
            profile = profile_for(item.findtext("type"), fallback)
            segments = [part.findall("trkpt") for part in item.findall("trkseg")] if item.tag == "trk" else [
                item.findall("rtept")]
            for index, points in enumerate(segments, 1):
                total_points += len(points)
                if total_points > MAX_POINTS:
                    return {"error": "Die GPX-Datei enthält zu viele Streckenpunkte."}
                name = f"{label} · Abschnitt {index}" if len(segments) > 1 else label
                track = track_geometry(points, name, profile)
                if track:
                    if len(tracks) >= 256:
                        return {"error": "Die GPX-Datei enthält zu viele einzelne Track-Abschnitte."}
                    tracks.append(track)
        return {"tracks": tracks} if tracks else {"error": "Keine GPX-Route mit mindestens zwei Punkten gefunden."}
    except InvalidGpx as error:
        return {"error": str(error)}
    except (OSError, ValueError, KeyError, TypeError, ET.ParseError):
        return {"error": "Die GPX-Datei konnte nicht gelesen werden."}


def export_track(route, label="OsmSail+ Route"):
    try:
        points = route.get("path", [])
        if not 2 <= len(points) <= MAX_POINTS:
            return {"error": "Es ist keine exportierbare Route vorhanden."}
        name = (route.get("name") or label or "OsmSail+ Route").strip()[:160] or "OsmSail+ Route"
        root = ET.Element("gpx", {"version": "1.1", "creator": "OsmSail+", "xmlns": GPX})
        track = ET.SubElement(root, "trk")
        ET.SubElement(track, "name").text = name
        ET.SubElement(track, "type").text = PROFILE_TYPES.get(route.get("profile"), "driving")
        segment = ET.SubElement(track, "trkseg")
        extras = route.get("gpx_points", [])
        for i, (x, y) in enumerate(points):
            lat, lon = unproject(x, y)
            node = ET.SubElement(segment, "trkpt", {"lat": f"{lat:.7f}", "lon": f"{lon:.7f}"})
            if i < len(extras):
                for key in ("ele", "time"):
                    if key in extras[i]:
                        ET.SubElement(node, key).text = str(extras[i][key])
        return write_track(root, name)
    except (OSError, ValueError, KeyError, TypeError):
        return {"error": "Der GPX-Track konnte nicht gespeichert werden."}


def write_track(root, name):
    folder = Path.home() / "Downloads"
    folder.mkdir(parents=True, exist_ok=True)
    stem = re.sub(r"[^\w -]+", "_", name).strip(" _-")[:70] or "OsmSail-Route"
    with NamedTemporaryFile(dir=folder, delete=False) as pending:
        temporary = Path(pending.name)
        try:
            ET.ElementTree(root).write(pending, encoding="utf-8", xml_declaration=True)
            pending.close()
            for suffix in range(1, 1000):
                filename = stem if suffix == 1 else f"{stem}-{suffix}"
                target = folder / (filename + ".gpx")
                try:
                    os.link(temporary, target)
                except FileExistsError:
                    continue
                return {"path": str(target)}
        finally:
            temporary.unlink(missing_ok=True)
    return {"error": "Für den GPX-Export ist kein freier Dateiname verfügbar."}
