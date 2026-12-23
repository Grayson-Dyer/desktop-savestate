#!/usr/bin/env python3
"""Tests for savestate trace (lib/savestate-trace): reading the system, and the report
it writes for made-up recordings. Run: python3 tests/test_trace.py"""
import contextlib
import importlib.machinery
import importlib.util
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
loader = importlib.machinery.SourceFileLoader("trace", os.path.join(HERE, "..", "lib", "savestate-trace"))
spec = importlib.util.spec_from_loader("trace", loader)
tr = importlib.util.module_from_spec(spec)
loader.exec_module(tr)

FAILS = 0


def ok(cond, what):
    global FAILS
    print(("  ok    " if cond else "  FAIL  ") + what)
    if not cond:
        FAILS += 1


print("reading the system:")
route = ("Iface\tDestination\tGateway \tFlags\tRefCnt\tUse\tMetric\tMask\t\tMTU\tWindow\tIRTT\n"
         "wlan0\t00000000\t0101A8C0\t0003\t0\t0\t600\t00000000\t0\t0\t0\n"
         "enp5s0\t00000000\t0100A8C0\t0003\t0\t0\t100\t00000000\t0\t0\t0\n"
         "enp5s0\t0000A8C0\t00000000\t0001\t0\t0\t100\t00FFFFFF\t0\t0\t0\n")
ok(tr.default_route(route) == ("enp5s0", "192.168.0.1"), "the default route with the lowest metric")
ok(tr.default_route("Iface\tDestination\n") == (None, None), "no default route")
dev = ("Inter-|   Receive |  Transmit\n face |bytes packets errs drop fifo frame compressed multicast|bytes ...\n"
       "    lo: 100 1 0 0 0 0 0 0 100 1 0 0 0 0 0 0\n"
       "enp5s0: 5000 40 2 3 0 0 0 0 7000 50 4 5 0 0 0 0\n")
ok(tr.netdev(dev, "enp5s0") == {"rx": 5000, "rxerr": 2, "rxdrop": 3, "tx": 7000, "txerr": 4, "txdrop": 5},
   "network counters of one interface")
snmp = ("Tcp: RtoAlgorithm RtoMin RetransSegs InErrs\nTcp: 1 200 77 0\n"
        "Udp: InDatagrams NoPorts InErrors OutDatagrams RcvbufErrors SndbufErrors\n"
        "Udp: 10 0 5 9 4 1\nUdpLite: InDatagrams NoPorts InErrors\nUdpLite: 0 0 0\n")
ok(tr.snmp(snmp) == {"udp_InErrors": 5, "udp_RcvbufErrors": 4, "udp_SndbufErrors": 1, "tcp_RetransSegs": 77},
   "UDP and TCP counters")
ok(tr.psi("some avg10=0.00 avg60=0.00 avg300=0.00 total=12345\nfull avg10=0.00 avg60=0.00 avg300=0.00 total=678\n")
   == {"some": 12345, "full": 678}, "stall times from /proc/pressure")
ok(tr.fields("MemTotal:       32000000 kB\nMemAvailable:   20000000 kB\n", ("MemAvailable",))
   == {"MemAvailable": 20000000}, "meminfo")
ok(tr.fields("pswpin 12\npswpout 34\n", ("pswpin", "pswpout")) == {"pswpin": 12, "pswpout": 34}, "vmstat")

seqs = {}
tr.parse_ping("[1000.500000] 64 bytes from 192.168.0.1: icmp_seq=1 ttl=64 time=0.512 ms\n", seqs)
tr.parse_ping("[1001.400000] no answer yet for icmp_seq=2\n", seqs)
tr.parse_ping("[1001.410000] From 10.0.0.1 icmp_seq=3 Destination Host Unreachable\n", seqs)
ok(seqs[1][1] == 0.512 and abs(seqs[1][0] - 1000.499488) < 1e-6, "a ping's answer: when it was sent, how long")
ok(seqs[2] == [1000.9, None], "a ping with no answer")
tr.parse_ping("[1002.000000] 64 bytes from 192.168.0.1: icmp_seq=2 ttl=64 time=1100 ms\n", seqs)
ok(seqs[2][1] == 1100, "an answer that comes late replaces 'no answer yet'")
ok(3 not in seqs, "an error from somewhere else isn't an answer")

