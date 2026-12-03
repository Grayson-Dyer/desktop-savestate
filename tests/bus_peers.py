"""Test clients for tests/bus_watch.sh, on the session bus:
  healthy   keeps reading and calling the bus, like any working app (or KWin)
  sleeper   subscribes to the test signal and gets frozen by the service
  emitter   PAYLOAD COUNT: sends COUNT signals of PAYLOAD bytes every 100 ms
  connections N: opens N more connections to the bus and holds them (like a program
            that leaks them), printing "holding N" or where it failed
Each prints "DISCONNECTED" if the bus drops it."""
import os
import sys
import time

import dbus
import dbus.service
from dbus.mainloop.glib import DBusGMainLoop
from gi.repository import GLib

role = sys.argv[1]
DBusGMainLoop(set_as_default=True)
bus = dbus.SessionBus()
bus.set_exit_on_disconnect(False)
loop = GLib.MainLoop()


def say(*a):
    print(f"{time.strftime('%H:%M:%S')} {role} {os.getpid()}:", *a, flush=True)


def dropped(*_):
    say("DISCONNECTED")
    loop.quit()


bus.add_signal_receiver(dropped, signal_name="Disconnected", dbus_interface="org.freedesktop.DBus.Local",
                        path="/org/freedesktop/DBus/Local")
bus.add_signal_receiver(lambda *_: None, signal_name="Tick", dbus_interface="test.Flood")
if role == "healthy":
    def call():
        try:
            bus.call_blocking("org.freedesktop.DBus", "/org/freedesktop/DBus",
                              "org.freedesktop.DBus", "ListNames", "", ())
        except dbus.DBusException as e:
            say("call failed:", e.get_dbus_name())
        return True
    GLib.timeout_add(200, call)
elif role == "connections":
    held = []
    for _ in range(int(sys.argv[2])):
        try:
            held.append(dbus.bus.BusConnection(dbus.bus.BUS_SESSION))
        except dbus.DBusException as e:
            say(f"connection {len(held) + 1} failed:", e.get_dbus_name())
            break
    say("holding", len(held))
elif role == "emitter":
    class Flood(dbus.service.Object):
        @dbus.service.signal("test.Flood", signature="s")
        def Tick(self, payload):
            pass
    flood, payload, count = Flood(bus, "/test"), "x" * int(sys.argv[2]), int(sys.argv[3])
    def burst():
        for _ in range(count):
            flood.Tick(payload)
        return True
    GLib.timeout_add(100, burst)
say("ready")
loop.run()
