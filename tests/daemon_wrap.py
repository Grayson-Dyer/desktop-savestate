"""Runs the real service (real dbus-python + GLib main loop) for tests/integration.sh,
faking only which app group each pid belongs to (FAKE_SCOPES, a JSON object) and,
with FAKE_KWIN_AGE_ADD, how long ago KWin (the login) started."""
import json
import os
import sys
import types

src = open(sys.argv[1]).read()
d = types.ModuleType("savestate_daemon")
exec(compile(src, "desktop-savestate-daemon", "exec"), d.__dict__)
pids = {int(k): v for k, v in json.loads(os.environ["FAKE_SCOPES"]).items()}
d.scope_of = lambda pid: pids.get(int(pid))
extra = float(os.environ.get("FAKE_KWIN_AGE_ADD") or 0)
if extra and hasattr(d, "kwin_identity"):
    real_identity = d.kwin_identity
    def older_kwin():
        key, age = real_identity()
        return key, None if age is None else age + extra
    d.kwin_identity = older_kwin
d.main()
