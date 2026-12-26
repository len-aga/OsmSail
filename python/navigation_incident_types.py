"""Supported outgoing road report categories."""
OPENBLITZER_TYPES = {
    "mobile_camera", "fixed_camera", "traffic_jam", "accident",
    "roadworks", "hazard", "closure", "visibility",
}
ROADSTR_TYPES = {
    "police": ("police", 4 * 3600),
    "fixed_camera": ("speed_camera", 30 * 86400),
    "traffic_jam": ("traffic_jam", 3600),
    "accident": ("accident", 4 * 3600),
    "roadworks": ("construction", 15 * 86400),
    "hazard": ("hazard", 4 * 3600),
    "closure": ("road_closure", 86400),
}
PROVIDER_TYPES = {
    "OpenBlitzer": OPENBLITZER_TYPES,
    "Roadstr": ROADSTR_TYPES,
    "Lufop": {"mobile_camera"},
}
