# OsmSail

OsmSail is a native Sailfish OS navigation app with MapLibre rendering, locally generated offline maps, offline address search and route planning for driving, cycling and walking.

## Install

Download the app RPM from [GitHub Releases](https://github.com/len-aga/OsmSail/releases). This preview was tested on the Jolla Phone 2026 and Sony Xperia 10 III with Sailfish OS 5.2. Map building currently requires **ARM64 and Python 3.11**.

Install the MapLibre dependencies from [SailfishOS:Chum](https://sailfishos-chum.github.io/) first. The tested packages were [mapboxgl-qml 3.2.2](https://sailfishos-chum.github.io/pkgs/mapboxgl-qml/) and [qmaplibregl 3.0.0+git2](https://sailfishos-chum.github.io/pkgs/qmaplibregl/). Then open the OsmSail RPM in the Sailfish file manager. The source RPM is available for rebuilding the package.

## Build an offline map

1. Open **Settings → Download maps** and select a region. Start with a small region if you want to test the setup.
2. OsmSail downloads the OpenStreetMap extract from Geofabrik, generates PMTiles and builds address, place and POI indexes. The first build also downloads Planetiler and Osmium from their upstream releases and verifies their checksums. Planetiler alone adds about 105 MB to the first download.
3. You can close OsmSail while the build runs. Reopen **Download maps** to see the current step, elapsed time and any available estimate. **Cancel** stops the current build and its queue.
4. The first installed map is selected automatically. When the map follows GPS, OsmSail can switch to another installed region. Offline address search checks the installed maps.

**Map building takes time.** On the test devices, Stuttgart took about **17 minutes** on an Xperia 10 III and Baden-Württemberg about **40 minutes** on a Jolla Phone 2026. Region size, data density and network speed affect these times. Building also needs temporary storage for the raw extract and intermediate files. Estimates improve after the device has completed a build.

No prebuilt maps or indexes are distributed. Offline map display and address search work once the map has been built. Online routing needs an internet connection. The optional experimental offline router needs a separate routing engine and compatible OBF routing data, which the app RPM does not include.

## Voice guidance with Speech Note and Piper

1. Install [Speech Note 4.9.1 for Sailfish OS (ARM64 RPM)](https://github.com/mkiol/dsnote/releases/download/v4.9.1/harbour-dsnote-4.9.1-1.aarch64.rpm).
2. Open Speech Note and download a **Piper text-to-speech (TTS)** voice matching the language selected in OsmSail, for example an English Piper voice for the default English interface.
3. In OsmSail, open **Settings → Navigation → Voice for announcements**, select the voice and tap **Test voice**. Enable **Spoken turn directions** if needed.

Speech synthesis runs on the device after the voice model is installed. Speed camera announcements are off by default. Follow the local rules on using speed camera alerts while driving.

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
