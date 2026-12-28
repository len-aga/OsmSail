"""Address lookup and route planning for the Sailfish preview."""

from functools import lru_cache
import directions as routing_words
import json
import math
import os
import time
from urllib.parse import urlencode

from navigation_camera_drafts import delete as camera_draft_delete, list_drafts as camera_drafts
from navigation_camera_drafts import save as camera_draft_save, send as send_camera_draft
from navigation_camera_log import record as camera_log_record, report as camera_log_report
from navigation_openblitzer import reports_on_route as openblitzer_reports_on_route
from navigation_blitzer import mobile_on_route as blitzer_mobile_on_route
from navigation_preferences import read as read_preferences, settings, update as update_settings, update_extra
from navigation_traffic import check as check_traffic
from navigation_voice import speak, poll as speech_poll, stop as speech_stop, voice_models as speech_voices

from http_request import get
from map_geometry import WORLD, project

from road_info import find_road
from navigation_lufop import cameras as lufop_cameras, check_key as check_lufop_key


def roadstr_mobile_on_route(path):
    from navigation_roadstr import on_route
    return on_route(path, kind=None)


def camera_contribute(lat, lon, actions):
    from concurrent.futures import ThreadPoolExecutor
    from sqlite3 import Error as DatabaseError

    from navigation_camera_log import record
    from navigation_openblitzer import contribute as openblitzer_submit
    from navigation_lufop import submit_mobile as lufop_submit
    from navigation_incident_types import PROVIDER_TYPES

    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return [{"error": "GPS-Position ungültig."}]

    def submit(action):
        provider = action.get("provider")
        confirmation = action.get("id") or ""
        kind = action.get("kind") or ("police" if provider == "Roadstr" else "mobile_camera")
        gone = action.get("gone") is True
        if gone and (not confirmation or provider not in {"OpenBlitzer", "Roadstr"}):
            return {"provider": provider, "error": "Diese Meldung kann nicht als erledigt markiert werden."}
        if kind not in PROVIDER_TYPES[provider]:
            return {"provider": provider, "error": provider + ": Meldungstyp wird nicht unterstützt."}
        if "kind" in action and not confirmation:
            current = camera_report_status(lat, lon, kind, [], [provider])[0]["state"]
            if current == "present":
                return {"provider": provider, "status": provider + ": Meldung bereits vorhanden.", "existing": True}
            if current != "missing":
                return {"provider": provider, "error": provider + ": Vorhandene Meldungen konnten nicht geprüft werden."}
        try:
            if provider == "OpenBlitzer":
                result = (openblitzer_submit(lat, lon, confirmation, kind, gone=True) if gone
                          else openblitzer_submit(lat, lon, confirmation, kind))
            elif provider == "Roadstr":
                from navigation_roadstr import contribute
                result = (contribute(lat, lon, confirmation, kind, gone=True) if gone
                          else contribute(lat, lon, confirmation, kind))
            elif provider == "Lufop" and not confirmation:
                result = lufop_submit(read_preferences().get("lufop_key", ""), lat, lon)
            else:
                return {"error": "Unbekannter Meldeempfänger."}
        except (DatabaseError, OSError, ImportError):
            result = {"error": provider + ": Meldeidentität konnte nicht verwendet werden."}
        record(provider, "Nicht mehr da" if gone else "Bestätigung" if confirmation else "Meldung",
               "error" if result.get("error") else "ok", {})
        return dict(result, provider=provider)

    # The UI sends one explicitly selected action per destination.
    by_provider = {action["provider"]: action for action in actions
                   if isinstance(action, dict) and action.get("provider") in {"OpenBlitzer", "Roadstr", "Lufop"}}
    with ThreadPoolExecutor(max_workers=3) as pool:
        return list(pool.map(submit, by_provider.values()))


