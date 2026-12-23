#!/bin/bash
# Integration test: runs the real service on a private D-Bus session bus and sends it
# the messages KWin and ksmserver would, then checks files and logs. Also logs out and
# back in (a new KWin process) in the ways that happen on real desktops.
#   dbus-run-session -- tests/integration.sh            (from the repository root)
# Needs python-dbus and python-gobject. PYTHON picks the interpreter (default python3).
set -u
cd "$(dirname "$0")/.." || exit 1
PY=${PYTHON:-python3}
DAEMON=${1:-lib/desktop-savestate-daemon}; T=$(mktemp -d); S=$T/slice; mkdir -p $S $T/home $T/run
for n in app-code-1.scope app-floorp-desktop-2-5.scope app-code-2.scope; do
  mkdir -p $S/$n; echo 0 > $S/$n/cgroup.freeze; : > $S/$n/cgroup.procs
  printf 'populated 1\nfrozen 0\n' > $S/$n/cgroup.events; echo $((600<<20)) > $S/$n/memory.current; : > $S/$n/memory.reclaim
done
export HOME=$T/home XDG_RUNTIME_DIR=$T/run SAVESTATE_APP_SLICE=$S SAVESTATE_RECLAIM_AFTER=1 SAVESTATE_FREEZE_DELAY=0.3
export SAVESTATE_DATA_DIR=$PWD/share
export FAKE_SCOPES='{"101": "app-code-1.scope", "102": "app-floorp-desktop-2-5.scope", "201": "app-code-2.scope"}'
LAYOUT=$HOME/.config/desktop-savestate/layout.json

start_kwin() {      # a new KWin process = a new login
  "$PY" tests/fake_kwin.py & KW=$!
  for _ in $(seq 50); do busctl --user status org.kde.KWin >/dev/null 2>&1 && return; sleep 0.1; done
}
stop_kwin() { kill $KW 2>/dev/null; wait $KW 2>/dev/null; sleep 0.3; }
start_service() {
  "$PY" tests/daemon_wrap.py "$DAEMON" >> $T/log 2>&1 & DM=$!
  for _ in $(seq 50); do busctl --user status local.savestate >/dev/null 2>&1 && return; sleep 0.1; done
}
stop_service() { kill -TERM $DM; wait $DM; }
call() { dbus-send --session --dest=local.savestate --type=method_call --print-reply=literal /local/savestate "local.savestate.$1" "${@:2}" 2>&1; }
upd() { call Update "string:$1" >/dev/null; }
place() { call Place int32:"$1" string:"$2" string:"$3" string:"$4" boolean:false | tr -d ' '; }
D='[["d1","Desktop 1"],["d2","Desktop 2"]]'
ok() { if eval "$1"; then echo "  ok    $2"; else echo "  FAIL  $2"; FAILS=$((FAILS+1)); fi; }
FAILS=0

