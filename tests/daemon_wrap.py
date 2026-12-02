"""Runs the real service (real dbus-python + GLib main loop) for tests/integration.sh,
faking only which app group each pid belongs to (FAKE_SCOPES, a JSON object)."""
import json
import os
import sys
import types

src = open(sys.argv[1]).read()
d = types.ModuleType("savestate_daemon")
exec(compile(src, "desktop-savestate-daemon", "exec"), d.__dict__)
pids = {int(k): v for k, v in json.loads(os.environ["FAKE_SCOPES"]).items()}
d.scope_of = lambda pid: pids.get(int(pid))
d.main()
