# OsmSail 0.1.0 Preview — RPM release 16

**Upgrading from release 12?** Install `harbour-osmsail-0.1.0-16.noarch.rpm` over the existing app. Keep your PMTiles maps, addresses and POIs. You can continue using online routing without rebuilding anything.

## Changes since release 12

- Optional offline routing (beta) for driving, cycling and walking. Includes turn restrictions, roundabout exit numbers and lane guidance where supported by the OSM data. Check local signs. Complex restrictions and long routes can still cause problems.
- Expand regions in the map catalogue, select multiple small areas and follow the build checklist. Builds continue in the background. Turn off **Offline routing** to save time and storage.
- Select POI categories and individual types. Refresh a region’s POIs or routing index independently under **Settings → Maps → Installed maps**.
- Improved GPS animation, POI refresh, terrain shading and road labels. Road names and shields now appear above the route line.
- Reorganised settings, nine interface languages and optional diagnostic logs. OBF support has been removed.

## Adding offline routing to an existing map

Open **Settings → Maps → Installed maps**, select the region and tap **Build routing index**. This downloads the regional OSM extract again and needs extra storage. Index all regions along the route. Select **Offline · PMTiles (Beta)** under **Settings → Navigation → Default routing service**.

## Installation and voice guidance

Install mapboxgl-qml 3.2.2 or newer and qmaplibregl 3.0.0 or newer from [SailfishOS:Chum](https://sailfishos-chum.github.io/), then install the noarch RPM. The source RPM is for rebuilding. Map creation requires ARM64 and Python 3.11.

Building maps can take tens of minutes. The first build downloads Planetiler and Osmium and verifies their checksums. No prebuilt maps or indexes are included.

For spoken directions, install [Speech Note 4.9.1 (ARM64 RPM)](https://github.com/mkiol/dsnote/releases/download/v4.9.1/harbour-dsnote-4.9.1-1.aarch64.rpm). Download a matching Piper TTS voice in Speech Note, then use **Settings → Voice guidance → Test voice** in OsmSail.

See the [README](https://github.com/len-aga/OsmSail/blob/v0.1.0-16/README.md) for setup, attribution and third-party licences. OsmSail is licensed under GPL-3.0-or-later.
