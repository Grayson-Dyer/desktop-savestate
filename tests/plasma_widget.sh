#!/bin/bash
# The panel widget in real Plasma 6 (plasmoidviewer, no screen), with stand-ins for the
# service and for systemd on a test bus (tests/fake_service.py):
#   - it installs, and its QML loads without errors: with the service missing, running,
#     turned off; on the desktop and in a panel
#   - it starts no programs and asks nothing while nobody looks: in a panel, closed, only
#     the Summary once; on the desktop, the details at start and when the service says
#     something changed
#   - its line to the service (Backend.qml), driven by tests/widget_service.qml: Summary,
#     pausing at a click, the details, the buttons, the service's Changed message, hiding
#     private desktops (KWin's shortcut); and with no service, turned off (systemd says
#     masked) or not running (a click starts it)
#   - with WIDGET_SHOTS=1, pictures of it (tests/widget_render.qml) go into the output
#     as base64 PNGs, light and dark, between "--- picture NAME" and "--- end" lines
#   tests/plasma_widget.sh     (needs plasma-sdk's plasmoidviewer; skips without it)
set -u
cd "$(dirname "$0")/.." || exit 1
if ! command -v plasmoidviewer >/dev/null || ! command -v kpackagetool6 >/dev/null; then
  echo "plasmoidviewer/kpackagetool6 not installed: skipped"; exit 0
fi
if [ -z "${INSIDE_BUS:-}" ]; then
  T=$(mktemp -d); export T HOME=$T/home XDG_RUNTIME_DIR=$T/run INSIDE_BUS=1
  mkdir -p "$HOME"; mkdir -m 700 "$XDG_RUNTIME_DIR"
  exec dbus-run-session -- "$0" "$@"
fi
FAILS=0
ok() { if eval "$1"; then echo "  ok    $2"; else echo "  FAIL  $2"; FAILS=$((FAILS+1)); fi; }
# Qt logs to the journal when it isn't on a terminal: make it print errors here instead
export QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software QT_FORCE_STDERR_LOGGING=1
QML=$(command -v qml6 || echo /usr/lib/qt6/bin/qml)
# Any program the widget started would be busctl (what it used before): this notes it
mkdir -p "$T/bin"
printf '#!/bin/sh\necho "$*" >> "%s/programs"\nexec /usr/bin/busctl "$@"\n' "$T" > "$T/bin/busctl"
chmod +x "$T/bin/busctl"; export PATH="$T/bin:$PATH"; : > "$T/programs"
kpackagetool6 --type Plasma/Applet --install plasmoid >/dev/null 2>&1 || {
  echo "  FAIL  the widget doesn't install as a Plasma package"; exit 1; }
ok '! grep -rqE "P5Support|plasma5support|engine: *\"executable\"" plasmoid/contents/ui' "its QML starts no programs (no executable engine)"

view() {   # view LOG [plasmoidviewer options]: run it for 12 s (no screen; on the desktop by default)
  local log=$1; shift
  timeout 12 plasmoidviewer -a local.savestate.widget "$@" > "$log" 2>&1
}
# errors from our QML (not the desktop's own), or the widget didn't load at all
qml_trouble() { grep -E "local\.savestate\.widget/contents/ui/[A-Za-z]+\.qml:[0-9]+|(Applet|Containment) .*(does not|doesn't) exist" "$1"; }
times() { grep -c "^\[\"$1\"" "$T/calls" 2>/dev/null; }      # how often the stand-ins were asked
stand_in() {   # stand_in [systemd STATE]: start a stand-in, wait until it's on the bus
  : > "$T/calls"
  python3 tests/fake_service.py "$T/calls" "$@" & SI=$!
  for _ in $(seq 50); do grep -q ready "$T/calls" 2>/dev/null && break; sleep 0.1; done
}

# 1. No service, no systemd on the bus: loads, says it isn't running, asks nothing more
: > "$T/calls"
view "$T/alone.log" -s 600x800
ok '! qml_trouble "$T/alone.log"' "loads in Plasma without errors, with the service not running"
ok '[ ! -s "$T/programs" ]' "  and starts no programs"

# 2. The service running (the stand-in), on the desktop: the details are open there
CHANGE_AFTER=8 stand_in
view "$T/with.log" -s 600x800
ok '! qml_trouble "$T/with.log"' "with the service running: no QML errors"
ok '[ "$(times Summary)" -ge 1 ]' "  asks for its Summary"
DESK=$(times Overview)
ok '[ "$DESK" = 2 ]' "  on the desktop, asks for the details at start and once more when the service says something changed ($DESK times in 12 s)"
ok '[ ! -s "$T/programs" ]' "  and starts no programs"

# 3. In a panel, closed: the Summary at start, and the Changed message: nothing else
: > "$T/calls"
view "$T/panel.log" -f horizontal -s 48x48
ok '! qml_trouble "$T/panel.log"' "in a panel: its icon loads without errors"
ok '[ "$(times Summary)" = 1 ] && [ "$(times Overview)" = 0 ]' \
   "  and while closed it asks only for the Summary, once ($(times Summary), $(times Overview) for the details)"
