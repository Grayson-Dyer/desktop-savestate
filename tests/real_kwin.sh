#!/bin/bash
# The KWin script in a real KWin (Plasma 6, virtual screen, no GPU). A stand-in service
# records what the script tells it, and the script must: report windows, ask where a
# newly opened window belongs and move it there (putting windows back after login),
# report desktop switches, and report a window going fullscreen. With Desktop 2 private,
# the window on it is kept out of screenshots and recordings (KWin's own setting), and
# isn't any more once KWin's settings say Desktop 2 is normal again.
#   tests/real_kwin.sh       (needs kwin_wayland and Qt's qml tool; skips without them)
set -u
cd "$(dirname "$0")/.." || exit 1
QML=/usr/lib/qt6/bin/qml
if ! command -v kwin_wayland >/dev/null || [ ! -x "$QML" ]; then
  echo "kwin_wayland or $QML not installed: skipped"; exit 0
fi
if [ -z "${INSIDE_BUS:-}" ]; then
  T=$(mktemp -d); export T HOME=$T/home XDG_RUNTIME_DIR=$T/run INSIDE_BUS=1
  mkdir -p "$HOME"; mkdir -m 700 "$XDG_RUNTIME_DIR"
  exec dbus-run-session -- "$0" "$@"
fi
export QT_FORCE_STDERR_LOGGING=1   # KWin's messages (and our script's errors) into its log, not the journal
FAILS=0
ok() { if eval "$1"; then echo "  ok    $2"; else echo "  FAIL  $2"; FAILS=$((FAILS+1)); fi; }
ok_within() {   # ok_within SECONDS CONDITION DESCRIPTION: ok as soon as CONDITION holds
  local end=$((SECONDS + $1))
  until eval "$2" 2>/dev/null; do
    [ "$SECONDS" -lt "$end" ] || { echo "  FAIL  $3"; FAILS=$((FAILS+1)); return 1; }
    sleep 0.2
  done
  echo "  ok    $3"
}
kwin() { busctl --user "$@"; }
VDM=(org.kde.KWin /VirtualDesktopManager org.kde.KWin.VirtualDesktopManager)
# what the script last reported about one window: python reads the stand-in's log
report() {   # report PID EXPR: evaluate EXPR on the last Update ("u") and that window ("w")
  python3 - "$T/calls" "$1" "$2" <<'PYEOF'
import json, sys
updates = [json.loads(l)[1] for l in open(sys.argv[1]) if l.startswith('["Update"')]
u = updates[-1] if updates else {}
w = next((w for w in u.get("windows", []) if w[0] == int(sys.argv[2])), None)
sys.exit(0 if eval(sys.argv[3]) else 1)
PYEOF
}

: > "$T/place"
PLACE_FILE=$T/place python3 tests/fake_service.py "$T/calls" & FS=$!
# kwin_wayland asks for CAP_SYS_NICE (a file capability), which a container may not
# grant: then the kernel refuses to run it at all, and a copy (without it) runs instead
KWIN=$(command -v kwin_wayland)
if ! "$KWIN" --version >/dev/null 2>&1; then cp "$KWIN" "$T/kwin_wayland"; KWIN=$T/kwin_wayland; fi
start_kwin() {   # start_kwin LOG: a KWin of its own, on a virtual screen
  QT_MESSAGE_PATTERN='[%{time process}] %{if-category}%{category}: %{endif}%{message}' \
  KWIN_COMPOSE=Q "$KWIN" --virtual --no-lockscreen --no-global-shortcuts --width 1024 --height 768 \
    --socket wayland-savestate > "$1" 2>&1 & KW=$!
}
start_kwin "$T/kwin.log"
ok_within 15 'kwin status org.kde.KWin >/dev/null' "KWin starts (virtual screen)"
kwin call "${VDM[@]}" createDesktop us 1 "Desktop 2" >/dev/null
D2=$(kwin --json=short get-property "${VDM[@]}" desktops | python3 -c 'import json,sys; print(json.load(sys.stdin)["data"][1][1])')
ok '[ -n "$D2" ]' "two virtual desktops"
kwriteconfig6 --file kwinrc --group Script-desktop-savestate --key PrivateDesktops "$D2"   # (savestate private on 2)
kwin call org.kde.KWin /Scripting org.kde.kwin.Scripting loadScript ss "$PWD/kwin/contents/code/main.js" desktop-savestate >/dev/null
kwin call org.kde.KWin /Scripting org.kde.kwin.Scripting start >/dev/null
ok_within 10 'grep -q "^\[\"Update\"" "$T/calls"' "the script loads and reports to the service"
ok_within 5 'report 0 "u.get(\"script\") == 4 and u.get(\"current\") == \"Desktop 1\""' "its reports say what script it is and where you are"

