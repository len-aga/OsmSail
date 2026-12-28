# OsmSail

OsmSail is a native Sailfish OS navigation app with MapLibre rendering, locally generated offline maps, offline address search and route planning for driving, cycling and walking.

## Install

Download the app RPM from [GitHub Releases](https://github.com/len-aga/OsmSail/releases). This preview was tested on the Jolla Phone 2026 and Sony Xperia 10 III with Sailfish OS 5.2. Map building currently requires **ARM64 and Python 3.11**.

Install the MapLibre dependencies from [SailfishOS:Chum](https://sailfishos-chum.github.io/) first. The tested packages were [mapboxgl-qml 3.2.2](https://sailfishos-chum.github.io/pkgs/mapboxgl-qml/) and [qmaplibregl 3.0.0+git2](https://sailfishos-chum.github.io/pkgs/qmaplibregl/). Then open the OsmSail RPM in the Sailfish file manager. The source RPM is available for rebuilding the package.

## Updating from 0.1.0-12

Install the new RPM over the existing app. Keep your PMTiles maps and their address and POI indexes. Offline routing is optional. To add it, open **Settings → Maps → Installed maps**, choose a region and select **Build routing index**. This downloads the region’s OSM data again. OBF files are no longer supported.

## Build an offline map

1. Open **Settings → Maps → Download maps** and expand the country or region. Select one or more areas at the lowest available level. For example, expand Europe → Germany → Baden-Württemberg and select Regierungsbezirk Stuttgart.
2. OsmSail downloads the OpenStreetMap extract from Geofabrik, generates PMTiles and builds address, place and POI indexes. The first build also downloads Planetiler and Osmium from their upstream releases and verifies their checksums. Planetiler alone adds about 105 MB to the first download.
3. You can close OsmSail while the build runs. Reopen **Download maps** to see the current step, elapsed time and any available estimate. **Cancel** stops the current build and its queue.
4. The first installed map is selected automatically. When the map follows GPS, OsmSail can switch to another installed region. Offline address search checks the installed maps.

**Map building takes time.** On the test devices, Stuttgart took about **17 minutes** on an Xperia 10 III and Baden-Württemberg about **40 minutes** on a Jolla Phone 2026. Region size, data density and network speed affect these times. Building also needs temporary storage for the raw extract and intermediate files. Estimates improve after the device has completed a build.

No prebuilt maps or indexes are distributed. Offline map display and address search work once the map has been built. Online routing needs an internet connection.

## Voice guidance with Speech Note and Piper

1. Install [Speech Note 4.9.1 for Sailfish OS (ARM64 RPM)](https://github.com/mkiol/dsnote/releases/download/v4.9.1/harbour-dsnote-4.9.1-1.aarch64.rpm).
2. Open Speech Note and download a **Piper text-to-speech (TTS)** voice matching the language selected in OsmSail, for example an English Piper voice for the default English interface.
3. In OsmSail, open **Settings → Voice guidance → Voice for announcements**, select the voice and tap **Test voice**. Enable **Spoken turn directions** if needed.

Speech synthesis runs on the device after the voice model is installed. Speed camera announcements are off by default. Follow the local rules on using speed camera alerts while driving.

## Diagnostics

Open **Settings → Diagnostics** to enable logging, then save and restart OsmSail. Logging is off by default. Up to ten sessions are stored locally. Check exported logs for personal information before sharing them.

## Build from source

Run `./build-rpm.sh` with `rpmbuild` available. The app RPM and source RPM are written to `dist/`. The MapLibre libraries remain separate package dependencies.

## Data and third-party components

- Map data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), available under ODbL. Regional extracts are provided by [Geofabrik](https://download.geofabrik.de/).
- [MapLibre Native](https://github.com/maplibre/maplibre-native) uses BSD-2-Clause. The [MapboxMap QML bindings](https://github.com/rinigus/mapbox-gl-qml) are available under LGPLv3.
- [Planetiler 0.12.0](https://github.com/onthegomap/planetiler/releases/tag/v0.12.0) uses Apache-2.0. Its launcher contains an OpenJDK runtime with separate [licence notices](https://github.com/onthegomap/planetiler/blob/v0.12.0/NOTICE.md). [Osmium 4.4.0](https://pypi.org/project/osmium/4.4.0/) uses BSD-2-Clause.
- Elevation data comes from [Mapzen Skadi on AWS Open Data](https://registry.opendata.aws/terrain-tiles/). See the [provider attribution and licence details](https://github.com/tilezen/joerd/blob/master/docs/attribution.md).
- [Maki map icons](https://github.com/mapbox/maki) use CC0. Bundled Noto Sans font data is covered by the included SIL Open Font License. Fuel logos retain their respective trademark ownership.
- Speech Note and voice models are installed separately. Consult the licence for each voice model.

## Licence

OsmSail's own source code is licensed under the [GNU General Public License, version 3 or later](LICENSE) (GPL-3.0-or-later). Third-party components retain their respective licences.

## Local routing (experimental)

Turn off **Offline routing** in **Download maps** to save space and build time.
The choice applies to all selected regions and is remembered for future builds.
Maps, search and POIs still work offline. Without a local routing index covering
the route, planning and recalculation require an online routing service.

By default, new builds create a separate `.routing.sqlite` street graph from the same
Geofabrik extract. For an existing map, tap its name in **Installed maps**
and select **Build routing index**. This downloads the region's OSM extract
again and needs additional disk space. The old map, addresses and POIs stay
in place. POI updates are separate and replace the region's POI index only
after successful processing. Removing a region also removes its indexes.

Select **Offline · PMTiles (Beta)** under **Default routing service** to
calculate routes without network requests. Indexed regions can connect via
shared OSM nodes. To refresh an existing routing index, select **Update routing index** on the region page.

The offline router uses mode-specific turn restrictions, including ordered
via ways with unambiguous junctions. It counts accessible exits on mapped
roundabouts and reads directional OSM turn lanes on approach roads. Lane
recommendations depend on available markings. Weekday ranges and simple
time windows use the device's local time at planning. Unsupported conditions
such as public holidays are treated conservatively for bans. Ambiguous
junctions and incomplete relations at extract boundaries can be missed.
Long routes can reach time or memory limits.
Verify suggestions against local signs. Older build times above exclude routing.
