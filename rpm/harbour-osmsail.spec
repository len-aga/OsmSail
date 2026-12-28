Name: harbour-osmsail
Version: 0.1.0
Release: %{?osmsail_build_release}%{!?osmsail_build_release:16}
Summary: Offline maps and navigation for Sailfish OS
License: GPL-3.0-or-later
Source0: %{name}-%{version}.tar.gz
BuildArch: noarch
AutoReqProv: no
Requires: libsailfishapp-launcher
Requires: sailfishsilica-qt5
Requires: qt5-qtpositioning
Requires: nemo-qml-plugin-configuration-qt5
Requires: pyotherside-qml-plugin-python3-qt5
Requires: python3-base >= 3.9
Requires: mapboxgl-qml >= 3.2.2
Requires: qmaplibregl >= 3.0.0

%description
OsmSail displays offline vector maps and provides route planning and navigation.

%prep
%setup -q

%install
install -d %{buildroot}%{_datadir}/%{name}
cp -a qml python tools %{buildroot}%{_datadir}/%{name}/
install -Dm644 rpm/%{name}.desktop %{buildroot}%{_datadir}/applications/%{name}.desktop
install -Dm644 icons/osmsail.png %{buildroot}%{_datadir}/icons/hicolor/172x172/apps/%{name}.png

%files
%doc README.md
%license LICENSE
%{_datadir}/%{name}
%{_datadir}/applications/%{name}.desktop
%{_datadir}/icons/hicolor/172x172/apps/%{name}.png
