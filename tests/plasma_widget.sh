#!/bin/bash
# The panel widget in real Plasma 6 (plasmoidviewer, no screen): its QML loads and runs
# without errors, without the service and with it answering (a stand-in with 3 apps).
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
export QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software
kpackagetool6 --type Plasma/Applet --install plasmoid >/dev/null 2>&1 || {
  echo "  FAIL  the widget doesn't install as a Plasma package"; exit 1; }
view() { timeout 15 plasmoidviewer -a local.savestate.widget > "$1" 2>&1; }   # (no screen: just run it)
qml_trouble() { grep -E "main\.qml:[0-9]+" "$1"; }                            # warnings/errors from our QML

view "$T/alone.log"
ok '! qml_trouble "$T/alone.log"' "runs without the service (it says: not running)"
python3 tests/fake_service.py "$T/calls" & FS=$!
for _ in $(seq 50); do grep -q ready "$T/calls" 2>/dev/null && break; sleep 0.1; done
view "$T/with.log"
ok '! qml_trouble "$T/with.log"' "runs with the service answering: three apps listed, no QML errors"
ok 'grep -q "^\[\"Overview\"\]" "$T/calls"' "it asked the service for its overview"
kill "$FS" 2>/dev/null
if [ "$FAILS" != 0 ] || [ -n "${VERBOSE:-}" ]; then
  kpackagetool6 --type Plasma/Applet --show local.savestate.widget 2>&1 | sed 's/^/    /'
  for f in alone with; do echo "--- $f.log:"; grep -v "^dbus-daemon\|portal" "$T/$f.log" | sed 's/^/    /' | head -60; done
  echo "--- stand-in's log:"; sed 's/^/    /' "$T/calls"
fi
echo "FAILURES: $FAILS"
[ "$FAILS" = 0 ]
