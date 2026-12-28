"""Generate offline badges with rsvg-convert and the icons/ directory of @mapbox/maki 8.2.0."""
from pathlib import Path
import subprocess
import sys
import xml.etree.ElementTree as ET

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "python"))
from poi_catalog import GROUPS, TYPES

custom = {
    "bench": "M2 3h11v4H2zM1 8h13v2H1zM3 10h2v3H3zM10 10h2v3h-2z",
    "hydrant": "M5 4a2.5 2.5 0 0 1 5 0zM4 5h7v1H4zM5 7h5v5H5zM2 7h2v3H2zM11 7h2v3h-2zM4 12h7v1H4z",
    "caravan": "M1 4h9v2h2l2 3v2H1zM3 5v3h2V5zM6 5v3h2V5zM10 7v2h2l-1-2zM5 11a1.5 1.5 0 1 0 0 .1M12 11a1.5 1.5 0 1 0 0 .1",
}
folder = root / "qml/poi-icons/badges"
folder.mkdir(exist_ok=True)
for key, (_, _, fallback, color) in GROUPS.items():
    for icon in sorted({fallback} | {v[2] for v in TYPES[key].values()}):
        source = Path(sys.argv[1]) / (icon + ".svg")
        if icon in custom:
            body = f'<path fill-rule="evenodd" d="{custom[icon]}"/>'
        elif source.exists():
            body = "".join(ET.tostring(child, encoding="unicode") for child in ET.parse(source).getroot())
        else:
            continue
        svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="48" height="48">
        <circle cx="24" cy="24" r="23" fill="#{color}" stroke="white" stroke-width="2"/>
        <g transform="translate(9 9) scale(2)" fill="white">{body}</g></svg>'''
        subprocess.run(["rsvg-convert", "-o", str(folder / (key + "-" + icon + ".png"))],
                       input=svg.encode(), check=True)
