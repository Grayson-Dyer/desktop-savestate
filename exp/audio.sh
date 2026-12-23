#!/bin/bash
# What a frozen (stopped) app that plays sound straight through PipeWire does to other apps' sound
SRC=$PWD/exp/rtplay.c; W=$(mktemp -d); cd "$W" || exit 1
gcc -O1 -o rtplay "$SRC" $(pkg-config --cflags --libs libpipewire-0.3) -lm || exit 1
export HOME=$W/home XDG_RUNTIME_DIR=$W/run PIPEWIRE_RUNTIME_DIR=$W/run; mkdir -p "$HOME" "$XDG_RUNTIME_DIR"; chmod 700 run
pipewire > pw.log 2>&1 & P1=$!
sleep 0.7; wireplumber > wp.log 2>&1 & P2=$!
sleep 2
pw-cli create-node adapter '{ factory.name=support.null-audio-sink node.name=testsink media.class=Audio/Sink object.linger=true audio.position=[FL FR] monitor.channel-volumes=true }' >/dev/null 2>&1
sleep 0.5
cat > tone.py <<'PY'
import wave, struct, math
for name, f in (("a", 440), ("b", 1000), ("c", 2000)):
    w = wave.open(f"{name}.wav", "wb"); w.setnchannels(2); w.setsampwidth(2); w.setframerate(48000)
    w.writeframes(b"".join(struct.pack("<hh", *(int(8000 * math.sin(2 * math.pi * f * i / 48000)),) * 2) for i in range(48000 * 20))); w.close()
PY
python3 tone.py
cat > tool.py <<'PY'
import json, subprocess, sys
mode, pid = sys.argv[1], sys.argv[2]
def run(*c):
    r = subprocess.run(c, capture_output=True, text=True); return f"{' '.join(c[:4])}: {r.returncode} {(r.stdout + r.stderr).strip()[-120:]}"
objs = json.loads(subprocess.run(["pw-dump"], capture_output=True, text=True).stdout)
P = {o["id"]: (o.get("info") or {}).get("props") or {} for o in objs}
wp = [i for i, p in P.items() if "wireplumber" in str(p.get("application.process.binary") or p.get("application.name")).lower()]
clients = {i for i, p in P.items() if str(p.get("pipewire.sec.pid")) == pid}
nodes = {o["id"]: (o["info"] or {}).get("state") for o in objs if o["type"].endswith(":Node") and P[o["id"]].get("client.id") in clients}
print(mode, "session manager", wp, "nodes", nodes)
if mode in ("hide", "show"):
    for w in wp:
        for n in nodes: print("  ", run("pw-cli", "permissions", str(w), str(n), "none" if mode == "hide" else "rwxml"))
if mode == "unlink":
    for o in objs:
        if o["type"].endswith(":Link") and o["info"]["output-node-id"] in nodes: print("  ", run("pw-cli", "destroy", str(o["id"])))
PY
pw-play --target testsink a.wav & A=$!
./rtplay 1000 & B=$!
sleep 1
pw-record --target testsink -P '{ stream.capture.sink=true }' --rate 48000 --channels 2 --format s16 rec.wav & R=$!
sleep 2
echo "threads of the app: $(cat /proc/$B/task/*/comm | sort | uniq -c | tr -s ' \n' ' ')"
[ "$1" = hide ] && python3 tool.py hide $B
[ "$1" = unlink ] && python3 tool.py unlink $B
sleep 0.1; kill -STOP $B; sleep 1.5
pw-play --target testsink c.wav & C=$!      # another app starts a sound meanwhile
sleep 1.5; timeout 2 pw-top -b -n 2 2>/dev/null | tail -6
sleep 1; kill -CONT $B
[ "$1" = hide ] && python3 tool.py show $B
sleep 1.5; pw-dump | python3 -c 'import json,sys; [print(o["id"], o["info"]["props"].get("application.name"), o["info"]["props"].get("application.process.binary"), o.get("permissions")) for o in json.load(sys.stdin) if o["type"].endswith(":Client")]' | head -8; pw-link -l | grep -A4 "^testsink:playback_FL"
sleep 1.5; kill $C; kill -INT $R; sleep 0.5; kill $A $B; kill $P2 $P1; wait 2>/dev/null
cat > power.py <<'PY'
import wave, struct, math
w = wave.open("rec.wav"); n = w.getnframes(); d = struct.unpack("<%dh" % (2 * n), w.readframes(n))[::2]; r = w.getframerate()
def power(x, f):
    s = sum(v * math.sin(2*math.pi*f*i/r) for i, v in enumerate(x)); c = sum(v * math.cos(2*math.pi*f*i/r) for i, v in enumerate(x))
    return 2 * math.hypot(s, c) / max(1, len(x))
for k in range(int(n / r)):
    x = d[k*r:(k+1)*r]; print("  second", k, "A %5.0f   B (frozen from 2) %5.0f   C (starts at ~3.5) %5.0f" % (power(x, 440), power(x, 1000), power(x, 2000)))
PY
python3 power.py; grep -v "libcamera\|bluez\|^$" wp.log | tail -4
