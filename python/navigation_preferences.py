"""Persistent local preferences for voice prompts and live traffic."""

import json
import os
from pathlib import Path
import tempfile

from navigation_blitzer_categories import category_options, disabled_types, selected_groups


SETTINGS = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "osmsail-maplibre" / "preferences.json"


def read():
    try:
        values = json.loads(SETTINGS.read_text(encoding="utf-8"))
        return values if isinstance(values, dict) else {}
    except (OSError, ValueError):
        return {}


def settings():
    values = read()
    return {key: values.get(key) is True for key in ("camera_voice", "traffic")} | {
        "maneuver_voice": values.get("maneuver_voice", True) is True,
        "freedrive_camera_voice": values.get("freedrive_camera_voice", True) is True,
        "graphhopper_key_set": bool(values.get("graphhopper_key")),
        "openrouteservice_key_set": bool(values.get("openrouteservice_key")),
        "heading_up": values.get("heading_up", True) is True,
        "lower_position": values.get("lower_position", True) is True,
        "osm_cameras": values.get("osm_cameras", True) is True,
        "roadstr_enabled": values.get("roadstr_enabled", False) is True,
        "openblitzer_enabled": values.get("openblitzer_enabled", False) is True,
        "blitzer_de_enabled": values.get("blitzer_de_enabled", False) is True,
        "blitzer_de_groups": selected_groups(values.get("blitzer_de_groups")),
        "blitzer_de_disabled_types": disabled_types(values.get("blitzer_de_disabled_types")),
        "blitzer_de_options": category_options(),
        "lufop_enabled": values.get("lufop_enabled", False) is True,
        "lufop_key_set": bool(values.get("lufop_key", "")),
        "traffic_key_set": bool(traffic_key()),
        "show_maneuvers": values.get("show_maneuvers", True) is True,
        "car_keep_screen_on": values.get("car_keep_screen_on", False) is True,
    }


def traffic_key():
    key = os.environ.get("SAILFISH_NAVIGATION_TOMTOM_KEY") or read().get("tomtom_key", "")
    return key.strip() if isinstance(key, str) else ""


def update(maneuver_voice, camera_voice, traffic, show_maneuvers, car_keep_screen_on, new_key, heading_up=False, lower_position=True,
           osm_cameras=True, lufop_enabled=False, lufop_key="", blitzer_de_enabled=False, openblitzer_enabled=False, roadstr_enabled=False, blitzer_de_groups=None, blitzer_de_disabled_types=None):
    values = read()
    values.update(maneuver_voice=bool(maneuver_voice), camera_voice=bool(camera_voice),
                  traffic=bool(traffic), show_maneuvers=bool(show_maneuvers), car_keep_screen_on=bool(car_keep_screen_on))
    values.update(heading_up=bool(heading_up), lower_position=bool(lower_position))
    values.update(osm_cameras=bool(osm_cameras), lufop_enabled=bool(lufop_enabled),
                  blitzer_de_enabled=bool(blitzer_de_enabled), openblitzer_enabled=bool(openblitzer_enabled),
                  roadstr_enabled=bool(roadstr_enabled))
    if blitzer_de_groups is not None:
        values["blitzer_de_groups"] = selected_groups(blitzer_de_groups)
    if blitzer_de_disabled_types is not None:
        values["blitzer_de_disabled_types"] = disabled_types(blitzer_de_disabled_types)
    if lufop_key:
        values["lufop_key"] = str(lufop_key).strip()
    if new_key:
        values["tomtom_key"] = str(new_key).strip()
    return write(values)


def update_extra(name, value):
    values = read()
    if name == "freedrive_camera_voice":
        values[name] = value is True
    elif name in ("graphhopper_key", "openrouteservice_key") and isinstance(value, str) and len(value) <= 512:
        values[name] = value.strip()
    else:
        return {"error": "Ungültige Einstellung."}
    return write(values)


def write(values):
    try:
        SETTINGS.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=SETTINGS.parent, delete=False) as pending:
            path = Path(pending.name)
            try:
                json.dump(values, pending)
                pending.flush()
                os.replace(path, SETTINGS)
            finally:
                path.unlink(missing_ok=True)
    except OSError:
        return {"error": "Einstellungen konnten nicht gespeichert werden."}
    return settings()