def camera_report_status(lat, lon, kind, known, providers=None):
    from concurrent.futures import ThreadPoolExecutor
    from navigation_incident_types import PROVIDER_TYPES
    from navigation_openblitzer import has_report
    from map_geometry import unproject

    def close(point):
        y, x = unproject(*point[:2])
        return math.hypot((y - lat) * 111320,
                          (x - lon) * 111320 * math.cos(math.radians(lat))) <= 100

    preferences = read_preferences()
    key = preferences.get("lufop_key", "")

    def status(provider):
        writable = kind in PROVIDER_TYPES[provider]
        if provider in known:
            return {"provider": provider, "state": "present"}
        if not writable and not (provider == "Lufop" and kind == "fixed_camera" and key):
            return {"provider": provider, "state": "unsupported"}
        if provider == "Lufop" and not preferences.get("lufop_enabled"):
            return {"provider": provider, "state": "disabled"}
        if provider == "Lufop" and not key:
            return {"provider": provider, "state": "no_key"}
        try:
            if provider == "OpenBlitzer":
                present = has_report(lat, lon, kind)
            else:
                if provider == "Roadstr":
                    from navigation_roadstr import on_route
                    result = on_route([project(lat, lon)], kind)
                else:
                    result = lufop_cameras(key, lat, lon)
                present = any(close(point) and (provider != "Lufop" or point[3] == (kind == "mobile_camera"))
                              for point in result.get("points", []))
                if not present and (result.get("error") or result.get("incomplete")):
                    return {"provider": provider, "state": "unknown"}
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            return {"provider": provider, "state": "unknown"}
        return {"provider": provider, "state": "present" if present else "missing" if writable else "unsupported"}

    sources = list(PROVIDER_TYPES) if providers is None else providers
    with ThreadPoolExecutor(max_workers=3) as pool:
        return list(pool.map(status, sources))


def camera_draft_send(identifier):
    return send_camera_draft(identifier, camera_contribute)


def lufop_access(key=""):
    return check_lufop_key(key or read_preferences().get("lufop_key", ""))


def lufop_nearby(lat, lon, key=""):
    return lufop_cameras(key or read_preferences().get("lufop_key", ""), lat, lon)


PHOTON = "https://photon.komoot.io"
OSRM = "https://routing.openstreetmap.de/routed-car"
_last_request = 0


def request_json(url, timeout=None):
    global _last_request
    delay = 1.05 - (time.monotonic() - _last_request)
    if delay > 0:
        time.sleep(delay)
    _last_request = time.monotonic()
    with (get(url) if timeout is None else get(url, timeout=timeout)) as response:
        payload = response.read(16 * 1024 ** 2 + 1)
    if len(payload) > 16 * 1024 ** 2:
        raise ValueError("Die Serverantwort ist zu groß.")
    return json.loads(payload)


@lru_cache(maxsize=32)
def lookup(place, street, number):
    params = {"limit": 8, "lang": "de", "countrycode": "DE"}
    params["postcode" if place.isdecimal() else "city"] = place
    if street:
        params["street"] = street
    if number:
        params["housenumber"] = number
    endpoint = os.environ.get("SAILFISH_NAVIGATION_GEOCODER", PHOTON).rstrip("/")
    data = request_json(endpoint + "/structured?" + urlencode(params), timeout=5)
    results = []
    for feature in data.get("features", []):
        lon, lat = feature["geometry"]["coordinates"]
        props = feature["properties"]
        road = props.get("street") or props.get("name", "")
        address = " ".join(part for part in (road, props.get("housenumber")) if part)
        area = " ".join(part for part in (props.get("postcode"), props.get("city") or props.get("locality")) if part)
        label = ", ".join(dict.fromkeys(part for part in (address, area) if part))
        results.append({"label": label, "lat": lat, "lon": lon,
                        "exact": not number or props.get("housenumber", "").casefold() == number.casefold()})
    return results


def search(place, street, number):
    place, street, number = (field.strip() for field in (place, street, number))
    if not place or (number and not street):
        return {"error": "Bitte Ort oder PLZ und für eine Hausnummer auch die Straße eingeben."}
    try:
        return {"results": lookup(place, street, number)}
    except (OSError, ValueError, KeyError, TypeError):
        return {"error": "Adresssuche nicht erreichbar. Bitte Internetverbindung prüfen."}


