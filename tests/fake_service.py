#!/usr/bin/env python3
"""A stand-in for the desktop-savestate service on the session bus, for tests against
real Plasma (the panel widget, a real KWin): answers like the service and appends every
call to LOG as a JSON line [method, args...].
  fake_service.py LOG            Place answers with the contents of $PLACE_FILE ("" if
                                 unset); with CHANGE_AFTER=seconds it sends one Changed
                                 message (the widget's icon changed) that long after it starts
  fake_service.py LOG systemd STATE
                                 instead a stand-in for the systemd user manager, whose
                                 desktop-savestate.service is in STATE ("masked" when it's
                                 turned off), noting GetUnitFileState and StartUnit
  fake_service.py LOG kglobalaccel
                                 instead a stand-in for KDE's global shortcuts, noting
                                 invokeShortcut (KWin's component)"""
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
SUMMARY = {"paused": False, "frozen": 2, "swapped": 1, "moving": 0, "low": False, "ending": False,
           "problem": "", "problems": 0, "rev": 0}
OVERVIEW = {
    "version": "test", "paused": False, "note": "", "swap_when": "low-ram",
    "swap_text": "frozen apps move to swap when free RAM drops below 8.0 GiB (25%, 50% while a fullscreen window is on screen)",
    "free": 14 * GiB, "total": 32 * GiB, "keep_free": 8 * GiB, "game": False, "low": False,
    "swap_total": 40 * GiB, "swap_free": 37 * GiB, "frozen_ram": 1324 << 20, "frozen_swap": 2 * GiB,
    "problems": [{"level": "warning", "text": 'rules.txt line 3: "keep-in-rm" isn\'t a setting',
                  "fix": "Fix it with: savestate rules"}],
    "apps": [
        {"scope": "app-floorp-desktop-2-x.scope", "id": "floorp-desktop-2", "name": "Floorp", "icon": "floorp",
         "desktop": "Desktop 2", "state": "swapped", "why": "", "frozen_s": 1500, "kept": False,
         "keep_in_ram": False, "ram": 300 << 20, "swap": 2 * GiB},
        {"scope": "app-code-1.scope", "id": "code", "name": "Visual Studio Code", "icon": "vscode",
         "desktop": "Desktop 3", "state": "frozen", "why": "", "frozen_s": 95, "kept": False,
         "keep_in_ram": True, "ram": GiB, "swap": 0},
        {"scope": "app-vesktop-2.scope", "id": "vesktop", "name": "Vesktop", "icon": "vesktop",
         "desktop": "Desktop 4", "state": "kept", "why": "You chose to keep it running", "frozen_s": 0,
         "kept": True, "keep_in_ram": False, "ram": 500 << 20, "swap": 0}],
    "shared": [{"scope": "app-org.chromium.Chromium-9.scope", "name": "Claude", "icon": "claude",
                "desktop": "All desktops", "rule": True, "all": True, "fixed": False}]}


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

    @dbus.service.method(IFACE)
    def Probe(self, *what):            # (tests' own KWin scripts report what they see here)
        note("Probe", *what)

    @dbus.service.method(IFACE, out_signature="s")
    def Summary(self):
        note("Summary")
        return json.dumps(SUMMARY)

    @dbus.service.method(IFACE, out_signature="s")
    def Overview(self):
        note("Overview")
        return json.dumps(OVERVIEW)

    @dbus.service.method(IFACE, in_signature="b", out_signature="s")
    def SetPaused(self, on):
        note("SetPaused", bool(on))
        SUMMARY.update(paused=bool(on), frozen=0 if on else 2)
        return json.dumps(SUMMARY)

    @dbus.service.method(IFACE, in_signature="sb")
    def KeepRunning(self, scope, on):
        note("KeepRunning", scope, bool(on))

    @dbus.service.method(IFACE, in_signature="sb")
    def KeepInRam(self, app, on):
        note("KeepInRam", app, bool(on))

    @dbus.service.method(IFACE, in_signature="sb")
    def Everywhere(self, scope, on):
        note("Everywhere", scope, bool(on))

    @dbus.service.signal(IFACE, signature="s")
    def Changed(self, news):
        note("Changed", json.loads(news))


class FakeSystemd(dbus.service.Object):
    def __init__(self, bus, state):
        super().__init__(bus, "/org/freedesktop/systemd1")
        self.state = state

    @dbus.service.method("org.freedesktop.systemd1.Manager", in_signature="s", out_signature="s")
    def GetUnitFileState(self, unit):
        note("GetUnitFileState", unit)
        return self.state

    @dbus.service.method("org.freedesktop.systemd1.Manager", in_signature="ss", out_signature="o")
    def StartUnit(self, unit, mode):
        note("StartUnit", unit, mode)
        return dbus.ObjectPath("/org/freedesktop/systemd1/job/1")


class FakeShortcuts(dbus.service.Object):
    @dbus.service.method("org.kde.kglobalaccel.Component", in_signature="s")
    def invokeShortcut(self, name):
        note("invokeShortcut", name)


DBusGMainLoop(set_as_default=True)
bus = dbus.SessionBus()
if sys.argv[2:3] == ["kglobalaccel"]:
    name = dbus.service.BusName("org.kde.kglobalaccel", bus, do_not_queue=True)
    FakeShortcuts(bus, "/component/kwin")
elif sys.argv[2:3] == ["systemd"]:
    name = dbus.service.BusName("org.freedesktop.systemd1", bus, do_not_queue=True)
    FakeSystemd(bus, sys.argv[3])
else:
    name = dbus.service.BusName("local.savestate", bus, do_not_queue=True)
    fake = Fake(bus, "/local/savestate")
    if os.environ.get("CHANGE_AFTER"):
        def change():
            SUMMARY.update(problem="warning", problems=1, rev=SUMMARY["rev"] + 1)
            fake.Changed(json.dumps(SUMMARY))
            return False
        GLib.timeout_add(int(float(os.environ["CHANGE_AFTER"]) * 1000), change)
note("ready")
GLib.MainLoop().run()
