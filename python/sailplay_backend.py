"""Publish the application identity used by the Sailplay car renderer."""

import sys


def main():
    sys.path.insert(0, "/opt/sailplay")
    from dbus.mainloop.glib import DBusGMainLoop
    from gi.repository import GLib
    from sailplay_sdk.service import Backend

    DBusGMainLoop(set_as_default=True)
    loop = GLib.MainLoop()
    service = Backend("de.local.SailfishNavigation", "harbour-sailfish-navigation-sailplay",
                      {"title": "OsmSail+"}, {})
    service.bus.call_on_disconnection(lambda connection: loop.quit())
    try:
        loop.run()
    finally:
        service.close()


if __name__ == "__main__":
    main()
