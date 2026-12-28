"""GeoJSON and style for the optional offline MapLibre map."""

import json
import math
from pathlib import Path

from map_geometry import MARKERS, WORLD, project, unproject
from terrain import frame as terrain_frame


AREAS = {"settlement": "#e9e3db", "business": "#e7dce1", "forest": "#bad4a7",
         "fields": "#efdea9", "meadow": "#d9e7ad", "scrub": "#c5d6a5", "orchard": "#d1dfae",
         "green": "#c5e1b8", "sports": "#a7d2ab", "wetland": "#b2d8d1",
         "water": "#89c4d6", "building": "#c9b9a7"}
LINES = {"path": ("#b2a18c", 1), "road": ("#ffffff", 3),
         "main": ("#f7cd75", 5), "motorway": ("#f3b363", 6),
         "river": ("#89c4d6", 2), "rail": ("#81828a", 1.2)}
ROAD_WIDTHS = {"road": (5, 2.5), "main": (8, 4), "motorway": (11, 4)}


PLACE_PRIORITY = {kind: index for index, kind in enumerate(
    ("city", "town", "village", "suburb", "hamlet", "quarter", "neighbourhood", "square"))}


def to_features(rows, x, y, zoom, width, height, *, building_numbers=False):
    units = WORLD / (256 * 2 ** zoom)
    span_x, span_y = width * units, height * units
    left, top = x - span_x / 2, y - span_y / 2
    def coordinates(u, v):
        px, py = left + u * span_x, top + v * span_y
        lat, lon = unproject(px, py)
        return [round(lon, 7), round(lat, 7)]

    features = []
    for kind, path, name, *extra in rows:
        if kind not in AREAS and kind not in LINES and kind not in MARKERS:
            continue
        coords = [coordinates(x, y)
                  for x, y in zip(path[::2], path[1::2])]
        if kind in AREAS:
            if len(coords) < 3 or len({tuple(point) for point in coords}) < 3:
                continue
            if coords[0] != coords[-1]:
                coords.append(coords[0])
            geometry = {"type": "Polygon", "coordinates": [coords]}
        elif kind in MARKERS and coords:
            geometry = {"type": "Point", "coordinates": coords[0]}
        elif len(coords) >= 2:
            geometry = {"type": "LineString", "coordinates": coords}
        else:
            continue
        road_kind = "motorway" if kind == "main" and extra and extra[0] == "motorway" else kind
        properties = {"kind": road_kind, "name": name or ""}
        if kind in ("main", "road") and len(extra) > 1 and extra[0] in ("motorway", "rural") and extra[1]:
            properties["ref"] = "".join(extra[1].split())
            properties["shield"] = extra[0]
        if kind in {"fuel", "parking"} and extra:
            properties.update(extra[0])
        if kind == "building":
            properties["height"] = extra[0] if extra else 8
        if kind == "place":
            properties["rank"] = PLACE_PRIORITY.get(extra[0], 7) if extra else 7
        features.append({"type": "Feature", "geometry": geometry, "properties": properties})
        if kind == "building" and building_numbers and name:
            vertices = coords[:-1]
            lon, lat = (sum(axis) / len(vertices) for axis in zip(*vertices))
            features.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [lon, lat]},
                             "properties": {"kind": "number", "name": name}})
    return features


def terrain_features(x, y, zoom, width, height, contours, hillshade):
    terrain = terrain_frame(x, y, zoom, width, height, contours, hillshade)
    if not terrain:
        return []
    units = WORLD / (256 * 2 ** zoom)
    span_x, span_y = width * units, height * units
    left, top = x - span_x / 2, y - span_y / 2

    def coordinate(px, py):
        return list(reversed(unproject(left + px * span_x, top + py * span_y)))

    features = []
    dx, dy = terrain["cell"]
    for tone, runs in terrain["shade"]:
        polygons = []
        for px, py, run in zip(runs[::3], runs[1::3], runs[2::3]):
            right, bottom = px + run * dx, py + dy
            polygons.append([[coordinate(px, py), coordinate(right, py), coordinate(right, bottom),
                              coordinate(px, bottom), coordinate(px, py)]])
        features.append({"type": "Feature", "properties": {"kind": "shade",
                         "opacity": abs(tone) * (.014 if tone < 0 else .019), "color": "#30251a" if tone < 0 else "#fff8e8"},
                         "geometry": {"type": "MultiPolygon", "coordinates": polygons}})
    for level, major, points in terrain["contours"]:
        lines = [[coordinate(*points[i:i + 2]), coordinate(*points[i + 2:i + 4])]
                 for i in range(0, len(points), 4)]
        features.append({"type": "Feature", "properties": {"kind": "contour", "height": level,
                         "major": major}, "geometry": {"type": "MultiLineString", "coordinates": lines}})
    return features


