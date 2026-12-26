"""OSM tags understood by the offline POI index and map."""
GROUPS = {
    "food": ("restaurant", {
        "amenity": "restaurant cafe fast_food bar pub biergarten food_court ice_cream",
    }),
    "shopping": ("shop", {"shop": "*", "amenity": "marketplace vending_machine"}),
    "pharmacy": ("pharmacy", {"amenity": "pharmacy"}),
    "health": ("hospital", {
        "amenity": "hospital clinic doctors dentist veterinary nursing_home",
        "healthcare": "*", "emergency": "defibrillator",
    }),
    "transit": ("bus", {
        "public_transport": "platform station stop_position",
        "highway": "bus_stop", "railway": "station halt tram_stop subway_entrance",
        "amenity": "bus_station ferry_terminal",
    }),
    "culture": ("museum", {
        "historic": "*", "tourism": "museum gallery artwork attraction viewpoint",
        "amenity": "theatre cinema arts_centre place_of_worship",
    }),
    "tourism": ("lodging", {"tourism": "*"}),
    "leisure": ("park", {"leisure": "*", "sport": "*", "natural": "peak cave_entrance spring"}),
    "charging": ("charging-station", {"amenity": "charging_station"}),
    "public_services": ("information", {
        "amenity": "townhall school university college kindergarten post_office bank atm library police fire_station community_centre",
    }),
    "small_amenities": ("toilet", {
        "amenity": "bench waste_basket recycling toilets drinking_water post_box shelter hunting_stand",
    }),
}
POI_KEYS = ("amenity", "shop", "tourism", "leisure", "historic", "healthcare", "emergency",
            "office", "sport", "craft", "public_transport", "railway", "highway",
            "natural", "man_made", "aeroway", "information")
POINT_TAGS = {
    "highway": {"bus_stop", "speed_camera", "traffic_signals", "crossing", "services", "rest_area"},
    "railway": {"station", "halt", "tram_stop", "subway_entrance", "level_crossing"},
    "natural": {"peak", "cave_entrance", "spring", "waterfall", "tree"},
    "aeroway": {"aerodrome", "terminal", "helipad", "gate"},
    "man_made": {"tower", "lighthouse", "water_tower", "windmill", "works"},
}
ICONS = {"cafe": "cafe", "atm": "bank", "bank": "bank", "school": "school",
         "toilets": "toilet", "information": "information"}


def classify(tags):
    amenity = tags.get("amenity")
    if amenity in ("fuel", "parking"):
        return amenity, amenity, amenity
    for group, (icon, rules) in GROUPS.items():
        for key, values in rules.items():
            value = tags.get(key)
            if value and (values == "*" or value in values.split()):
                return group, value, ICONS.get(value, icon)
    if tags.get("highway") == "speed_camera":
        return "camera", "speed_camera", "information"
    for key in POI_KEYS:
        value = tags.get(key)
        if value and (key not in POINT_TAGS or value in POINT_TAGS[key]):
            return "other_poi", value, "marker"
    return None
