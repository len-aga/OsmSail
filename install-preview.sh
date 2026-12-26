#!/bin/sh
set -eu

project=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
launcher=$(command -v sailfish-qml)
preview="$HOME/.local/libexec/osmsail-maplibre-preview"
data="$preview/share/harbour-osmsail"
desktop="$HOME/.local/share/applications"

mkdir -p "$preview/bin" "$data/qml" "$data/python" "$desktop"
if ! cmp -s "$launcher" "$preview/bin/sailfish-qml"; then
    launcher_copy=$(mktemp "$preview/bin/.sailfish-qml.XXXXXX")
    cp "$launcher" "$launcher_copy"
    chmod 755 "$launcher_copy"
    mv -f "$launcher_copy" "$preview/bin/sailfish-qml"
fi
fonts="$HOME/.local/libexec/sailfish-navigation-preview/share/harbour-sailfish-navigation/qml/maplibre-font"
if [ -d "$fonts" ]; then
    cp -R "$fonts" "$data/qml/"
fi
cp -R "$project/qml/maplibre-font" "$data/qml/"
cp "$project"/qml/*.qml "$data/qml/"
mkdir -p "$data/qml/road-shields" "$data/qml/blitzer-pins" "$data/qml/poi-icons" "$data/qml/map-patterns"
cp "$project"/qml/road-shields/*.png "$data/qml/road-shields/"
cp "$project"/qml/blitzer-pins/*.png "$data/qml/blitzer-pins/"
cp "$project"/qml/poi-icons/*.png "$data/qml/poi-icons/"
cp -R "$project/qml/poi-icons/maki" "$data/qml/poi-icons/"
cp "$project/qml/poi-icons/README.md" "$data/qml/poi-icons/"
cp "$project"/qml/map-patterns/*.png "$data/qml/map-patterns/"
cp "$project"/python/*.py "$data/python/"
mkdir -p "$data/tools"
cp "$project"/tools/build-address-index.py "$project"/tools/build-place-index.py "$project"/tools/build-poi-index.py "$data/tools/"

if [ -d "$project/python/vendor" ]; then
    mkdir -p "$data/python/vendor"
    cp "$project"/python/vendor/*.py "$project"/python/vendor/*.txt "$project"/python/vendor/*.whl "$data/python/vendor/"
fi

cat > "$preview/bin/start-preview" <<'LAUNCHER'
#!/bin/sh
set -eu
bin=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
runtime="$bin/../maplibre-runtime/usr/lib64"
if [ ! -d "$runtime/qt5/qml" ]; then
    runtime="$HOME/.local/libexec/sailfish-navigation-preview/maplibre-runtime/usr/lib64"
fi
if [ -d "$runtime/qt5/qml" ]; then
    export LD_LIBRARY_PATH="$runtime${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
    export QML2_IMPORT_PATH="$runtime/qt5/qml${QML2_IMPORT_PATH:+:$QML2_IMPORT_PATH}"
fi
logdir="${XDG_CACHE_HOME:-$HOME/.cache}/osmsail-maplibre"
log="$logdir/launch.log"
if (
    umask 077
    mkdir -p "$logdir" || exit 1
    if [ -f "$log" ] && [ "$(wc -c < "$log")" -gt 393216 ]; then
        mv -f "$log" "$log.1" || :
    fi
    printf '\nOsmSail Start %s\n' "$(date -Is)" >> "$log"
); then
    exec "$bin/sailfish-qml" harbour-osmsail >> "$log" 2>&1
fi
exec "$bin/sailfish-qml" harbour-osmsail
LAUNCHER
chmod +x "$preview/bin/start-preview"

icon="$HOME/.local/share/icons/hicolor/172x172/apps/osmsail.png"
mkdir -p "$(dirname "$icon")"
cp "$project/icons/osmsail.png" "$icon"
cat > "$desktop/harbour-osmsail-maplibre-preview.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=OsmSail
Icon=$icon
Exec=/usr/bin/systemd-run --user --collect --unit=osmsail-maplibre-preview "$preview/bin/start-preview"
Terminal=false
X-Nemo-Application-Type=generic

[X-Sailjail]
Sandboxing=Disabled
DESKTOP
