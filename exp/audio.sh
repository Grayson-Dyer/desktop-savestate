#!/bin/bash
# TOOL=none|park   an app (rtplay) plays and is stopped; others play on
W=$(mktemp -d); cd "$W" || exit 1
SND=${SND:-/home/claude/desktop-savestate/lib/savestate-sound}
SRC=${SRC:-/tmp/ci-wt/exp/rtplay.c}
gcc -O1 -o rtplay "$SRC" $(pkg-config --cflags --libs libpipewire-0.3) -lm || exit 1
export HOME=$W/home XDG_RUNTIME_DIR=$W/run PIPEWIRE_RUNTIME_DIR=$W/run; mkdir -p "$HOME" "$XDG_RUNTIME_DIR"; chmod 700 run
pipewire > pw.log 2>&1 & P1=$!
sleep 0.7; WIREPLUMBER_DEBUG=${WPD:-2} wireplumber > wp.log 2>&1 & P2=$!
sleep 2
for s in testsink other; do
pw-cli create-node adapter "{ factory.name=support.null-audio-sink node.name=$s media.class=Audio/Sink object.linger=true audio.position=[FL FR] monitor.channel-volumes=true }" >/dev/null 2>&1; done
sleep 0.5; wpctl set-default "$(pw-dump | python3 -c 'import json,sys; print([o["id"] for o in json.load(sys.stdin) if ((o.get("info") or {}).get("props") or {}).get("node.name")=="testsink"][0])')"
python3 - <<'PY'
import wave, struct, math
for name, f in (("a", 440), ("b", 1000), ("c", 2000)):
    w = wave.open(f"{name}.wav", "wb"); w.setnchannels(2); w.setsampwidth(2); w.setframerate(48000)
    w.writeframes(b"".join(struct.pack("<hh", *(int(8000 * math.sin(2 * math.pi * f * i / 48000)),) * 2) for i in range(48000 * 25))); w.close()
PY
pw-play a.wav & A=$!
./rtplay 1000 & B=$!
sleep 1
rec() { pw-record --target "$1" -P '{ stream.capture.sink=true }' --rate 48000 --channels 2 --format s16 "$1.wav" & }
rec testsink; R=$!; rec other; R2=$!
sleep 2
show() { echo "== $1"; pw-link -l | grep -A3 -E "^(rtplay|pw-play|testsink|other|desktop-savestate).*playback_FL|rtplay.*output_FL" | head -24; }
show "before"
if [ "$1" = park ]; then t0=$(date +%s%N); python3 "$SND" park "$W/run/snd/app.json" $B; echo "parked in $(( ($(date +%s%N)-t0)/1000000 )) ms: $(cat "$W/run/snd/app.json")"; fi
kill -STOP $B; show "stopped"; sleep 1.5
pw-play c.wav & C=$!      # another app starts a sound meanwhile
sleep 1.5; timeout 2 pw-top -b -n 2 2>/dev/null | tail -8
if [ "$2" = switch ]; then wpctl set-default "$(pw-dump | python3 -c 'import json,sys; print([o["id"] for o in json.load(sys.stdin) if ((o.get("info") or {}).get("props") or {}).get("node.name")=="other"][0])')"; sleep 0.5; show "other output chosen while stopped"; fi
sleep 1; kill -CONT $B
if [ "$1" = park ]; then t0=$(date +%s%N); python3 "$SND" back "$W/run/snd/app.json"; echo "back in $(( ($(date +%s%N)-t0)/1000000 )) ms"; fi
sleep 1.5; show "after"; pw-metadata 2>/dev/null | grep target; ls "$W/run/snd" 2>/dev/null; pw-dump | grep -c desktop-savestate.parked
wpctl set-default "$(pw-dump | python3 -c 'import json,sys; print([o["id"] for o in json.load(sys.stdin) if ((o.get("info") or {}).get("props") or {}).get("node.name")=="'"$([ "$2" = switch ] && echo testsink || echo other)"'"][0])')"
sleep 1; show "output changed after"
sleep 1.5; kill $C; kill -INT $R $R2; sleep 0.5; kill $A $B; kill $P2 $P1; wait 2>/dev/null
cat > power.py <<'PY'
import wave, struct, math, sys
def power(x, f, r):
    s = sum(v * math.sin(2*math.pi*f*i/r) for i, v in enumerate(x)); c = sum(v * math.cos(2*math.pi*f*i/r) for i, v in enumerate(x))
    return 2 * math.hypot(s, c) / max(1, len(x))
for name in ("testsink", "other"):
    try: w = wave.open(name + ".wav")
    except Exception as e: print(name, e); continue
    n = w.getnframes(); d = struct.unpack("<%dh" % (2 * n), w.readframes(n))[::2]; r = w.getframerate()
    for k in range(int(n / r)):
        x = d[k*r:(k+1)*r]; print("  %-8s second %d  A %5.0f   B (the app) %5.0f   C %5.0f" % (name, k, power(x, 440, r), power(x, 1000, r), power(x, 2000, r)))
PY
python3 power.py; grep -v "libcamera\|bluez\|^$" wp.log | tail -${LOG:-4}
