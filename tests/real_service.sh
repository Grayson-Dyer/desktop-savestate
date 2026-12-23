#!/bin/bash
# The real service and the KWin script together, in a real KWin (Plasma 6, two virtual
# screens, no GPU) with real windows; only the apps' cgroups are stand-ins (plain folders).
#   - a service that starts later (an update) hears about your windows at once
#   - after a session that broke off: windows go back to every desktop they were on, and
#     savestate reopen opens the apps that didn't come back
#   - rules.txt: apps on every desktop, or on some; Meta+Shift+K writes such a rule and
#     takes it away; minimized apps freeze if their rule says so
#   - an app you copied something in stays awake until you copy something else
#   - password prompts show on every desktop
#   - screens that each show their own desktop: what's in sight on the other one stays awake
#   tests/real_service.sh       (needs kwin_wayland, Qt's qml tool, python-dbus, python-gobject
#                                and wl-clipboard; skips without them)
set -u
cd "$(dirname "$0")/.." || exit 1
QML=/usr/lib/qt6/bin/qml
if ! command -v kwin_wayland >/dev/null || [ ! -x "$QML" ] || ! command -v wl-copy >/dev/null || ! command -v gio >/dev/null; then
  echo "kwin_wayland, $QML, wl-copy or gio not installed: skipped"; exit 0
fi
if [ -z "${INSIDE_BUS:-}" ]; then
  T=$(mktemp -d); export T HOME=$T/home XDG_RUNTIME_DIR=$T/run INSIDE_BUS=1
  mkdir -p "$HOME"; mkdir -m 700 "$XDG_RUNTIME_DIR"
  exec dbus-run-session -- "$0" "$@"
fi
export QT_FORCE_STDERR_LOGGING=1 WAYLAND_DISPLAY=wayland-savestate
FAILS=0; ok() { if eval "$1"; then echo "  ok    $2"; else echo "  FAIL  $2"; FAILS=$((FAILS+1)); fi; }
ok_within() {
  local end=$((SECONDS + $1))
  until eval "$2" 2>/dev/null; do
    [ "$SECONDS" -lt "$end" ] || { echo "  FAIL  $3"; FAILS=$((FAILS+1)); return 1; }
    sleep 0.2
  done
  echo "  ok    $3"
}
S=$T/slice; CONF=$HOME/.config/desktop-savestate; mkdir -p "$S" "$CONF" "$T/bin" "$HOME/.local/share/applications"
echo '{}' > "$T/scopes"
VDM=(org.kde.KWin /VirtualDesktopManager org.kde.KWin.VirtualDesktopManager)
SCRIPTING=(org.kde.KWin /Scripting org.kde.kwin.Scripting)
service() { busctl --user --json=short call local.savestate /local/savestate local.savestate "$@" 2>/dev/null; }
said() {      # said METHOD EXPR: evaluate EXPR on what the service answers ("a")
  service "$1" | python3 -c 'import json,sys; d=json.load(sys.stdin)["data"][0]; a=json.loads(d) if d.startswith("{") else d; sys.exit(0 if eval(sys.argv[1]) else 1)' "$2"
}
frozen() { [ "$(cat "$S/app-$1-1.scope/cgroup.freeze")" = 1 ]; }
awake() { [ "$(cat "$S/app-$1-1.scope/cgroup.freeze")" = 0 ]; }
N=0; script() {   # script JS: something a person would do with a window, done by a script of the test's
  N=$((N + 1)); { cat <<'JSEOF'
const win = name => workspace.windowList().find(w => String(w.resourceClass).endsWith(name));
JSEOF
  echo "$1"; } > "$T/do$N.js"
  busctl --user call "${SCRIPTING[@]}" loadScript ss "$T/do$N.js" "savestate-test-$N" >/dev/null
  busctl --user call "${SCRIPTING[@]}" start >/dev/null; sleep 0.3
}
goto() { busctl --user set-property "${VDM[@]}" current s "$1"; }
cat > "$T/window.qml" <<'QMLEOF'
import QtQuick
import QtQuick.Window
Window { width: 320; height: 200; visible: true; title: "a window of it" }
QMLEOF
PIDS=(); app() {   # app NAME: start an app with a window, in a (stand-in) scope of its own
  mkdir -p "$S/app-$1-1.scope"; echo 0 > "$S/app-$1-1.scope/cgroup.freeze"; : > "$S/app-$1-1.scope/cgroup.procs"
  printf 'populated 1\nfrozen 0\n' > "$S/app-$1-1.scope/cgroup.events"
  [ -e "$T/bin/$1" ] || cp "$QML" "$T/bin/$1"
  sh -c 'python3 - "$$" "$1" "$2" <<PY
import json, sys
d = json.load(open(sys.argv[2])); d[sys.argv[1]] = f"app-{sys.argv[3]}-1.scope"; json.dump(d, open(sys.argv[2], "w"))
PY
exec env QT_QPA_PLATFORM=wayland QT_QUICK_BACKEND=software "$3" "$4"' sh "$T/scopes" "$1" "$T/bin/$1" "$T/window.qml" > "$T/$1.log" 2>&1 & PIDS+=($!)
}
# (systemd isn't here: its place is taken by something that just runs the program)
printf '#!/bin/sh\necho "$@" >> %s/systemd-run\nwhile case "$1" in --*) true;; *) false;; esac; do shift; done\nexec "$@"\n' "$T" > "$T/bin/systemd-run"
chmod +x "$T/bin/systemd-run"; export PATH=$T/bin:$PATH
printf '#!/bin/bash\n. %s/app.sh; app missing; wait\n' "$T" > "$T/bin/start-missing"; chmod +x "$T/bin/start-missing"
{ declare -f app; printf 'S=%q T=%q QML=%q\n' "$S" "$T" "$QML"; } > "$T/app.sh"
printf '[Desktop Entry]\nType=Application\nName=Missing App\nExec=%s/bin/start-missing\n' "$T" > "$HOME/.local/share/applications/missing.desktop"