# A window opens while the service is putting windows back: it belongs on Desktop 2
echo "$D2" > "$T/place"
cat > "$T/window.qml" <<'QMLEOF'
import QtQuick
import QtQuick.Window
Window { width: 320; height: 200; visible: true; title: "savestate test window" }
QMLEOF
WAYLAND_DISPLAY=wayland-savestate QT_QPA_PLATFORM=wayland QT_QUICK_BACKEND=software "$QML" "$T/window.qml" > "$T/app.log" 2>&1 & APP=$!
ok_within 15 'grep "^\[\"Place\"" "$T/calls" | grep -q "\[\"Place\", $APP,"' "it asks where a newly opened window belongs"
ok_within 10 'report $APP "w and w[7] == [\"$D2\"] and not w[1] and w[2] == \"Desktop 2\""' "and moves it to Desktop 2 when told"
# Desktop 2 is private: the window there is kept out of screenshots and recordings (a
# second script of the test's own reads KWin's setting for it)
PROBES=0
probe() {   # probe: what KWin says about the test window, into the stand-in's log
  PROBES=$((PROBES + 1))
  cat > "$T/probe$PROBES.js" <<'JSEOF'
for (const w of workspace.windowList())
    if (w.caption === "savestate test window")
        callDBus("local.savestate", "/local/savestate", "local.savestate", "Probe", String(w.excludeFromCapture));
JSEOF
  kwin call org.kde.KWin /Scripting org.kde.kwin.Scripting loadScript ss "$T/probe$PROBES.js" "savestate-test-probe$PROBES" >/dev/null
  kwin call org.kde.KWin /Scripting org.kde.kwin.Scripting start >/dev/null
}
probed() { [ "$(grep '^\["Probe"' "$T/calls" | tail -1)" = "[\"Probe\", \"$1\"]" ]; }
probe
ok_within 10 'probed true' "private Desktop 2: its window is kept out of screenshots and recordings"
ok_within 5 'report $APP "u[\"private\"] == {\"desktops\": [[\"$D2\", \"Desktop 2\"]], \"shown\": False}"' \
  "  and the service is told which desktops are private"
echo "done" > "$T/place"
# Switching desktops is reported, and the window is on screen there
kwin set-property "${VDM[@]}" current s "$D2"
ok_within 10 'report $APP "u[\"current\"] == \"Desktop 2\" and w[1]"' "a desktop switch is reported"
# The window goes fullscreen (like a game starting): a second script does it
cat > "$T/fullscreen.js" <<'JSEOF'
for (const w of workspace.windowList())
    if (w.caption === "savestate test window") w.fullScreen = true;
JSEOF
kwin call org.kde.KWin /Scripting org.kde.kwin.Scripting loadScript ss "$T/fullscreen.js" savestate-test-fullscreen >/dev/null
kwin call org.kde.KWin /Scripting org.kde.kwin.Scripting start >/dev/null
ok_within 10 'report $APP "w[6] is True"' "a window going fullscreen is reported"
# Pinned to all desktops (a chat app, say): hidden while you're on a private desktop,
# shown on one that isn't
cat > "$T/pin.js" <<'JSEOF'
for (const w of workspace.windowList())
    if (w.caption === "savestate test window") w.onAllDesktops = true;
