#!/bin/bash
# time_script.sh OLD NEW: what a report costs KWin, with 40 windows open, for two versions of the script
set -u
T=$(mktemp -d); export T HOME=$T/home XDG_RUNTIME_DIR=$T/run WAYLAND_DISPLAY=wayland-t QT_FORCE_STDERR_LOGGING=1; mkdir -p "$HOME"; mkdir -m 700 "$XDG_RUNTIME_DIR"
python3 tests/fake_service.py "$T/calls" & 
KWIN=$(command -v kwin_wayland); "$KWIN" --version >/dev/null 2>&1 || { cp "$KWIN" "$T/kwin_wayland"; KWIN=$T/kwin_wayland; }
"$KWIN" --virtual --no-lockscreen --no-global-shortcuts --width 1024 --height 768 --socket wayland-t > "$T/kwin.log" 2>&1 &
sleep 4
cat > "$T/w.qml" <<'Q'
import QtQuick
import QtQuick.Window
Item { Repeater { model: 40; Item { Window { width: 200; height: 100; visible: true; title: "window " + index + " - An App" } } } }
Q
QT_QPA_PLATFORM=wayland QT_QUICK_BACKEND=software /usr/lib/qt6/bin/qml "$T/w.qml" > "$T/w.log" 2>&1 &
sleep 6; i=0
for round in 1 2 3; do for f in "$1" "$2"; do
  i=$((i + 1)); { echo "(function (callDBus, registerShortcut, tell, name) {"; cat "$f"; cat <<'JS'
    sync(); const t0 = Date.now(); for (let k = 0; k < 400; k++) sync(); const ms = Date.now() - t0;
    tell("local.savestate", "/local/savestate", "local.savestate", "Probe", name + ": " + (ms / 400).toFixed(3) + " ms per report, " + workspace.windowList().length + " windows");
JS
  echo "})(function () {}, function () {}, callDBus, \"$(basename "$f")\");"; } > "$T/t$i.js"
  busctl --user call org.kde.KWin /Scripting org.kde.kwin.Scripting loadScript ss "$T/t$i.js" "t$i" >/dev/null
  busctl --user call org.kde.KWin /Scripting org.kde.kwin.Scripting start >/dev/null; sleep 3
done; done
grep '^\["Probe"' "$T/calls"; grep -E "t[0-9]\.js" "$T/kwin.log" | head -3; kill $(jobs -p) 2>/dev/null