pw = tr.PwTop()
header = "S   ID  QUANT   RATE    WAIT    BUSY   W/Q   B/Q  ERR FORMAT           NAME \n"
rows = ["R   31   1024  48000  13.4us   6.7us  0.00  0.00    {a}    S16LE 2 48000 alsa_output.usb-headset\n",
        "R   45   1024  48000  10.1us   3.2us  0.00  0.00    {b}    F32LE 2 48000  + Discord Voice\n",
        "S   27      0      0    ---     ---   ---   ---     0                  Dummy-Driver\n"]
got = []
for a, b in ((0, 0), (0, 3), (2, 3)):
    got += pw.line(header, 0)
    for r in rows:
        got += pw.line(r.format(a=a, b=b), 0)
ok(got == [("Discord Voice", 3, 45), ("alsa_output.usb-headset", 2, 31)], "audio skips per stream, from pw-top")
ok(pw.line("R   45   1024  48000  10.1us   3.2us  0.00  0.00    9    F32LE 2 48000  + Other app\n", 0) == [],
   "a stream number used again by another stream isn't a skip")
dump = """[{"id": 38, "type": "PipeWire:Interface:Client", "info": {"props": {"application.process.id": 2048}}},
 {"id": 39, "type": "PipeWire:Interface:Node", "info": {"props": {"node.name": "pw-cat", "client.id": 38}}},
 {"id": 50, "type": "PipeWire:Interface:Node", "info": {"props": {"node.name": "Discord", "application.process.id": 777,
  "client.id": 49}}},
 {"id": 27, "type": "PipeWire:Interface:Node", "info": {"props": {"node.name": "Dummy-Driver"}}}]"""
ok(tr.stream_pids(dump) == {39: 2048, 50: 777}, "which program each audio stream belongs to (pw-dump)")
ok(tr.stream_pids("not json") == {}, "  and nothing from a broken dump")
ok(tr.scope_of("0::/user.slice/user-1000.slice/user@1000.service/app.slice/app-game-12.scope\n")
   == "app-game-12.scope" and tr.scope_of("0::/user.slice/user-1000.slice/session.slice/x.service\n") is None,
   "the app a process belongs to")
ok(tr.journal_line("1765000000.123456 pc desktop-savestate-daemon[812]: freeze app-floorp-2.scope\n")
   == (1765000000.123456, "freeze app-floorp-2.scope"), "a line of the service's log")
ok(tr.journal_line("-- No entries --\n") is None, "journal chatter is skipped")
ok(abs(tr.binom_tail(2, 4, 0.5) - 11 / 16) < 1e-12 and abs(tr.binom_tail(0, 3, 0.2) - 1) < 1e-12,
   "chance arithmetic")


# ---------------------------------------------------------------- made-up recordings
T0 = 1_800_000_000


def recording(seconds=600, router=1.0, internet=20.0):
    """A quiet recording: one sample a second, pings every half second."""
    samples = [{"t": T0 + i + 0.05, "tx": 50_000, "rx": 200_000, "free": 16 << 30, "helpers": 0,
                "frozen": 3, "paused": False} for i in range(seconds)]
    pings = {"router": {}, "internet": {}}
    for i in range(seconds * 2):
        pings["router"][i + 1] = [T0 + i * 0.5 + 0.1, router]
        pings["internet"][i + 1] = [T0 + i * 0.5 + 0.2, internet]
    return samples, [], pings


def lose(pings, label, start, seconds):
    for seq, v in pings[label].items():
        if start <= v[0] - T0 < start + seconds:
            v[1] = None