def zoom_width(metres, minimum, latitude, inset=0):
    # MapLibre zoom uses 512 logical pixels per tile.
    metres_per_pixel = 40075016.69 * math.cos(math.radians(latitude)) / 512
    stops = []
    for zoom in (8, 12, 14, 15, 16, 17, 18, 19, 20):
        width = max(minimum, metres * 2 ** zoom / metres_per_pixel) + inset
        stops.extend((zoom, round(width, 2)))
    return ["interpolate", ["exponential", 2], ["zoom"], *stops]


def style(latitude=48.918, live=False):
    pin_layout = {
        "icon-anchor": "bottom", "icon-pitch-alignment": "viewport",
        "icon-rotation-alignment": "viewport", "icon-allow-overlap": True,
        "icon-ignore-placement": True, "text-ignore-placement": True,
        "text-allow-overlap": True, "text-font": ["Noto Sans Regular"],
        "text-pitch-alignment": "viewport", "text-rotation-alignment": "viewport",
        "text-size": 18, "text-offset": [0, -2.39],
    }
    layers = [{"id": "background", "type": "background", "paint": {"background-color": "#f4f0e7"}}]
    for kind, color in AREAS.items():
        layers.append({"id": kind, "type": "fill", "source": "overlays",
                       "filter": ["==", "kind", kind], "paint": {"fill-color": color}})
        if kind == "building":
            layers[-1]["paint"]["fill-outline-color"] = "#a99c8b"
        if live and kind in ("forest", "fields"):
            layers.append({"id": kind + "-pattern", "type": "fill", "source": "overlays", "minzoom": 13,
                           "filter": ["==", "kind", kind],
                           "paint": {"fill-pattern": kind + "-pattern", "fill-antialias": False}})
    if live:
        layers.extend([
            {"id": "terrain-shade", "type": "fill", "source": "overlays", "filter": ["==", "kind", "shade"],
             "paint": {"fill-color": ["get", "color"], "fill-opacity": ["get", "opacity"], "fill-antialias": False}},
            {"id": "terrain-contours", "type": "line", "source": "overlays", "filter": ["==", "kind", "contour"],
             "paint": {"line-color": "#805b3d", "line-opacity": 0.8,
                       "line-width": ["case", ["==", ["get", "major"], True], 1.9, 0.95]}},
        ])
    for kind, (color, width) in LINES.items():
        if kind in ROAD_WIDTHS:
            width = zoom_width(*ROAD_WIDTHS[kind], latitude)
        paint = {"line-color": color, "line-width": width}
        if kind == "path":
            paint.update({"line-width": zoom_width(1, 1, latitude), "line-dasharray": [3, 2]})
        layers.append({"id": kind, "type": "line", "source": "overlays",
                       "filter": ["==", "kind", kind], "layout": {"line-join": "round"},
                       "paint": paint})
    layers.extend([
        {"id": "test-route", "type": "line", "source": "overlays", "filter": ["==", "kind", "route"],
         "layout": {"line-cap": "round", "line-join": "round"},
         "paint": {"line-color": "#2468dc", "line-width": zoom_width(3.5, 1.75, latitude), "line-opacity": 0.88}},
        {"id": "buildings-3d", "type": "fill-extrusion", "source": "overlays", "minzoom": 16,
         "filter": ["==", "kind", "building"], "layout": {"visibility": "none"},
         "paint": {"fill-extrusion-color": "#bd9d81", "fill-extrusion-height": ["get", "height"],
                   "fill-extrusion-opacity": 0.30}},
        {"id": "street-names", "type": "symbol", "source": "overlays", "minzoom": 15,
         "filter": ["all", ["in", "kind", "road", "main", "motorway"], ["!=", "name", ""]],
         "layout": {"symbol-placement": "line-center", "text-field": "{name}",
                    "text-rotation-alignment": "map", "text-pitch-alignment": "map",
                    "text-keep-upright": True, "text-max-angle": 48, "text-padding": 1,
                    "text-size": ["interpolate", ["linear"], ["zoom"], 15, 30, 18, 38, 20, 43],
                    "text-font": ["Noto Sans Regular"]},
         "paint": {"text-color": "#202833", "text-halo-color": "#fffdf8", "text-halo-width": 2.4}},
    ])
    for kind, color, zoom in (("motorway", "#ffffff", 11), ("rural", "#252a32", 13)):
        layers.append({
            "id": "road-shields-" + kind, "type": "symbol",
            "source": "road-shields" if live else "overlays", "minzoom": zoom,
            "filter": ["==", "shield", kind],
            "layout": {"symbol-placement": "point" if live else "line", "symbol-spacing": 850,
                       "text-field": "{ref}", "text-font": ["Noto Sans Regular"], "text-size": 29,
                       "text-rotation-alignment": "viewport", "text-pitch-alignment": "viewport",
                       "icon-image": "shield-" + kind, "icon-text-fit": "both",
                       "icon-text-fit-padding": [4, 9, 4, 9],
                       "icon-rotation-alignment": "viewport", "icon-pitch-alignment": "viewport"},
            "paint": {"text-color": color},
        })
    sources = {"overlays": empty_source()}
    if live:
        sources.update({name: empty_source() for name in ("active-route", "moving-fix", "terrain-lines", "cameras", "incidents", "dwd-alerts", "route-markers", "road-shields")})
        route = next(layer for layer in layers if layer["id"] == "test-route")
        route.update({"id": "active-route", "source": "active-route"})
        layers.insert(layers.index(route), dict(route, id="route-leading-segment", source="moving-fix"))
        next(layer for layer in layers if layer["id"] == "terrain-contours")["source"] = "terrain-lines"
        street_names = next(layer for layer in layers if layer["id"] == "street-names")
        layers.remove(street_names)
        layers.insert(layers.index(route) + 1, street_names)
        poi_kinds = ["food", "pharmacy", "transit", "culture"]
        layers.extend([
            {"id": "poi-signs", "type": "symbol", "source": "overlays", "minzoom": 14,
             "filter": ["in", "kind", "parking", "fuel"],
             "layout": {"icon-image": ["case", ["==", ["get", "kind"], "parking"],
                                       ["match", ["get", "parking_type"], "garage", "poi-parking-garage",
                                        "underground", "poi-parking-underground", "surface", "poi-parking",
                                        "poi-parking-unknown"],
                                       ["==", ["coalesce", ["get", "fuel_logo"], ""], ""], "poi-fuel",
                                       ["concat", "poi-fuel-", ["to-string", ["get", "fuel_logo"]]]],
                        "icon-pitch-alignment": "viewport", "icon-rotation-alignment": "viewport",
                        "icon-size": 1.90, "icon-allow-overlap": True, "icon-ignore-placement": True}},
            {"id": "dkv-badges", "type": "symbol", "source": "overlays", "minzoom": 14,
             "filter": ["all", ["==", "kind", "fuel"], ["==", "dkv", True]],
             "layout": {"icon-image": "dkv-badge", "icon-size": 1.12, "icon-offset": [31, -18],
                        "icon-pitch-alignment": "viewport", "icon-rotation-alignment": "viewport",
                        "icon-allow-overlap": True, "icon-ignore-placement": True}},
            {"id": "map-place-names", "type": "symbol", "source": "overlays",
             "filter": ["==", "kind", "place"],
             "layout": {"text-field": "{name}",
                        "text-size": ["match", ["get", "rank"], 0, 52, 1, 43, 2, 35, 29],
                        "symbol-sort-key": ["get", "rank"], "text-padding": 6,
                        "text-font": ["Noto Sans Regular"]},
             "paint": {"text-color": "#222933", "text-halo-color": "#fff", "text-halo-width": 3}},
            {"id": "house-numbers", "type": "symbol", "source": "overlays", "minzoom": 17.5,
             "filter": ["==", "kind", "number"],
             "layout": {"text-field": "{name}", "text-size": ["interpolate", ["linear"], ["zoom"], 17.5, 28, 20, 34], "text-padding": 1,
                        "text-rotation-alignment": "viewport", "text-pitch-alignment": "viewport",
                        "text-font": ["Noto Sans Regular"]},
             "paint": {"text-color": "#463d36", "text-halo-color": "#463d36", "text-halo-width": 0.85}},
            {"id": "poi-shadow", "type": "circle", "source": "overlays", "minzoom": 14,
             "filter": ["in", "kind", *poi_kinds],
             "paint": {"circle-radius": 37, "circle-color": "#47351b", "circle-opacity": 0.30,
                       "circle-blur": 0.35, "circle-translate": [1, 3]}},
            {"id": "poi", "type": "circle", "source": "overlays", "minzoom": 14,
             "filter": ["in", "kind", *poi_kinds],
             "paint": {"circle-radius": 35, "circle-stroke-width": 3, "circle-stroke-color": "#fff7e6",
                       "circle-color": ["match", ["get", "kind"], "food", "#ba6135", "pharmacy", "#ad4876",
                                        "transit", "#35869e", "#428e59"]}},
            {"id": "poi-symbol", "type": "symbol", "source": "overlays", "minzoom": 14,
             "filter": ["in", "kind", *poi_kinds],
             "layout": {"text-field": ["match", ["get", "kind"], "food", "G",
                                      "pharmacy", "+", "transit", "H", "K"],
                        "text-font": ["Noto Sans Regular"], "text-size": 36, "text-allow-overlap": True},
             "paint": {"text-color": "#fff"}},
            {"id": "fixed-camera-symbol", "type": "symbol", "source": "overlays", "minzoom": 13,
             "filter": ["==", "kind", "camera"],
             "layout": {**pin_layout, "icon-image": "osm-camera-pin", "icon-size": 1.78}},
            {"id": "online-cameras", "type": "circle", "source": "cameras", "minzoom": 12,
             "filter": ["==", "pin", ""],
             "paint": {"circle-radius": 35, "circle-color": ["get", "color"],
                       "circle-stroke-width": 3, "circle-stroke-color": "#fff"}},
            {"id": "online-camera-symbols", "type": "symbol", "source": "cameras", "minzoom": 12,
             "filter": ["==", "pin", ""],
             "layout": {"text-field": "{symbol}", "text-font": ["Noto Sans Regular"],
                        "text-size": 35, "text-allow-overlap": True}, "paint": {"text-color": "#fff"}},
            {"id": "blitzer-de-pins", "type": "symbol", "source": "cameras", "minzoom": 12,
             "filter": ["!=", "pin", ""],
             "layout": {**pin_layout, "icon-image": "{pin}", "icon-size": 1.90,
                        "text-field": "{symbol}", "text-size": 31, "text-offset": [0, -2.7]},
             "paint": {"text-color": "#172330"}},
            {"id": "incident-outline", "type": "line", "source": "incidents", "filter": ["==", "kind", "line"],
             "layout": {"line-cap": "round", "line-join": "round"},
             "paint": {"line-width": zoom_width(8.4, 12, latitude, inset=2),
                       "line-color": "#ffffff", "line-opacity": 0.78}},
            {"id": "incident-lines", "type": "line", "source": "incidents", "filter": ["==", "kind", "line"],
             "layout": {"line-cap": "round", "line-join": "round"},
             "paint": {"line-width": zoom_width(8.4, 12, latitude), "line-color": ["get", "color"],
                       "line-opacity": 0.78}},
            {"id": "incident-markers", "type": "circle", "source": "incidents", "filter": ["==", "kind", "point"],
             "paint": {"circle-radius": 10, "circle-color": ["get", "color"],
                       "circle-stroke-color": "#fff", "circle-stroke-width": 2}},
            {"id": "incident-symbol", "type": "symbol", "source": "incidents", "filter": ["==", "kind", "point"],
             "layout": {"text-field": "{symbol}", "text-size": 15, "text-font": ["Noto Sans Regular"],
                        "text-allow-overlap": True}, "paint": {"text-color": "#fff"}},
        ])
        for incident_id in ("incident-outline", "incident-lines"):
            incident_layer = next(layer for layer in layers if layer["id"] == incident_id)
            layers.remove(incident_layer)
            layers.insert(layers.index(route), incident_layer)
        route_index = next(index for index, layer in enumerate(layers) if layer["id"] == "active-route")
        layers[route_index:route_index] = [
            {"id": "dwd-alert-fill", "type": "fill", "source": "dwd-alerts",
             "paint": {"fill-color": ["get", "color"],
                       "fill-opacity": ["case", ["==", ["get", "onRoute"], True], 0.23, 0.13]}},
            {"id": "dwd-alert-border", "type": "line", "source": "dwd-alerts",
             "paint": {"line-color": ["get", "color"],
                       "line-width": ["case", ["==", ["get", "onRoute"], True], 3, 1.5],
                       "line-opacity": 0.74}},
        ]
        layers.extend([
            {"id": "route-marker-circle", "type": "circle", "source": "route-markers",
             "filter": ["!in", "marker", "C", "F"],
             "paint": {"circle-radius": 19, "circle-color": ["get", "color"],
                       "circle-stroke-width": 3, "circle-stroke-color": "#fff"}},
            {"id": "route-marker-label", "type": "symbol", "source": "route-markers",
             "filter": ["!in", "marker", "C", "F"],
             "layout": {"text-field": "{marker}", "text-font": ["Noto Sans Regular"], "text-size": 21,
                        "text-allow-overlap": True, "text-ignore-placement": True},
             "paint": {"text-color": "#fff"}},
            {"id": "geocache-pins", "type": "symbol", "source": "route-markers",
             "filter": ["==", "marker", "C"],
             "layout": {**pin_layout, "icon-image": "geocache-pin", "icon-size": 2.05, "text-size": 28,
                        "text-offset": [0, -3.35], "text-field": "C"},
             "paint": {"text-color": "#fff"}},
        ])
        layers.append({"id": "destination", "type": "circle", "source": "active-route",
                       "filter": ["==", "kind", "destination"],
                       "paint": {"circle-radius": 11, "circle-color": "#c52c3b",
                                 "circle-stroke-color": "#fff", "circle-stroke-width": 3}})
        layers.append({"id": "gps", "type": "circle", "source": "moving-fix",
                       "filter": ["==", "kind", "position"],
                       "paint": {"circle-radius": 9, "circle-color": "#0876d2",
                                 "circle-stroke-color": "#fff", "circle-stroke-width": 3}})
    return {"version": 8, "sources": sources, "layers": layers}


