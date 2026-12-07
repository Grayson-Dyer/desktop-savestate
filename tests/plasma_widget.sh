#!/bin/bash
# The panel widget in real Plasma 6 (plasmoidviewer, no screen): it installs, its QML
# loads without errors, and it asks the service for its overview, both with the service
# missing and with a stand-in answering (3 apps), whose answer must parse. On the desktop
# it asks every 10 seconds; in a panel, closed, only once.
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
# The widget's busctl calls go through this, which notes them and what they returned
mkdir -p "$T/bin"
cat > "$T/bin/busctl" <<EOF
#!/bin/sh
echo "\$*" >> "$T/busctl.calls"
out=\$(/usr/bin/busctl "\$@"); rc=\$?
printf '%s\n' "\$out" | tee -a "$T/busctl.out"
exit \$rc
EOF
chmod +x "$T/bin/busctl"; export PATH="$T/bin:$PATH"
kpackagetool6 --type Plasma/Applet --install plasmoid >/dev/null 2>&1 || {
  echo "  FAIL  the widget doesn't install as a Plasma package"; exit 1; }
view() {   # view LOG [plasmoidviewer options]: run it for 12 s (no screen; on the desktop by default)
  local log=$1; shift
  : > "$T/busctl.calls"; : > "$T/busctl.out"
  timeout 12 plasmoidviewer -a local.savestate.widget "$@" > "$log" 2>&1
}
# errors from our QML (not the desktop's own), or the widget didn't load at all
qml_trouble() { grep -E "local\.savestate\.widget/contents/ui/main\.qml:[0-9]+|(Applet|Containment) .*(does not|doesn't) exist" "$1"; }
asked() { grep -c "local.savestate Overview" "$T/busctl.calls"; }
parsed() {   # the widget's own command returned the stand-in's overview, as the widget parses it
  python3 -c 'import json,sys; o=[l for l in open(sys.argv[1]) if l.strip()]; sys.exit(len(json.loads(json.loads(o[-1])["data"][0])["apps"]) != 3)' "$T/busctl.out" 2>/dev/null
}

view "$T/alone.log" -s 600x800
ok '! qml_trouble "$T/alone.log"' "loads in Plasma without errors, with the service not running"
ok '[ "$(asked)" -ge 1 ]' "  and asks for the service's overview (it isn't there: shows 'not running')"
python3 tests/fake_service.py "$T/calls" & FS=$!
for _ in $(seq 50); do grep -q ready "$T/calls" 2>/dev/null && break; sleep 0.1; done
view "$T/with.log" -s 600x800
ok 'grep -q "^\[\"Overview\"\]" "$T/calls"' "with the service running, it asks it for its overview"
ok 'parsed' "  and gets 3 apps back, in the form it reads"
ok '! qml_trouble "$T/with.log"' "  and lists them without QML errors"
DESK=$(asked)
ok '[ "$DESK" -le 4 ]' "  on the desktop it asks every 10 s, not every 2 ($DESK times in 12 s)"
view "$T/panel.log" -f horizontal -s 48x48
ok '! qml_trouble "$T/panel.log"' "in a panel: its icon loads without errors"
PANEL=$(asked)
ok '[ "$PANEL" = 1 ]' "  and while closed it asks only once, when it starts ($PANEL times in 12 s)"
mkdir -p "$HOME/.config/desktop-savestate"; touch "$HOME/.config/desktop-savestate/off"
view "$T/off.log" -s 600x800
ok '! qml_trouble "$T/off.log"' "turned off ('savestate off'): it loads without errors"
OFF=$(asked)
ok '[ "$OFF" = 0 ]' "  and doesn't ask the service anything ($OFF times)"
rm -f "$HOME/.config/desktop-savestate/off"
kill "$FS" 2>/dev/null
if [ "$FAILS" != 0 ] || [ -n "${VERBOSE:-}" ]; then
  kpackagetool6 --type Plasma/Applet --show local.savestate.widget 2>&1 | sed 's/^/    /'
  for f in alone with panel off; do echo "--- $f.log:"; grep -v "^dbus-daemon\|portal" "$T/$f.log" | sed 's/^/    /' | head -60; done
  echo "--- stand-in's log:"; sed 's/^/    /' "$T/calls"
  echo "--- busctl calls:"; sed 's/^/    /' "$T/busctl.calls" | head; cut -c1-200 "$T/busctl.out" | sed 's/^/    /' | tail -3
fi
echo "FAILURES: $FAILS"
[ "$FAILS" = 0 ]
