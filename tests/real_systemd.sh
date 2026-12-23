#!/bin/bash
# The installed service under the real systemd (your user manager), with real apps in real
# scopes, real memory and swap, and the real logind. KWin's reports are the test's own.
# With Google Chrome (or, in $ELECTRON, an Electron app to run) and Xvfb installed, also
# that one: such apps leave their pages and GPU process in the unit they were started in,
# and move their main process to a scope of its own.
#   tests/real_systemd.sh      (after "make install". It restarts the service with its own
#                               settings and freezes things, so it only runs in CI, or with
#                               CI=1. Needs a user manager, a session bus and swap)
set -u
[ -n "${CI:-}" ] || { echo "SKIPPED: only for a machine nobody is using (CI=1)"; exit 0; }
FAILS=0; ok() { if eval "$1"; then echo "  ok    $2"; else echo "  FAIL  $2"; FAILS=$((FAILS+1)); fi; }
ok_within() {
  local end=$((SECONDS + $1))
  until eval "$2" 2>/dev/null; do
    [ "$SECONDS" -lt "$end" ] || { echo "  FAIL  $3"; FAILS=$((FAILS+1)); return 1; }
    sleep 0.05
  done
  echo "  ok    $3"
}
export XDG_RUNTIME_DIR=${XDG_RUNTIME_DIR:-/run/user/$(id -u)}
export DBUS_SESSION_BUS_ADDRESS=${DBUS_SESSION_BUS_ADDRESS:-unix:path=$XDG_RUNTIME_DIR/bus}
if ! systemctl --user show-environment >/dev/null 2>&1 || ! systemctl --user cat desktop-savestate.service >/dev/null 2>&1; then
  echo "SKIPPED: no systemd user manager, or the package isn't installed"; exit 0
fi
U=$(id -u); ROOT=/sys/fs/cgroup/user.slice/user-$U.slice/user@$U.service; S=$ROOT/app.slice; CONF=$HOME/.config/desktop-savestate
mkdir -p "$CONF"; printf 'SAVESTATE_FREEZE_DELAY=0.3\nSAVESTATE_SWAP_WHEN=frozen\nSAVESTATE_RECLAIM_AFTER=1\n' > "$CONF/settings.conf"
jour() { journalctl --user -u desktop-savestate -o cat --since "$SINCE" --no-pager 2>/dev/null; }
SINCE=$(date '+%Y-%m-%d %H:%M:%S')
systemctl --user daemon-reload; systemctl --user restart desktop-savestate.service
ok_within 10 '[ "$(systemctl --user is-active desktop-savestate)" = active ] && busctl --user status local.savestate >/dev/null' "the service starts under systemd"
ok_within 5 'systemd-inhibit --list --no-pager 2>/dev/null | grep "Desktop Save States" | grep -q "sleep:shutdown\|shutdown:sleep"' "the real logind waits for it before sleep and shutdown"

T=$(mktemp -d); cat > "$T/app.py" <<'PY'
import os, sys, time
block = os.urandom(1 << 20); data = [bytes(b ^ (i & 255) for b in block[:4096]) + block[4096:] for i in range(int(sys.argv[2]))]
n = 0
while True:
    n += 1
    with open(sys.argv[1], "w") as f: f.write(str(n))
    time.sleep(0.02)
PY
launch() { systemd-run --user --scope --quiet --collect --slice=app.slice --unit="$1" /usr/bin/python3 "$T/app.py" "$T/$1" "$2" & }
launch app-hog-1.scope 700; ok_within 30 '[ -s "$T/app-hog-1.scope" ]' "an app with 700 MB, in a scope of its own"
P=$(head -1 "$S/app-hog-1.scope/cgroup.procs")
report() { busctl --user --json=short call local.savestate /local/savestate local.savestate Update s '{"script":5,"current":"Desktop 1","desktops":[["d1","Desktop 1"],["d2","Desktop 2"]],"windows":[['"$P"','"$1"',"Desktop 2","hog","Hog","normal",false,["d2"],"{h}",false,"hog"]]}'; }
stopped() { local a; a=$(cat "$T/app-hog-1.scope"); sleep 0.2; [ "$(cat "$T/app-hog-1.scope")" = "$a" ]; }
report true > /dev/null; ok '! stopped' "in sight: it runs"
report false > "$T/reply"; ok_within 3 'stopped' "out of sight: frozen"
ok 'grep -q "heard" "$T/reply"' "  the report's answer has the rules for the KWin script"
ok_within 10 '[ "$(cat "$ROOT/savestate.slice/cpu.idle")" = 1 ]' "its memory moves to swap in a group that only gets idle CPU time"
ok_within 5 'grep -qx savestate-swap $(sed "s#.*#/proc/&/comm#" "$ROOT"/savestate.slice/savestate-swap-*.scope/cgroup.procs)' "  that's where the helpers are"
ok_within 60 'jour | grep -q "^swap   app-hog-1.scope"' "  done"
ok '[ "$(cat "$S/app-hog-1.scope/memory.swap.current")" -gt $((500 << 20)) ]' "  most of it is in swap ($(($(cat "$S/app-hog-1.scope/memory.swap.current") >> 20)) MiB)"
ok_within 5 '! ls -d "$ROOT"/savestate.slice/savestate-swap-*.scope' "  and the helpers' group is gone"
ok 'stopped' "frozen still"; launch app-hog-2.scope 1; ok_within 5 '! stopped' "opened again: systemd says so, and the frozen one is woken"
ok 'jour | grep -q "^wake   app-hog-1.scope  (you launched hog again)"' "  and the log says why"
report true > /dev/null; ok '! stopped' "back in sight: it runs, with its memory from swap"
report false > /dev/null; ok_within 12 'stopped' "away: frozen again, a few seconds after it was woken"

