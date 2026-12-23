#!/bin/bash
# The real service with real processes in real cgroups: an app split over two units, the way
# Chromium and Electron leave themselves, must freeze, thaw and wake as one, with its main
# process and its helpers; and a computer that goes to sleep (a stand-in for logind).
#   dbus-run-session -- tests/real_apps.sh            (from the repository root)
# Needs python-dbus, python-gobject and a cgroup v2 tree it may make groups in; skips without.
set -u
cd "$(dirname "$0")/.." || exit 1
PY=${PYTHON:-python3}; DAEMON=${1:-lib/desktop-savestate-daemon}; T=$(mktemp -d); U=$(id -u)
for CG in /sys/fs/cgroup /sys/fs/cgroup/unified ""; do [ -e "$CG/cgroup.controllers" ] && break; done
ROOT=$CG/savestate-test-$$
if [ -z "$CG" ] || ! mkdir "$ROOT" 2>/dev/null || [ ! -e "$ROOT/cgroup.freeze" ]; then
  echo "SKIPPED: no cgroup v2 tree this user may make groups in"; exit 0
fi
S=$ROOT/user.slice/user-$U.slice/user@$U.service/app.slice; mkdir -p "$S"
export HOME=$T/home XDG_RUNTIME_DIR=$T/run SAVESTATE_APP_SLICE=$S SAVESTATE_FREEZE_DELAY=0.3 SAVESTATE_DATA_DIR=$PWD/share
unset WAYLAND_DISPLAY; mkdir -p "$HOME" "$XDG_RUNTIME_DIR"; chmod 700 "$XDG_RUNTIME_DIR"
FAILS=0; ok() { if eval "$1"; then echo "  ok    $2"; else echo "  FAIL  $2"; FAILS=$((FAILS+1)); fi; }
finish() {
  kill "${PIDS[@]}" 2>/dev/null; sleep 0.3
  find "$ROOT" -name cgroup.kill -exec sh -c 'echo 1 > "$1"' sh {} \; 2>/dev/null
  sleep 0.2; find "$ROOT" -depth -type d -exec rmdir {} \; 2>/dev/null; rm -rf "$T"
}
PIDS=(); trap finish EXIT

# A system bus of its own, with logind on it
printf '%s\n' '<!DOCTYPE busconfig PUBLIC "-//freedesktop//DTD D-Bus Bus Configuration 1.0//EN" "http://www.freedesktop.org/standards/dbus/1.0/busconfig.dtd">' \
  '<busconfig><type>session</type><listen>unix:path='"$T"'/system</listen><auth>EXTERNAL</auth><policy context="default"><allow send_destination="*" eavesdrop="true"/><allow eavesdrop="true"/><allow own="*"/></policy></busconfig>' > "$T/bus.conf"
dbus-daemon --config-file="$T/bus.conf" --nofork 2>/dev/null & PIDS+=($!)
export DBUS_SYSTEM_BUS_ADDRESS=unix:path=$T/system
for _ in $(seq 50); do [ -S "$T/system" ] && break; sleep 0.1; done
mkfifo "$T/tell"; "$PY" tests/fake_logind.py < "$T/tell" > "$T/logind" 2>&1 & PIDS+=($!)
exec 7> "$T/tell"
"$PY" tests/fake_kwin.py & PIDS+=($!)
for _ in $(seq 50); do busctl --user status org.kde.KWin >/dev/null 2>&1 && grep -q ready "$T/logind" && break; sleep 0.1; done

# The app: a main process that counts, and two helpers that count, all in the unit it was
# started in; then it asks for a scope named after its main process and moves only that
# there. It also has a name on the message bus, like an app with a tray icon.
cat > "$T/app.py" <<'PY'
import os, sys, threading, time
t, slice_ = sys.argv[1], sys.argv[2]
def count(name):
    n = 0
    while True:
        n += 1
        with open(f"{t}/{name}", "w") as f: f.write(str(n))
        time.sleep(0.02)
if "--type=renderer" in sys.argv: count(slice_)
kids = []
for i in (1, 2):
    kids.append(os.fork())
    if not kids[-1]: os.execv(sys.executable, [sys.executable, sys.argv[0], t, f"kid{i}", "--type=renderer"])
scope = f"{slice_}/app-org.chromium.Chromium-{os.getpid()}.scope"
os.mkdir(scope)
with open(scope + "/cgroup.procs", "w") as f: f.write(str(os.getpid()))
threading.Thread(target=count, args=("main",), daemon=True).start()
import dbus, dbus.service
from dbus.mainloop.glib import DBusGMainLoop
from gi.repository import GLib
DBusGMainLoop(set_as_default=True)
class Tray(dbus.service.Object):
    @dbus.service.method("org.kde.StatusNotifierItem", in_signature="ii")
    def Activate(self, x, y):
        with open(f"{t}/clicked", "w") as f: f.write("yes")
bus = dbus.SessionBus(); name = dbus.service.BusName(f"org.kde.StatusNotifierItem-{os.getpid()}-1", bus); Tray(bus, "/StatusNotifierItem")
GLib.MainLoop().run()
PY
UNIT=$S/app-my\\x2dapp@1234.service; mkdir "$UNIT"
sh -c 'echo $$ > "$1/cgroup.procs"; exec "$2" "$3" "$4" "$5"' sh "$UNIT" "$PY" "$T/app.py" "$T" "$S" & APP=$!; PIDS+=("$APP")
SCOPE=$S/app-org.chromium.Chromium-$APP.scope
for _ in $(seq 50); do [ -e "$T/main" ] && busctl --user status "org.kde.StatusNotifierItem-$APP-1" >/dev/null 2>&1 && break; sleep 0.1; done
ok '[ "$(cat "$SCOPE/cgroup.procs")" = '"$APP"' ] && [ "$(wc -l < "$UNIT/cgroup.procs")" = 2 ]' "the app: its main process in a scope, its helpers in the unit it started in"