INFO = {"version": "1.3.1", "kernel": "7.3.5", "pipewire": "1.6.0", "iface": "enp5s0", "wifi": False,
        "driver": "r8169", "router": "192.168.0.1", "internet": "1.1.1.1"}

print("the report:")
samples, events, pings = recording()
rep = tr.analyze(samples, events, pings, INFO)
ok("Nothing went wrong" in rep and "DETAILS" not in rep, "a quiet recording: nothing went wrong")
ok("router normally answers in 1.0 ms" in rep and "driver r8169" in rep, "it says what the network normally does")

samples, events, pings = recording()
lose(pings, "router", 100, 2)
lose(pings, "internet", 100, 2.5)
events.append((T0 + 30, "freeze", "app-floorp-2.scope"))
rep = tr.analyze(samples, events, pings, INFO)
ok("no answer from your router for about" in rep, "the router stopped answering: one problem")
ok("lost contact with your own router" in rep and "cable, router port or network adapter" in rep,
   "  it points between the PC and the router")
ok("wasn't doing anything around any" in rep, "  Desktop Save States was idle then: not the cause")
ok("DETAILS" in rep and "*" in rep.split("DETAILS")[1], "  the details mark the bad seconds")

samples, events, pings = recording()
for i, start in enumerate((60, 180, 300, 420, 540)):
    lose(pings, "internet", start, 2)
    for s in samples[start - 3:start + 1]:
        s["helpers"] = 2                  # moving apps to swap each time
rep = tr.analyze(samples, events, pings, INFO)
ok("busy around 5 of the 5 problems, far more often than chance" in rep and "likely involved" in rep,
   "problems every time it moves apps to swap: it's likely involved")
ok("past your router" in rep, "  internet stalls with the router fine: past the router")

samples, events, pings = recording()
for i in range(0, 600, 4):
    events.append((T0 + i, "service", f"drain  app-{i}.scope"))      # busy all the time
for start in (100, 300, 500):
    lose(pings, "router", start, 2)
rep = tr.analyze(samples, events, pings, INFO)
ok("about what chance gives" in rep, "problems while it's busy all the time anyway: chance, not the cause")

samples, events, pings = recording()
for i in range(600):
    events.append((T0 + i + 0.3, "audio", "Some Game skipped (+40)"))       # nonstop: a frozen app
events.append((T0 + 200.5, "audio", "Discord Voice skipped (+2)"))
rep = tr.analyze(samples, events, pings, INFO)
ok("skipped the whole time" in rep and "Some Game: skipped in 600 of" in rep, "nonstop skipping is named once")
ok("1 problem" in rep and "audio skipped: Discord Voice" in rep, "  and a one-off skip is a problem")
ok("Audio skipped on this PC" in rep, "  it points at audio on this PC")

samples, events, pings = recording()
lose(pings, "router", 300, 2)
for s in samples[296:302]:
    s["helpers"] = 3
events.append((T0 + 298.4, "thaw", "app-org.mozilla.firefox-1234.scope"))
rep = tr.analyze(samples, events, pings, INFO)
ok("(Desktop Save States around it: moving apps to swap; unfroze org.mozilla.firefox)" in rep,
   "each problem says what Desktop Save States was doing around it")
ok("may be coincidence" in rep and "savestate pause" in rep, "  one problem alone can't show a pattern")
ok(tr.short_app("app-flatpak-com.discordapp.Discord-5678.scope") == "com.discordapp.Discord"
   and tr.short_app("app-steam@a1b2.service") == "steam"
   and tr.short_app(r"app-visual\x2dstudio\x2dcode@a1b2.service") == "visual-studio-code",
   "  apps are named as 'savestate' names them")

samples, events, pings = recording()
for i in range(0, 40, 6):
    events.append((T0 + 200 + i, "audio", "Game Audio skipped (+30) [game, frozen]"))
