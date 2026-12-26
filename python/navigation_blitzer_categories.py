"""Meldungstypen der öffentlichen Blitzer.de-Karte."""

# Fixed and mobile controls may share a type code. Their installation
# flags distinguish cases such as a camera on a trailer.
CONTROL_TYPES = {
    "0": ("Kontrolle", "K"), "1": ("Blitzer", "M"), "2": ("Ampelblitzer", "R"),
    "3": ("Gewichtskontrolle", "G"), "4": ("Verkehrskontrolle", "P"),
    "5": ("Alkoholkontrolle", "P"), "6": ("Abstandskontrolle", "A"),
    "7": ("Blitzer", "M"), "ts": ("Blitzeranhänger", "T"),
    "11": ("Ampelblitzer", "R"), "12": ("Abschnittskontrolle", "A"),
    "101": ("Abstandskontrolle", "A"), "102": ("Blitzerattrappe", "F"),
    "103": ("Auffahrtskontrolle", "K"), "104": ("Spurkontrolle", "K"),
    "105": ("Einfahrtskontrolle", "K"), "106": ("Fußgängerüberweg", "!"),
    "107": ("Fester Blitzer", "F"), "108": ("Gewichtskontrolle", "G"),
    "109": ("Höhenkontrolle", "H"), "110": ("Ampel- und Geschwindigkeitsblitzer", "R"),
    "111": ("Ampelblitzer", "R"), "112": ("Beginn der Abschnittskontrolle", "A"),
    "113": ("Ende der Abschnittskontrolle", "A"), "114": ("Blitzer im Tunnel", "F"),
    "115": ("Überholverbot", "!"), "117": ("Stationäre Polizeikontrolle", "P"),
}
FIXED_TYPES = {
    code for code in CONTROL_TYPES if code.isdecimal() and int(code) >= 100
}
HAZARD_TYPES = {
    "20": ("tailback", "Stauende", "S"), "21": ("hazard", "Unfall", "U"),
    "22": ("roadwork", "Tagesbaustelle", "B"), "23": ("hazard", "Hindernis", "H"),
    "24": ("hazard", "Rutschgefahr", "G"), "25": ("hazard", "Sichtbehinderung", "V"),
    "26": ("roadwork", "Dauerbaustelle", "B"), "29": ("hazard", "Pannenfahrzeug", "P"),
    "closure": ("closure", "Sperrung", "X"), "vwd": ("police", "Polizeimeldung", "P"),
}
OPTIONS = {
    "fixed": "Feste Blitzer", "trailer": "Teilstationäre Blitzer", "mobile": "Mobile Blitzer",
    "tailback": "Stauenden", "roadwork": "Baustellen", "hazard": "Gefahrenstellen",
    "closure": "Sperrungen", "police": "Polizeimeldungen",
}
OLD_GROUPS = {
    "redlight": "fixed", "section": "fixed", "other": "fixed", "accident": "hazard",
    "obstacle": "hazard", "slippery": "hazard", "visibility": "hazard", "breakdown": "hazard",
}
COLORS = {
    "fixed": "#bc333d", "trailer": "#7f3ab1", "mobile": "#d47722",
    "tailback": "#d47722", "roadwork": "#d47722", "hazard": "#d47722",
    "closure": "#bc333d", "police": "#2875ad",
}


def selected_groups(groups):
    if not isinstance(groups, (tuple, list)):
        return list(OPTIONS)
    wanted = {OLD_GROUPS.get(group, group) for group in groups if isinstance(group, str)}
    return [group for group in OPTIONS if group in wanted]


def type_id(group, label):
    return group + ":" + label


def category_options():
    variants = {group: {} for group in OPTIONS}
    for code in (*CONTROL_TYPES, *HAZARD_TYPES):
        for info in ({}, {"fixed": "1"}, {"partly_fixed": "1"}):
            group, label, symbol = classify_marker(code, info)
            variants[group][label] = {"id": type_id(group, label), "label": label, "symbol": symbol}
    return [{"id": group, "label": label, "types": list(variants[group].values())}
            for group, label in OPTIONS.items()]


def disabled_types(values):
    if not isinstance(values, (tuple, list)):
        return []
    wanted = {value for value in values if isinstance(value, str)}
    return [entry["id"] for option in category_options() for entry in option["types"]
            if entry["id"] in wanted]


def query_codes(groups):
    codes = {code for code, (group, _, _) in HAZARD_TYPES.items() if group in groups}
    if set(groups) & {"mobile", "fixed", "trailer"}:
        codes.update(code for code in CONTROL_TYPES if code not in FIXED_TYPES and code != "ts")
    if "fixed" in groups:
        codes.update(FIXED_TYPES)
    if "trailer" in groups:
        codes.add("ts")
    return sorted(codes)


def classify_marker(code, info):
    if code in HAZARD_TYPES:
        return HAZARD_TYPES[code]
    if code not in CONTROL_TYPES:
        return None
    label, symbol = CONTROL_TYPES[code]
    flags = info if isinstance(info, dict) else {}
    if code in FIXED_TYPES or code in {"11", "12"} or str(flags.get("fixed")) == "1":
        return "fixed", "Fester Blitzer" if label == "Blitzer" else label, "F" if symbol == "M" else symbol
    if code == "ts" or str(flags.get("partly_fixed")) == "1":
        return "trailer", "Blitzeranhänger" if label == "Blitzer" else label, "T" if symbol == "M" else symbol
    return "mobile", "Mobiler Blitzer" if label == "Blitzer" else label, symbol