cat > "$T/later.py" <<'PY'
import sys, types
d = types.ModuleType("d"); exec(compile(open(sys.argv[1]).read(), "daemon", "exec"), d.__dict__)
real = d.kwin_identity
d.kwin_identity = lambda: (lambda k: (k[0], k[1] + 600))(real())      # (not right after a login)
d.PLASMA_SAVERS = (sys.argv[2],)
d.main()
PY
printf '#!/bin/sh\necho "[0]" > %s/plasma-saved\n' "$T" > "$T/saver"; chmod +x "$T/saver"
"$PY" "$T/later.py" "$DAEMON" "$T/saver" > "$T/log" 2>&1 & DM=$!; PIDS+=("$DM")
for _ in $(seq 50); do busctl --user status local.savestate >/dev/null 2>&1 && break; sleep 0.1; done
upd() { dbus-send --session --dest=local.savestate --type=method_call --print-reply=literal /local/savestate local.savestate.Update "string:$1" > "$T/reply"; }
D='[["d1","Desktop 1"],["d2","Desktop 2"]]'
away() { upd '{"script":5,"heard":'"${1:-0}"',"current":"Desktop 1","desktops":'"$D"',"windows":[['"$APP"',false,"Desktop 2","my-app","My App","normal",false,["d2"],"{a}",false,"my-app"]]}'; }
here() { upd '{"script":5,"current":"Desktop 2","desktops":'"$D"',"windows":[['"$APP"',true,"Desktop 2","my-app","My App","normal",false,["d2"],"{a}",false,"my-app"]]}'; }
running() { local a b c; a=$(cat "$T/main"); b=$(cat "$T/kid1"); c=$(cat "$T/kid2"); sleep 0.3
  [ "$(cat "$T/main")" != "$a" ] && [ "$(cat "$T/kid1")" != "$b" ] && [ "$(cat "$T/kid2")" != "$c" ]; }
stopped() { local a; a=$(cat "$T/main" "$T/kid1" "$T/kid2"); sleep 0.3; [ "$(cat "$T/main" "$T/kid1" "$T/kid2")" = "$a" ]; }
here; ok running "in sight: all of it runs"
away; sleep 0.8; ok stopped "out of sight: all of it stops, helpers too"
ok 'grep -q "frozen 1" "$SCOPE/cgroup.events" && grep -q "frozen 1" "$UNIT/cgroup.events"' "  frozen by the kernel, both units"
ok 'dbus-send --session --dest=local.savestate --type=method_call --print-reply=literal /local/savestate local.savestate.Explain | grep -q "^my-app *FROZEN"' "  savestate why calls it by its name"
here; ok running "back: it runs on"
away; sleep 0.8; ok stopped "away again"
gdbus call --session --dest "org.kde.StatusNotifierItem-$APP-1" --object-path /StatusNotifierItem --method org.kde.StatusNotifierItem.Activate 0 0 > /dev/null 2>&1
ok '[ -e "$T/clicked" ]' "a click on its tray icon reaches it: woken for it"
ok 'grep -q "^wake   app-org.chromium.Chromium-$APP.scope" "$T/log"' "  and the log says why"
sleep 9.5; ok stopped "frozen again a few seconds later"

# Sleep: logind waits for the service, which saves the layout and has Plasma save its list
ok 'grep -q "^lock sleep:shutdown delay" "$T/logind"' "asked logind to wait for it before sleep and shutdown"
LAYOUT=$HOME/.config/desktop-savestate/layout.json; field() { "$PY" -c "import json,sys; print(json.load(open(sys.argv[1]))[sys.argv[2]])" "$LAYOUT" "$1"; }
echo "PrepareForSleep 1" >&7; sleep 1
ok 'grep -q "^lock closed" "$T/logind"' "going to sleep: done in time, the computer can go"
ok '[ "$(field asleep)" != None ] && [ -e "$T/plasma-saved" ]' "  after saving where windows are, and Plasma's list of apps"
echo "PrepareForSleep 0" >&7; sleep 0.8
ok '[ "$(field asleep)" = None ] && [ "$(grep -c "^lock sleep" "$T/logind")" = 2 ]' "awake again: ready for the next time"
ok stopped "  and the app is still frozen"
echo "PrepareForSleep 1" >&7; sleep 1; kill -KILL "$DM"; wait "$DM" 2>/dev/null
ok '[ "$(field asleep)" != None ] && [ "$(field session_end)" = None ]' "it never wakes up: the saved layout says so"
ok 'stopped' "  (the service was killed: its app is still frozen)"
SAVESTATE_LIBDIR=$PWD/lib bin/savestate thaw-all > /dev/null
ok running "savestate thaw-all without the service: all of it runs"
ok '! grep -qE "Traceback|\[error\]" "$T/log"' "no errors in the service log"
[ "$FAILS" = 0 ] || sed 's/^/    /' "$T/log" "$T/logind"
echo "FAILURES: $FAILS"
[ "$FAILS" = 0 ]