rep = tr.analyze(samples, events, pings, INFO)
ok("1 problem" in rep, "audio skips reported in bursts are one problem")
ok("Audio of game kept skipping while Desktop Save States had it frozen" in rep
   and "isn't the cause" not in rep, "  a frozen app's audio skipping: Desktop Save States is involved")

samples, events, pings = recording()
events += [(T0 + 50, "mark", "you pressed Enter here"), (T0 + 400, "mark", "voices cut")]
rep = tr.analyze(samples, events, pings, INFO)
ok("2 problems (2 marked by you)" in rep and "(voices cut)" in rep, "your marks are problems too")
ok("most likely on the other people's end" in rep, "  with nothing wrong here, it says so")

samples, events, pings = recording()
for s in samples:
    s["paused"] = True
lose(pings, "router", 200, 3)
rep = tr.analyze(samples, events, pings, INFO)
ok("paused the whole time" in rep and "didn't cause these" in rep, "paused the whole time: it can't be the cause")

samples, events, pings = recording()
for s in samples:
    s["off"] = True
lose(pings, "router", 200, 3)
rep = tr.analyze(samples, events, pings, INFO)
ok("turned off (savestate off) the whole time" in rep and "was turned off for the whole recording" in rep,
   "turned off the whole time: it can't be the cause")

samples, events, pings = recording()
samples[250]["carrier"] = 2
events.append((T0 + 250.2, "kernel", "r8169 0000:05:00.0 enp5s0: Link is Down"))
rep = tr.analyze(samples, events, pings, INFO)
ok("network connection itself dropped" in rep and "driver r8169" in rep, "the link dropped: cable or driver")
ok("kernel: r8169" in rep, "  the kernel's message is in the details")

samples, events, pings = recording()
for seq in list(pings["router"])[::10]:
    pings["router"][seq][1] = None        # a router that ignores every tenth ping
rep = tr.analyze(samples, events, pings, INFO)
ok("Nothing went wrong" in rep, "a router that often ignores single pings isn't a problem")

samples, events, pings = recording()
for s in samples[310:313]:
    s["udp_RcvbufErrors"] = 400
rep = tr.analyze(samples, events, pings, INFO)
ok("didn't read its network data in time" in rep, "packets dropped by a program while the network was fine")

samples, events, pings = recording(router=1.0)
pings["router"][801][1] = 650.0           # one very slow answer (the router rarely misses)
rep = tr.analyze(samples, events, pings, INFO)
ok("your router answered slowly" in rep, "a rare very slow answer from the router counts")

samples, events, pings = recording()
pings["router"] = {i: [T0 + i * 0.5, None] for i in range(1, 1200)}
rep = tr.analyze(samples, events, pings, INFO)
ok("router test never answered" in rep and "Nothing went wrong" in rep, "a router that ignores pings isn't checked")
ok(tr.analyze([], [], {}, INFO).startswith("Nothing was recorded"), "stopped right away")

print("as it happens:")
rec = tr.Recorder()
now = T0 + 100
rec.pings = {"router": {1: [now - 4.5, 1.0], 2: [now - 4.0, None], 3: [now - 3.5, 1.0]},
             "internet": {1: [now - 4.5, None], 2: [now - 4.0, None]}}
rec.answers = {"router"}
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    rec.say_live(now)
ok("no answer from your router" in buf.getvalue() and "internet" not in buf.getvalue(),
   "a lost ping is shown (not for a target that never answers)")
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    rec.say_live(now + 10)
ok(buf.getvalue() == "", "each ping is shown once")
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    for i in range(40):                   # skipping every second, for 40 seconds
        rec.events.append((now + 20 + i, "audio", "Some Game skipped (+40)"))
        rec.say_live(now + 21 + i)
out = buf.getvalue()
ok(out.count("audio skipped: Some Game") == 3 and out.count("keeps skipping") == 1,
   "a stream that keeps skipping is shown 3 times, then once as 'keeps skipping'")

print(f"\nFAILURES: {FAILS}")
sys.exit(1 if FAILS else 0)