def empty_source():
    return {"type": "geojson", "data": {"type": "FeatureCollection", "features": []}}


def live_style(latitude, path=""):
    base = style(latitude, True)
    if path.lower().endswith(".pmtiles"):
        from pmtiles_map import style as regional_style
        return regional_style(path, base)
    return base


def regional_overlays(path, latitude, longitude, zoom, width, height, hidden, contours, hillshade, tilted=False):
    return {"points": regional_services(path, latitude, longitude, zoom, width, height, hidden),
            "terrain": regional_terrain(latitude, longitude, zoom, width, height, contours, hillshade, tilted)}


def regional_terrain(latitude, longitude, zoom, width, height, contours, hillshade, tilted=False):
    if not (contours or hillshade):
        return []
    x, y = project(latitude, longitude)
    terrain_zoom = max(8, min(20, int(zoom + 1.5)))
    # Cover the rotated viewport and the much larger footprint of a tilted camera.
    size = math.ceil(math.hypot(width, height) * (4 if tilted else 1.2) * 2 ** (terrain_zoom - zoom - 1))
    return terrain_features(x, y, terrain_zoom, size, size, contours, hillshade)


def contour_data(latitude, longitude, zoom, width, height, tilted):
    features = regional_terrain(latitude, longitude, zoom, width, height, True, False, tilted)
    return json.dumps({"type": "FeatureCollection", "features": features}, separators=(",", ":"), allow_nan=False)


def regional_services(path, latitude, longitude, zoom, width, height, hidden):
    from pmtiles_map import services
    return services(path, latitude, longitude, zoom, width, height, hidden)


def regional_poi(path, zoom, latitude, longitude, pin_latitude, pin_longitude, hidden):
    from pmtiles_map import pick_poi
    return pick_poi(path, zoom, latitude, longitude, pin_latitude, pin_longitude, hidden)


def visible_poi_rows(rows, hidden):
    if not hidden:
        return rows
    result = []
    for row in rows:
        kind, point, name, *extra = row
        if kind in hidden:
            continue
        if kind == "parking" and "parking_" + (extra[0].get("parking_type", "unknown") if extra else "unknown") in hidden:
            continue
        if kind == "fuel" and extra and "dkv" in hidden:
            if extra[0].get("dkv_only"):
                continue
            row = [kind, point, name, {**extra[0], "dkv": False}]
        result.append(row)
    return result


def regional_map_at(preferred, latitude, longitude):
    from pmtiles_map import map_at
    return map_at(preferred, latitude, longitude)
