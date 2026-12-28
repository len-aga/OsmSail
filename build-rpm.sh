#!/bin/sh
set -eu

if [ "$#" -gt 1 ]; then
    echo "Usage: $0 [local-release]" >&2
    exit 2
fi
if [ "$#" -eq 1 ]; then
    case "$1" in
        ''|*[!0-9.]*)
            echo "Invalid RPM release: $1" >&2
            exit 2
            ;;
    esac
    set -- --define "osmsail_build_release $1"
fi

project=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
build=$(mktemp -d)
trap 'rm -rf "$build"' EXIT
if command -v rpmbuild >/dev/null 2>&1; then
    builder=rpmbuild
else
    tools=${SAILFISH_RPM_TOOLS:-"$HOME/.cache/sailupp-plus/rpm-tools"}
    builder="$tools/usr/bin/rpmbuild"
    export LD_LIBRARY_PATH="$tools/usr/lib/x86_64-linux-gnu"
    export RPM_CONFIGDIR="$tools/usr/lib/rpm"
fi
mkdir -p "$build/SOURCES" "$build/harbour-osmsail-0.1.0" "$project/dist"
cp -R "$project"/README.md "$project"/LICENSE "$project"/qml "$project"/python "$project"/tools \
    "$project"/icons "$project"/rpm "$build/harbour-osmsail-0.1.0/"
tar -C "$build" --exclude=__pycache__ --exclude='*.pyc' \
    -czf "$build/SOURCES/harbour-osmsail-0.1.0.tar.gz" harbour-osmsail-0.1.0
"$builder" -ba "$@" --define "_topdir $build" --define "__os_install_post %{nil}" \
    --define "_binary_payload w3.gzdio" "$project/rpm/harbour-osmsail.spec"
cp "$build"/RPMS/noarch/*.rpm "$build"/SRPMS/*.rpm "$project/dist/"