def maneuver_text(action, modifier, road, exit_number, language="de"):
    if language in routing_words.PHRASES:
        return routing_words.instruction(action, modifier, road, exit_number, language)
    if language == "en":
        target = f" onto {road}" if road else ""
        if action == "arrive":
            return "Destination reached"
        if action == "depart":
            return f"Start on {road}" if road else "Start route"
        if action in ("roundabout", "rotary", "roundabout turn"):
            return f"Take exit {exit_number} at the roundabout" if exit_number else "Enter the roundabout"
        if action in ("exit roundabout", "exit rotary"):
            return "Exit the roundabout"
        if modifier == "uturn":
            return "Make a U-turn"
        if modifier in ("left", "right", "slight left", "slight right", "sharp left", "sharp right"):
            if action in ("fork", "merge", "on ramp", "off ramp"):
                return f"Keep {modifier.rsplit(' ', 1)[-1]}{target}"
            turn = {"slight left": "Turn slightly left", "slight right": "Turn slightly right",
                    "sharp left": "Turn sharply left", "sharp right": "Turn sharply right"}
            return turn.get(modifier, f"Turn {modifier}") + target
        return f"Continue straight{target}"

    directions = {
        "left": "links", "right": "rechts", "slight left": "leicht links", "slight right": "leicht rechts",
        "sharp left": "scharf links", "sharp right": "scharf rechts", "straight": "geradeaus",
    }
    direction = directions.get(modifier, "")
    if action == "arrive":
        return "Ziel erreicht"
    if action == "depart":
        return "Route beginnen" + (" auf " + road if road else "")
    if action in ("roundabout", "rotary", "roundabout turn"):
        return "Im Kreisverkehr Ausfahrt " + str(exit_number) + " nehmen" if exit_number else "In den Kreisverkehr fahren"
    if action in ("exit roundabout", "exit rotary"):
        return "Kreisverkehr verlassen"
    if modifier == "uturn":
        return "Wenden"
    target = " auf " + road if road else ""
    if action in ("fork", "merge", "on ramp", "off ramp", "end of road"):
        return direction.capitalize() + " halten" + target if direction else "Der Straße folgen" + target
    if direction == "geradeaus" or not direction:
        return "Geradeaus weiter" + target
    return direction.capitalize() + " abbiegen" + target


def maneuver_lanes(step):
    intersections = step.get("intersections") or []
    lanes = intersections[0].get("lanes") or [] if intersections else []
    return [{"directions": lane.get("indications") or ["none"], "valid": lane.get("valid") is True}
            for lane in lanes]


TRAVEL_PROFILES = {
    "car": ("driving", "Autoroute"),
    "bike": ("cycling", "Fahrradroute"),
    "foot": ("walking", "Fußroute"),
}


VALHALLA = "https://valhalla1.openstreetmap.de"
VALHALLA_PROFILES = {"car": "auto", "bike": "bicycle", "foot": "pedestrian"}


def valhalla_url(coordinates, profile, start_bearing, start_radius, language="de"):
    locations = [{"lat": lat, "lon": lon, "type": "break"} for lat, lon in coordinates]
    if profile == "car" and start_bearing is not None and math.isfinite(float(start_bearing)):
        locations[0].update(heading=round(float(start_bearing)) % 360, heading_tolerance=35)
        if start_radius is not None and math.isfinite(float(start_radius)):
            locations[0]["radius"] = round(max(20, min(45, float(start_radius))))
    options = {"locations": locations, "costing": VALHALLA_PROFILES[profile], "format": "osrm",
               "shape_format": "geojson", "language": routing_words.LOCALES.get(language, "en-US")}
    endpoint = os.environ.get("SAILFISH_NAVIGATION_VALHALLA", VALHALLA).rstrip("/")
    return endpoint + "/route?" + urlencode({"json": json.dumps(options, separators=(",", ":"))})


