"""A stand-in for KWin's org.kde.KWin.Session D-Bus interface, so the integration test
can make the same calls ksmserver makes when a session is saved or ends."""
import dbus
import dbus.service
from dbus.mainloop.glib import DBusGMainLoop
from gi.repository import GLib

DBusGMainLoop(set_as_default=True)
bus = dbus.SessionBus()
name = dbus.service.BusName("org.kde.KWin", bus)


class Session(dbus.service.Object):
    @dbus.service.method("org.kde.KWin.Session", in_signature="u")
    def setState(self, state):
        pass


Session(bus, "/Session")
GLib.MainLoop().run()
