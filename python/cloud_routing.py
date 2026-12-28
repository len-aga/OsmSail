"""Cloud routing adapters returning the navigation controller's route format."""
import directions
import json
import math
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from map_geometry import WORLD, project
from navigation_preferences import read

PROFILES = {
    "graphhopper": {"car": "car", "bike": "bike", "foot": "foot"},
    "openrouteservice": {"car": "driving-car", "bike": "cycling-regular", "foot": "foot-walking"},
}


def plan(provider, profile, coordinates, timeout, language="de"):
    language = language if language in directions.LOCALES else "en"
    key = read().get(provider + "_key")
    if not key:
        return {"error": "Für diesen Routenplaner fehlt der API-Schlüssel."}
    points = [[lon, lat] for lat, lon in coordinates]
    mode = PROFILES[provider][profile]
    headers = {"Content-Type": "application/json", "User-Agent": "OsmSail+"}
    if provider == "graphhopper":
        url = "https://graphhopper.com/api/1/route?" + urlencode({"key": key})
        body = {"points": points, "profile": mode, "locale": language,
                "instructions": True, "points_encoded": False}
    else:
        url = f"https://api.openrouteservice.org/v2/directions/{mode}/geojson"
        headers["Authorization"] = key
        body = {"coordinates": points, "language": language, "instructions": True}
    try:
        request = Request(url, data=json.dumps(body).encode(), headers=headers)
        with urlopen(request, timeout=timeout or 8) as response:
            payload = response.read(16 * 1024 ** 2 + 1)
        if len(payload) > 16 * 1024 ** 2:
            raise ValueError
        return convert(provider, profile, json.loads(payload), language)
    except (OSError, KeyError, ValueError, TypeError, IndexError):
        return {"error": "Cloud-Route nicht verfügbar. Bitte API-Schlüssel, Kontingent und Routenpunkte prüfen."}


def convert(provider, profile, data, language="de"):
    if provider == "graphhopper":
        route = data["paths"][0]
        coordinates = route["points"]["coordinates"]
        raw = [(s["interval"][0], s["text"], s["sign"] == 4, s["sign"] == 5)
               for s in route["instructions"]]
        distance, duration = route["distance"], route["time"] / 1000
    else:
        route = data["features"][0]
        coordinates = route["geometry"]["coordinates"]
        segments = route["properties"]["segments"]
        raw = []
        for leg, segment in enumerate(segments):
            for step in segment["steps"]:
                finish = step["type"] == 10
                via = finish and leg < len(segments) - 1
                raw.append((step["way_points"][0], f"{directions.WAYPOINT.get(language, 'Waypoint')} {leg + 1}" if via
                            else step["instruction"], finish and not via, via))
        summary = route["properties"]["summary"]
        distance, duration = summary["distance"], summary["duration"]

    if not 2 <= len(coordinates) <= 150000:
        raise ValueError
    path = []
    offsets = []
    length = 0
    for lon, lat, *_ in coordinates:
        point = project(lat, lon)
        if path:
            length += math.hypot(point[0] - path[-1][0], point[1] - path[-1][1]) * (
                40075016.69 * math.cos(math.radians(lat)) / WORLD)
        path.append(point)
        offsets.append(round(length, 1))
    steps = []
    via_offsets = []
    for index, text, arrival, via in raw:
        if not 0 <= index < len(path):
            raise ValueError
        steps.append({"index": index, "text": text, "arrival": arrival,
                      "action": "via" if via else "arrive" if arrival else "turn",
                      "direction": "", "lanes": [], "ref": "", "previous_ref": ""})
        if via:
            via_offsets.append(offsets[index])
    return {"path": path, "offsets": offsets, "steps": steps, "distance": distance,
            "duration": duration, "profile": profile, "via_offsets": via_offsets}