start_kwin
start_later() {     # the service in the middle of a login (right after one, apps get 20 s before they freeze)
  export FAKE_KWIN_AGE_ADD=600; start_service; unset FAKE_KWIN_AGE_ADD
}
start_later
# 1. code hidden (Desktop 2), floorp visible -> code freezes after the 0.3 s delay
upd '{"current":"Desktop 1","desktops":'"$D"',"windows":[[101,false,"Desktop 2","code","api","normal",false,["d2"],"{c}"],[102,true,"Desktop 1","floorp","yt","normal",false,["d1"],"{f}"]]}'
ok '[ "$(cat $S/app-code-1.scope/cgroup.freeze)" = 0 ]' "not frozen before the freeze delay"
sleep 0.7
ok '[ "$(cat $S/app-code-1.scope/cgroup.freeze)" = 1 ]' "frozen after the delay (GLib recheck timer)"
ok '[ "$(cat $S/app-floorp-desktop-2-5.scope/cgroup.freeze)" = 0 ]' "visible app untouched"
# 2. after RECLAIM_AFTER (1 s) its memory is moved to swap by the worker thread
sleep 1.6
ok '[ -s $S/app-code-1.scope/memory.reclaim ]' "memory moved to swap (timer, then a child process at idle priority)"
ok 'grep -q "^swap   app-code-1.scope" $T/log' "logged the swap"
# 3. switch to Desktop 2: instant thaw
upd '{"current":"Desktop 2","desktops":'"$D"',"windows":[[101,true,"Desktop 2","code","api","normal",false,["d2"],"{c}"],[102,false,"Desktop 1","floorp","yt","normal",false,["d1"],"{f}"]]}'
ok '[ "$(cat $S/app-code-1.scope/cgroup.freeze)" = 0 ]' "thawed instantly on switching back"
# 4. layout.json: written ~5 s after real changes; a title-only change waits (timer cancel/replace works)
#    (GLib's whole-second timers may fire up to a second late, hence 6.5 s)
sleep 6.5
ok '[ -s $LAYOUT ]' "layout saved within ~5 s"
C1=$(md5sum < $LAYOUT)
upd '{"current":"Desktop 2","desktops":'"$D"',"windows":[[101,true,"Desktop 2","code","api - edited","normal",false,["d2"],"{c}"],[102,false,"Desktop 1","floorp","yt","normal",false,["d1"],"{f}"]]}'
sleep 5.5
ok '[ "$(md5sum < $LAYOUT)" = "$C1" ]' "title-only change not written within 5 s"
upd '{"current":"Desktop 2","desktops":'"$D"',"windows":[[101,true,"Desktop 2","code","api - edited","normal",false,["d1"],"{c}"],[102,false,"Desktop 1","floorp","yt","normal",false,["d1"],"{f}"]]}'
sleep 6.5
ok 'grep -q "api - edited" $LAYOUT' "a real change brings the pending write forward (old timer removed)"
# 5. Place after login with nothing to restore -> "done"
ok '[ "$(place 101 code x {z})" = done ]' "Place answers done (no restore)"
# 6. layout / explain / status methods still answer
ok 'call Layout | grep -q "Desktop memory: ON"' "Layout method"
ok 'call Explain | grep -q "You.re on: Desktop 2"' "Explain method"
# 7. KDE starts ending the session -> everything thawed, no refreezing; logout cancelled -> resumes
upd '{"current":"Desktop 1","desktops":'"$D"',"windows":[[101,false,"Desktop 2","code","api","normal",false,["d2"],"{c}"],[102,true,"Desktop 1","floorp","yt","normal",false,["d1"],"{f}"]]}'
sleep 0.7
ok '[ "$(cat $S/app-code-1.scope/cgroup.freeze)" = 1 ]' "frozen again before logout"
dbus-send --session --dest=org.kde.KWin --type=method_call --print-reply /Session org.kde.KWin.Session.setState uint32:2 >/dev/null
sleep 0.5
ok '[ "$(cat $S/app-code-1.scope/cgroup.freeze)" = 0 ]' "session ending (seen through the D-Bus monitor): thawed"
upd '{"current":"Desktop 1","desktops":'"$D"',"windows":[[101,false,"Desktop 2","code","api","normal",false,["d2"],"{c}"],[102,true,"Desktop 1","floorp","yt","normal",false,["d1"],"{f}"]]}'
sleep 0.7
ok '[ "$(cat $S/app-code-1.scope/cgroup.freeze)" = 0 ]' "no freezing while the session ends"
dbus-send --session --dest=org.kde.KWin --type=method_call --print-reply /Session org.kde.KWin.Session.setState uint32:0 >/dev/null
sleep 0.8
ok '[ "$(cat $S/app-code-1.scope/cgroup.freeze)" = 1 ]' "logout cancelled: freezing resumes"
# 8. Logout: SIGTERM thaws everything, saves the layout with the session end, exits cleanly
stop_service; RC=$?
ok '[ $RC = 0 ]' "clean exit on SIGTERM"
ok '[ "$(cat $S/app-code-1.scope/cgroup.freeze)" = 0 ]' "everything thawed on exit"
ok '"$PY" -c "import json,sys; d=json.load(open(sys.argv[1])); assert d[\"session_end\"]" $LAYOUT' "layout saved with session end"