chromium_app() {   # chromium_app NAME COMMAND...: an app that splits itself over two units
  local name=$1 unit="app-$1\\x2dapp@77.service" main scope
  systemd-run --user --quiet --collect --slice=app.slice --unit="$unit" --setenv=DISPLAY=:77 "${@:2}"
  main=$(systemctl --user show -p MainPID --value "$unit")
  if ! ok_within 30 '[[ "$(cat /proc/'"$main"'/cgroup)" == */app.slice/app-*-'"$main"'.scope ]]' "$name moves its main process to a scope of its own"; then
    systemctl --user status "$unit" --no-pager | head -30; return
  fi
  scope=$(basename "$(cut -d: -f3 "/proc/$main/cgroup")"); sleep 4
  echo "        $scope and $unit, with $(wc -l < "$S/$unit/cgroup.procs") processes: $(sed 's#.*#/proc/&/cmdline#' "$S/$unit/cgroup.procs" | while read -r f; do tr '\0' '\n' < "$f" | grep -m1 -o -- '--type=[a-z-]*' || basename "$(tr '\0' ' ' < "$f" | cut -d' ' -f1)"; done | sort | uniq -c | tr -s ' \n' ' ')"
  see() { busctl --user --json=short call local.savestate /local/savestate local.savestate Update s '{"script":5,"current":"Desktop 1","desktops":[["d1","Desktop 1"],["d2","Desktop 2"]],"windows":[['"$main"','"$1"',"Desktop 2","'"$name"'","A page","normal",false,["d2"],"{b}",false,"'"$name"'"]]}' >/dev/null; }
  used() { cat "$S/$scope/cpu.stat" "$S/$unit/cpu.stat" | awk '/^usage_usec/ { n += $2 } END { print n }'; }
  see true; sleep 1; local a b; a=$(used); sleep 1; b=$(used)
  ok "[ $((b - a)) -gt 1000 ]" "  in sight: it uses the CPU ($(((b - a) / 1000)) ms in a second)"
  see false; ok_within 4 'grep -q "frozen 1" "$S/$scope/cgroup.events"' "  out of sight: frozen"
  # (recent Chromes take their helpers along to the scope; only their crash handlers stay)
  if tr '\0' '\n' < <(sed 's#.*#/proc/&/cmdline#' "$S/$unit/cgroup.procs" | xargs cat) | grep -q -- '^--type='; then
    ok 'grep -q "frozen 1" "$S/$unit/cgroup.events"' "  and so is the unit it was started in, with its pages"
  fi
  sleep 0.5; a=$(used); sleep 1; b=$(used); ok "[ $((b - a)) = 0 ]" "  none of it uses the CPU any more ($((b - a)) us in a second)"
  ok_within 40 'jour | grep -qF "swap   $scope"' "  its memory moves to swap"
  ok 'busctl --user --json=short call local.savestate /local/savestate local.savestate Explain | grep -q "FROZEN"' "  and savestate why knows it"
  see true; ok_within 3 'grep -q "frozen 0" "$S/$scope/cgroup.events" && grep -q "frozen 0" "$S/$unit/cgroup.events"' "  back: all of it runs"
  systemctl --user stop "$unit" "$scope" 2>/dev/null
}
if command -v Xvfb >/dev/null; then
  Xvfb :77 -screen 0 1024x768x24 >/dev/null 2>&1 & XV=$!; sleep 1
  PAGE='data:text/html,<title>A page</title><script>setInterval(() => { for (let i = 0; i < 1e6; i++); }, 50)</script>'
  if command -v google-chrome >/dev/null; then
    chromium_app chrome google-chrome --user-data-dir="$T/chrome" --no-first-run --no-default-browser-check "$PAGE"
  fi
  if [ -n "${ELECTRON:-}" ]; then
    mkdir "$T/electron"; echo '{"name": "my-electron", "version": "1.0.0", "main": "main.js"}' > "$T/electron/package.json"
    cat > "$T/electron/main.js" <<JS
const { app, BrowserWindow } = require("electron");
app.whenReady().then(() => new BrowserWindow({ width: 400, height: 300 }).loadURL(\`$PAGE\`));
JS
    chromium_app electron "$ELECTRON" --no-sandbox "$T/electron"
  fi
  kill "$XV" 2>/dev/null
fi

systemctl --user stop desktop-savestate.service; ok_within 3 '! stopped' "the service stops: everything runs"
ok '! jour | grep -E "Traceback|\[error\]|\[warn\]"' "no errors or warnings in its log"
ok '! systemd-inhibit --list --no-pager 2>/dev/null | grep -q "Desktop Save States"' "logind doesn't wait for it any more"
[ "$FAILS" = 0 ] || jour | sed 's/^/    /'
systemctl --user stop app-hog-1.scope app-hog-2.scope 2>/dev/null; rm -rf "$T" "$CONF/settings.conf"
echo "FAILURES: $FAILS"
[ "$FAILS" = 0 ]