kill "$SI" 2>/dev/null; wait "$SI" 2>/dev/null

# 4. Turned off ('savestate off' masks the service): no service, systemd says masked
stand_in systemd masked
view "$T/off.log" -s 600x800
ok '! qml_trouble "$T/off.log"' "turned off: loads without errors"
ok '[ "$(times GetUnitFileState)" -ge 1 ] && [ "$(times StartUnit)" = 0 ]' "  asks systemd why the service isn't there, starts nothing"
kill "$SI" 2>/dev/null; wait "$SI" 2>/dev/null

# 5. Its line to the service, step by step
if [ -x "$QML" ]; then
  CHANGE_AFTER=4 stand_in
  python3 tests/fake_service.py "$T/calls" kglobalaccel & SK=$!
  for _ in $(seq 50); do [ "$(grep -c ready "$T/calls")" = 2 ] && break; sleep 0.1; done
  timeout 30 "$QML" tests/widget_service.qml > "$T/drive.log" 2>&1; rc=$?
  steps() { grep -o "STEP .*" "$T/drive.log"; }
  ok '[ $rc = 0 ] && steps | grep -qx "STEP done"' "driving it: every step done"
  ok 'steps | grep -qx "STEP summary mode=on problem="' "  finds the service and its Summary: on, nothing wrong"
  ok 'steps | grep -qx "STEP clicked mode=paused" && steps | grep -qx "STEP paused mode=paused" && grep -qx "\[\"SetPaused\", true\]" "$T/calls"' \
     "  a click pauses it: the icon at once, the service told (SetPaused true)"
  ok 'steps | grep -qx "STEP details apps=3 problems=1 problem=warning"' "  looking: the details, with the service's problem"
  ok 'grep -qx "\[\"KeepRunning\", \"app-code-1.scope\", true\]" "$T/calls" && grep -qx "\[\"KeepInRam\", \"code\", false\]" "$T/calls" && grep -qx "\[\"Everywhere\", \"app-code-1.scope\", true\]" "$T/calls"' \
     "  its buttons: keep running, keep in RAM, on every desktop, with the right app"
  ok 'steps | grep -qx "STEP changed problem=warning" && [ "$(times Overview)" -ge 2 ]' \
     "  the service's Changed message updates the icon, and the details are asked for again"
  ok 'grep -qx "\[\"invokeShortcut\", \"DesktopSaveStatePrivateHide\"\]" "$T/calls"' \
     "  its Hide button for private desktops: KWin's shortcut for it"
  kill "$SI" "$SK" 2>/dev/null; wait "$SI" "$SK" 2>/dev/null
  for state in masked enabled; do
    stand_in systemd "$state"
    timeout 30 "$QML" tests/widget_service.qml -- alone > "$T/drive-$state.log" 2>&1
    want=$([ "$state" = masked ] && echo "mode=off problem=" || echo "mode=stopped problem=error")
    starts=$([ "$state" = masked ] && echo 0 || echo 1)
    ok 'grep -q "STEP $want$" "$T/drive-$state.log" && [ "$(times StartUnit)" = "$starts" ]' \
       "  no service, systemd says $state: $want, and a click starts it $starts time(s)"
    kill "$SI" 2>/dev/null; wait "$SI" 2>/dev/null
  done
else
  echo "  (no qml runtime: its line to the service not driven)"
fi

# 6. Pictures, for a person to look at
if [ -n "${WIDGET_SHOTS:-}" ] && [ -x "$QML" ]; then
  for scheme in BreezeLight BreezeDark; do
    mkdir -p "$T/$scheme"
    { cat "/usr/share/color-schemes/$scheme.colors" 2>/dev/null; printf '\n[General]\nColorScheme=%s\n' "$scheme"; } \
      > "$T/$scheme/kdeglobals"
    XDG_CONFIG_HOME="$T/$scheme" QT_QUICK_CONTROLS_STYLE=org.kde.desktop \
      timeout 30 "$QML" tests/widget_render.qml -- "$T/$scheme.png" > "$T/render-$scheme.log" 2>&1
    if [ -s "$T/$scheme.png" ]; then
      echo "--- picture $scheme"; base64 -w 0 "$T/$scheme.png"; echo; echo "--- end"
    else
      echo "  (no picture for $scheme)"; sed 's/^/    /' "$T/render-$scheme.log" | head -20
    fi
  done
fi

if [ "$FAILS" != 0 ] || [ -n "${VERBOSE:-}" ]; then
  kpackagetool6 --type Plasma/Applet --show local.savestate.widget 2>&1 | sed 's/^/    /'
  for f in alone with panel off drive drive-masked drive-enabled; do
    [ -e "$T/$f.log" ] || continue
    echo "--- $f.log:"; grep -v "^dbus-daemon\|portal" "$T/$f.log" | sed 's/^/    /' | head -60
  done
  echo "--- the stand-in's last log:"; sed 's/^/    /' "$T/calls"
  echo "--- programs started:"; sed 's/^/    /' "$T/programs"
fi
echo "FAILURES: $FAILS"
[ "$FAILS" = 0 ]