# 9. Log back in while the runtime folder survived the logout (common on real desktops):
#    a new KWin, a new service, the old marker still there -> windows must still go back
stop_kwin; start_kwin
start_service
upd '{"current":"Desktop 1","desktops":'"$D"',"windows":[]}'
ok '[ "$(place 201 code api {n1})" = d2 ]' "re-login: reopened window goes back to its desktop"
ok 'grep -q "^restore: 2 window" $T/log' "re-login: logged what it restores"
upd '{"current":"Desktop 1","desktops":'"$D"',"windows":[[201,false,"Desktop 2","code","api","normal",false,["d2"],"{n1}"]]}'
# 10. The service restarts in the middle of that login (update, crash): no second restore
stop_service; start_service
upd '{"current":"Desktop 1","desktops":'"$D"',"windows":[[201,false,"Desktop 2","code","api","normal",false,["d2"],"{n1}"]]}'
ok '[ "$(place 201 code api {n2})" = done ]' "service restart mid-login: nothing restored twice"
ok 'grep -q "already done for this login" $T/log' "service restart: logged why"
# 11. Log out and in while the service keeps running (no stop in between)
stop_kwin; start_kwin
upd '{"current":"Desktop 1","desktops":'"$D"',"windows":[]}'
ok '[ "$(place 201 code api {n3})" = d2 ]' "service kept running across re-login: restores too"
ok 'grep -q "new login" $T/log' "service kept running: noticed the new login"
# 12. savestate doctor reads the service's self-report
sed "s#/usr/bin/python3#$PY#g" bin/savestate > $T/savestate && chmod +x $T/savestate
$T/savestate doctor > $T/doctor 2>&1
ok 'grep -q "service version" $T/doctor && grep -q "restore at login" $T/doctor' "doctor shows the service's report"
stop_service
# 13. An update restarts the service long after login, with the empty marker 1.1.1 left
#     behind: nothing may be restored (it would move windows you've opened since)
write_layout() { printf '{"session_end": 1, "desktops": %s, "windows": [{"cls": "code", "title": "api", "desktops": ["d2"], "all": false, "floorp": null, "removed_at": null, "order": 1}]}' "$D" > $LAYOUT; }
stop_kwin; start_kwin; write_layout; : > $XDG_RUNTIME_DIR/desktop-savestate.restored
start_later
upd '{"current":"Desktop 1","desktops":'"$D"',"windows":[]}'
ok '[ "$(place 201 code api {n4})" = done ]' "service started 10 min after login: nothing restored"
ok 'grep -q "restore: not needed: the service started 10 min after you logged in" $T/log' "late start: logged why"
stop_service
#     control: the same layout at a real login is put back
stop_kwin; start_kwin; write_layout; start_service
upd '{"current":"Desktop 1","desktops":'"$D"',"windows":[]}'
ok '[ "$(place 201 code api {n5})" = d2 ]' "same layout at a fresh login: restored"
stop_service
# 14. Per-desktop Floorp: after login every profile that was open is opened once,
#     Desktop 1's included. Right away when Plasma isn't going to launch Floorp...
FR=$T/fr; mkdir -p $FR/main $FR/savestate-profiles/desktop-2 $T/state
printf "FLOORP_CMD=(floorp)\nFLOORP_ROOT='%s'\nFLOORP_MAIN_NAME='main'\nFLOORP_MAIN_DIR='%s/main'\n" "$FR" "$FR" \
  > $HOME/.config/desktop-savestate/floorp.conf
printf '#!/bin/sh\necho "$SAVESTATE_FLOORP_DESKTOP" >> %s/launched\n' "$T" > $T/fake-launcher; chmod +x $T/fake-launcher
export SAVESTATE_FLOORP_LAUNCHER=$T/fake-launcher XDG_STATE_HOME=$T/state
write_floorp_layout() { printf '{"session_end": 1, "desktops": %s, "windows": [%s, %s, %s]}' "$D" \
  '{"cls": "floorp", "title": "Video - YouTube — Ablaze Floorp", "desktops": ["d1"], "all": false, "floorp": null, "removed_at": null, "order": 1}' \
  '{"cls": "floorp", "title": "Docs — Ablaze Floorp", "desktops": ["d2"], "all": false, "floorp": null, "removed_at": null, "order": 2}' \
  '{"cls": "floorp", "title": "Music", "desktops": ["d2"], "all": false, "floorp": 2, "removed_at": null, "order": 3}' > $LAYOUT; }
