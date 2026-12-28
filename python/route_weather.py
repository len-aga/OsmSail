"""Open-Meteo hourly weather at estimated points in an OsmSail+ trip."""

from bisect import bisect_left, bisect_right
from functools import lru_cache
import json
import math
from time import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from map_geometry import unproject

URL = "https://api.open-meteo.com/v1/forecast"
VARIABLES = ("temperature_2m", "precipitation_probability", "precipitation", "weather_code", "wind_gusts_10m")


def sample_route(route, progress):
    path, offsets = route["path"], route["offsets"]
    if len(path) < 2 or len(path) != len(offsets) or offsets[-1] <= 0:
        return []
    duration = max(0, route["duration"])
    times = route.get("time_offsets", [])
    timed = len(times) == len(path) and times[-1] > 0
    start = min(offsets[-1], max(0, progress))
    length = offsets[-1] - start
    if length <= 0:
        return []
    intervals = min(6, max(1, math.ceil(length / 30000)))

    def sample(distance):
        index = min(len(path) - 2, bisect_right(offsets, distance) - 1)
        index = max(0, index)
        width = offsets[index + 1] - offsets[index]
        fraction = (distance - offsets[index]) / width if width > 0 else 0
        x, y = (a + (b - a) * fraction for a, b in zip(path[index], path[index + 1]))
        elapsed = (times[index] + (times[index + 1] - times[index]) * fraction
                   if timed else duration * distance / offsets[-1])
        return unproject(x, y), elapsed

    _, start_seconds = sample(start)
    points = []
    for i in range(intervals + 1):
        distance = start + length * i / intervals
        (lat, lon), elapsed = sample(distance)
        points.append((round(lat, 4), round(lon, 4), round(distance - start), max(0, elapsed - start_seconds)))
    return points


@lru_cache(maxsize=12)
def download(locations, days, cache_period):
    query = urlencode({
        "latitude": ",".join(str(point[0]) for point in locations),
        "longitude": ",".join(str(point[1]) for point in locations),
        "hourly": ",".join(VARIABLES),
        "timezone": "GMT", "timeformat": "unixtime", "forecast_days": days,
    })
    request = Request(f"{URL}?{query}", headers={"User-Agent": "OsmSail+/route-weather"})
    with urlopen(request, timeout=8) as response:
        payload = response.read(2 * 1024 * 1024 + 1)
    if len(payload) > 2 * 1024 * 1024:
        raise ValueError("Wetterantwort zu groß")
    reports = json.loads(payload)
    if not isinstance(reports, list) or len(reports) != len(locations):
        raise ValueError("Unvollständige Wettervorhersage")
    return reports, int(time())


def weather_text(code):
    if code == 0:
        return "Klar"
    if code in {1, 2}:
        return "Teils bewölkt"
    if code == 3:
        return "Bedeckt"
    if code in {45, 48}:
        return "Nebel"
    if code in {51, 53, 55}:
        return "Nieselregen"
    if code in {56, 57, 66, 67}:
        return "Gefrierender Regen"
    if code in {61, 63, 65, 80, 81, 82}:
        return "Regen"
    if code in {71, 73, 75, 77, 85, 86}:
        return "Schnee"
    if code in {95, 96, 99}:
        return "Gewitter"
    return "Wetterlage offen"


def predict(route, progress=0):
    try:
        points = sample_route(route, progress)
        if not points:
            return {"error": "Plane zuerst eine Route."}
        now = int(time())
        days = max(2, min(16, math.ceil((now % 86400 + points[-1][3] + 3600) / 86400)))
        data, downloaded = download(tuple((lat, lon) for lat, lon, _, _ in points), days, now // 600)
        forecasts = []
        for i, ((_, _, distance, elapsed), report) in enumerate(zip(points, data)):
            arrival = round(now + elapsed)
            hourly = report["hourly"]
            index = bisect_left(hourly["time"], arrival)
            if index >= len(hourly["time"]):
                raise ValueError("Fahrt liegt außerhalb der Vorhersage")
            values = {var: hourly[var][index] for var in VARIABLES}
            if all(value is None for value in values.values()):
                continue
            forecasts.append({
                "arrival": arrival, "distance": distance, "temperature": values["temperature_2m"],
                "probability": values["precipitation_probability"], "rain": values["precipitation"],
                "gusts": values["wind_gusts_10m"], "summary": weather_text(values["weather_code"]),
                "position": "Start" if i == 0 else "Ziel" if i == len(points) - 1 else "",
            })
        return {"points": forecasts, "downloaded": downloaded}
    except (OSError, ValueError, TypeError, KeyError, IndexError, OverflowError):
        return {"error": "Die Fahrtvorhersage ist zurzeit nicht verfügbar."}