KWIN=$(command -v kwin_wayland)
if ! "$KWIN" --version >/dev/null 2>&1; then cp "$KWIN" "$T/kwin_wayland"; KWIN=$T/kwin_wayland; fi
KWIN_COMPOSE=Q "$KWIN" --virtual --no-lockscreen --output-count 2 --width 1024 --height 768 \
  --socket wayland-savestate > "$T/kwin.log" 2>&1 & KW=$!
ok_within 15 'busctl --user status org.kde.KWin >/dev/null' "KWin starts (two virtual screens)"
busctl --user call "${VDM[@]}" createDesktop us 1 "Desktop 2" >/dev/null
busctl --user call "${VDM[@]}" createDesktop us 2 "Desktop 3" >/dev/null
read -r D1 D2 D3 < <(busctl --user --json=short get-property "${VDM[@]}" desktops | python3 -c 'import json,sys; print(*(d[1] for d in json.load(sys.stdin)["data"]))')
busctl --user call "${SCRIPTING[@]}" loadScript ss "$PWD/kwin/contents/code/main.js" desktop-savestate >/dev/null
busctl --user call "${SCRIPTING[@]}" start >/dev/null
app early; sleep 3

# The session before broke off (no "session_end") with two apps open on Desktops 2 and 3
python3 - "$CONF/layout.json" "$D1" "$D2" "$D3" <<'PYEOF'
import json, sys
path, *d = sys.argv[1:]
win = lambda cls, app, order: {"cls": cls, "title": "x", "desktops": d[1:], "all": False, "floorp": None, "removed_at": None, "order": order, "app": app}
json.dump({"version": 1, "saved_at": 5, "session_end": None, "asleep": None, "desktops": [[i, f"Desktop {n}"] for n, i in enumerate(d, 1)],
           "windows": [win("org.qt-project.back", "back", 1), win("back", "back", 2), win("org.qt-project.missing", "missing", 3), win("missing", "missing", 4)]}, open(path, "w"))
PYEOF
export FAKE_SCOPES_FILE=$T/scopes SAVESTATE_APP_SLICE=$S SAVESTATE_FREEZE_DELAY=0.5 SAVESTATE_DATA_DIR=$PWD/share SAVESTATE_LIBDIR=$PWD/lib
export SAVESTATE_CLI=$PWD/bin/savestate FAKE_LOGIN_SETTLE=3
python3 tests/daemon_wrap.py lib/savestate_daemon.py > "$T/log" 2>&1 & DM=$!
ok_within 10 'said Doctor "a[\"remembering\"] == 1 and a[\"kwin_script\"] == \"current\""' "a service that starts later hears about the windows at once"
ok 'said Doctor "a[\"clipboard\"] == \"on\""' "  and that you copy something, from now on"
app back
ok_within 15 'said Layout "\"Desktop 2, Desktop 3:\" in a"' "a window of the session that broke off goes back to both desktops it was on"
ok 'said Layout "\"Missing App\" in a and \"savestate reopen\" in a"' "  savestate layout names the app that isn't back"
bin/savestate reopen > "$T/reopen"
ok 'grep -qx "Opening: Missing App" "$T/reopen" && grep -q -- "--slice=app.slice --unit=app-missing-[0-9a-f]*.scope gio launch" "$T/systemd-run"' "savestate reopen opens it, in a scope of its own"
ok_within 15 'said Overview "[x[\"desktop\"] for x in a[\"shared\"]].count(\"Desktop 2, Desktop 3\") == 2"' "  and its window goes where it was"
ok_within 8 'frozen back' "out of sight (you're on Desktop 1): frozen, some seconds after it opened"
goto "$D3"; ok_within 5 'awake back' "Desktop 3: awake"
goto "$D2"; sleep 1.5; ok 'awake back' "Desktop 2: awake too"
goto "$D1"; ok_within 5 'frozen back' "Desktop 1: frozen again, soon"