printf '[0]\nappId=org.kde.dolphin.desktop\n' > $T/state/plasmasessionrestorestaterc
: > $T/launched
stop_kwin; start_kwin; write_floorp_layout; start_service
upd '{"current":"Desktop 1","desktops":'"$D"',"windows":[]}'
sleep 3
ok '[ "$(sort $T/launched | tr "\n" " ")" = "1 2 " ]' "Plasma won't launch Floorp: every profile opened right away"
#     a window still showing just the app name waits; its real title says where it goes
ok '[ "$(place 301 floorp "Ablaze Floorp" {p1})" = wait ]' "placeholder title: waits"
ok '[ "$(place 301 floorp "Docs — Ablaze Floorp" {p1})" = d2 ]' "real title: straight to its desktop"
stop_service
#     ...and when Plasma launches Floorp, that gets Desktop 1's; the copy opens alongside
printf '[0]\nappId=floorp.desktop\n' > $T/state/plasmasessionrestorestaterc
: > $T/launched
stop_kwin; start_kwin; write_floorp_layout; start_service
upd '{"current":"Desktop 1","desktops":'"$D"',"windows":[]}'
sleep 1.5
ok '[ ! -s $T/launched ]' "Plasma will launch Floorp: the service leaves it to Plasma"
ok '[ "$(call FloorpRestoreNext | tr -d " ")" = 1 ]' "Plasma's launch is handed Desktop 1's Floorp"
sleep 3
ok '[ "$(cat $T/launched)" = 2 ]' "the copy is opened alongside"
ok 'grep -q "restore Floorp for desktop 1 (your own profile)" $T/log' "logged what it reopened"
stop_service
unset SAVESTATE_FLOORP_LAUNCHER

# 15. After the session crashed, the service restarts in a session with no KWin and is
#     stopped when you log in again: having seen no windows, it keeps the saved layout
write_layout; C=$(md5sum < $LAYOUT)
start_service; stop_service
ok '[ "$(md5sum < $LAYOUT)" = "$C" ]' "no window reports since it started: the saved layout is kept"
ok 'grep -q "^kept the saved layout: no windows reported since the service started" $T/log' "and the log says so"

# 16. Frozen apps move to swap only when RAM runs low (the default since 1.3): nothing while
#     there's room; when it's low and a game goes fullscreen with more set aside for games
#     (SAVESTATE_GAME_KEEP_FREE=50; the same line by default since 1.5), the service looks
#     at once and moves the frozen app (its rule lets it go first, without the usual 10 s wait)
mem() { printf 'MemTotal:       33554432 kB\nMemFree:         1000000 kB\nMemAvailable:   %s kB\n' "$1" > $T/meminfo; }
mem 20971520
printf 'code-2 swap-first\n' > $HOME/.config/desktop-savestate/rules.txt
: > $S/app-code-2.scope/memory.reclaim
export SAVESTATE_SWAP_WHEN=low-ram SAVESTATE_MEMINFO=$T/meminfo SAVESTATE_GAME_KEEP_FREE=50; start_later
unset SAVESTATE_SWAP_WHEN SAVESTATE_MEMINFO SAVESTATE_GAME_KEEP_FREE
upd '{"script":3,"current":"Desktop 1","desktops":'"$D"',"windows":[[201,false,"Desktop 2","code","x","normal",false,["d2"],"{k}"]]}'
sleep 1.5
ok '[ "$(cat $S/app-code-2.scope/cgroup.freeze)" = 1 ] && [ ! -s $S/app-code-2.scope/memory.reclaim ]' \
   "low-ram: frozen, but with plenty of RAM it stays in RAM"
