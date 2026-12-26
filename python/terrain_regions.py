"""One-degree elevation tiles covering selected regions and German federal states."""

# Tile coverage derived from the medium-resolution deutschlandGeoJSON state boundaries
# (public domain, https://github.com/isellsoap/deutschlandGeoJSON).
REGIONS = {
    'Baden-Württemberg': ((47, (7, 8, 9, 10)), (48, (7, 8, 9, 10)), (49, (8, 9, 10))),
    'Bayern': ((47, (9, 10, 11, 12, 13)), (48, (9, 10, 11, 12, 13)), (49, (9, 10, 11, 12, 13)), (50, (8, 9, 10, 11, 12))),
    'Berlin': ((52, (13,)),),
    'Brandenburg': ((51, (12, 13, 14)), (52, (11, 12, 13, 14)), (53, (11, 12, 13, 14))),
    'Bremen': ((53, (8, 9)),),
    'Hamburg': ((53, (9, 10)),),
    'Hessen': ((49, (7, 8, 9)), (50, (7, 8, 9, 10)), (51, (8, 9, 10))),
    'Mecklenburg-Vorpommern': ((53, (10, 11, 12, 13, 14)), (54, (10, 11, 12, 13, 14))),
    'Niedersachsen': ((51, (9, 10)), (52, (6, 7, 8, 9, 10, 11)), (53, (6, 7, 8, 9, 10, 11))),
    'Nordrhein-Westfalen': ((50, (5, 6, 7, 8)), (51, (5, 6, 7, 8, 9)), (52, (6, 7, 8, 9))),
    'Rheinland-Pfalz': ((48, (8,)), (49, (6, 7, 8)), (50, (6, 7, 8))),
    'Saarland': ((49, (6, 7)),),
    'Sachsen': ((50, (11, 12, 13, 14)), (51, (12, 13, 14, 15))),
    'Sachsen-Anhalt': ((50, (11, 12)), (51, (10, 11, 12, 13)), (52, (10, 11, 12)), (53, (11,))),
    'Schleswig-Holstein': ((53, (8, 9, 10)), (54, (7, 8, 9, 10, 11)), (55, (8,))),
    'Thüringen': ((50, (9, 10, 11, 12)), (51, (9, 10, 11, 12))),
}

# Bounding boxes in whole degrees. Large countries are offered in sections.
# Bounds are south, west, north, east, with exclusive north and east edges.
REGION_BOUNDS = {
    "Österreich": (46, 9, 50, 18),
    "Schweiz": (45, 5, 48, 11),
    "Frankreich · Alpen": (43, 4, 47, 8),
    "Frankreich · Nord": (46, -6, 52, 9),
    "Frankreich · Süd": (42, -2, 47, 8),
    "Italien · Nord": (43, 6, 48, 14),
    "Italien · Mitte": (41, 10, 44, 15),
    "Italien · Süd und Inseln": (35, 8, 42, 19),
    "Niederlande": (50, 3, 54, 8),
    "Belgien und Luxemburg": (49, 2, 52, 7),
    "Tschechien": (48, 12, 52, 19),
    "Polen · Süd": (49, 14, 53, 25),
    "Polen · Nord": (53, 14, 56, 25),
    "Dänemark": (54, 8, 58, 16),
    "Slowenien": (45, 13, 47, 17),
    "Spanien · Pyrenäen": (41, -2, 44, 4),
    "Portugal": (36, -10, 43, -6),
    "Großbritannien · Schottland": (54, -8, 61, 0),
    "Norwegen · Süd": (57, 4, 63, 13),
    "Island": (63, -25, 67, -13),
    "USA · Grand Canyon": (35, -115, 38, -111),
    "Kanada · Banff": (50, -118, 53, -114),
    "Argentinien und Chile · Südpatagonien": (-52, -75, -47, -69),
    "Südafrika · Kapregion": (-35, 17, -31, 22),
    "Nepal · Everest": (26, 85, 30, 89),
    "Japan · Fuji": (34, 137, 37, 140),
    "Australien · Tasmanien": (-44, 144, -39, 149),
    "Neuseeland · Südinsel": (-48, 166, -40, 175),
}

for name, (south, west, north, east) in REGION_BOUNDS.items():
    REGIONS[name] = tuple((latitude, range(west, east)) for latitude in range(south, north))
