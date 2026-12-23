#!/bin/bash
# A frozen app that plays through PipeWire itself, in a real PipeWire with WirePlumber and
# two (virtual) sound cards, listened to. savestate-sound takes it off the card before it
# freezes: everything else must play on, and when it runs again its sound must be back, on
# the output you've chosen meanwhile, with nothing of the detour left behind. The same for
# one that listens to the microphone.
#   dbus-run-session -- tests/sound.sh       (from the repository root)
# Needs pipewire, wireplumber, a C compiler and libpipewire's headers; skips without them.
set -u
cd "$(dirname "$0")/.." || exit 1
for tool in pipewire wireplumber pw-dump pw-cli pw-metadata pw-link pw-play pw-record wpctl gcc pkg-config; do
  command -v $tool >/dev/null || { echo "SKIPPED: $tool isn't installed"; exit 0; }
done
W=$(mktemp -d); PY=${PYTHON:-python3}
# shellcheck disable=SC2046
gcc -O1 -o "$W/rtplay" tests/rtplay.c $(pkg-config --cflags --libs libpipewire-0.3) -lm 2> "$W/gcc" || {
  echo "SKIPPED: libpipewire's headers aren't installed"; exit 0; }
SOUND=("$PY" "$PWD/lib/savestate-sound")
export HOME=$W/home XDG_RUNTIME_DIR=$W/run PIPEWIRE_RUNTIME_DIR=$W/run; mkdir -p "$HOME"; mkdir -m 700 "$XDG_RUNTIME_DIR"
STATE=$W/run/desktop-savestate-sound/app-rtplay-1.scope
FAILS=0; ok() { if eval "$1"; then echo "  ok    $2"; else echo "  FAIL  $2"; FAILS=$((FAILS+1)); fi; }
PIDS=(); finish() { kill -CONT "${PIDS[@]}" 2>/dev/null; kill "${PIDS[@]}" 2>/dev/null; wait 2>/dev/null; rm -rf "$W"; }
trap finish EXIT

pipewire > "$W/pipewire.log" 2>&1 & PIDS+=($!); sleep 0.7
wireplumber > "$W/wireplumber.log" 2>&1 & PIDS+=($!); sleep 2
for card in speakers headphones; do
  pw-cli create-node adapter "{ factory.name=support.null-audio-sink node.name=$card media.class=Audio/Sink object.linger=true audio.position=[FL FR] monitor.channel-volumes=true }" > /dev/null 2>&1
done; sleep 0.7
node() { pw-dump | "$PY" -c 'import json,sys; print(*[o["id"] for o in json.load(sys.stdin) if o["type"].endswith(":Node") and ((o.get("info") or {}).get("props") or {}).get("node.name") == sys.argv[1]])' "$1"; }
wpctl set-default "$(node speakers)"
"$PY" - "$W" <<'PYEOF'
import math, struct, sys, wave
for name, f in (("A", 440), ("C", 2000)):
    w = wave.open(f"{sys.argv[1]}/{name}.wav", "wb"); w.setnchannels(2); w.setsampwidth(2); w.setframerate(48000)
    w.writeframes(b"".join(struct.pack("<hh", *(int(8000 * math.sin(2 * math.pi * f * i / 48000)),) * 2) for i in range(48000 * 40))); w.close()
