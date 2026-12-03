#!/usr/bin/env python3
"""A stand-in for the desktop-savestate service on the session bus, for tests against
real Plasma (the panel widget, a real KWin): answers like the service and appends every
call to LOG as a JSON line [method, args...].
  fake_service.py LOG     Place answers with the contents of $PLACE_FILE ("" if unset)"""
import json
import os
import sys

import dbus
import dbus.service
from dbus.mainloop.glib import DBusGMainLoop
from gi.repository import GLib

LOG = sys.argv[1]
IFACE = "local.savestate"
GiB = 1 << 30
OVERVIEW = {
    "version": "test", "paused": False, "swap_when": "low-ram",
    "swap_text": "frozen apps move to swap when free RAM drops below 8.0 GiB (25%, 50% while a fullscreen window is on screen)",
    "free": 14 * GiB, "total": 32 * GiB, "keep_free": 8 * GiB, "game": False, "low": False,
    "apps": [
        {"scope": "app-floorp-desktop-2-x.scope", "id": "floorp-desktop-2", "name": "Floorp", "icon": "floorp",
         "desktop": "Desktop 2", "state": "swapped", "frozen_s": 1500, "kept": False, "keep_in_ram": False,
         "ram": 300 << 20, "swap": 2 * GiB},
        {"scope": "app-code-1.scope", "id": "code", "name": "Visual Studio Code", "icon": "vscode",
         "desktop": "Desktop 3", "state": "frozen", "frozen_s": 95, "kept": False, "keep_in_ram": True,
         "ram": GiB, "swap": 0},
        {"scope": "app-vesktop-2.scope", "id": "vesktop", "name": "Vesktop", "icon": "vesktop",
         "desktop": "Desktop 4", "state": "running", "frozen_s": 0, "kept": True, "keep_in_ram": False,
         "ram": 500 << 20, "swap": 0}]}


def note(method, *args):
    with open(LOG, "a") as f:
        f.write(json.dumps([method] + [a if isinstance(a, (bool, int, float, dict, list)) else str(a)
                                       for a in args]) + "\n")


class Fake(dbus.service.Object):
    @dbus.service.method(IFACE)
    def Update(self, payload):
        note("Update", json.loads(str(payload)))

    @dbus.service.method(IFACE, out_signature="s")
    def Place(self, pid, cls="", title="", wid="", refine=False):
        note("Place", int(pid), cls, title, wid, bool(refine))
        try:
            with open(os.environ["PLACE_FILE"]) as f:
                return f.read().strip()
        except (KeyError, OSError):
            return ""

    @dbus.service.method(IFACE)
    def ToggleKeep(self, pid, label=""):
        note("ToggleKeep", int(pid), label)

    @dbus.service.method(IFACE, out_signature="s")
    def Overview(self):
        note("Overview")
        return json.dumps(OVERVIEW)

    @dbus.service.method(IFACE, in_signature="sb")
    def KeepRunning(self, scope, on):
        note("KeepRunning", scope, bool(on))


DBusGMainLoop(set_as_default=True)
bus = dbus.SessionBus()
name = dbus.service.BusName("local.savestate", bus, do_not_queue=True)
Fake(bus, "/local/savestate")
note("ready")
GLib.MainLoop().run()