JSEOF
kwin call org.kde.KWin /Scripting org.kde.kwin.Scripting loadScript ss "$T/pin.js" savestate-test-pin >/dev/null
kwin call org.kde.KWin /Scripting org.kde.kwin.Scripting start >/dev/null
ok_within 10 'report $APP "w[2] == \"All desktops\" and w[1]"' "a window pinned to all desktops is reported so"
D1=$(kwin --json=short get-property "${VDM[@]}" desktops | python3 -c 'import json,sys; print(json.load(sys.stdin)["data"][0][1])')
kwin set-property "${VDM[@]}" current s "$D1"
sleep 1; probe
ok_within 10 'probed false' "pinned, on Desktop 1 (not private): it shows in recordings"
kwin set-property "${VDM[@]}" current s "$D2"
sleep 1; probe
ok_within 10 'probed true' "pinned, on private Desktop 2: kept out of recordings"
# savestate private off 2: KWin reads its settings again, and the window shows in recordings
kwriteconfig6 --file kwinrc --group Script-desktop-savestate --key PrivateDesktops --delete
kwin --expect-reply=no call org.kde.KWin /KWin org.kde.KWin reconfigure
sleep 1; probe
ok_within 10 'probed false' "Desktop 2 normal again: its window shows in screenshots and recordings again"

ok '! grep -E "main\.js:[0-9]+" "$T/kwin.log"' "no errors from the script"
ok 'kill -0 $KW' "KWin is still running"
kill "$APP" "$KW" 2>/dev/null; wait "$APP" "$KW" 2>/dev/null

# 'savestate off' switches the script off in KWin's settings. With the script installed
# as the package installs it, a new KWin (your next login) must not run it, and neither
# must a package update's reload; switched back on ('savestate on'), it runs again.
SCRIPTING=(org.kde.KWin /Scripting org.kde.kwin.Scripting)
loaded() { kwin call "${SCRIPTING[@]}" isScriptLoaded s desktop-savestate 2>/dev/null | grep -q true; }
kpackagetool6 --type KWin/Script --install "$PWD/kwin" > "$T/kpackage.log" 2>&1
kwriteconfig6 --file kwinrc --group Plugins --key desktop-savestateEnabled false
start_kwin "$T/kwin2.log"
ok_within 15 'kwin status org.kde.KWin >/dev/null' "switched off: a new KWin starts (a new login)"
sleep 3
ok '! loaded' "  and doesn't run the script"
kwin call "${SCRIPTING[@]}" unloadScript s desktop-savestate >/dev/null
kwin call "${SCRIPTING[@]}" start >/dev/null                         # what a package update does
sleep 2
ok '! loaded' "  nor after a package update's reload"
kwriteconfig6 --file kwinrc --group Plugins --key desktop-savestateEnabled true
kwin call "${SCRIPTING[@]}" unloadScript s desktop-savestate >/dev/null
kwin call "${SCRIPTING[@]}" start >/dev/null                         # what 'savestate on' does
ok_within 10 'loaded' "switched back on: it runs again"
kwriteconfig6 --file kwinrc --group Plugins --key desktop-savestateEnabled false
kwin call "${SCRIPTING[@]}" unloadScript s desktop-savestate >/dev/null
kwin call "${SCRIPTING[@]}" start >/dev/null                         # what 'savestate off' does
sleep 2
ok '! loaded' "switched off again while running: unloaded, and it stays so"
kill "$KW" "$FS" 2>/dev/null; wait 2>/dev/null
if [ "$FAILS" != 0 ] || [ -n "${VERBOSE:-}" ]; then
  echo "--- stand-in's log:"; sed 's/^/    /' "$T/calls" | cut -c1-300 | tail -20
  echo "--- KWin's log:"; sed 's/^/    /' "$T/kwin.log" | tail -30
  echo "--- second KWin's log:"; sed 's/^/    /' "$T/kwin2.log" 2>/dev/null | tail -20
  echo "--- kpackagetool6:"; sed 's/^/    /' "$T/kpackage.log" 2>/dev/null | tail -5
  echo "--- window's log:"; sed 's/^/    /' "$T/app.log" | tail -10
fi
echo "FAILURES: $FAILS"
[ "$FAILS" = 0 ]