PYEOF
hear() {   # hear CARD: which tones play there right now: A (another app), B (the app), C (a third)
  timeout -s INT 1.5 pw-record --target "$1" -P '{ stream.capture.sink=true }' --rate 48000 --channels 2 --format s16 "$W/heard.wav" > /dev/null 2>&1
  tones
}
tones() {
  "$PY" - "$W/heard.wav" <<'PYEOF'
import math, struct, sys, wave
w = wave.open(sys.argv[1]); n = w.getnframes(); d = struct.unpack("<%dh" % (2 * n), w.readframes(n))[::2]
d = d[-28800:-4800]             # half a second of it, near the end
def loud(f):
    s = sum(v * math.sin(2 * math.pi * f * i / 48000) for i, v in enumerate(d))
    c = sum(v * math.cos(2 * math.pi * f * i / 48000) for i, v in enumerate(d))
    return 2 * math.hypot(s, c) / max(1, len(d)) > 5000
print("".join(name for name, f in (("A", 440), ("B", 1000), ("C", 2000)) if loud(f)))
PYEOF
}
goes_to() { pw-link -l | "$PY" -c '
import sys
here, out = "", []
for line in sys.stdin:
    if not line.startswith(" "): here = line.strip()
    elif here.startswith("rtplay:output") and "|->" in line: out.append(line.split("|->")[1].strip().split(":")[0])
print(*sorted(out))'; }

pw-play "$W/A.wav" & PIDS+=($!)
"$W/rtplay" 1000 & APP=$!; PIDS+=("$APP"); sleep 1.5
ok '[ "$(hear speakers)" = AB ]' "two apps play: both are heard"
ok 'cat /proc/$APP/task/*/comm | grep -qE "^(data-loop\.|pw-data-loop)"' "  the app plays through PipeWire itself (one of its data threads runs in it)"
"${SOUND[@]}" park "$STATE" "$APP"
ok '[ -s "$STATE" ] && [ "$(goes_to)" = "" ]' "taken off the sound card: linked to nothing"
kill -STOP "$APP"; sleep 1
ok '[ "$(hear speakers)" = A ]' "it freezes: the other app plays on"
pw-play "$W/C.wav" & PIDS+=($!); sleep 1
ok '[ "$(hear speakers)" = AC ]' "  and so does one that starts meanwhile"
wpctl set-default "$(node headphones)"; sleep 1
ok '[ "$(hear headphones)" = AC ] && [ "$(goes_to)" = "" ]' "you switch to headphones: they follow, the frozen app stays off"
kill -CONT "$APP"; "${SOUND[@]}" back "$STATE"; sleep 1
ok '[ "$(hear headphones)" = ABC ] && [ "$(goes_to)" = "headphones headphones" ]' "it thaws: its sound is back, on the headphones"
ok '[ "$(hear speakers)" = "" ]' "  and only there"
ok '[ ! -e "$STATE" ] && [ -z "$(node desktop-savestate.parked)" ] && ! pw-metadata | grep -q parked' "  with nothing left behind"
wpctl set-default "$(node speakers)"; sleep 1
ok '[ "$(hear speakers)" = ABC ] && [ "$(goes_to)" = "speakers speakers" ]' "back to the speakers: it follows, as before"
# An app told to use one output (in a volume control) goes back to that one
serial=$(pw-dump | "$PY" -c 'import json,sys; print(next(o["info"]["props"]["object.serial"] for o in json.load(sys.stdin) if o["type"].endswith(":Node") and o["info"]["props"].get("node.name") == "headphones"))')
pw-metadata "$(node rtplay)" target.object "$serial" Spa:Id > /dev/null; sleep 0.7
"${SOUND[@]}" park "$STATE" "$APP"; ok '[ "$(goes_to)" = "" ]' "moved to one output by hand, then frozen"
"${SOUND[@]}" back "$STATE"; sleep 0.7
ok '[ "$(goes_to)" = "headphones headphones" ]' "  back on that one"
# The microphone (a virtual one that plays tone A) and an app that listens to it itself,
# like a game with voice chat: frozen, it mustn't silence the microphone for the others
pw-cli create-node adapter "{ factory.name=support.null-audio-sink node.name=mic media.class=Audio/Source/Virtual object.linger=true audio.position=[FL FR] }" > /dev/null 2>&1; sleep 0.5
pw-play --target 0 "$W/A.wav" & VOICE=$!; PIDS+=("$VOICE"); sleep 0.7
for side in FL FR; do pw-link "$(pw-dump | "$PY" -c 'import json,sys; d = json.load(sys.stdin)
client = {o["id"] for o in d if o["type"].endswith(":Client") and str(o["info"]["props"].get("pipewire.sec.pid")) == sys.argv[1]}
node = {o["id"] for o in d if o["type"].endswith(":Node") and o["info"]["props"].get("client.id") in client}
print(next(o["id"] for o in d if o["type"].endswith(":Port") and o["info"]["props"]["node.id"] in node and o["info"]["props"].get("audio.channel") == sys.argv[2]))' $VOICE $side)" "mic:input_$side"; done
"$W/rtplay" mic "$W/count" & LISTENER=$!; PIDS+=("$LISTENER"); sleep 1
mic() { PIPEWIRE_PROPS='' timeout -s INT 1.5 pw-record --target mic --rate 48000 --channels 2 --format s16 "$W/heard.wav" > /dev/null 2>&1; tones; }
listens() { local a; a=$(cat "$W/count"); sleep 0.4; [ "$(cat "$W/count")" != "$a" ]; }
ok 'listens && [ "$(mic)" = A ]' "an app listens to the microphone, and so does another"
"${SOUND[@]}" park "$STATE" "$LISTENER"; kill -STOP "$LISTENER"; sleep 1
ok '[ "$(mic)" = A ]' "it freezes: the other one still hears you"
kill -CONT "$LISTENER"; "${SOUND[@]}" back "$STATE"; sleep 0.7
ok 'listens && [ "$(mic)" = A ]' "it thaws: it hears you again"
ok '[ ! -e "$STATE" ] && [ -z "$(node desktop-savestate.parked)" ] && ! pw-metadata | grep -q parked' "  with nothing left behind"
# Nothing to do for apps the sound card doesn't wait for
rm -rf "$W/run/desktop-savestate-sound"; "${SOUND[@]}" park "$STATE" $$
ok '[ $? = 0 ] && [ ! -e "$STATE" ]' "an app without sound: nothing to do"
# Nobody moves it (WirePlumber hangs): it says so, and leaves everything as it was
kill -STOP "${PIDS[1]}"; "${SOUND[@]}" park "$STATE" "$APP"; CODE=$?
kill -CONT "${PIDS[1]}"; sleep 1
ok '[ $CODE = 1 ] && [ ! -e "$STATE" ]' "WirePlumber hangs: it says it couldn't"
ok '[ "$(goes_to)" = "headphones headphones" ] && [ -z "$(node desktop-savestate.parked)" ]' "  and leaves the app where it was"
if [ "$FAILS" != 0 ]; then pw-link -l | head -40; pw-metadata; tail -n 5 "$W"/*.log; fi
echo "FAILURES: $FAILS"
[ "$FAILS" = 0 ]
