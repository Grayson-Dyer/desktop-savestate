#!/bin/bash
# The message-bus watch, on a real dbus-broker (the bus Arch and CachyOS use).
#
# A frozen app can't read its D-Bus messages, so they queue up in the bus. All of a
# user's programs share one allowance there; once it's used up, dbus-broker
# disconnects programs that are still working: whichever next needs room for a
# message (on a desktop that can be KWin, which ends the session). Run 1 shows that
# happening with the watch off; run 2 shows the service letting the frozen app read
# in time, under a flood well past the allowance.
#
# Runs 3 and 4: dbus-broker (up to at least 37) also ends the session when the bus runs
# out of open files (two per connection; systemd gives it 1024). With a low limit, 300
# connections kill it; with the service running, the bus gets more room and survives.
#
# Needs dbus-broker and systemd-socket-activate; skips without them.
# Run from anywhere: tests/bus_watch.sh [path to the service]
set -u
cd "$(dirname "$0")/.." || exit 1
PY=${PYTHON:-python3}
DAEMON=$(realpath "${1:-lib/desktop-savestate-daemon}")
for tool in dbus-broker-launch systemd-socket-activate; do
  command -v "$tool" >/dev/null || { echo "skipped: $tool isn't installed"; exit 0; }
done
[ -S /run/systemd/journal/socket ] || { echo "skipped: dbus-broker-launch needs the journal"; exit 0; }
dbus-broker --version 2>/dev/null | head -1
T=$(mktemp -d)
SCOPE=$T/slice/app-sleeper-1.scope
mkdir -p "$T/home" "$T/run" "$SCOPE"
FAILS=0
ok() { if eval "$1"; then echo "  ok    $2"; else echo "  FAIL  $2"; FAILS=$((FAILS+1)); fi; }
PIDS=()
cleanup() {   # clients first, the bus last (so nobody logs a drop while being stopped)
  local i
  for (( i = ${#PIDS[@]} - 1; i >= 0; i-- )); do kill -CONT "${PIDS[i]}" 2>/dev/null; kill "${PIDS[i]}" 2>/dev/null; done
  wait 2>/dev/null
}
trap cleanup EXIT
dropped() { grep -q DISCONNECTED "$T/healthy.log" "$T/emitter.log" 2>/dev/null; }
waitfor() {   # waitfor SECONDS COMMAND...: until the command succeeds
  local n=$(( $1 * 10 )); shift
  for (( ; n > 0; n-- )); do "$@" 2>/dev/null && return 0; sleep 0.1; done
  return 1
}

# run SECONDS CHECK_EVERY: freeze a client, flood it, stop early if a working one is dropped
run() {
  local secs=$1 every=$2 i
  : > "$SCOPE/cgroup.freeze"; : > "$SCOPE/memory.reclaim"; echo 0 > "$SCOPE/memory.current"
  printf 'populated 1\nfrozen 0\n' > "$SCOPE/cgroup.events"
  rm -f "$T/bus.sock"
  export DBUS_SESSION_BUS_ADDRESS="unix:path=$T/bus.sock"
  systemd-socket-activate -l "$T/bus.sock" env DBUS_SESSION_BUS_ADDRESS="$DBUS_SESSION_BUS_ADDRESS" \
    dbus-broker-launch --scope user > "$T/broker.log" 2>&1 & PIDS+=($!)
  waitfor 10 "$PY" -c 'import dbus; dbus.SessionBus()' || { echo "the bus didn't start"; cat "$T/broker.log"; exit 1; }
  "$PY" tests/bus_peers.py healthy > "$T/healthy.log" 2>&1 & PIDS+=($!)
  "$PY" tests/bus_peers.py sleeper > "$T/sleeper.log" 2>&1 & SLEEPER=$!; PIDS+=($!)
  waitfor 10 grep -q ready "$T/healthy.log" && waitfor 10 grep -q ready "$T/sleeper.log"
  HOME=$T/home XDG_RUNTIME_DIR=$T/run SAVESTATE_APP_SLICE=$T/slice FAKE_FREEZE_STOPS=1 \
    FAKE_SCOPES="{\"$SLEEPER\": \"app-sleeper-1.scope\"}" SAVESTATE_FREEZE_DELAY=0 \
    SAVESTATE_RECLAIM_AFTER=0 SAVESTATE_BUS_CHECK_EVERY="$every" \
    "$PY" tests/daemon_wrap.py "$DAEMON" > "$T/service.log" 2>&1 & PIDS+=($!)
  waitfor 10 grep -q running "$T/service.log"
  # KWin's report: the sleeper's window is on another desktop, so it gets frozen
  dbus-send --session --print-reply --dest=local.savestate /local/savestate local.savestate.Update \
    string:"{\"current\":\"Desktop 1\",\"windows\":[[$SLEEPER,false,\"Desktop 2\",\"sleeper\",\"S\"]]}" >/dev/null
  waitfor 5 grep -q "^freeze app-sleeper-1.scope" "$T/service.log"
  "$PY" tests/bus_peers.py emitter 65536 12 > "$T/emitter.log" 2>&1 & PIDS+=($!)   # ~7.5 MiB/s
  for (( i = 0; i < secs * 2; i++ )); do
    dropped && break
    sleep 0.5
  done
  if [ -n "${DEBUG:-}" ]; then   # DEBUG=1 tests/bus_watch.sh: what each run saw
    echo "  [after $(( i / 2 )) s] sleeper $(ps -o stat= -p "$SLEEPER")"
    grep -hE "^(freeze|drain|thaw)|DISCONNECTED" "$T/service.log" "$T/healthy.log" "$T/emitter.log" \
      | sed 's/^/  | /' | tail -n 8
  fi
  dropped && DROPPED=1 || DROPPED=0
  cleanup; PIDS=()
}

echo "run 1: watch off (about 40 s)"
run 60 0
ok '[ $DROPPED = 1 ]' "a frozen app's messages fill the allowance: the bus drops a working client"
echo "run 2: watch on (60 s, about 450 MiB sent: well past the allowance)"
run 60 2
ok '[ $DROPPED = 0 ]' "with the watch, no working client is dropped"
ok 'grep -q "^drain  app-sleeper-1.scope" "$T/service.log"' "the frozen app was let read its messages"
ok '! grep -q "^\[error\]" "$T/service.log"' "no errors in the service log"

# files_run WITH_SERVICE [CONNECTIONS]: a bus allowed 256 open files, then 300 (or more)
# more connections
files_run() {
  rm -f "$T/bus.sock"; : > "$T/service.log"; : > "$T/conns.log"
  export DBUS_SESSION_BUS_ADDRESS="unix:path=$T/bus.sock"
  ( ulimit -Sn 256
    exec systemd-socket-activate -l "$T/bus.sock" env DBUS_SESSION_BUS_ADDRESS="$DBUS_SESSION_BUS_ADDRESS" \
      dbus-broker-launch --scope user ) > "$T/broker.log" 2>&1 & LAUNCHER=$!; PIDS+=($!)
  waitfor 10 "$PY" -c 'import dbus; dbus.SessionBus()' || { echo "the bus didn't start"; exit 1; }
  if [ "$1" = 1 ]; then
    HOME=$T/home XDG_RUNTIME_DIR=$T/run SAVESTATE_APP_SLICE=$T/slice FAKE_SCOPES='{}' \
      SAVESTATE_BUS_FILES_EVERY=1 "$PY" tests/daemon_wrap.py "$DAEMON" > "$T/service.log" 2>&1 & PIDS+=($!)
    waitfor 10 grep -q "^message bus: room for" "$T/service.log"
  fi
  "$PY" tests/bus_peers.py connections "${2:-300}" > "$T/conns.log" 2>&1 & PIDS+=($!)
  waitfor 20 grep -qE "holding|failed" "$T/conns.log"; sleep 0.5
}
echo "run 3: a bus allowed 256 open files, 300 connections, no service"
files_run 0
if kill -0 "$LAUNCHER" 2>/dev/null; then   # a dbus-broker with issue #435 fixed (or patched) lives on
  ok '! grep -q "holding 300" "$T/conns.log"' "this dbus-broker survives running out of open files, but turns connections away"
else
  ok true "the bus runs out of open files and dies (as dbus-broker 37 did on a real desktop)"
fi
cleanup; PIDS=()
echo "run 4: the same with the service running, and 600 connections"
files_run 1 600
ok 'kill -0 $LAUNCHER 2>/dev/null && grep -q "holding 600" "$T/conns.log"' "the bus has room: all 600 connected, still running"
ok 'grep -q "^message bus: room for" "$T/service.log"' "the service gave the bus more room (it says so in the log)"
waitfor 5 grep -q "^message bus: holds " "$T/service.log"
ok 'grep -qE "^message bus: holds [0-9]+ open files of [0-9]+: 6[0-9]{2} connections \(most: python[0-9.]* 6[0-9]{2}" "$T/service.log"' \
   "its open files, looked at every minute, are noted with who holds them"
cleanup; PIDS=()

echo "FAILURES: $FAILS"
[ "$FAILS" = 0 ]