def plan(start_lat, start_lon, target_lat, target_lon, profile="car", start_bearing=None, start_radius=None,
         intermediate=None, *, timeout=None, provider="osrm", language="de"):
    profile = profile if isinstance(profile, str) and profile in TRAVEL_PROFILES else "car"
    route_kind, route_label = TRAVEL_PROFILES[profile]
    try:
        coordinates = [(start_lat, start_lon)]
        coordinates.extend((point["lat"], point["lon"]) for point in (intermediate or []))
        coordinates.append((target_lat, target_lon))
        coordinates = [(float(lat), float(lon)) for lat, lon in coordinates]
        if len(coordinates) > 50:
            return {"error": "Pro Route sind bis zu 50 Punkte einschließlich Start und Ziel möglich."}
        if not all(-90 <= lat <= 90 and -180 <= lon <= 180 for lat, lon in coordinates):
            raise ValueError
        from cloud_routing import PROFILES, plan as cloud_plan
        if provider in PROFILES:
            return cloud_plan(provider, profile, coordinates, timeout, language)
        if provider == "valhalla":
            url = valhalla_url(coordinates, profile, start_bearing, start_radius, language)
        else:
            default = OSRM if profile == "car" else f"https://routing.openstreetmap.de/routed-{profile}"
            env = "SAILFISH_NAVIGATION_ROUTER" if profile == "car" else f"SAILFISH_NAVIGATION_ROUTER_{profile.upper()}"
            endpoint = os.environ.get(env, default).rstrip("/")
            places = ";".join(f"{lon:.6f},{lat:.6f}" for lat, lon in coordinates)
            url = f"{endpoint}/route/v1/{route_kind}/{places}"
            query = {"overview": "false", "steps": "true", "geometries": "geojson", "alternatives": "false"}
            if profile == "car" and start_bearing is not None and math.isfinite(float(start_bearing)):
                suffix = ";" * (len(coordinates) - 1)
                query["bearings"] = f"{round(float(start_bearing)) % 360},35{suffix}"
                if start_radius is not None and math.isfinite(float(start_radius)):
                    query["radiuses"] = f"{round(max(20, min(45, float(start_radius))))}{suffix}"
            url += "?" + urlencode(query)
        data = request_json(url) if timeout is None else request_json(url, timeout=timeout)
        route = data["routes"][0]
        path = []
        steps = []
        offsets = []
        time_offsets = []
        distance = 0.0
        elapsed = 0.0
        previous = None
        via_offsets = []
        previous_ref = ""
        legs = route["legs"]
        if len(legs) != len(coordinates) - 1:
            raise ValueError("Unvollständige Route")
        for leg_index, leg in enumerate(legs):
            intermediate_leg = leg_index < len(legs) - 1
            for step in leg["steps"]:
                maneuver = step["maneuver"]
                action = maneuver["type"]
                references = [ref.replace(" ", "") for ref in (step.get("ref") or "").split(";")]
                reference = next((ref for ref in references if ref.startswith("A") and ref[1:].isdigit()),
                                 references[0])
                start = max(0, len(path) - 1)
                first_new = len(path)
                step_start_distance = distance
                for lon, lat in step["geometry"]["coordinates"]:
                    point = project(lat, lon)
                    if path and point == path[-1]:
                        continue
                    if previous is not None:
                        metres_per_unit = 40075016.69 * math.cos(math.radians(lat)) / WORLD
                        distance += math.hypot(point[0] - previous[0], point[1] - previous[1]) * metres_per_unit
                    path.append(point)
                    offsets.append(round(distance, 1))
                    previous = point
                step_seconds = max(0, float(step.get("duration") or 0))
                step_length = distance - step_start_distance
                for offset in offsets[first_new:]:
                    fraction = (offset - step_start_distance) / step_length if step_length > 0 else 0
                    time_offsets.append(round(elapsed + step_seconds * max(0, min(1, fraction)), 1))
                elapsed += step_seconds
                if action != "depart":
                    at_via = action == "arrive" and intermediate_leg
                    steps.append({"index": start, "arrival": action == "arrive" and not at_via,
                                  "text": f"{routing_words.WAYPOINT.get(language, 'Waypoint')} {leg_index + 1}" if at_via else
                                  maneuver_text(action, maneuver.get("modifier", ""), step.get("name", ""),
                                                maneuver.get("exit"), language),
                                  "action": "via" if at_via else action, "direction": maneuver.get("modifier", ""),
                                  "lanes": maneuver_lanes(step), "ref": reference,
                                  "previous_ref": previous_ref})
                previous_ref = reference
            if intermediate_leg:
                via_offsets.append(round(distance, 1))
        if len(path) < 2:
            return {"error": "Start und Ziel liegen zu nah beieinander."}
        if len(path) > 150000:
            return {"error": "Die Route ist für diese Vorschau zu lang."}
        if not steps or not steps[-1]["arrival"]:
            steps.append({"index": len(path) - 1, "arrival": True, "text": maneuver_text("arrive", "", "", None, language)})
        result = {"path": path, "offsets": offsets, "steps": steps,
                  "distance": route["distance"], "duration": route["duration"], "profile": profile}
        if via_offsets:
            result["via_offsets"] = via_offsets
        if elapsed > 0 and len(time_offsets) == len(path):
            result["time_offsets"] = time_offsets
        return result
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        return {"error": f"Keine {route_label} verfügbar. Bitte Internet, Start und Ziel prüfen."}


