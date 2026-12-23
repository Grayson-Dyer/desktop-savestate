"""Runs the real service (real dbus-python + GLib main loop) for the tests, faking
only which app group each pid belongs to (FAKE_SCOPES, a JSON object, or
FAKE_SCOPES_FILE, a file with one, read at every look); with FAKE_LOGIN_SETTLE, how long
apps opened by the login get before they freeze; with FAKE_KWIN_AGE_ADD, how long ago KWin (the login) started; and with FAKE_FREEZE_STOPS,
freezing also stops the group's processes (SIGSTOP/SIGCONT), so a frozen test client
really stops reading its messages, where cgroups can't be frozen."""
import json
import os
import signal
import sys
import types

src = open(sys.argv[1]).read()
d = types.ModuleType("savestate_daemon")
exec(compile(src, "desktop-savestate-daemon", "exec"), d.__dict__)
pids = {int(k): v for k, v in json.loads(os.environ.get("FAKE_SCOPES") or "{}").items()}
if os.environ.get("FAKE_SCOPES_FILE"):
    def look(pid):
        try:
            with open(os.environ["FAKE_SCOPES_FILE"]) as f:
                return json.load(f).get(str(pid))
        except (OSError, ValueError):
            return None
    d.scope_of = look
else:
    d.scope_of = lambda pid: pids.get(int(pid))
if os.environ.get("FAKE_LOGIN_SETTLE"):
    d.LOGIN_SETTLE = float(os.environ["FAKE_LOGIN_SETTLE"])
extra = float(os.environ.get("FAKE_KWIN_AGE_ADD") or 0)
if extra and hasattr(d, "kwin_identity"):
    real_identity = d.kwin_identity
    def older_kwin():
        key, age = real_identity()
        return key, None if age is None else age + extra
    d.kwin_identity = older_kwin
if os.environ.get("FAKE_FREEZE_STOPS"):
    real_set_frozen = d.set_frozen
    def set_frozen_and_stop(name, on):
        for pid, scope in pids.items():
            if scope == name:
                try:
                    os.kill(pid, signal.SIGSTOP if on else signal.SIGCONT)
                except ProcessLookupError:
                    pass
        return real_set_frozen(name, on)
    d.set_frozen = set_frozen_and_stop
d.main()
