#!/bin/bash
# Integration test: runs the real service on a private D-Bus session bus and sends it
# the messages KWin and ksmserver would, then checks files and logs.
#   dbus-run-session -- tests/integration.sh            (from the repository root)
# Needs python-dbus and python-gobject. PYTHON picks the interpreter (default python3).
set -u
cd "$(dirname "$0")/.." || exit 1
PY=${PYTHON:-python3}
DAEMON=${1:-lib/desktop-savestate-daemon}; T=$(mktemp -d); S=$T/slice; mkdir -p $S $T/home $T/run
for n in app-code-1.scope app-floorp-desktop-2-5.scope; do
  mkdir -p $S/$n; echo 0 > $S/$n/cgroup.freeze; : > $S/$n/cgroup.procs
  printf 'populated 1\nfrozen 0\n' > $S/$n/cgroup.events; echo $((600<<20)) > $S/$n/memory.current; : > $S/$n/memory.reclaim
done
export HOME=$T/home XDG_RUNTIME_DIR=$T/run SAVESTATE_APP_SLICE=$S SAVESTATE_RECLAIM_AFTER=1 SAVESTATE_FREEZE_DELAY=0.3
export SAVESTATE_DATA_DIR=$PWD/share
export FAKE_SCOPES='{"101": "app-code-1.scope", "102": "app-floorp-desktop-2-5.scope"}'
"$PY" tests/fake_kwin.py & KW=$!
"$PY" tests/daemon_wrap.py "$DAEMON" > $T/log 2>&1 & DM=$!
for i in $(seq 50); do busctl --user status local.savestate >/dev/null 2>&1 && break; sleep 0.1; done
call() { dbus-send --session --dest=local.savestate --type=method_call --print-reply=literal /local/savestate "local.savestate.$1" "${@:2}" 2>&1; }
upd() { call Update "string:$1" >/dev/null; }
D='[["d1","Desktop 1"],["d2","Desktop 2"]]'
ok() { if eval "$1"; then echo "  ok    $2"; else echo "  FAIL  $2"; FAILS=$((FAILS+1)); fi; }
FAILS=0
# 1. code hidden (Desktop 2), floorp visible -> code freezes after the 0.3 s delay
upd '{"current":"Desktop 1","desktops":'"$D"',"windows":[[101,false,"Desktop 2","code","api","normal",false,["d2"],"{c}"],[102,true,"Desktop 1","floorp","yt","normal",false,["d1"],"{f}"]]}'
ok '[ "$(cat $S/app-code-1.scope/cgroup.freeze)" = 0 ]' "not frozen before the freeze delay"
sleep 0.7
ok '[ "$(cat $S/app-code-1.scope/cgroup.freeze)" = 1 ]' "frozen after the delay (GLib recheck timer)"
ok '[ "$(cat $S/app-floorp-desktop-2-5.scope/cgroup.freeze)" = 0 ]' "visible app untouched"
# 2. after RECLAIM_AFTER (1 s) its memory is moved to swap by the worker thread
sleep 1.6
ok '[ -s $S/app-code-1.scope/memory.reclaim ]' "memory moved to swap (timer with arguments + queue + worker)"
ok 'grep -q "^swap   app-code-1.scope" $T/log' "logged the swap"
# 3. switch to Desktop 2: instant thaw
upd '{"current":"Desktop 2","desktops":'"$D"',"windows":[[101,true,"Desktop 2","code","api","normal",false,["d2"],"{c}"],[102,false,"Desktop 1","floorp","yt","normal",false,["d1"],"{f}"]]}'
ok '[ "$(cat $S/app-code-1.scope/cgroup.freeze)" = 0 ]' "thawed instantly on switching back"
# 4. layout.json: written ~5 s after real changes; a title-only change waits (timer cancel/replace works)
sleep 5.5
ok '[ -s $HOME/.config/desktop-savestate/layout.json ]' "layout saved within ~5 s"
M1=$(stat -c %Y.%N $HOME/.config/desktop-savestate/layout.json | cut -d. -f1); C1=$(md5sum < $HOME/.config/desktop-savestate/layout.json)
upd '{"current":"Desktop 2","desktops":'"$D"',"windows":[[101,true,"Desktop 2","code","api - edited","normal",false,["d2"],"{c}"],[102,false,"Desktop 1","floorp","yt","normal",false,["d1"],"{f}"]]}'
sleep 5.5
ok '[ "$(md5sum < $HOME/.config/desktop-savestate/layout.json)" = "$C1" ]' "title-only change not written within 5 s"
upd '{"current":"Desktop 2","desktops":'"$D"',"windows":[[101,true,"Desktop 2","code","api - edited","normal",false,["d1"],"{c}"],[102,false,"Desktop 1","floorp","yt","normal",false,["d1"],"{f}"]]}'
sleep 5.5
ok 'grep -q "api - edited" $HOME/.config/desktop-savestate/layout.json' "a real change brings the pending write forward (old timer removed)"
# 5. Place after login with nothing to restore -> "done"
ok '[ "$(call Place int32:101 string:code string:x string:{z} boolean:false | tr -d " ")" = done ]' "Place answers done (no restore)"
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
# 8. SIGTERM: thaw everything, save layout with session end, exit cleanly
kill -TERM $DM; wait $DM; RC=$?
ok '[ $RC = 0 ]' "clean exit on SIGTERM"
ok '[ "$(cat $S/app-code-1.scope/cgroup.freeze)" = 0 ]' "everything thawed on exit"
ok '"$PY" -c "import json,sys; d=json.load(open(sys.argv[1])); assert d[\"session_end\"]" $HOME/.config/desktop-savestate/layout.json' "layout saved with session end"
ok '! grep -qE "Traceback|\[error\]" $T/log' "no errors in the service log"
kill $KW 2>/dev/null
echo "--- service log:"; sed 's/^/    /' $T/log
echo "FAILURES: $FAILS"
[ "$FAILS" = 0 ]