# Rules
printf 'pinned all-desktops\nsome desktops=2,Desktop,3\n' > "$CONF/rules.txt"; service RulesChanged > /dev/null
app pinned; app some
ok_within 15 'said Overview "any(x[\"desktop\"] == \"All desktops\" and x[\"rule\"] for x in a[\"shared\"])"' "all-desktops: the app opens on every desktop"
ok_within 15 'said Overview "[x[\"desktop\"] for x in a[\"shared\"]].count(\"Desktop 2, Desktop 3\") == 3"' "desktops=2,3: on those"
ok_within 8 'awake pinned && frozen some' "  the first is always in sight, the second isn't"
bin/savestate rule remove pinned all-desktops
ok_within 5 'said Overview "not any(x[\"desktop\"] == \"All desktops\" for x in a[\"shared\"])"' "its rule taken away: only on this desktop, at once"
script 'workspace.activeWindow = win("early");'
press() { busctl --user call org.kde.kglobalaccel /component/kwin org.kde.kglobalaccel.Component invokeShortcut s "$1"; }
press DesktopSaveStateEverywhere
ok_within 5 'grep -q "early all-desktops" "$CONF/rules.txt" && said Overview "any(x[\"desktop\"] == \"All desktops\" and x[\"rule\"] for x in a[\"shared\"])"' "Meta+Shift+K: the app you're in on every desktop, and a rule for next time"
press DesktopSaveStateEverywhere
ok_within 5 '! grep -q "all-desktops" <(grep -v "^#" "$CONF/rules.txt") && said Overview "not any(x[\"desktop\"] == \"All desktops\" for x in a[\"shared\"])"' "  again: only here, and no rule"
bin/savestate rule add early freeze-minimized
script 'win("early").minimized = true;'; ok_within 5 'frozen early' "freeze-minimized: minimized on this desktop, it freezes"
script 'win("early").minimized = false;'; ok_within 5 'awake early' "  and runs again when it's back"

# Copy and paste
goto "$D2"; sleep 0.5; script 'workspace.activeWindow = win("back");'; echo hello | wl-copy; sleep 0.5
goto "$D1"; sleep 2.5; ok 'awake back && frozen some' "you copied something in an app: it stays awake to hand it over, the others freeze"
ok 'said Explain "\"you copied something in it: awake\" in a"' "  and savestate why says so"
script 'workspace.activeWindow = win("early");'; sleep 0.3; echo other | wl-copy
ok_within 5 'frozen back' "you copied something else since: frozen"

# A password prompt
app polkit-kde-authentication-agent-1
ok_within 15 'said Layout "\"All desktops:\" in a and \"polkit-kde\" in a.split(\"All desktops:\")[1]"' "a password prompt shows on every desktop"

# Each screen with its own desktop
kwriteconfig6 --file kwinrc --group Windows --key PerOutputVirtualDesktops true
busctl --user --expect-reply=no call org.kde.KWin /KWin org.kde.KWin reconfigure; sleep 1
script 'const w = win("some"), other = workspace.screens.find(s => s !== workspace.activeScreen); workspace.sendClientToScreen(w, other); workspace.setCurrentDesktopForScreen(workspace.desktops[1], other);'
ok_within 5 'said Explain "a.startswith(\"You.re on: Desktop 1 and Desktop 2\".replace(\"You.re\", \"You\" + chr(39) + \"re\"))"' "each screen shows its own desktop: both are where you are"
ok_within 5 'awake some && frozen back' "  the app on the other screen's desktop is awake"

# Before sleep, the service has Plasma note which apps are open, with Plasma's own tool
if command -v plasmashell >/dev/null; then
  ok 'for f in $(grep -oE "/usr/[a-z/]+/plasma-fallback-session-save" lib/savestate_daemon.py); do [ -x "$f" ] && break; done; [ -x "$f" ]' "Plasma's session saver is where the service looks for it"
fi
ok '! grep -E "main\.js:[0-9]+" "$T/kwin.log"' "no errors from the script"
ok '! grep -E "Traceback|\[error\]|clipboard:" "$T/log"' "none from the service"
kill -TERM "$DM"; wait "$DM"; ok '[ $? = 0 ]' "the service stops cleanly"
if [ "$FAILS" != 0 ] || [ -n "${VERBOSE:-}" ]; then
  echo "--- service log:"; sed 's/^/    /' "$T/log" | tail -80
  echo "--- KWin's log:"; sed 's/^/    /' "$T/kwin.log" | tail -30
  echo "--- rules.txt:"; grep -v '^#' "$CONF/rules.txt"; echo "--- layout:"; cat "$CONF/layout.json" | head -60
fi
kill "${PIDS[@]}" "$KW" 2>/dev/null; pkill -P $$ 2>/dev/null; wait 2>/dev/null
echo "FAILURES: $FAILS"
[ "$FAILS" = 0 ]