mem 6291456
upd '{"script":3,"current":"Desktop 1","desktops":'"$D"',"windows":[[201,false,"Desktop 2","code","x","normal",false,["d2"],"{k}"],[102,true,"Desktop 1","game","Game","normal",true,["d1"],"{g}"]]}'
sleep 1.5
ok '[ -s $S/app-code-2.scope/memory.reclaim ]' "RAM low, a game goes fullscreen: moved to swap right away"
ok 'grep -q "^low RAM: 6.0 GiB free, keeping 16.0 GiB free while a fullscreen window is on screen" $T/log' "logged why"
ok 'grep -q "^swap   app-code-2.scope" $T/log' "and logged the move"
ok 'call SwapStatus | grep -q "below 8.0 GiB (25%, 50% while a fullscreen window is on screen); 6.0 GiB free now"' \
   "SwapStatus answers"
ok 'call Overview | grep -q "\"state\": \"swapped\""' "Overview: the app shows as moved to swap"
stop_service
rm $HOME/.config/desktop-savestate/rules.txt

# 18. The panel widget: the service tells it when what its icon shows changes (nothing
#     polls it), pauses and resumes when it's clicked, and keeps an app in RAM
"$PY" -u -c '
import dbus, dbus.mainloop.glib
from gi.repository import GLib
dbus.mainloop.glib.DBusGMainLoop(set_as_default=True)
dbus.SessionBus().add_signal_receiver(lambda s: print(s, flush=True), signal_name="Changed",
                                      dbus_interface="local.savestate", path="/local/savestate")
GLib.MainLoop().run()' > $T/changed 2>&1 & LISTEN=$!
export SAVESTATE_CLI=$T/savestate; start_later; unset SAVESTATE_CLI
upd '{"script":3,"current":"Desktop 1","desktops":'"$D"',"windows":[[201,false,"Desktop 2","code","x","normal",false,["d2"],"{k}"]]}'
sleep 1
ok 'grep -q "\"frozen\": 1" $T/changed' "an app froze: the widget is told"
n=$(wc -l < $T/changed)
ok 'call SetPaused boolean:true | grep -q "\"paused\": true"' "SetPaused: the reply says it's paused"
ok '[ "$(cat $S/app-code-2.scope/cgroup.freeze)" = 0 ] && [ -e $HOME/.config/desktop-savestate/paused ]' \
   "  everything unfrozen at once"
sleep 0.5
ok 'tail -n +$((n + 1)) $T/changed | grep -q "\"paused\": true"' "  and the widget is told"
call SetPaused boolean:false > /dev/null; sleep 1
ok '[ "$(cat $S/app-code-2.scope/cgroup.freeze)" = 1 ] && [ ! -e $HOME/.config/desktop-savestate/paused ]' \
   "resumed: the hidden app freezes again right away (no desktop switch needed)"
ok 'call Summary | grep -q "\"frozen\": 1"' "Summary answers"
call KeepInRam string:code-2 boolean:true > /dev/null; sleep 1
ok 'grep -q "^code-2 keep-in-ram" $HOME/.config/desktop-savestate/rules.txt' "KeepInRam: the rule is in rules.txt"
ok 'call Overview | grep -q "\"keep_in_ram\": true"' "  and Overview shows it"
stop_service; kill $LISTEN 2>/dev/null; wait $LISTEN 2>/dev/null
rm -f $HOME/.config/desktop-savestate/rules.txt

# 17. Turned off ('savestate off'): the real service won't start, exits cleanly (so
# systemd doesn't restart it), touching nothing
touch $HOME/.config/desktop-savestate/off
"$PY" tests/daemon_wrap.py "$DAEMON" >> $T/log 2>&1; rc=$?
ok '[ $rc = 0 ] && tail -1 $T/log | grep -q "^turned off (.savestate off.): not starting"' "turned off: it doesn't start, and exits cleanly"
ok '! busctl --user status local.savestate >/dev/null 2>&1' "  and it isn't on the bus"
rm $HOME/.config/desktop-savestate/off

ok '! grep -qE "Traceback|\[error\]" $T/log' "no errors in the service log"
stop_kwin
echo "--- savestate doctor (inside the test bus: no systemd, no pacman here):"; sed 's/^/    /' $T/doctor
echo "--- service log:"; sed 's/^/    /' $T/log
echo "FAILURES: $FAILS"
[ "$FAILS" = 0 ]
