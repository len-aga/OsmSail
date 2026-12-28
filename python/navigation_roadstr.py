"""Roadstr/Roadbeacon road events over public Nostr relays."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
import json
import math
from pathlib import Path
import re
from secrets import token_bytes
import sys
from time import monotonic, time

from navigation_camera_log import mobile_freshness
from navigation_contributions import identity
from navigation_incident_types import ROADSTR_TYPES
from map_geometry import project, unproject
from vendor.roadstr_bip340 import compute_xonly_pubkey, sign_schnorr, verify_schnorr, SECP256K1_ORDER

sys.path.append(str(Path(__file__).with_name("vendor") / "websocket_client-1.9.2-py3-none-any.whl"))
import websocket

RELAYS = ("wss://nos.lol", "wss://relay.primal.net", "wss://relay.damus.io", "wss://nostr.oxtr.dev")
GEOHASH = "0123456789bcdefghjkmnpqrstuvwxyz"
POLICE_LIFETIME = 4 * 3600
RETENTION = 14 * 86400
HEX_ID = re.compile(r"[a-f0-9]{64}")


def geohash(lat, lon, precision):
    bounds = [[-180.0, 180.0], [-90.0, 90.0]]
    coords = [lon, lat]
    bits = 0
    result = []
    for i in range(precision * 5):
        axis = i % 2
        span = bounds[axis]
        midpoint = sum(span) / 2
        right = coords[axis] >= midpoint
        span[int(not right)] = midpoint
        bits = bits * 2 + right
        if i % 5 == 4:
            result.append(GEOHASH[bits])
            bits = 0
    return "".join(result)


def route_cells(path):
    latitude_step = 180 / 1024
    longitude_step = 360 / 1024
    latitudes, longitudes = zip(*(unproject(*point) for point in path))
    south = max(0, math.floor((min(latitudes) - 0.002 + 90) / latitude_step))
    north = min(1023, math.floor((max(latitudes) + 0.002 + 90) / latitude_step))
    west = max(0, math.floor((min(longitudes) - 0.004 + 180) / longitude_step))
    east = min(1023, math.floor((max(longitudes) + 0.004 + 180) / longitude_step))
    if (north - south + 1) * (east - west + 1) > 24:
        raise ValueError("Too many cells")
    return [geohash((y + 0.5) * latitude_step - 90, (x + 0.5) * longitude_step - 180, 4)
            for y in range(south, north + 1) for x in range(west, east + 1)]


def event_hash(event):
    fields = [0, *(event[name] for name in ("pubkey", "created_at", "kind", "tags", "content"))]
    return sha256(json.dumps(fields, ensure_ascii=False, separators=(",", ":")).encode()).digest()


def verified(event, kind, now):
    if not isinstance(event, dict) or event.get("kind") != kind or type(event.get("created_at")) is not int:
        return False
    if not now - RETENTION <= event["created_at"] <= now + 300:
        return False
    tags = event.get("tags")
    if (not isinstance(tags, list) or len(tags) > 32
            or any(not isinstance(tag, list) or any(not isinstance(field, str) for field in tag) for tag in tags)
            or not isinstance(event.get("content"), str)
            or not isinstance(event.get("pubkey"), str) or not HEX_ID.fullmatch(event["pubkey"])
            or not isinstance(event.get("sig"), str) or len(event["sig"]) != 128):
        return False
    try:
        digest = event_hash(event)
        return digest.hex() == event.get("id") and bool(
            verify_schnorr(bytes.fromhex(event["pubkey"]), bytes.fromhex(event["sig"]), digest))
    except (ValueError, AssertionError, UnicodeError):
        return False


def tags_by_name(tags):
    return {entry[0]: entry[1] for entry in tags if len(entry) >= 2}


def _messages(socket, deadline):
    while monotonic() < deadline:
        socket.settimeout(max(0.1, deadline - monotonic()))
        message = socket.recv()
        if not message or len(message) > 256 * 1024:
            raise ValueError("Invalid relay message")
        try:
            value = json.loads(message)
        except ValueError:
            continue
        if isinstance(value, list):
            yield value


def _subscription(socket, name, filters, deadline):
    socket.send(json.dumps(["REQ", name, filters]))
    results = []
    for message in _messages(socket, deadline):
        if len(message) >= 2 and message[1] == name:
            if message[0] == "EOSE":
                socket.send(json.dumps(["CLOSE", name]))
                return results, True
            if message[0] == "CLOSED":
                return results, False
            if message[0] == "EVENT" and len(message) == 3:
                results.append(message[2])
                if len(results) >= filters["limit"]:
                    socket.send(json.dumps(["CLOSE", name]))
                    return results, False
    return results, False


def _read_relay(relay, cells, now, categories, lifetime):
    reports, votes, complete = [], [], False
    try:
        with closing(websocket.create_connection(relay, timeout=3)) as socket:
            deadline = monotonic() + 4
            since = now - max(RETENTION, lifetime)
            reports, complete = _subscription(socket, "reports", {
                "kinds": [1315], "#g": cells, "#t": categories, "since": since, "limit": 96,
            }, deadline)
            reports = [event for event in reports if verified(event, 1315, now)]
            if reports:
                votes, votes_complete = _subscription(socket, "votes", {
                    "kinds": [1316, 1317], "#e": [event["id"] for event in reports], "since": since, "limit": 160,
                }, deadline)
                complete &= votes_complete
    except (OSError, ValueError, websocket.WebSocketException):
        complete = False
    return reports, votes, complete


def _active_reports(reports, votes, now, category="police", lifetime=POLICE_LIFETIME):
    latest = {}
    for vote in votes.values():
        tags = vote["tags"]
        if len(tags) != 2 or any(len(tag) != 2 for tag in tags) or [tag[0] for tag in tags] != ["e", "status"]:
            continue
        target, status = tags[0][1], tags[1][1]
        if target not in reports or vote["created_at"] < reports[target]["created_at"] or status not in {
                "still_there", "no_longer_there"}:
            continue
        key = (target, vote["pubkey"])
        choice = (vote["created_at"], status == "still_there")
        latest[key] = max(choice, latest.get(key, choice))

    for identifier, report in reports.items():
        fields = tags_by_name(report["tags"])
        if fields.get("t") != category or "alt" in fields:
            continue
        try:
            lat, lon = float(fields["lat"]), float(fields["lon"])
            expires_at = int(fields["expiration"])
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                continue
        except (KeyError, ValueError):
            continue
        created = report["created_at"]
        expiry = created + lifetime
        confirmed = created
        balance = 0
        for stamp, yes in sorted(value for (target, _), value in latest.items() if target == identifier):
            if yes:
                expiry = max(expiry, stamp + lifetime)
                confirmed = stamp
            else:
                expiry = min(expiry, stamp)
            if now - stamp < 300:
                balance += 1 if yes else -1
        if now < min(expiry, expires_at) and balance >= 0:
            yield identifier, lat, lon, confirmed


def _speed_corrections(reports, updates):
    latest = {}
    for update in updates:
        fields = tags_by_name(update["tags"])
        target = fields.get("e")
        report = reports.get(target)
        limit = fields.get("maxspeed", "")
        if (report is None or update["pubkey"] != report["pubkey"]
                or update["created_at"] <= report["created_at"]
                or not re.fullmatch(r"[0-9]{1,3}", limit)
                or not 5 <= int(limit) <= 300):
            continue
        candidate = (update["created_at"], update["id"], int(limit))
        latest[target] = max(candidate, latest.get(target, candidate))
    return {target: value[2] for target, value in latest.items()}


def on_route(path, kind="police"):
    if not path:
        return {"points": [], "count": 0}
    try:
        cells = route_cells(path)
    except ValueError:
        return {"error": "Roadstr-Ausschnitt zu groß."}
    now = int(time())
    kinds = ROADSTR_TYPES if kind is None else {kind: ROADSTR_TYPES[kind]}
    categories = [category for category, _ in kinds.values()]
    max_lifetime = max(lifetime for _, lifetime in kinds.values())
    reports, votes, updates, successful = {}, {}, {}, 0
    with ThreadPoolExecutor(max_workers=len(RELAYS)) as pool:
        for entries, replies, complete in pool.map(lambda relay: _read_relay(relay, cells, now, categories, max_lifetime), RELAYS):
            reports.update((event["id"], event) for event in entries)
            votes.update((event["id"], event) for event in replies if verified(event, 1316, now))
            updates.update((event["id"], event) for event in replies if verified(event, 1317, now))
            successful += bool(complete)
    if not successful and not reports:
        return {"error": "Roadstr-Relays liefern gerade keine vollständige Antwort."}
    markers = {
        "police": ("Polizeikontrolle", "P"),
        "fixed_camera": ("Stationärer Blitzer", "F"),
        "traffic_jam": ("Stau", "S"),
        "accident": ("Unfall", "U"),
        "roadworks": ("Baustelle", "B"),
        "hazard": ("Gefahrenstelle", "!"),
        "closure": ("Straßensperrung", "×"),
    }
    limits = _speed_corrections(reports, updates.values())
    points, police_timestamps = [], []
    for report_kind, (category, lifetime) in kinds.items():
        label, symbol = markers[report_kind]
        is_police = report_kind == "police"
        for identifier, lat, lon, confirmed in _active_reports(reports, votes, now, category, lifetime):
            details = {"reportKind": report_kind, "label": label, "symbol": symbol,
                       "hazard": report_kind not in {"police", "fixed_camera"},
                       "color": "#a43339"}
            if identifier in limits:
                details["speedLimit"] = limits[identifier]
            points.append([*project(lat, lon), "Roadstr", is_police, identifier, category, details])
            if is_police:
                police_timestamps.append(datetime.fromtimestamp(confirmed, timezone.utc).isoformat())
    return {"points": points, "count": len(reports), "incomplete": successful < len(RELAYS),
            **mobile_freshness(police_timestamps)}


def signed_event(secret, lat, lon, confirmation, now, report_type="police", *, gone=False):
    public_key, _ = compute_xonly_pubkey(secret)
    if confirmation:
        kind, tags = 1316, [["e", confirmation], ["status", "no_longer_there" if gone else "still_there"]]
    else:
        latitude, longitude = f"{lat:.6f}", f"{lon:.6f}"
        kind = 1315
        tags = [["lat", latitude], ["lon", longitude]]
        tags.extend(["g", geohash(float(latitude), float(longitude), precision)] for precision in (4, 5, 6))
        category, lifetime = ROADSTR_TYPES[report_type]
        tags.extend([["t", category], ["expiration", str(now + max(RETENTION, lifetime))]])
    event = {"pubkey": public_key.hex(), "created_at": now, "kind": kind, "tags": tags, "content": ""}
    digest = event_hash(event)
    event.update(id=digest.hex(), sig=sign_schnorr(secret, digest, token_bytes(32)).hex())
    return event


def _publish(relay, event):
    try:
        with closing(websocket.create_connection(relay, timeout=3)) as socket:
            socket.send(json.dumps(["EVENT", event]))
            for message in _messages(socket, monotonic() + 4):
                if len(message) >= 3 and message[:2] == ["OK", event["id"]]:
                    return message[2] is True
    except (OSError, ValueError, websocket.WebSocketException):
        return False
    return False


def contribute(lat, lon, confirmation, kind="police", *, gone=False):
    if kind not in ROADSTR_TYPES:
        return {"error": "Roadstr unterstützt diesen Meldungstyp nicht."}
    if (gone or confirmation) and not HEX_ID.fullmatch(confirmation):
        return {"error": "Ungültige Roadstr-Meldung."}
    try:
        secret = bytes.fromhex(identity("roadstr", lambda: (1 + int.from_bytes(token_bytes(32), "big")
                                                            % (SECP256K1_ORDER - 1)).to_bytes(32, "big").hex()))
        event = signed_event(secret, lat, lon, confirmation, int(time()), kind, gone=gone)
        with ThreadPoolExecutor(max_workers=len(RELAYS)) as pool:
            acknowledgements = sum(pool.map(lambda relay: _publish(relay, event), RELAYS))
    except (OSError, ValueError, AttributeError):
        return {"error": "Roadstr-Meldung konnte nicht gesendet werden."}
    if not acknowledgements:
        return {"error": "Kein Roadstr-Relay hat den Empfang bestätigt."}
    if gone:
        return {"status": f"Roadstr: „Nicht mehr da“ von {acknowledgements} Relays angenommen."}
    return {"status": f"Roadstr: von {acknowledgements} Relays angenommen."}
