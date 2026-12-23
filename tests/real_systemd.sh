#!/bin/bash
# The installed service under the real systemd (your user manager), with real apps in real
# scopes, real memory and swap, and the real logind. KWin's reports are the test's own.
#   tests/real_systemd.sh      (after "make install"; for a machine where nobody uses it:
#                               CI. Needs a user manager, a session bus and swap)
set -u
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
ok 'grep -qx savestate-swap $(sed "s#.*#/proc/&/comm#" "$ROOT"/savestate.slice/savestate-swap-*.scope/cgroup.procs)' "  that's where the helpers are" || { find "$ROOT/savestate.slice"; }
ok_within 60 'jour | grep -q "^swap   app-hog-1.scope"' "  done"
ok '[ "$(cat "$S/app-hog-1.scope/memory.swap.current")" -gt $((500 << 20)) ]' "  most of it is in swap ($(($(cat "$S/app-hog-1.scope/memory.swap.current") >> 20)) MiB)"
ok_within 5 '! ls -d "$ROOT"/savestate.slice/savestate-swap-*.scope' "  and the helpers' group is gone"
launch app-hog-2.scope 1; ok_within 5 '! stopped' "opened again: systemd says so, and the frozen one is woken"
ok 'jour | grep -q "^wake   app-hog-1.scope  (you launched hog again)"' "  and the log says why"
report true > /dev/null; ok '! stopped' "back in sight: it runs, with its memory from swap"
report false > /dev/null; ok_within 3 'stopped' "away: frozen again"
systemctl --user stop desktop-savestate.service; ok_within 3 '! stopped' "the service stops: everything runs"
ok '! jour | grep -E "Traceback|\[error\]|\[warn\]"' "no errors or warnings in its log"
ok '! systemd-inhibit --list --no-pager 2>/dev/null | grep -q "Desktop Save States"' "logind doesn't wait for it any more"
[ "$FAILS" = 0 ] || jour | sed 's/^/    /'
systemctl --user stop app-hog-1.scope app-hog-2.scope 2>/dev/null; rm -rf "$T" "$CONF/settings.conf"
echo "FAILURES: $FAILS"
[ "$FAILS" = 0 ]