def plan_checked(start_lat, start_lon, target_lat, target_lon, profile="car", start_bearing=None,
                 start_radius=None, intermediate=None, preferred="", provider="osrm", language="de"):
    from offline_routing import internet_route_available, motorway_comparison, plan as local_plan

    try:
        coordinates = [(start_lat, start_lon), *((point["lat"], point["lon"]) for point in (intermediate or [])),
                       (target_lat, target_lon)]
        coordinates = [(float(lat), float(lon)) for lat, lon in coordinates]
        if len(coordinates) > 50 or not all(-90 <= lat <= 90 and -180 <= lon <= 180 for lat, lon in coordinates):
            raise ValueError
    except (ValueError, KeyError, TypeError):
        return {"error": "Ungültige Routenpunkte. Pro Route sind bis zu 50 Punkte möglich."}
    profile = profile if profile in TRAVEL_PROFILES else "car"
    provider = provider if provider in ("offline", "osrm", "valhalla", "graphhopper", "openrouteservice") else "osrm"
    locale = {"language": language} if language in routing_words.LOCALES and language != "de" else {}
    online = None
    if provider != "offline" and internet_route_available():
        options = {"provider": "valhalla"} if provider != "osrm" else {}
        online = plan(start_lat, start_lon, target_lat, target_lon, profile, start_bearing, start_radius,
                      intermediate, timeout=8 if provider == "valhalla" else 6, **options, **locale)
    offline = local_plan(coordinates, profile, start_bearing, preferred, **locale)
    if not online or online.get("error"):
        if offline.get("error") and online:
            return {"error": online["error"] + " " + offline["error"]}
        offline.pop("road_sections", None)
        return offline

    online["source"] = "online"
    online["provider"] = provider
    if offline.get("error"):
        online["routing_check"] = "unavailable"
        return online
    reference = motorway_comparison(online, offline)
    offline.pop("road_sections", None)
    if reference:
        online["routing_check"] = "motorway_exit"
        online["routing_reference"] = reference
        online["offline_alternative"] = offline
    else:
        online["routing_check"] = "completed"
    return online


def camera_nearby(path, x, y, radius):
    if not path.lower().endswith(".pmtiles"):
        return []
    from map_geometry import unproject
    from pmtiles_map import services
    lat, lon = unproject(x, y)
    size = radius * 512 * 2**14 / WORLD / 0.9
    rows = services(path, lat, lon, 14, size, size / max(0.01, math.cos(math.radians(lat))), [], only="camera")
    points = []
    for row in rows:
        px, py = project(row["point"][1], row["point"][0])
        if math.hypot(px-x, py-y) <= radius:
            points.append([px, py, "OSM", False])
    return points
