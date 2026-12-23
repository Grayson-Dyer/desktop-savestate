"""A stand-in for logind's Manager (on DBUS_SYSTEM_BUS_ADDRESS), so the tests can put a
computer to sleep and wake it: Inhibit hands out a file, "lock closed" is printed when its
owner lets go, and each line on standard input is a signal to send, e.g. "PrepareForSleep 1"."""
import os
import sys

import dbus
import dbus.service
from dbus.mainloop.glib import DBusGMainLoop
from gi.repository import GLib

DBusGMainLoop(set_as_default=True)
bus = dbus.SystemBus()
name = dbus.service.BusName("org.freedesktop.login1", bus)
IFACE = "org.freedesktop.login1.Manager"


class Manager(dbus.service.Object):
    @dbus.service.method(IFACE, in_signature="ssss", out_signature="h")
    def Inhibit(self, what, who, _why, mode):
        ours, theirs = os.pipe()
        print(f"lock {what} {mode} {who}", flush=True)
        GLib.io_add_watch(ours, GLib.PRIORITY_DEFAULT, GLib.IO_HUP, self.closed)
        fd = dbus.types.UnixFd(theirs)
        os.close(theirs)
        return fd

    def closed(self, fd, _cond):
        os.close(fd)
        print("lock closed", flush=True)
        return False

    @dbus.service.signal(IFACE, signature="b")
    def PrepareForSleep(self, starting):
        pass

    @dbus.service.signal(IFACE, signature="b")
    def PrepareForShutdown(self, starting):
        pass


manager = Manager(bus, "/org/freedesktop/login1")


def told(*_):
    line = sys.stdin.readline().split()
    if not line:
        return False
    getattr(manager, line[0])(line[1] == "1")
    return True


GLib.io_add_watch(0, GLib.PRIORITY_DEFAULT, GLib.IO_IN | GLib.IO_HUP, told)
print("ready", flush=True)
GLib.MainLoop().run()
