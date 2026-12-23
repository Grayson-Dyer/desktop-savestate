import os, sys, types, tempfile, json, shutil
dbus = types.ModuleType("dbus"); dbus.service = types.ModuleType("dbus.service")
class Obj:
    def __init__(self,*a,**k): pass
dbus.service.Object = Obj
dbus.service.method = lambda *a, **k: (lambda f: f)
dbus.service.signal = lambda *a, **k: (lambda f: f)
dbus.Array = lambda items, signature=None: list(items); dbus.UInt32 = int
dbus.lowlevel = types.ModuleType("dbus.lowlevel"); dbus.lowlevel.HANDLER_RESULT_NOT_YET_HANDLED = 1; dbus.lowlevel.HANDLER_RESULT_HANDLED = 0
dbus.mainloop = types.ModuleType("dbus.mainloop"); glibmod = types.ModuleType("dbus.mainloop.glib")
glibmod.DBusGMainLoop = lambda **k: None
timers = []
gi = types.ModuleType("gi"); repo = types.ModuleType("gi.repository")
delay_timers = []
save_timers = []
reclaim_timers = []
floorp_timers = []
bus_timers = []
refreeze_timers = []
mem_timers = []
widget_timers = []    # the panel widget's message (Changed), and problems going stale
trouble_timers = []
_timer_ids = {}
def _add_timer(lst, f, *args):
    """Fake GLib timer: kept in a list the test can fire; returns an id like GLib."""
    call = lambda: f(*args)
    lst.append(call)
    _timer_ids[len(_timer_ids) + 1] = (lst, call)
    return len(_timer_ids)
def _remove_timer(i):
    lst, call = _timer_ids.get(i, (None, None))
    if lst is not None and call in lst:
        lst.remove(call)
    return True
timer_secs = {}   # seconds each kind of timer was last set for
def _add_seconds(s, f, *a):
    timer_secs[f.__name__] = s
    return _add_timer(_which(f), f, *a)
def _which(f):
    return {"_save_now": save_timers, "_queue_reclaim": reclaim_timers, "check_memory": mem_timers,
            "_relaunch_floorp": floorp_timers, "check_bus": bus_timers,
            "_expire_trouble": trouble_timers}.get(f.__name__, timers)
def _add_ms(ms, f, *a):
    timer_secs[f.__name__] = ms / 1000
    return _add_timer({"check_bus": bus_timers, "_end_drain": refreeze_timers, "check_memory": mem_timers,
                       "_queue_reclaim": reclaim_timers, "_send_changed": widget_timers}.get(f.__name__, delay_timers), f, *a)
child_watches = []   # (pid, callback, args): processes the service asked GLib to watch
def finish_children():
    """Wait for the processes the service started and report their ends, as GLib would."""
    while child_watches:
        pid, f, a = child_watches.pop(0)
        f(pid, os.waitpid(pid, 0)[1], *a)
repo.GLib = types.SimpleNamespace(
    timeout_add_seconds=_add_seconds,
    timeout_add=_add_ms,
    idle_add=lambda f, *a: f(*a), source_remove=_remove_timer, SOURCE_REMOVE=False, SOURCE_CONTINUE=True,
    PRIORITY_DEFAULT=0, child_watch_add=lambda prio, pid, f, *a: child_watches.append((pid, f, a)) or len(child_watches))
for n,m in {"dbus":dbus,"dbus.lowlevel":dbus.lowlevel,"dbus.service":dbus.service,"dbus.mainloop":dbus.mainloop,"dbus.mainloop.glib":glibmod,"gi":gi,"gi.repository":repo}.items():
    sys.modules[n]=m
# (nothing from the machine it runs on: not your shell's SAVESTATE_ settings, not your home)
for _k in [k for k in os.environ if k.startswith("SAVESTATE_")]:
    del os.environ[_k]
tmp = tempfile.mkdtemp(); os.environ["SAVESTATE_APP_SLICE"] = tmp; os.environ["HOME"] = tempfile.mkdtemp(); os.environ["XDG_RUNTIME_DIR"] = tempfile.mkdtemp()
# (nor its KDE settings: CachyOS, for one, has its own defaults in XDG_CONFIG_DIRS)
for _k in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME", "WAYLAND_DISPLAY"): os.environ.pop(_k, None)
os.environ["XDG_CONFIG_DIRS"] = tempfile.mkdtemp()
d = types.ModuleType("d"); exec(compile(open("lib/savestate_daemon.py").read(), "daemon", "exec"), d.__dict__)
UID = os.getuid()
d.FREEZE_DELAY = 0   # most tests: freeze immediately; the delay is tested at the end
# The older tests: frozen apps move to swap 2 minutes after freezing, one at a time
# (moving them only when RAM runs low, the default since 1.3, is tested at the end)
d.SWAP_WHEN = "frozen"; d.SWAP_JOBS = 1

# app ids from the user's real unit names
for name, want in [("app-com.microsoft.VSCode-115891.scope","com.microsoft.vscode"),
    ("app-org.kde.kwrite@e7910aeaff2a440d9b4c93523945c5ad.service","org.kde.kwrite"),
    ("app-Alacritty@b94c27cc9eb84a2991c0b10dd80a70b9.service","alacritty"),
    ("app-systemsettings@8bf6521099c44b7985ee8ea786545652.service","systemsettings"),
    ("app-org.chromium.Chromium-2511.scope","org.chromium.chromium"),
    ("app-vesktop-1723238.scope","vesktop"), ("app-floorp-12345.scope","floorp"),
    ("app-flatpak-one.ablaze.floorp-777.scope","one.ablaze.floorp"),
    ("app-foo-bar-123.scope","foo-bar"), ("app-steam@autostart.service","steam"),
    ("run-p9-i9.scope", None)]:
    assert d.app_id(name) == want, (name, d.app_id(name))

base = f"0::/user.slice/user-{UID}.slice/user@{UID}.service/app.slice/"
assert d.parse_scope(base + "app-vesktop@autostart.service\n") == "app-vesktop@autostart.service"
assert d.parse_scope(f"0::/user.slice/user-{UID}.slice/user@{UID}.service/session.slice/plasma-kwin_wayland.service\n") is None

names = ["app-floorp-1.scope", "app-code-2.scope", "app-vesktop-3.scope", "run-p9-i9.scope", "app-floorp-50.scope"]
def mk(n):
    os.makedirs(os.path.join(tmp, n), exist_ok=True)
    for f, v in [("cgroup.freeze","0"),("memory.current", str(600<<20)),("memory.reclaim",""),("cgroup.events","populated 1\nfrozen 0\n")]:
        open(os.path.join(tmp, n, f), "w").write(v)
for n in names: mk(n)
pidmap = {101:"app-floorp-1.scope", 102:"app-code-2.scope", 103:"app-vesktop-3.scope", 104:"run-p9-i9.scope", 105:"app-code-2.scope"}
d.scope_of = lambda pid: pidmap.get(pid)
os.makedirs(d.CONF_DIR, exist_ok=True); open(d.EXCLUDE_FILE,"w").write("# c\nvesktop\n")
fz = lambda n: open(os.path.join(tmp,n,"cgroup.freeze")).read()
def upd(cur, wins): d.SaveState().Update(json.dumps({"current": cur, "windows": wins}))

# Scenario from the user's report: Floorp has windows on Desktop 1 AND 2 -> never frozen on 1 or 2
upd("Desktop 1", [[101, True, "Desktop 1", "floorp", "GitHub"], [101, False, "Desktop 2", "floorp", "YouTube"],
                  [102, False, "Desktop 3", "code", "main.py"], [103, False, "Desktop 2", "vesktop", "Discord"],
                  [104, False, "Desktop 4", "game", "Game"]])
assert fz("app-floorp-1.scope")=="0" and fz("app-code-2.scope")=="1" and fz("run-p9-i9.scope")=="1" and fz("app-vesktop-3.scope")=="0"
# Go to Desktop 3: floorp hidden everywhere -> frozen
upd("Desktop 3", [[101, False, "Desktop 1", "floorp", "GitHub"], [101, False, "Desktop 2", "floorp", "YouTube"],
                  [102, True, "Desktop 3", "code", "main.py"], [104, False, "Desktop 4", "game", "Game"]])
assert fz("app-floorp-1.scope")=="1" and fz("app-code-2.scope")=="0"
# User clicks the Floorp launcher on Desktop 3 -> new scope app-floorp-50 -> old copy wakes
d.on_unit_new("app-floorp-50.scope", "/x")
assert fz("app-floorp-1.scope")=="0", "relaunch must wake the frozen copy"
assert len(delay_timers)==1, "looked at again when its few seconds are over"
# unrelated launches don't wake anything
d.on_unit_new("app-org.kde.kwrite@abc.service"); d.on_unit_new("run-p1-i1.scope"); d.on_unit_new("plasma-foo.service")
assert len(delay_timers)==1
# Floorp opens the new window on Desktop 3 -> it stays awake after grace ends
upd("Desktop 3", [[101, False, "Desktop 1", "floorp", "GitHub"], [101, False, "Desktop 2", "floorp", "YouTube"],
                  [101, True, "Desktop 3", "floorp", "New Tab"], [102, True, "Desktop 3", "code", "main.py"], [104, False, "Desktop 4", "game", "Game"]])
d.grace.clear(); delay_timers.pop()()
assert fz("app-floorp-1.scope")=="0"
# If instead no window appeared (e.g. link opened elsewhere), grace end re-freezes it
upd("Desktop 3", [[101, False, "Desktop 1", "floorp", "GitHub"], [102, True, "Desktop 3", "code", "main.py"]])
assert fz("app-floorp-1.scope")=="1"
d.on_unit_new("app-floorp-51.scope"); assert fz("app-floorp-1.scope")=="0"
d.grace.clear(); delay_timers.pop()(); assert fz("app-floorp-1.scope")=="1", "re-frozen after grace"

# Explain output
open(os.path.join(tmp,"app-floorp-1.scope","cgroup.events"),"w").write("populated 1\nfrozen 1\n")
upd("Desktop 1", [[101, False, "Desktop 2", "floorp", "YouTube - a very long title that keeps going and going"],
                  [102, True, "Desktop 1", "code", "main.py"], [103, False, "Desktop 2", "vesktop", "Discord"],
                  [104, True, "All desktops", "game", "PiP"], [999, False, "Desktop 2", "mystery", "x"]])
print(d.explain())
# old list payload still accepted; garbage ignored
d.SaveState().Update(json.dumps([[101, True]])); d.SaveState().Update(json.dumps({"windows":[["x"], None, [1]]}))
d.SaveState().Update("not json")
# app exits while frozen -> dropped cleanly
upd("Desktop 1", [[102, False, "Desktop 2", "code", "x"], [104, True, "Desktop 1", "g", "g"]])
shutil.rmtree(os.path.join(tmp,"app-code-2.scope"))
upd("Desktop 1", [[104, True, "Desktop 1", "g", "g"]]); assert "app-code-2.scope" not in d.frozen
# pause + leftovers
open(d.PAUSE_FILE,"w").write(""); upd("Desktop 1", [[101, False, "Desktop 2", "floorp", "y"]]); assert not d.frozen and fz("app-floorp-1.scope")=="0"
os.remove(d.PAUSE_FILE)
open(os.path.join(tmp,"app-vesktop-3.scope","cgroup.freeze"),"w").write("1"); d.thaw_leftovers(); assert fz("app-vesktop-3.scope")=="0"
upd("Desktop 1", [[101, False, "Desktop 2", "floorp", "y"]])
while reclaim_timers: reclaim_timers.pop(0)()      # its time is up: moved to swap by a child process
finish_children()
assert d.frozen["app-floorp-1.scope"]["reclaimed"] and not d.swap_pids and not d.swaps
assert open(os.path.join(tmp, "app-floorp-1.scope", "memory.reclaim")).read() == str(600 << 20), "all of it, in one go"

# --- v4 safety guards ---
for n in ["app-Alacritty@b94c.service", "app-floorp-1.scope"]:
    mk(n); open(os.path.join(tmp, n, "cgroup.procs"), "w").write("")
pidmap[201] = "app-Alacritty@b94c.service"; pidmap[202] = "app-plasmashell-x.scope"
d.frozen.clear()
# plasmashell living inside Alacritty's group (started from that terminal): must never freeze
open(os.path.join(tmp, "app-Alacritty@b94c.service", "cgroup.procs"), "w").write(f"{os.getpid()}\n")
d.CRITICAL.add(open(f"/proc/{os.getpid()}/comm").read().strip())   # pretend this process is plasmashell
upd("Desktop 3", [[201, False, "Desktop 1", "Alacritty", "~", True], [101, False, "Desktop 1", "floorp", "x", True]])
assert fz("app-Alacritty@b94c.service") == "0", "desktop component inside -> never frozen"
assert fz("app-floorp-1.scope") == "1"
# a visible popup/tooltip of an app (on all desktops) keeps it awake; when it closes, it freezes
upd("Desktop 3", [[101, False, "Desktop 1", "floorp", "x", True], [101, True, "All desktops", "floorp", "", False]])
assert fz("app-floorp-1.scope") == "0", "visible popup -> stay awake"
upd("Desktop 3", [[101, False, "Desktop 1", "floorp", "x", True]])
assert fz("app-floorp-1.scope") == "1"
upd("Desktop 3", [[201, False, "Desktop 1", "Alacritty", "~", True], [101, False, "Desktop 1", "floorp", "x", True],
                  [101, True, "All desktops", "floorp", "", False], [555, True, "All desktops", "plasmashell", "", False]])
print(d.explain())

# --- v4: payload from the new KWin script: [pid, vis, desktops, class, caption, kind, fullscreen] ---
d.frozen.clear(); d.pending.clear()
# Ghost scenario: Floorp's main window on Desktop 1, a fullscreen overlay of it visible on every desktop
upd("Desktop 2", [[101, False, "Desktop 1", "floorp", "YouTube", "normal", True],
                  [101, True, "All desktops", "floorp", "", "popup", True]])
assert fz("app-floorp-1.scope") == "0", "on-screen overlay must keep Floorp awake (no frozen ghost)"
ex = d.explain(); print(ex)
assert "menu/popup/overlay on screen" in ex and "floorp popup fullscreen" in ex
upd("Desktop 2", [[101, False, "Desktop 1", "floorp", "YouTube", "normal", True]])
assert fz("app-floorp-1.scope") == "1"
# older bool 'main' flag still understood
d.frozen.clear(); upd("Desktop 2", [[101, False, "Desktop 1", "floorp", "x", True]]); assert fz("app-floorp-1.scope") == "1"

# --- v6: Meta+K keep-running toggle (ATLauncher + Minecraft share one group) ---
notes = []; d.notify = lambda summ, body: notes.append((summ, body))
mk("app-atlauncher-77.scope"); pidmap[301] = "app-atlauncher-77.scope"; pidmap[302] = "app-atlauncher-77.scope"
d.thaw_ours("test reset"); d.pending.clear()
AT = [[301, False, "Desktop 1", "ATLauncher", "ATLauncher", "normal", False],
      [302, False, "Desktop 2", "Minecraft", "Minecraft 1.21", "normal", True]]
upd("Desktop 3", AT); assert fz("app-atlauncher-77.scope") == "1", "launcher+game hidden -> frozen"
d.toggle_keep(302, "Minecraft")
assert fz("app-atlauncher-77.scope") == "0" and "app-atlauncher-77.scope" in d.kept
assert "ON" in notes[-1][1]
upd("Desktop 3", AT); assert fz("app-atlauncher-77.scope") == "0", "stays awake while kept"
assert "kept running (Meta+K)" in d.explain()
d.toggle_keep(302, "Minecraft"); assert fz("app-atlauncher-77.scope") == "1" and "OFF" in notes[-1][1]
d.toggle_keep(103, "vesktop"); assert "never-freeze" in notes[-1][1]
d.toggle_keep(424242, "kwin"); assert "Not a launched app" in notes[-1][1]
d.toggle_keep(302, "Minecraft"); shutil.rmtree(os.path.join(tmp, "app-atlauncher-77.scope"))
upd("Desktop 3", []); assert "app-atlauncher-77.scope" not in d.kept, "forgotten when the app closes"
print("keep toggle OK", notes[:2])

# --- v4: 2-second freeze delay (thaw stays instant) ---
clock = [1000.0]
wall = [1_000_000.0]
import time as _realtime
d.time = types.SimpleNamespace(monotonic=lambda: clock[0], time=lambda: wall[0], sleep=lambda s: None,
                               clock_gettime=_realtime.clock_gettime, CLOCK_BOOTTIME=_realtime.CLOCK_BOOTTIME)
d.FREEZE_DELAY = 2.0; d.recheck.update(id=0, due=0.0)
for n in d.frozen: d.set_frozen(n, False)
d.frozen.clear(); d.pending.clear(); delay_timers.clear()
W_hidden = [[101, False, "Desktop 1", "floorp", "x", "normal", False]]
upd("Desktop 2", W_hidden)
assert fz("app-floorp-1.scope") == "0" and "app-floorp-1.scope" in d.pending and len(delay_timers) == 1
assert "freezing in a moment" in d.explain()
upd("Desktop 2", W_hidden); assert len(delay_timers) == 1, "only one recheck timer at a time"
clock[0] += 2.5; delay_timers.pop()()
assert fz("app-floorp-1.scope") == "1", "frozen after the delay"
# quick flick away and back within the delay -> never frozen
for n in list(d.frozen): d.set_frozen(n, False)
d.frozen.clear(); d.pending.clear(); delay_timers.clear(); d.recheck.update(id=0, due=0.0)
upd("Desktop 2", W_hidden); clock[0] += 0.5
upd("Desktop 1", [[101, True, "Desktop 1", "floorp", "x", "normal", False]])
clock[0] += 3; delay_timers.pop()()
assert fz("app-floorp-1.scope") == "0" and not d.pending, "flicking back cancels the freeze"
# thaw is instant
d.set_frozen("app-floorp-1.scope", True); d.frozen["app-floorp-1.scope"] = {"since": clock[0], "reclaimed": False}
upd("Desktop 1", [[101, True, "Desktop 1", "floorp", "x", "normal", False]])
assert fz("app-floorp-1.scope") == "0"

# --- v1.1: desktop memory --------------------------------------------------------
d.FREEZE_DELAY = 0
for n in list(d.frozen): d.set_frozen(n, False)
d.frozen.clear(); d.pending.clear(); d.tracked.clear(); save_timers.clear()
DESKS = [["id1", "Desktop 1"], ["id2", "Desktop 2"], ["id3", "Desktop 3"], ["id4", "Desktop 4"]]
for n in ["app-code-9.scope", "app-org.kde.konsole-5.scope", "app-floorp-desktop-3-777.scope"]: mk(n)
pidmap.update({501: "app-code-9.scope", 502: "app-org.kde.konsole-5.scope", 503: "app-floorp-desktop-3-777.scope"})
open(d.EXCLUDE_FILE, "w").write("vesktop\n")
def upd2(cur, wins): d.SaveState().Update(json.dumps({"current": cur, "desktops": DESKS, "windows": wins}))
W = [[501, False, "Desktop 2", "code", "main.py - api - Visual Studio Code", "normal", False, ["id2"], "{w-api}"],
     [501, False, "Desktop 4", "code", "notes.md - blog - Visual Studio Code", "normal", False, ["id4"], "{w-blog}"],
     [502, True, "All desktops", "konsole", "~ : fish", "normal", False, [], "{w-konsole}"],
     [503, False, "Desktop 3", "floorp", "YouTube - Floorp", "normal", False, ["id3"], "{w-floorp3}"],
     [502, True, "Desktop 1", "konsole", "", "menu", False, ["id1"], "{w-menu}"]]   # menus aren't remembered
upd2("Desktop 1", W)
assert len(d.tracked) == 4 and d.tracked["{w-floorp3}"]["floorp"] == 3 and d.tracked["{w-konsole}"]["all"]
assert len(save_timers) == 1; save_timers.pop()()
saved = json.load(open(d.LAYOUT_FILE)); assert len(saved["windows"]) == 4 and saved["desktops"] == DESKS
# a window closed during normal use is forgotten after 90 s
wall[0] += 10; upd2("Desktop 1", W[:3] + W[4:]); assert d.tracked["{w-floorp3}"]["removed_at"] == wall[0]
wall[0] += 100; upd2("Desktop 1", W[:3] + W[4:]); assert "{w-floorp3}" not in d.tracked
upd2("Desktop 1", W); assert fz("app-code-9.scope") == "1"
# logout started then cancelled: thaw, then freezing resumes
d.on_monitor_message(None, types.SimpleNamespace(get_interface=lambda: "org.kde.KWin.Session",
                     get_member=lambda: "setState", get_args_list=lambda: [1]))
assert fz("app-code-9.scope") == "0" and d.ending["until"] > clock[0]
upd2("Desktop 1", W); assert fz("app-code-9.scope") == "0", "no freezing while the session is ending"
d.on_monitor_message(None, types.SimpleNamespace(get_interface=lambda: "org.kde.KWin.Session",
                     get_member=lambda: "setState", get_args_list=lambda: [0]))
assert d.ending["until"] == 0.0 and fz("app-code-9.scope") == "1" and d.session_end[0] is None
# real logout: unfreeze, windows close one by one, service stops
d.on_monitor_message(None, types.SimpleNamespace(get_interface=lambda: "org.kde.KWin.Session",
                     get_member=lambda: "setState", get_args_list=lambda: [2]))
assert fz("app-code-9.scope") == "0" and d.session_end[0] == wall[0]
wall[0] += 3; upd2("Desktop 1", W[1:]); wall[0] += 3; upd2("Desktop 1", [])
wall[0] += 200; upd2("Desktop 1", []); assert len(d.tracked) == 4, "nothing forgotten while logging out"
d.save_layout()
saved = json.load(open(d.LAYOUT_FILE)); assert saved["session_end"] and len(saved["windows"]) == 4
# shutdown signal from logind does the same
d.ending["until"] = 0.0; d.on_prepare_shutdown(True); assert d.ending["until"] > clock[0]

# --- next login ------------------------------------------------------------------
d.tracked.clear(); d.desktops_now[:] = []; d.session_end[0] = None; d.ending["until"] = 0.0
d.restore.update(until=0.0, pool=[], saved_desktops=[], floorp=[], claimed=set(), assigned={})
clock[0] += 50; wall[0] += 3600
d.load_restore("kwin-A")
assert len(d.restore["pool"]) == 4 and d.restore["floorp"] == [3], d.restore
pool_id = id(d.restore["pool"]); d.load_restore("kwin-A"); assert id(d.restore["pool"]) == pool_id, "only once per login"
assert "Putting reopened windows back" in d.explain()
upd2("Desktop 1", [])                                     # KWin reports the desktops
mk("app-code-10.scope"); mk("app-org.kde.konsole-6.scope"); mk("app-floorp-desktop-3-888.scope")
pidmap.update({601: "app-code-10.scope", 602: "app-org.kde.konsole-6.scope", 603: "app-floorp-desktop-3-888.scope"})
# VS Code reopens two windows titled just "Visual Studio Code": they wait for their
# real titles, which put each straight onto its own desktop (no moving back and forth)
assert d.place(601, "code", "Visual Studio Code", "{v1}", False) == "wait"
assert d.place(601, "code", "Visual Studio Code", "{v2}", False) == "wait"
assert d.place(601, "code", "notes.md - blog - Visual Studio Code", "{v1}", True) == "id4"
assert d.place(601, "code", "main.py - api - Visual Studio Code", "{v2}", True) == "id2"
for e in d.restore["pool"]: e["used"] = False
d.restore["assigned"].clear(); d.restore["placed"].clear()
# windows that open on a page saying nothing of where they belong are guessed in saved order...
t1 = d.place(601, "code", "Welcome - Visual Studio Code", "{n1}", False)
t2 = d.place(601, "code", "Welcome - Visual Studio Code", "{n2}", False)
assert (t1, t2) == ("id2", "id4")
assert d.place(601, "code", "x", "{n1}", False) == "", "never placed twice"
# ...then the real titles show they were the other way round: they swap
assert d.place(601, "code", "notes.md - blog - Visual Studio Code", "{n1}", True) == "id4"
assert d.place(601, "code", "main.py - api - Visual Studio Code", "{n2}", True) == "id2"
assert d.place(601, "code", "main.py - api - Visual Studio Code", "{n2}", True) == "", "settled"
assert d.place(601, "gimp", "x", "{g}", False) == "", "unknown app stays put"
lt = d.layout_text(); print(lt)
assert "Putting reopened windows back" in lt
# Floorp: Plasma reopens it once -> copy 3; then nothing left to hand out
assert d.floorp_restore_next() == "3" and d.floorp_restore_next() == ""
assert d.place(602, "Konsole", "~ : fish", "{k}", False) == "all"
assert d.place(603, "floorp", "Floorp", "{f}", False) == "id3", "Floorp copy 3 goes to desktop 3"
# every remembered window is back: restoring stops early and tells KWin to stop asking
assert d.place(601, "gimp", "x", "{g2}", False) == "done" and d.restore["until"] == 0.0
# desktops recreated with new ids: same position is used
d.restore["saved_desktops"] = DESKS
d.desktops_now[:] = [["n1", "Desktop 1"], ["n2", "Desktop 2"], ["n3", "Desktop 3"], ["n4", "Desktop 4"]]
assert d.target_for({"desktops": ["id4"], "all": False}) == "n4"
d.desktops_now[:] = DESKS
# copies Plasma didn't reopen are relaunched (only if they aren't running)
fr = tempfile.mkdtemp(); os.makedirs(f"{fr}/main"); os.makedirs(f"{fr}/savestate-profiles/desktop-2"); os.makedirs(f"{fr}/savestate-profiles/desktop-4")
open(d.FLOORP_CONF, "w").write(f"FLOORP_CMD=(floorp)\nFLOORP_ROOT='{fr}'\nFLOORP_MAIN_NAME='x'\nFLOORP_MAIN_DIR='{fr}/main'\n")
out = tempfile.mktemp(); launcher = tempfile.mktemp()
open(launcher, "w").write(f"#!/bin/sh\necho $SAVESTATE_FLOORP_DESKTOP >> {out}\n"); os.chmod(launcher, 0o755)
d.FLOORP_LAUNCHER = launcher
import fcntl, time as _t
held = open(f"{fr}/savestate-profiles/desktop-4/.parentlock", "a")
import subprocess as _sp
locker = _sp.Popen([sys.executable, "-c", "import fcntl,sys,time; f=open(sys.argv[1],'a'); fcntl.lockf(f,fcntl.LOCK_EX); time.sleep(3)", f"{fr}/savestate-profiles/desktop-4/.parentlock"])
_t.sleep(0.5)
d.restore.update(floorp=[2, 3, 4], claimed={3})
d.launch_missing_floorp(); _t.sleep(0.5); locker.wait()
assert open(out).read().split() == ["2"], open(out).read()
assert len(child_watches) <= 1, "one launch, collected when it ends (no zombie)"; finish_children()
os.makedirs(os.path.expanduser("~/.config"), exist_ok=True)
open(os.path.expanduser("~/.config/ksmserverrc"), "w").write("[General]\nloginMode=emptySession\n")
os.remove(out); d.restore.update(floorp=[2], claimed=set()); d.launch_missing_floorp(); _t.sleep(0.3)
assert not os.path.exists(out), "no relaunch when Plasma starts with an empty session"
# restore window over: nothing gets moved any more, and KWin is told to stop asking
d.restore["until"] = clock[0] + 100; clock[0] += 500
assert d.place(601, "code", "main.py - api - Visual Studio Code", "{late}", False) == "done"
# turned off in settings
d.RESTORE = False; os.remove(d.RESTORED_MARK); d.restore["pool"] = []; d.load_restore("kwin-B"); assert d.restore["pool"] == []
print("desktop memory OK")

# --- 1.1.1: the performance changes keep behaviour -------------------------------
import time as _time
d.RESTORE = True
# never-freeze list: cached, but picks up every edit
opened = []
_real_open = open
d.__dict__["open"] = lambda *a, **k: (opened.append(str(a[0])), _real_open(*a, **k))[1]
_real_open(d.EXCLUDE_FILE, "w").write("alpha\n"); assert d.exclusions() == ["alpha"]
opened.clear(); d.exclusions(); d.exclusions()
assert d.EXCLUDE_FILE not in opened, "an unchanged list is not read again"
_real_open(d.EXCLUDE_FILE, "w").write("alpha\nbeta\n"); assert d.exclusions() == ["alpha", "beta"]
_time.sleep(0.02); _real_open(d.EXCLUDE_FILE, "w").write("gamma\nbeta\n"); assert d.exclusions() == ["gamma", "beta"], "same-size edit"
os.remove(d.EXCLUDE_FILE); assert d.exclusions() == []
_real_open(d.EXCLUDE_FILE, "w").write("vesktop\n"); assert d.exclusions() == ["vesktop"]
del d.__dict__["open"]

# each process is looked up once per update, shared by tracking and freezing
lookups = []; _scope = d.scope_of
d.scope_of = lambda pid: (lookups.append(pid), _scope(pid))[1]
for n in list(d.frozen): d.set_frozen(n, False)
d.frozen.clear(); d.pending.clear(); d.FREEZE_DELAY = 0
W3 = [[501, False, "Desktop 2", "code", "a", "normal", False, ["id2"], "{c1}"],
      [501, False, "Desktop 2", "code", "", "popup", False, ["id2"], "{c2}"],
      [502, True, "Desktop 1", "konsole", "~", "normal", False, ["id1"], "{k1}"],
      [503, False, "Desktop 3", "floorp", "x", "normal", False, ["id3"], "{f1}"]]
def on(desk, wins):
    """The windows as KWin would report them while you're on `desk` (an id)."""
    return [[w[0], w[2] == "All desktops" or desk in w[7]] + w[2:] for w in wins]
def go(desk):
    upd2(dict(DESKS)[desk], on(desk, W3))
go("id1"); lookups.clear(); go("id1")        # (a new app's other units are looked for once, and when it freezes)
assert sorted(lookups) == [501, 502, 503], lookups

# desktop parts: looked for right before a freeze, not on every update
scans = []; _crit = d.critical_in
d.critical_in = lambda name: (scans.append(name), _crit(name))[1]
assert fz("app-code-9.scope") == "1"
scans.clear(); go("id1"); go("id1")
assert scans == [], "already frozen: no rescans"
go("id2"); go("id1")                                  # back to code's desktop, then away again
assert scans.count("app-code-9.scope") == 1 and fz("app-code-9.scope") == "1"
# an app found to contain a desktop part is never frozen, not rescanned, and forgotten when it closes
go("id3"); assert fz("app-floorp-desktop-3-777.scope") == "0"     # you visit Floorp's desktop...
_real_open(os.path.join(tmp, "app-floorp-desktop-3-777.scope", "cgroup.procs"), "w").write(f"{os.getpid()}\n")
d.CRITICAL.add(_real_open(f"/proc/{os.getpid()}/comm").read().strip())
scans.clear(); go("id1")
assert "app-floorp-desktop-3-777.scope" in d.protected and fz("app-floorp-desktop-3-777.scope") == "0"
scans.clear(); go("id1"); go("id2"); go("id1")
assert "app-floorp-desktop-3-777.scope" not in scans and fz("app-floorp-desktop-3-777.scope") == "0"
shutil.rmtree(os.path.join(tmp, "app-floorp-desktop-3-777.scope")); go("id1")
assert "app-floorp-desktop-3-777.scope" not in d.protected
d.critical_in = _crit; d.scope_of = _scope

# moving memory to swap: one timer per freeze, stale timers ignored, nothing polls
assert "time.sleep(10)" not in _real_open("lib/savestate_daemon.py").read()
_real_open(d.EXCLUDE_FILE, "w").write("vesktop\nkonsole\n")   # as by default: Konsole never freezes
for n in list(d.frozen): d.set_frozen(n, False)
d.frozen.clear(); reclaim_timers.clear(); d.RECLAIM_AFTER = 120
go("id1"); assert fz("app-code-9.scope") == "1" and len(reclaim_timers) == 1
first = reclaim_timers.pop()
clock[0] += 1; go("id2"); clock[0] += 1; go("id1")   # thawed, frozen again
assert len(reclaim_timers) == 1
first(); assert not d.swap_queue and not d.swap_pids, "timer from an earlier freeze does nothing"
reclaim_timers.pop()(); assert list(d.swaps) == ["app-code-9.scope"]
finish_children(); assert d.frozen["app-code-9.scope"]["reclaimed"]
d.RECLAIM_AFTER = 0; clock[0] += 1; go("id2"); go("id1")
assert reclaim_timers == [], "swap turned off: no timers"
d.RECLAIM_AFTER = 120

# layout.json: soon after real changes, later for title-only changes, never for nothing
save_timers.clear(); d.save_timer.update(id=0, due=0.0); go("id1")
if save_timers: save_timers.pop()()
d.save_timer.update(id=0, due=0.0)
go("id1"); assert save_timers == [], "nothing changed: no write planned"
retitled = on("id1", W3); retitled[0][4] = "a - new title"
upd2("Desktop 1", retitled)
assert len(save_timers) == 1 and round(d.save_timer["due"] - clock[0]) == d.SAVE_LATER
moved = [list(w) for w in retitled]; moved[0][7] = ["id4"]; moved[0][2] = "Desktop 4"
upd2("Desktop 1", moved)
assert len(save_timers) == 1 and round(d.save_timer["due"] - clock[0]) == d.SAVE_SOON, "earlier write replaces the later one"
os.remove(d.LAYOUT_FILE); save_timers.pop()()
assert d.save_timer["id"] == 0 and json.load(_real_open(d.LAYOUT_FILE))["windows"]

# restore: nothing to do -> not started; all windows back -> ends early and says "done"
if os.path.exists(d.RESTORED_MARK): os.remove(d.RESTORED_MARK)
d.restore.update(until=0.0, pool=[], saved_desktops=[], floorp=[], claimed=set(), assigned={})
_real_open(d.LAYOUT_FILE, "w").write(json.dumps({"session_end": 1, "desktops": DESKS, "windows": []}))
d.load_restore("kwin-C"); assert d.restore["until"] == 0.0
assert d.place(601, "code", "x", "{q}", False) == "done"
os.remove(d.RESTORED_MARK)
_real_open(d.LAYOUT_FILE, "w").write(json.dumps({"session_end": 1, "desktops": DESKS, "windows": [
    {"cls": "konsole", "title": "~ : fish", "desktops": [], "all": True, "floorp": None, "removed_at": None, "order": 1},
    {"cls": "code", "title": "api", "desktops": ["id2"], "all": False, "floorp": None, "removed_at": None, "order": 2}]}))
d.load_restore("kwin-D"); assert d.restore["until"] > clock[0]
assert d.place(602, "konsole", "~ : fish", "{k9}", False) == "all"
assert d.restore["until"] > clock[0] and d.place(601, "gimp", "x", "{g9}", False) == ""
assert d.place(601, "code", "Visual Studio Code", "{c9}", False) == "id2"     # its only one: no title needed
assert d.place(601, "gimp", "x", "{g10}", False) == "done" and d.restore["until"] == 0.0
# two windows of an app on two desktops: a guess goes on until the titles settle it
os.remove(d.RESTORED_MARK)
_real_open(d.LAYOUT_FILE, "w").write(json.dumps({"session_end": 1, "desktops": DESKS, "windows": [
    {"cls": "code", "title": "api", "desktops": ["id2"], "all": False, "floorp": None, "removed_at": None, "order": 1},
    {"cls": "code", "title": "blog", "desktops": ["id4"], "all": False, "floorp": None, "removed_at": None, "order": 2}]}))
d.load_restore("kwin-E"); assert d.restore["until"] > clock[0]
assert d.place(601, "code", "Welcome", "{c10}", False) == "id2" and d.place(601, "code", "api", "{c11}", False) == "id4"
assert d.restore["until"] > clock[0] and d.place(601, "gimp", "x", "{g11}", False) == "", "guesses: keep going"
assert d.place(601, "code", "api", "{c11}", True) == "id2" and d.place(601, "code", "blog", "{c10}", True) == "id4"
assert d.place(601, "gimp", "x", "{g12}", False) == "done" and d.restore["until"] == 0.0
assert d.floorp_restore_next() == ""
# the logout listener must never let the D-Bus library answer (monitors may not send)
msg = types.SimpleNamespace(get_interface=lambda: "org.kde.KWin.Session", get_member=lambda: "aboutToSaveSession",
                            get_args_list=lambda: ["x"])
assert d.on_monitor_message(None, msg) == dbus.lowlevel.HANDLER_RESULT_HANDLED
other = types.SimpleNamespace(get_interface=lambda: "org.example.Other", get_member=lambda: "Foo", get_args_list=lambda: [])
assert d.on_monitor_message(None, other) == dbus.lowlevel.HANDLER_RESULT_HANDLED
assert "set_exit_on_disconnect(False)" in _real_open("lib/savestate_daemon.py").read()
d.session_ending(False)
print("performance changes OK")

# --- 1.1.2: telling logins apart -------------------------------------------------------
kwin_pid = [os.getpid()]
d.session_bus = types.SimpleNamespace(call_blocking=lambda *a, **k: kwin_pid[0])
def fresh_state():
    d.restore.update(until=0.0, pool=[], saved_desktops=[], floorp=[], claimed=set(), assigned={}, placed=set())
    d.kwin.update(key=None, recheck=True)
LAYOUT2 = {"session_end": 1, "desktops": DESKS, "windows": [
    {"cls": "code", "title": "api", "desktops": ["id2"], "all": False, "floorp": None, "removed_at": None, "order": 1}]}
key_a, age_a = d.kwin_identity(); assert key_a and key_a.startswith(f"{os.getpid()}:"), key_a
assert 0 <= age_a < 3600 * 24 * 365, age_a
# the runtime folder survived the logout: an OLD marker from the previous KWin is there
_real_open(d.RESTORED_MARK, "w").write("123:456")
_real_open(d.LAYOUT_FILE, "w").write(json.dumps(LAYOUT2)); fresh_state()
d.check_login()
assert d.kwin["key"] == key_a and d.restore["until"] > clock[0], "new KWin -> restore, despite the old marker"
assert _real_open(d.RESTORED_MARK).read() == key_a
d.check_login(); assert d.kwin["recheck"] is False, "nothing to re-check until KWin changes"
# the service restarts within the same login: same KWin -> no second restore
fresh_state(); d.check_login(); assert d.restore["until"] == 0.0 and "already done" in d.report["restore"]
# KWin not on the bus yet: decide later
fresh_state(); kwin_pid[0] = 999999999; d.check_login(); assert d.kwin["key"] is None and d.kwin["recheck"]
kwin_pid[0] = os.getpid(); d.check_login(); assert d.kwin["key"] == key_a
# log out and in while the service keeps running: KWin changes hands -> save, start fresh, restore
for n in list(d.frozen): d.set_frozen(n, False)
d.frozen.clear(); d.tracked.clear(); d.restore.update(until=0.0, pool=[]); d.session_end[0] = None
upd2("Desktop 1", on("id1", W3))                    # last session: code on Desktop 2 (frozen)
assert fz("app-code-9.scope") == "1" and d.tracked
# (the new KWin: a process that has just started, as after a real login)
new_kwin = _sp.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
d.on_kwin_owner_changed("org.kde.KWin", ":1.5", ":1.9"); kwin_pid[0] = new_kwin.pid
upd2("Desktop 1", [])                               # the new KWin's first report
assert d.kwin["key"] != key_a and fz("app-code-9.scope") == "0", "old session's apps unfrozen"
assert not d.tracked and d.restore["until"] > clock[0], "starts fresh and restores the last session"
assert any(e["cls"] == "code" and e["desktops"] == ["id2"] for e in d.restore["pool"])
# an old KWin script (no window ids) is reported once
d.report["kwin_script"] = "?"
upd2("Desktop 1", [[501, False, "Desktop 2", "code", "a", "normal", False]])
assert d.report["kwin_script"].startswith("OLD")
upd2("Desktop 1", on("id1", W3)); assert d.report["kwin_script"].startswith("from before 1.3")
d.SaveState().Update(json.dumps({"script": 3, "current": "Desktop 1", "desktops": DESKS, "windows": on("id1", W3)}))
assert d.report["kwin_script"].startswith("from before 1.5")
assert d.script_misses(d.report["kwin_script"]) == "private desktops aren't kept private"
d.SaveState().Update(json.dumps({"script": 4, "current": "Desktop 1", "desktops": DESKS, "windows": on("id1", W3)}))
assert d.report["kwin_script"].startswith("from before 1.6")
d.SaveState().Update(json.dumps({"script": 5, "current": "Desktop 1", "desktops": DESKS, "windows": on("id1", W3)}))
assert d.report["kwin_script"] == "current"
# the doctor report
rep_ = json.loads(d.doctor_report())
for k in ("version", "kwin_script", "remembering", "saved_windows", "restore", "watch_logout", "frozen"):
    assert k in rep_, k
assert rep_["version"] == d.VERSION and rep_["restore"].startswith("in progress")
new_kwin.kill(); new_kwin.wait()
d.restore["settle"] = 0.0             # (the login is over: apps freeze as usual)
print("login detection OK")

# --- 1.1.3: restore only right after a real login -----------------------------------
LAYOUT3 = {"session_end": 1, "desktops": DESKS, "windows": [
    {"cls": "code", "title": "api", "desktops": ["id2"], "all": False, "floorp": None, "removed_at": None, "order": 1},
    {"cls": "floorp", "title": "yt", "desktops": ["id2"], "all": False, "floorp": 2, "removed_at": None, "order": 2},
    {"cls": "floorp", "title": "x", "desktops": ["id4"], "all": False, "floorp": 4, "removed_at": None, "order": 3}]}
def relogin(age, layout=LAYOUT3):
    fresh_state(); d.floorp_timer.update(id=0); floorp_timers.clear()
    if os.path.exists(d.RESTORED_MARK): os.remove(d.RESTORED_MARK)
    _real_open(d.LAYOUT_FILE, "w").write(json.dumps(layout))
    d.kwin.update(key=f"kwin-{age}", recheck=False)     # this KWin has been looked at
    d.load_restore(f"kwin-{age}", age)
# the service started 10 minutes after KWin (an update mid-session): nothing restored
relogin(600)
assert d.restore["until"] == 0.0 and "started 10 min after" in d.report["restore"]
relogin(5 * 3600 + 120); assert "started 5 h after" in d.report["restore"]
relogin(600)
assert d.place(601, "code", "api", "{u1}", False) == "done", "a window you open now is left alone"
# a real login, service up 3 s after KWin: the window runs until 90 s after KWin started
relogin(3)
assert abs((d.restore["until"] - clock[0]) - (d.RESTORE_WINDOW - 3)) < 0.01
print("restore timing OK")

# --- 1.1.4: each Floorp profile reopened once, Desktop 1's included ------------------
YT = "Some video - YouTube — Ablaze Floorp"
LAYOUT4 = {"session_end": 1, "desktops": DESKS, "windows": [
    {"cls": "floorp", "title": YT, "desktops": ["id1"], "all": False, "floorp": None, "removed_at": None, "order": 1},
    {"cls": "floorp", "title": "Docs — Ablaze Floorp", "desktops": ["id3"], "all": False, "floorp": None, "removed_at": None, "order": 2},
    {"cls": "floorp", "title": "Ablaze Floorp", "desktops": ["id2"], "all": False, "floorp": None, "removed_at": None, "order": 3},
    {"cls": "floorp", "title": "yt", "desktops": ["id2"], "all": False, "floorp": 2, "removed_at": None, "order": 4},
    {"cls": "floorp", "title": "x", "desktops": ["id4"], "all": False, "floorp": 4, "removed_at": None, "order": 5}]}
open(os.path.expanduser("~/.config/ksmserverrc"), "w").write("[General]\nloginMode=restorePreviousLogout\n")
d.PLASMA_RESTORE_LIST = tempfile.mktemp()
def plasma_list(*app_ids):
    _real_open(d.PLASMA_RESTORE_LIST, "w").write("".join(f"[{i}]\nappId={a}\n" for i, a in enumerate(app_ids)))
# Desktop 1's own profile is reopened too, once per-desktop Floorp is set up
assert d.floorp_profiles([dict(e, used=False) for e in LAYOUT4["windows"]]) == [1, 2, 4]
os.rename(d.FLOORP_CONF, d.FLOORP_CONF + ".off")
assert d.floorp_profiles([dict(e, used=False) for e in LAYOUT4["windows"]]) == [2, 4], \
    "plain Floorp (not set up per desktop): Plasma reopens it as usual"
os.rename(d.FLOORP_CONF + ".off", d.FLOORP_CONF)
# will Plasma launch Floorp at this login? (its Wayland restore list)
assert d.plasma_reopens_floorp() is None
plasma_list("org.kde.dolphin.desktop", "floorp.desktop"); assert d.plasma_reopens_floorp() is True
plasma_list("org.kde.dolphin.desktop"); assert d.plasma_reopens_floorp() is False
# Plasma won't launch Floorp: the service opens every profile right away
relogin(3, LAYOUT4); assert d.restore["floorp"] == [1, 2, 4]
assert len(floorp_timers) == 1 and timer_secs["_relaunch_floorp"] == 1
# Plasma will: its launch gets Desktop 1's profile and the rest open alongside
plasma_list("floorp.desktop"); relogin(3, LAYOUT4)
assert timer_secs["_relaunch_floorp"] == d.FLOORP_RELAUNCH_AFTER - 3, "a late Plasma is waited for"
assert d.floorp_restore_next() == "1"
assert len(floorp_timers) == 1 and timer_secs["_relaunch_floorp"] == 1, "the others right away"
launched = []; _lm = d.launch_missing_floorp
d.launch_missing_floorp = lambda: launched.append(True)
floorp_timers.pop()(); assert launched and d.floorp_timer["id"] == 0
d.launch_missing_floorp = _lm
# a profile that's already open isn't handed out again (that would add a window)
relogin(3, LAYOUT4)
locker = _sp.Popen([sys.executable, "-c", "import fcntl,sys,time; f=open(sys.argv[1],'a'); fcntl.lockf(f,fcntl.LOCK_EX); time.sleep(2)", f"{fr}/main/.parentlock"])
_t.sleep(0.5)
assert d.floorp_restore_next() == "2", "Desktop 1's Floorp already running: skipped"
locker.wait()
# a new login while an opening is pending: the old one is dropped
relogin(3, LAYOUT4); assert floorp_timers
d.start_fresh_session(); assert not floorp_timers and d.floorp_timer["id"] == 0
# Floorp is opened with the session's current environment (systemd's), over our own
d.session_bus = types.SimpleNamespace(call_blocking=lambda *a, **k: ["WAYLAND_DISPLAY=wayland-9", "SESSION_MANAGER=local/x:@/tmp/.ICE-unix/1", "junk"])
env = d.session_environment()
assert env["WAYLAND_DISPLAY"] == "wayland-9" and env["SESSION_MANAGER"].endswith("/1") and env["HOME"] == os.environ["HOME"]
def no_bus(*a, **k): raise RuntimeError("no systemd here")
d.session_bus = types.SimpleNamespace(call_blocking=no_bus)
assert d.session_environment() == dict(os.environ)
print("floorp reopening OK")

# --- 1.1.4: a placeholder title ("Ablaze Floorp", "") never decides where a window goes
relogin(3, LAYOUT4)
d.desktops_now[:] = DESKS
assert d.generic_title("Ablaze Floorp", [YT]) and d.generic_title("", [YT])
assert not d.generic_title("notes.txt — Kate", ["old notes.txt — Kate"]), "a real title that ends another"
assert d.place(702, "floorp", "Ablaze Floorp", "{m1}", False) == "wait"
assert d.place(702, "floorp", "", "{m1}", True) == "wait"
assert "{m1}" not in d.restore["placed"], "waiting isn't put back"
assert d.place(702, "floorp", YT, "{m1}", True) == "id1", "placed by its real title"
assert d.place(702, "floorp", "Ablaze Floorp", "{m1}", True) == "", "back to a placeholder: stays"
assert d.place(703, "floorp", "Docs — Ablaze Floorp", "{m2}", False) == "id3"
# one remembered window left: any window of that app is it, title or not
assert d.place(704, "floorp", "Ablaze Floorp", "{m3}", False) == "id2"
print("placeholder titles OK")

# --- 1.1.5: frozen apps read their D-Bus messages before they pile up ------------------
# The bus's figures as dbus-broker gives them (GetStats: PeerAccounting, UserAccounting)
for n in ("app-a-1.scope", "app-b-2.scope", "app-c-3.scope"): mk(n)
pidmap.update({501: "app-a-1.scope", 505: "app-a-1.scope", 503: "app-b-2.scope", 506: "app-c-3.scope"})
def stats(left=900, drained=False):
    k = 0 if drained else 1
    peers = [[":1.5", {"UnixUserID": UID, "ProcessID": 501}, {"OutgoingBytes": k * 3 << 20, "OutgoingFds": 0}],
             [":1.9", {"UnixUserID": UID, "ProcessID": 505}, {"OutgoingBytes": k * 2 << 20, "OutgoingFds": 0}],
             [":1.7", {"UnixUserID": UID, "ProcessID": 503}, {"OutgoingBytes": 0, "OutgoingFds": k * 20}],
             [":1.6", {"UnixUserID": UID, "ProcessID": 506}, {"OutgoingBytes": k * 100 << 10, "OutgoingFds": 0}],
             [":1.8", {"UnixUserID": UID + 1, "ProcessID": 501}, {"OutgoingBytes": 9 << 20}],
             [":1.3", {"UnixUserID": UID, "ProcessID": 999}, {"OutgoingBytes": 0}]]
    return {"org.bus1.DBus.Debug.Stats.PeerAccounting": peers,
            "org.bus1.DBus.Debug.Stats.UserAccounting": [[UID, [["Bytes", left, 1000], ["Fds", 990, 1000]], {}]]}
answer = [stats()]
def bus_call(*a, **k):
    if isinstance(answer[0], Exception): raise answer[0]
    return answer[0]
d.session_bus = types.SimpleNamespace(call_blocking=bus_call)
assert d.bus_backlog() == ({"app-a-1.scope": (5 << 20, 0), "app-b-2.scope": (0, 20),
                            "app-c-3.scope": (100 << 10, 0)}, False), "per app, your connections only"
answer[0] = stats(left=400); assert d.bus_backlog()[1], "over half of your allowance used"
answer[0] = RuntimeError("UnknownMethod"); assert d.bus_backlog() is None, "not dbus-broker"
logs = []; _log = d.log; d.log = lambda *a: logs.append(" ".join(map(str, a)))
def frozen_again():               # their second is up and they've read everything
    was = answer[0]; answer[0] = stats(left=900, drained=True)
    while refreeze_timers: refreeze_timers.pop()()
    answer[0] = was
for n in list(d.frozen): d.set_frozen(n, False)
d.frozen.clear(); d.draining.clear(); d.pending.clear()
for n in ("app-a-1.scope", "app-b-2.scope", "app-c-3.scope"):
    d.set_frozen(n, True); d.frozen[n] = {"since": clock[0], "reclaimed": True}
# watching starts with the first frozen app, once
bus_timers.clear(); d.bus_watch["timer"] = 0
d.watch_bus(); d.watch_bus(); assert len(bus_timers) == 1
# only apps with messages piling up get to read them, for a moment
answer[0] = stats(); drains = d.bus_watch["drains"]
assert d.check_bus() is True and d.bus_watch["stats"] is True
assert fz("app-a-1.scope") == "0" and fz("app-b-2.scope") == "0", "5 MiB / 20 files waiting: awake"
assert fz("app-c-3.scope") == "1", "100 KiB waiting is nothing: stays frozen"
assert set(d.draining) == {"app-a-1.scope", "app-b-2.scope"} and len(refreeze_timers) == 2
assert d.bus_watch["drains"] == drains + 2 and any(l.startswith("drain  app-a-1.scope") for l in logs)
d.check_bus(); assert len(refreeze_timers) == 2, "not twice while reading"
# messages still coming in after its second: it reads on, for 10 seconds at most
refreeze_timers[0]() is True or sys.exit("still reading: stays awake")
assert "app-a-1.scope" in d.draining and fz("app-a-1.scope") == "0"
clock[0] += 11
assert refreeze_timers.pop(0)() is False and fz("app-a-1.scope") == "1", "frozen again after 10 s"
d.check_bus(); assert "app-a-1.scope" in d.draining   # and next time round it reads again
# KWin reports in the meantime: a reading app isn't frozen again early...
upd("Desktop 1", [[501, False, "Desktop 2", "a", "A"], [503, False, "Desktop 2", "b", "B"],
                  [506, False, "Desktop 2", "c", "C"]])
assert fz("app-a-1.scope") == "0" and "app-a-1.scope" in d.draining
frozen_again()
assert fz("app-a-1.scope") == "1" and fz("app-b-2.scope") == "1" and not d.draining
# ...and one you switch to while it reads just stays awake
d.check_bus(); assert "app-a-1.scope" in d.draining
upd("Desktop 2", [[501, True, "Desktop 2", "a", "A"]])
assert "app-a-1.scope" not in d.frozen and "app-a-1.scope" not in d.draining
frozen_again(); assert fz("app-a-1.scope") == "0", "its timer was cancelled: not frozen behind your back"
upd("Desktop 1", [[501, False, "Desktop 2", "a", "A"], [503, False, "Desktop 2", "b", "B"],
                  [506, False, "Desktop 2", "c", "C"]])
d.frozen["app-a-1.scope"]["reclaimed"] = True
# the log says so at most every 10 minutes per app
logs.clear(); d.check_bus(); frozen_again()
assert not any(l.startswith("drain  app-b-2.scope") for l in logs)
# over half of your allowance used: every frozen app with anything waiting reads
answer[0] = stats(left=400); d.check_bus()
assert "app-c-3.scope" in d.draining
frozen_again()
# a bus that can't show its queues: every frozen app reads every 2 minutes instead
answer[0] = RuntimeError("UnknownMethod"); d.bus_watch["last_breath"] = clock[0] - 200
d.check_bus(); assert set(d.draining) == set(d.frozen) and d.bus_watch["stats"] is False
frozen_again(); d.check_bus(); assert not d.draining, "not again within 2 minutes"
clock[0] += 121; d.check_bus(); assert set(d.draining) == set(d.frozen)
frozen_again()
assert d.bus_watch_state() == "timer"
# nothing frozen: the watch stops
for n in list(d.frozen): d.set_frozen(n, False)
d.frozen.clear(); d.bus_watch["timer"] = 7
assert d.check_bus() is False and d.bus_watch["timer"] == 0
d.log = _log
print("message bus watch OK")

# --- 1.1.6: the session bus gets room for open files ------------------------------------
# A stand-in for dbus-broker: a process named dbus-broker, started with systemd's 1024-like
# low limit, as the child of the bus "launcher" (this test process)
# (it names itself: a renamed copy of a program doesn't run everywhere, e.g. Rust coreutils)
import resource
def low_limit(): resource.setrlimit(resource.RLIMIT_NOFILE, (256, resource.getrlimit(resource.RLIMIT_NOFILE)[1]))
broker = _sp.Popen([sys.executable, "-c", "import ctypes, time; ctypes.CDLL(None).prctl(15, b'dbus-broker', 0, 0, 0)"
                    "; print('ready', flush=True); time.sleep(30)"], preexec_fn=low_limit, stdout=_sp.PIPE)
assert broker.stdout.readline().strip() == b"ready"
replies = {"GetConnectionUnixProcessID": os.getpid(), "GetStats": stats()}
d.session_bus = types.SimpleNamespace(call_blocking=lambda _n, _p, _i, method, *a, **k: replies[method])
assert d.bus_process() == broker.pid, "the bus names its launcher; the broker is its child"
logs = []; d.log = lambda *a: logs.append(" ".join(map(str, a)))
d.give_bus_room()
soft, hard = resource.prlimit(broker.pid, resource.RLIMIT_NOFILE)
assert soft == (d.BUS_OPEN_FILES if hard == resource.RLIM_INFINITY else min(d.BUS_OPEN_FILES, hard)), soft
assert d.BUS_OPEN_FILES >= 1 << 19, "16384 ran out on a real session: all the room the system allows"
assert any("room for" in l and "it had 256" in l for l in logs)
logs.clear(); d.give_bus_room(); assert not logs, "already enough: left alone"
h = d.bus_health()
assert h["connections"] == len(stats()["org.bus1.DBus.Debug.Stats.PeerAccounting"]) and h["files"] >= 3
assert h["limit"] == soft and h["top"] and h["top"][0][1] >= 1
# another bus program (not dbus-broker under its launcher): left alone
replies["GetConnectionUnixProcessID"] = broker.pid
assert d.bus_process() is None and d.bus_health() is None
broker.kill(); broker.wait(); broker.stdout.close(); d.log = _log
print("bus open files OK")

# --- 1.5.2: how many files the bus holds, looked at every minute, frozen apps or not --------
# (a session's bus ran out of its 16384 while the watch never saw a crowd of connections)
holder = _sp.Popen([sys.executable, "-c", "import ctypes, os, time; ctypes.CDLL(None).prctl(15, b'dbus-broker', 0, 0, 0)"
                    "; fds = [os.open('/dev/null', os.O_RDONLY) for _ in range(120)]"
                    "; print('ready', flush=True); time.sleep(30)"], stdout=_sp.PIPE)
assert holder.stdout.readline().strip() == b"ready"
peers = [[f":1.{i}", {"ProcessID": os.getpid(), "UnixUserID": UID}, {"OutgoingFds": 0}] for i in range(20)] + \
        [[":9.1", {"ProcessID": 999999999, "UnixUserID": UID}, {"OutgoingFds": 70}]]
replies = {"GetConnectionUnixProcessID": os.getpid(), "GetStats": {
    "org.bus1.DBus.Debug.Stats.PeerAccounting": peers, "org.bus1.DBus.Debug.Stats.UserAccounting": []}}
d.session_bus = types.SimpleNamespace(call_blocking=lambda _n, _p, _i, method, *a, **k: replies[method])
logs = []; d.log = lambda *a: logs.append(" ".join(map(str, a)))
sent = []; _notify = d.notify; d.notify = lambda *a, **k: sent.append(a)
said = lambda: [l for l in logs if l.startswith("message bus: holds ")]
d.bus_files.update(pid=None, high=0, at=0.0, text="", alerted=-1e9); d.trouble.pop("busfiles", None)
assert d.check_bus_files() is True and d.bus_files["pid"] == holder.pid, "found the broker"
assert not logs and "busfiles" not in d.trouble, "a usual number of files: nothing to say"
d.BUS_FILES_LOOK = 100                      # (the stand-in holds about 125)
d.check_bus_files()
assert len(said()) == 1 and "21 connections (most: " in said()[0], logs
assert "70 files waiting to be read (most: ? 70)" in said()[0] and "held by the bus itself" not in said()[0]
assert d.trouble["busfiles"][0] == "warning" and not sent, "in the widget; no notification yet"
d.check_bus_files(); assert len(said()) == 1, "said again only 100 files later"
d.BUS_FILES_ALERT = 100; d.check_bus_files()
assert d.trouble["busfiles"][0] == "error" and len(sent) == 1 and "filling up" in sent[0][0], sent
d.check_bus_files(); assert len(sent) == 1, "a notification at most once an hour"
assert json.loads(d.doctor_report())["bus_files"]["high"] == 100, "and in savestate doctor"
replies["GetStats"] = {"org.bus1.DBus.Debug.Stats.PeerAccounting": peers[:3],
                       "org.bus1.DBus.Debug.Stats.UserAccounting": []}
d.bus_files["high"] = 0; logs.clear(); d.check_bus_files()
assert "held by the bus itself" in said()[0], logs
d.BUS_FILES_LOOK = 10 ** 6; d.check_bus_files(); assert d.bus_files["high"] == 0, "back to normal: news again next time"
holder.kill(); holder.wait(); holder.stdout.close()
d.BUS_FILES_LOOK = 100
assert d.check_bus_files() is True and d.bus_files["pid"] is None, "the broker is gone: nothing to read"
d.BUS_FILES_LOOK, d.BUS_FILES_ALERT = 1000, 8192
d.trouble.pop("busfiles", None); d.bus_files.update(high=0, text="")
d.notify = _notify; d.log = _log
print("bus files watch OK")

# --- 1.5.2: Plasma's "launch apps that were open", read the way Plasma reads it ------------
plasma_rc = os.path.expanduser("~/.config/ksmserverrc"); saved_rc = _real_open(plasma_rc).read()
cachy = os.environ["XDG_CONFIG_DIRS"]
_real_open(os.path.join(cachy, "ksmserverrc"), "w").write("[General]\nloginMode=emptySession\n")
os.remove(plasma_rc)
assert d.plasma_restores_sessions() is False, "CachyOS's own default: start with an empty session"
_real_open(plasma_rc, "w").write("[General]\nconfirmLogout=false\nloginMode=restorePreviousLogout\n")
assert d.plasma_restores_sessions() is True, "your own setting wins"
_real_open(os.path.join(cachy, "ksmserverrc"), "w").write("[General]\nloginMode[$i]=emptySession\n")
assert d.plasma_restores_sessions() is False, "unless the system's default is locked"
_real_open(plasma_rc, "w").write("[Other]\nloginMode=restorePreviousLogout\n")
os.remove(os.path.join(cachy, "ksmserverrc"))
assert d.plasma_restores_sessions() is True, "nothing set anywhere: Plasma's default reopens apps"
assert d.kde_setting("ksmserverrc", "General", "loginMode") is None
_real_open(plasma_rc, "w").write(saved_rc)
print("Plasma's login setting OK")

# --- 1.2.0: lighter on the machine ---------------------------------------------------------
d.FREEZE_DELAY = 0; d.RECLAIM_AFTER = 120
for n in list(d.frozen): d.unfreeze(n)
d.pending.clear(); d.kept.clear(); d.protected.clear(); d.grace.clear(); d.draining.clear()
open(d.EXCLUDE_FILE, "w").write("")
for n in ("app-big-1.scope", "app-big-2.scope"): mk(n)
pidmap.update({701: "app-big-1.scope", 702: "app-big-2.scope"}); d.scope_of = lambda pid: pidmap.get(pid)
def big(vis1, vis2):
    return [[701, vis1, "Desktop 2", "big", "b1", "normal", False, ["d2"], "{b1}"],
            [702, vis2, "Desktop 2", "big", "b2", "normal", False, ["d2"], "{b2}"]]
def upd3(wins): d.SaveState().Update(json.dumps({"current": "Desktop 1", "windows": wins}))
logs = []; _log = d.log; d.log = lambda *a: logs.append(" ".join(map(str, a)))
reclaim_timers.clear(); child_watches.clear()
upd3(big(False, False)); assert fz("app-big-1.scope") == "1" and fz("app-big-2.scope") == "1"
# thawing cancels the planned move to swap (no stale wakeups 2 minutes later)
assert len(reclaim_timers) == 2
upd3(big(True, True)); assert reclaim_timers == [] and not d.frozen
# reports while apps stay frozen: nothing written to the kernel's freezer, a look every 5 s
upd3(big(False, False)); writes = []; _sf = d.set_frozen
d.set_frozen = lambda n, on: writes.append((n, on)) or _sf(n, on)
for _ in range(20): upd3(big(False, False))
assert writes == [], "nothing written while they stay frozen"
open(os.path.join(tmp, "app-big-1.scope", "cgroup.freeze"), "w").write("0")   # something else thawed it
upd3(big(False, False)); assert fz("app-big-1.scope") == "0", "not looked at again within 5 s"
clock[0] += 5; upd3(big(False, False))
assert fz("app-big-1.scope") == "1" and writes == [("app-big-1.scope", True)], "frozen again; the other only read"
d.set_frozen = _sf
# moving memory to swap: a child process at idle CPU priority, one app at a time
fifo = os.path.join(tmp, "app-big-1.scope", "memory.reclaim"); os.remove(fifo); os.mkfifo(fifo)  # a slow one
upd3(big(True, True)); reclaim_timers.clear()
upd3(big(False, True)); upd3(big(False, False))       # app-big-1 frozen first, then app-big-2
while reclaim_timers: reclaim_timers.pop(0)()
assert list(d.swaps) == ["app-big-1.scope"] and d.swap_queue == ["app-big-2.scope"], "one at a time"
child = next(iter(d.swaps["app-big-1.scope"]["pids"]))
for _ in range(200):
    if os.sched_getscheduler(child) == os.SCHED_IDLE: break
    _t.sleep(0.01)
assert os.sched_getscheduler(child) == os.SCHED_IDLE, "it only gets CPU time nothing else wants"
assert open(f"/proc/{child}/comm").read().strip() == "savestate-swap", "named for what it does (top, htop)"
# you switch back to it: its move stops at once (the child is ended), the next app's starts
upd3(big(True, False)); assert "app-big-1.scope" not in d.frozen and fz("app-big-1.scope") == "0"
finish_children()
assert d.frozen["app-big-2.scope"]["reclaimed"] and not d.swap_pids and not d.swap_queue
assert [l for l in logs if l.startswith("swap")] == ["swap   app-big-2.scope  600 MiB -> 600 MiB in RAM"], logs
# an app gone in the meantime: nothing to report
os.remove(fifo); upd3(big(False, False)); logs.clear()
while reclaim_timers: reclaim_timers.pop(0)()
finish_children(); assert not d.frozen["app-big-1.scope"]["reclaimed"] and not logs, logs
# the "drain" log's memory of apps stays small: entries older than 10 minutes go
d.drain_logged.clear(); d.drain_logged.update({f"app-old-{i}.scope": clock[0] - 700 for i in range(50)})
d.drain("app-big-1.scope", "a test"); assert list(d.drain_logged) == ["app-big-1.scope"]
d.stop_draining("app-big-1.scope")
for n in list(d.frozen): d.unfreeze(n)
d.log = _log
print("lighter on the machine OK")

# --- 1.2.1: a service that hasn't seen your windows leaves the saved layout alone -----------
# (after the session crashed, a restarted service ran with no KWin and saved "no windows"
# over the layout saved during the session, so the next login had nothing to put back)
logs = []; _log = d.log; d.log = lambda *a: logs.append(" ".join(map(str, a)))
_real_open(d.LAYOUT_FILE, "w").write('{"windows": [{"cls": "code"}]}'); before = _real_open(d.LAYOUT_FILE).read()
heard, d.last_report[0] = d.last_report[0], 0.0
assert d.save_layout() is False and _real_open(d.LAYOUT_FILE).read() == before, "kept as it was"
d.session_ending(True, "ending"); d.session_ending(False)
assert _real_open(d.LAYOUT_FILE).read() == before, "not at logout either"
d.last_report[0] = heard
assert d.save_layout() is True and _real_open(d.LAYOUT_FILE).read() != before, "saved once KWin has reported"
# --- and the bus: far more connections than a desktop needs are noted, with who holds them
me = _real_open(f"/proc/{os.getpid()}/comm").read().strip()
peers = [[f":1.{i}", {"ProcessID": os.getpid(), "UnixUserID": os.getuid()}, {}] for i in range(340)] + \
        [[f":2.{i}", {"ProcessID": 999999999, "UnixUserID": os.getuid()}, {}] for i in range(10)]
d.bus_peak.update(n=0, at=0.0, top=[], logged=0); logs.clear()
d.note_crowd(peers[:120]); assert d.bus_peak["n"] == 0 and not logs, "a usual number: nothing noted"
d.note_crowd(peers)
assert d.bus_peak["n"] == 350 and d.bus_peak["top"][0] == (me, 340) and ("?", 10) in d.bus_peak["top"]
crowd_lines = lambda: [l for l in logs if "connections, far more than a desktop needs" in l]
assert len(crowd_lines()) == 1 and f"{me} 340" in crowd_lines()[0], logs
d.note_crowd(peers + peers[:30]); assert d.bus_peak["n"] == 380 and len(crowd_lines()) == 1, "the log: every 100 more"
d.note_crowd(peers[:200]); assert d.bus_peak["n"] == 380, "the most seen is kept"
big = {"org.bus1.DBus.Debug.Stats.PeerAccounting": peers * 2, "org.bus1.DBus.Debug.Stats.UserAccounting": []}
d.session_bus = types.SimpleNamespace(call_blocking=lambda *a, **k: big)
d.bus_backlog(); assert d.bus_peak["n"] == 700 and len(crowd_lines()) == 2, "seen through the bus watch"
assert json.loads(d.doctor_report())["bus_peak"]["n"] == 700, "and in savestate doctor"
d.bus_peak.update(n=0, at=0.0, top=[], logged=0)
assert json.loads(d.doctor_report())["bus_peak"] is None
d.log = _log
print("kept layout and crowded bus OK")

# --- 1.3: which way frozen apps move to swap (settings, and settings from before 1.3) -----
for env, reclaim, want in [({}, 120, "low-ram"), ({}, 0, "never"), ({}, 300, "frozen"),
                           ({"SAVESTATE_SWAP_WHEN": "frozen"}, 120, "frozen"),
                           ({"SAVESTATE_SWAP_WHEN": "never"}, 300, "never"),
                           ({"SAVESTATE_SWAP_WHEN": " Low-RAM "}, 0, "low-ram"),
                           ({"SAVESTATE_SWAP_WHEN": "sometimes"}, 0, "never")]:
    os.environ.pop("SAVESTATE_SWAP_WHEN", None); os.environ.update(env); d.RECLAIM_AFTER = reclaim
    assert d._swap_when() == want, (env, reclaim, d._swap_when())
os.environ.pop("SAVESTATE_SWAP_WHEN", None); d.RECLAIM_AFTER = 120
for val, want in [("30", 30.0), ("30%", 30.0), (" 12.5 ", 12.5), ("150", 90.0), ("-3", 0.0), ("lots", 25.0)]:
    os.environ["SAVESTATE_KEEP_FREE"] = val
    assert d._percent("SAVESTATE_KEEP_FREE", "25") == want, (val, d._percent("SAVESTATE_KEEP_FREE", "25"))
os.environ.pop("SAVESTATE_KEEP_FREE")
# 1.5: while a game is on screen the normal line counts unless SAVESTATE_GAME_KEEP_FREE says more
def fresh_daemon(**env):
    """The service's settings as it reads them at start, with these environment variables."""
    keep = {k: os.environ.pop(k) for k in ("SAVESTATE_GAME_KEEP_FREE", "SAVESTATE_KEEP_FREE") if k in os.environ}
    os.environ.update(env)
    try:
        m = types.ModuleType("m")
        exec(compile(open("lib/savestate_daemon.py").read(), "daemon", "exec"), m.__dict__)
        return m
    finally:
        for k in env:
            os.environ.pop(k, None)
        os.environ.update(keep)
for env, want in [({}, 25.0), ({"SAVESTATE_GAME_KEEP_FREE": ""}, 25.0), ({"SAVESTATE_GAME_KEEP_FREE": "50"}, 50.0),
                  ({"SAVESTATE_GAME_KEEP_FREE": "10"}, 25.0), ({"SAVESTATE_KEEP_FREE": "30"}, 30.0)]:
    m = fresh_daemon(**env)
    assert m.GAME_KEEP_FREE == want, (env, m.GAME_KEEP_FREE)
m.MEM_TOTAL = 32 << 30
assert m.swap_text() == "frozen apps move to swap when free RAM drops below 9.6 GiB (30%)", m.swap_text()
_mt = []; m.watch_memory = lambda delay=0.0: _mt.append(delay)
m.note_game([(1, True, "D1", "game", "Game", True, "normal", True, [], "{g}")])
assert m.memwatch["game"] and not m.game_line() and _mt == [], "a game on screen, same line: no extra look"
m = fresh_daemon(SAVESTATE_GAME_KEEP_FREE="50"); m.MEM_TOTAL = 32 << 30
assert m.swap_text().endswith("(25%, 50% while a fullscreen window is on screen)")
_mt = []; m.watch_memory = lambda delay=0.0: _mt.append(delay)
m.note_game([(1, True, "D1", "game", "Game", True, "normal", True, [], "{g}")])
assert _mt == [0] and m.game_line(), "a higher line for games: looked at right away"
# ...and a settings.conf copied from the old template (its 50) is switched to that, once
os.makedirs(d.CONF_DIR, exist_ok=True)
old_conf = ("SAVESTATE_FREEZE_DELAY=2\n" + d.OLD_GAME_NOTE + "SAVESTATE_KEEP_FREE=25\n" + d.OLD_GAME_LINE
            + "\n\n# (frozen) Seconds\nSAVESTATE_RECLAIM_AFTER=120\n")
_settings = os.path.join(d.CONF_DIR, "settings.conf")
open(_settings, "w").write(old_conf)
said = []; _l = d.log; d.log = lambda *a: said.append(" ".join(map(str, a)))
os.environ["SAVESTATE_GAME_KEEP_FREE"] = "50"; d.GAME_KEEP_FREE = 50.0; d.KEEP_FREE = 25.0
d.update_settings()
new_conf = open(_settings).read()
tmpl = open("share/settings.conf").read()
block = tmpl[tmpl.index("# (low-ram) Percent"):tmpl.index("# (frozen)")]
assert block.rstrip("\n") in new_conf and d.OLD_GAME_LINE not in new_conf.split("\n"), new_conf
assert d.GAME_KEEP_FREE == 25.0 and len(said) == 1 and said[0].startswith("settings: games now keep the normal 25% free"), said
said.clear(); d.update_settings(); assert not said and open(_settings).read() == new_conf, "once"
dotfile = tempfile.mktemp(); os.replace(_settings, dotfile); open(dotfile, "w").write(old_conf); os.symlink(dotfile, _settings)
d.update_settings(); assert os.path.islink(_settings) and open(dotfile).read() == new_conf, "a link stays one"
os.remove(_settings); said.clear()
open(_settings, "w").write(old_conf.replace("=50", "=60")); os.environ["SAVESTATE_GAME_KEEP_FREE"] = "60"
d.GAME_KEEP_FREE = 60.0; d.update_settings()
assert not said and d.GAME_KEEP_FREE == 60.0 and "=60" in open(_settings).read(), "your own value stays"
os.remove(_settings); os.environ.pop("SAVESTATE_GAME_KEEP_FREE"); d.log = _l
d.GAME_KEEP_FREE = 25.0

# --- 1.3: per-app rules (rules.txt) --------------------------------------------------------
logs = []; _log = d.log; d.log = lambda *a: logs.append(" ".join(map(str, a)))
got = d.parse_rules("# a comment\n\nCode keep-in-ram freeze-after=5m  # VS Code\nvesktop freeze-after=90\n"
                    "floorp swap-first swap-after=1.5h\nbad keep-in-rm swap-after=soon\nother never-swap\nlonely\n")
assert got == [("code", {"keep-in-ram": True, "freeze-after": 300.0}), ("vesktop", {"freeze-after": 90.0}),
               ("floorp", {"swap-first": True, "swap-after": 5400.0}), ("other", {"keep-in-ram": True})], got
assert sum("isn't a setting" in l for l in logs) == 2 and any('line 6: "keep-in-rm"' in l for l in logs), logs
assert d.duration("2h") == 7200 and d.duration("45") == 45 and d.duration("x") is None and d.duration("") is None
os.makedirs(d.CONF_DIR, exist_ok=True)
_real_open(d.RULES_FILE, "w").write("floorp swap-after=10m\nfloorp-desktop-2 keep-in-ram freeze-after=1m\nfloorp freeze-after=20s\n")
assert d.app_rules("app-floorp-desktop-2-abc.scope") == {"swap-after": 600.0, "keep-in-ram": True, "freeze-after": 20.0}, \
    "every matching line counts, later ones win"
assert d.app_rules("app-floorp-xyz.scope") == {"swap-after": 600.0, "freeze-after": 20.0}
assert d.app_rules("app-code-1.scope") == {}
_time.sleep(0.02); _real_open(d.RULES_FILE, "w").write("floorp swap-after=99m\n")
assert d.app_rules("app-floorp-xyz.scope") == {"swap-after": 5940.0}, "an edit is picked up"
os.remove(d.RULES_FILE); assert d.rules() == [], "no file: no rules"

# --- 1.3: frozen apps move to swap only when RAM runs low ----------------------------------
for n in list(d.frozen): d.unfreeze(n)
d.pending.clear(); d.kept.clear(); d.protected.clear(); d.grace.clear(); d.draining.clear()
mem_timers.clear(); reclaim_timers.clear(); child_watches.clear(); delay_timers.clear(); d.recheck.update(id=0, due=0.0)
GiB = 1 << 30
d.SWAP_WHEN = "low-ram"; d.SWAP_JOBS = 4; d.MEM_TOTAL = 32 * GiB; d.KEEP_FREE = 25.0; d.GAME_KEEP_FREE = 50.0
free = [20 * GiB]; d.meminfo = lambda field=b"MemAvailable:": free[0]
d.memwatch.update(timer=0, due=0.0, game=False, low=False)
sizes = {"app-huge-1.scope": 3 * GiB, "app-mid-2.scope": 1 * GiB, "app-tiny-3.scope": 200 << 20,
         "app-keeper-4.scope": 2 * GiB, "app-first-5.scope": 100 << 20}
for i, (n, size) in enumerate(sizes.items()):
    mk(n); _real_open(os.path.join(tmp, n, "memory.current"), "w").write(str(size)); pidmap[800 + i] = n
_real_open(d.RULES_FILE, "w").write("keeper keep-in-ram\nfirst swap-first\n")
BIGW = [[800 + i, False, "Desktop 2", n.split("-")[1], "t", "normal", False, ["d2"], "{b%d}" % i]
        for i, n in enumerate(sizes)]
def upd4(wins): d.SaveState().Update(json.dumps({"current": "Desktop 1", "windows": wins}))
upd4(BIGW)
assert all(fz(n) == "1" for n in sizes) and reclaim_timers == [], "low-ram: no timer moves anything by itself"
assert len(mem_timers) == 1 and timer_secs["check_memory"] == 10, "free RAM looked at once they could move"
# plenty of RAM: nothing moves; looked at again sooner the closer free RAM is to the line
clock[0] += 10; mem_timers.pop()()
assert not d.swaps and not child_watches and timer_secs["check_memory"] == 6, timer_secs   # (20 - 8) GiB at 2 GiB/s
free[0] = 9 * GiB; mem_timers.pop()()
assert not d.swaps and timer_secs["check_memory"] == 1
# RAM runs low: swap-first apps go first, then the biggest, which gets every free process
# (sharing its work); keep-in-ram never moves
amounts = []; _spawn = d.spawn_reclaim
d.spawn_reclaim = lambda work, go: amounts.extend((p.split("/")[-2], a) for p, a in work) or _spawn(work, go)
free[0] = 6 * GiB; logs.clear(); mem_timers.pop()()
assert any(l.startswith("low RAM: 6.0 GiB free, keeping 8.0 GiB free: moving") for l in logs), logs
assert set(d.swaps) == {"app-first-5.scope", "app-huge-1.scope"} and len(d.swap_pids) == 4, d.swaps
assert [a for n, a in amounts if n == "app-first-5.scope"] == [100 << 20], "a small app: one process"
assert sorted(a for n, a in amounts if n == "app-huge-1.scope") == [GiB] * 3, "3 GiB shared by 3 processes"
finish_children()
assert d.frozen["app-huge-1.scope"]["reclaimed"] and d.frozen["app-first-5.scope"]["reclaimed"]
assert sum(l.startswith("swap   app-huge-1.scope  3072 MiB") for l in logs) == 1, "one line for the app"
assert len(mem_timers) == 1 and timer_secs["check_memory"] == 1, "looked at every second while RAM is low"
mem_timers.pop()()
assert list(d.swaps) == ["app-mid-2.scope"] and len(d.swap_pids) == 4, "the next biggest"
finish_children()
free[0] = 9.7 * GiB; mem_timers.pop()()          # above the line + 5% of RAM: enough
assert not d.swaps and not d.frozen["app-tiny-3.scope"]["reclaimed"] and not d.memwatch["low"]
assert not d.frozen["app-keeper-4.scope"]["reclaimed"] and "app-keeper-4.scope" not in [n for n, _ in amounts]
# a fullscreen window on screen (a game): more is kept free, and it's looked at right away
logs.clear()
upd4(BIGW + [[900, True, "Desktop 1", "game", "Game", "normal", True, ["d1"], "{g}"]])
assert d.memwatch["game"] and len(mem_timers) == 1 and timer_secs["check_memory"] == 0.001
mem_timers.pop()()
assert any("keeping 16.0 GiB free while a fullscreen window is on screen" in l for l in logs), logs
assert list(d.swaps) == ["app-tiny-3.scope"]
finish_children()
mem_timers.pop()()
assert mem_timers == [], "nothing left that could move: no more looking"
upd4(BIGW); assert not d.memwatch["game"], "the game is gone"
# switching back while it's moving: every process moving it stops at once
upd4([[w[0], True] + w[2:] for w in BIGW]); assert not d.frozen
fifo = os.path.join(tmp, "app-huge-1.scope", "memory.reclaim"); os.remove(fifo); os.mkfifo(fifo)
free[0] = 2 * GiB; upd4([BIGW[0]]); clock[0] += 11
mem_timers.clear(); d.memwatch.update(timer=0, low=False); logs.clear(); d.check_memory()
assert list(d.swaps) == ["app-huge-1.scope"] and len(d.swap_pids) == 4
upd4([[800, True] + BIGW[0][2:]])
finish_children()                                  # (would hang if any were still waiting)
assert not d.swaps and not d.swap_pids and not d.frozen and not [l for l in logs if l.startswith("swap")]
os.remove(fifo); _real_open(fifo, "w").write("")
d.spawn_reclaim = _spawn
# swap-after: by time, however much RAM is free; keep-in-ram wins over it
_real_open(d.RULES_FILE, "w").write("tiny swap-after=30s\nkeeper keep-in-ram swap-after=1m\n")
free[0] = 20 * GiB; reclaim_timers.clear()
upd4([BIGW[2], BIGW[3]])
assert len(reclaim_timers) == 1 and timer_secs["_queue_reclaim"] == 30
reclaim_timers.pop()(); finish_children(); assert d.frozen["app-tiny-3.scope"]["reclaimed"]
# freeze-after: an app waits its own time before freezing; the others don't wait for it
for n in list(d.frozen): d.unfreeze(n)
_real_open(d.RULES_FILE, "w").write("mid freeze-after=5m\n")
d.FREEZE_DELAY = 2.0; d.pending.clear(); delay_timers.clear(); d.recheck.update(id=0, due=0.0)
upd4([BIGW[0], BIGW[1]])
assert {"app-huge-1.scope", "app-mid-2.scope"} <= set(d.pending) and len(delay_timers) == 1
clock[0] += 2.5; delay_timers.pop()()
assert fz("app-huge-1.scope") == "1" and fz("app-mid-2.scope") == "0", "the other one after the usual 2 s"
assert len(delay_timers) == 1 and "freezes in 4 min 57 s (rules.txt)" in d.explain()
clock[0] += 300; delay_timers.pop()()
assert fz("app-mid-2.scope") == "1"
d.FREEZE_DELAY = 0
# the panel widget's view, and keeping an app running from it (like Meta+K)
data = tempfile.mkdtemp(); os.makedirs(f"{data}/applications")
_real_open(f"{data}/applications/huge.desktop", "w").write(
    "[Desktop Entry]\nType=Application\nName=Huge App\nName[de]=Riesig\nIcon=huge-icon\n\n[Desktop Action new]\nName=New\nIcon=x\n")
os.environ["XDG_DATA_DIRS"] = data; d._desktop_entries.clear()
_real_open(d.RULES_FILE, "w").write("keeper keep-in-ram\n")
upd4(BIGW)
o = json.loads(d.SaveState().Overview()); apps = {a["scope"]: a for a in o["apps"]}
assert apps["app-huge-1.scope"]["name"] == "Huge App" and apps["app-huge-1.scope"]["icon"] == "huge-icon"
assert apps["app-mid-2.scope"]["name"] == "mid" and apps["app-mid-2.scope"]["desktop"] == "Desktop 2", "no .desktop file: its class"
assert apps["app-keeper-4.scope"]["keep_in_ram"] and apps["app-huge-1.scope"]["ram"] == 3 * GiB
assert o["swap_when"] == "low-ram" and o["keep_free"] == 8 * GiB and o["free"] == 20 * GiB
assert [a["scope"] for a in o["apps"]][:2] == ["app-huge-1.scope", "app-keeper-4.scope"], "biggest first"
d.SaveState().KeepRunning("app-mid-2.scope", True)
assert fz("app-mid-2.scope") == "0" and "app-mid-2.scope" in d.kept
assert {a["scope"]: a for a in json.loads(d.SaveState().Overview())["apps"]}["app-mid-2.scope"]["state"] == "kept"
d.SaveState().KeepRunning("app-mid-2.scope", False); assert fz("app-mid-2.scope") == "1"
d.SaveState().KeepRunning("../../etc", True); d.SaveState().KeepRunning("app-nope.scope", True)
assert d.kept == set(), "only real app groups"
assert d.SaveState().SwapStatus() == ("frozen apps move to swap when free RAM drops below 8.0 GiB "
                                      "(25%, 50% while a fullscreen window is on screen); 20.0 GiB free now")
r = json.loads(d.doctor_report()); assert r["rules"] == 1 and r["swap"]["when"] == "low-ram"
for n in list(d.frozen): d.unfreeze(n)
d.log = _log
print("low-RAM swapping and rules OK")

# --- 1.4: the panel widget: told when its icon changes, its details, pause, keep in RAM ---
logs = []; _log = d.log; d.log = lambda *a: logs.append(" ".join(map(str, a)))
sent = []
d.service[0] = types.SimpleNamespace(Changed=lambda news: sent.append(json.loads(news)))
d.report.update(watch_launches=True, watch_logout=True, watch_shutdown=True, kwin_script="current")
def upd4(wins, **more): d.SaveState().Update(json.dumps(dict({"current": "Desktop 1", "windows": wins, "script": 5}, **more)))
for n in list(d.frozen): d.unfreeze(n)
d.trouble.clear(); d.trouble_timer["id"] = 0; trouble_timers.clear(); widget_timers.clear(); d.widget.update(timer=0, sent=None)
def tell():
    """The widget's message goes out (its timer), if one is due."""
    while widget_timers:
        widget_timers.pop(0)()
d.changed(); tell(); assert sent and sent[-1]["frozen"] == 0 and sent[-1]["problem"] == "", sent
sent.clear(); d.changed(); tell(); assert not sent, "the same again: not sent"
upd4(BIGW)
assert len(widget_timers) == 1 and timer_secs["_send_changed"] == d.WIDGET_DELAY / 1000, \
    "five apps froze: one message, a moment later"
tell(); assert len(sent) == 1 and sent[0]["frozen"] == 5 and not sent[0]["paused"], sent
upd4(BIGW); tell(); assert len(sent) == 1, "nothing changed: nothing sent"
upd4(BIGW[:2] + [[802, True] + BIGW[2][2:]]); tell()
assert len(sent) == 2 and sent[1]["frozen"] == 2, "one came back, two left with their windows"
assert json.loads(d.SaveState().Summary()) == sent[-1]
upd4(BIGW); tell(); sent.clear()
# its details: every app on other desktops, frozen or why not; memory and swap
d.swap_room = lambda: (8 * GiB, 6 * GiB)
_real_open(d.EXCLUDE_FILE, "w").write("first\n")
_real_open(os.path.join(tmp, "app-huge-1.scope", "memory.swap.current"), "w").write(str(GiB))
upd4(BIGW); tell()
d.frozen["app-huge-1.scope"]["reclaimed"] = True
d.kept.add("app-tiny-3.scope"); upd4(BIGW)
o = json.loads(d.SaveState().Overview()); apps = {a["scope"]: a for a in o["apps"]}
assert apps["app-huge-1.scope"]["state"] == "swapped" and apps["app-mid-2.scope"]["state"] == "frozen"
assert apps["app-first-5.scope"]["state"] == "never" and apps["app-first-5.scope"]["why"] == 'On your never-freeze list ("first")'
assert apps["app-tiny-3.scope"]["state"] == "kept" and apps["app-tiny-3.scope"]["why"] == "You chose to keep it running"
assert o["frozen_ram"] == 6 * GiB and o["frozen_swap"] == GiB, (o["frozen_ram"], o["frozen_swap"])
assert o["swap_total"] == 8 * GiB and o["swap_free"] == 6 * GiB and o["problems"] == [] and o["note"] == "", (o["problems"], o["note"])
assert [a["state"] for a in o["apps"]][:3] == ["swapped", "frozen", "frozen"], "frozen first, biggest first"
assert [a["scope"] for a in o["apps"]][3:] == ["app-first-5.scope", "app-tiny-3.scope"], "then the others by name"
_real_open(d.EXCLUDE_FILE, "w").write(""); d.kept.clear(); upd4(BIGW); tell(); sent.clear()
# pausing from the widget: everything thaws at once, and the reply says so
r = json.loads(d.SaveState().SetPaused(True))
assert r["paused"] and r["frozen"] == 0 and os.path.exists(d.PAUSE_FILE) and not d.frozen
assert all(fz(n) == "0" for n in sizes)
assert "paused: nothing is frozen until you resume" in logs
o = json.loads(d.SaveState().Overview())
assert {a["state"] for a in o["apps"]} == {"paused"} and o["paused"], "what would be frozen, and why it isn't"
tell(); assert sent[-1]["paused"] and sent[-1]["frozen"] == 0
logs.clear(); d.SaveState().SetPaused(True); assert not logs, "already paused: nothing to do"
# ...and resuming: apps on other desktops freeze again right away, not at the next switch
r = json.loads(d.SaveState().SetPaused(False))
assert not r["paused"] and r["frozen"] == 5 and not os.path.exists(d.PAUSE_FILE)
assert all(fz(n) == "1" for n in sizes) and "resumed" in logs
# paused from outside (an older savestate pause): noticed at the next report
tell(); sent.clear(); _real_open(d.PAUSE_FILE, "w").close(); upd4(BIGW); tell()
assert sent[-1]["paused"] and not d.frozen
os.remove(d.PAUSE_FILE); upd4(BIGW); tell(); assert not sent[-1]["paused"] and len(d.frozen) == 5
# keep running from the widget: a change the icon doesn't show still reaches it
sent.clear(); d.SaveState().KeepRunning("app-mid-2.scope", True); tell()
assert sent and sent[-1]["frozen"] == 4 and sent[-1]["rev"] > 0
rev = sent[-1]["rev"]; d.SaveState().KeepRunning("app-mid-2.scope", False); tell()
assert sent[-1]["frozen"] == 5 and sent[-1]["rev"] > rev
# keep in RAM from the widget: the same rule savestate rule writes (a new rules.txt starts
# as a copy of the template: this checkout's, not one that's installed)
def rule_lines():
    return [ln.strip() for ln in _real_open(d.RULES_FILE) if ln.split("#", 1)[0].strip()]
d.CLI = os.path.abspath("bin/savestate"); os.remove(d.RULES_FILE); sent.clear()
os.environ["SAVESTATE_DATA_DIR"] = os.path.abspath("share")
d.SaveState().KeepInRam("Huge", True); finish_children(); tell()
assert rule_lines() == ["huge keep-in-ram"] and d.app_rules("app-huge-1.scope") == {"keep-in-ram": True}, rule_lines()
assert sent and json.loads(d.SaveState().Overview())["apps"][0]["keep_in_ram"]
d.SaveState().KeepInRam("huge", False); finish_children()
assert rule_lines() == [] and d.app_rules("app-huge-1.scope") == {}, rule_lines()
os.environ.pop("SAVESTATE_DATA_DIR")
d.SaveState().KeepInRam("../x; rm -rf ~", True); assert not child_watches, "only app ids"
# problems: shown until fixed, or until a while after they last happened
sent.clear()
os.remove(os.path.join(tmp, "app-mid-2.scope", "cgroup.freeze")); os.mkdir(os.path.join(tmp, "app-mid-2.scope", "cgroup.freeze"))
upd4(BIGW[:1] + BIGW[2:] + [[801, True] + BIGW[1][2:]]); tell()
assert sent[-1]["problem"] == "error" and sent[-1]["problems"] == 1, sent
p = json.loads(d.SaveState().Overview())["problems"]
assert p == [{"level": "error", "text": "Couldn't unfreeze mid: Is a directory", "fix": "Run: savestate thaw-all"}], p
assert len(trouble_timers) == 1 and timer_secs["_expire_trouble"] == d.TROUBLE_FOR + 1
os.rmdir(os.path.join(tmp, "app-mid-2.scope", "cgroup.freeze")); mk("app-mid-2.scope")
upd4(BIGW); tell(); assert sent[-1]["problem"] == "" and not d.trouble, "it worked later: gone"
d.note_trouble("swap:x", "warning", "Couldn't move x to swap: No space left on device"); tell()
assert sent[-1]["problem"] == "warning"
clock[0] += d.TROUBLE_FOR + 2; trouble_timers.pop()(); tell()
assert sent[-1]["problem"] == "" and not d.trouble and not trouble_timers, "stale: gone, and nothing left to time"
_real_open(d.RULES_FILE, "w").write("huge keep-in-rm\n"); upd4(BIGW); tell()
assert sent[-1]["problem"] == "warning"
assert d.problems() == [{"level": "warning", "text": 'rules.txt line 1: "keep-in-rm" isn\'t a setting',
                         "fix": "Fix it with: savestate rules"}]
_time.sleep(0.02); _real_open(d.RULES_FILE, "w").write("huge keep-in-ram\n"); upd4(BIGW); tell()
assert sent[-1]["problem"] == "", "fixed: gone"
d.report.update(kwin_script="from before 1.3: run 'savestate start' (or log out and in)", watch_logout=False)
assert [p["text"] for p in d.problems()] == [
    "KWin is running an older copy of its part, so games going fullscreen aren't noticed",
    "Can't tell when you log out, so frozen apps might not get to save first"]
d.report.update(kwin_script="current", watch_logout=True)
# private desktops, as the KWin script reports them: in the details, and a warning while
# you've let screenshots and recordings see them
sent.clear()
upd4(BIGW, private={"desktops": [["d3", "Desktop 3"]], "shown": False}); tell()
o = json.loads(d.SaveState().Overview())
assert o["private"] == {"desktops": ["Desktop 3"], "shown": False} and o["problems"] == [], o["private"]
assert sent and sent[-1]["problem"] == ""
upd4(BIGW, private={"desktops": [["d3", "Desktop 3"]], "shown": True}); tell()
assert sent[-1]["problem"] == "warning"
assert d.problems() == [{"level": "warning", "text": "Private desktops (Desktop 3) show in screenshots and recordings right now",
                         "fix": "Hide them again: Meta+Shift+P, or savestate private hide", "action": "hide-private"}]
assert json.loads(d.doctor_report())["private"] == {"desktops": ["Desktop 3"], "shown": True}
upd4(BIGW, private={"desktops": [], "shown": True}); tell()
assert sent[-1]["problem"] == "", "none private: nothing to warn about"
upd4(BIGW, private="nonsense"); upd4(BIGW); tell()
assert d.privacy == {"desktops": [], "shown": False}, "a report without it (or a broken one): none"
# RAM runs low with no room in swap: that's shown too
d.swap_room = lambda: (0, 0); d.note_swap_room()
assert d.problems()[0]["text"] == "There's no swap, so frozen apps can't leave RAM"
d.swap_room = lambda: (8 * GiB, 100 << 20); d.note_swap_room()
assert d.problems()[0]["text"].startswith("Swap is almost full (0.1 GiB left)")
d.swap_room = lambda: (8 * GiB, 6 * GiB); d.note_swap_room(); assert d.problems() == []
for n in list(d.frozen): d.unfreeze(n)
tell(); d.service[0] = None; d.log = _log
print("panel widget OK")

# --- 1.6: apps in several pieces, and by their real names ----------------------------------
# Chromium and Electron ask systemd for a scope named after their main process and move only
# that process there: the rest (pages, GPU, network) stays in the unit the app was started in
logs = []; _log = d.log; d.log = lambda *a: logs.append(" ".join(map(str, a)))
for n in list(d.frozen): d.unfreeze(n)
d.apps.clear(); d.pending.clear(); d.kept.clear(); d.protected.clear(); d.grace.clear(); d.FREEZE_DELAY = 0
_real_open(d.EXCLUDE_FILE, "w").write(""); _real_open(d.RULES_FILE, "w").write("")
d.CRITICAL.discard(_real_open("/proc/self/comm").read().strip())      # (python isn't a piece of the desktop any more)
assert d.plain(r"app-visual\x2dstudio\x2dcode@ab.service") == "app-visual-studio-code@ab.service"
assert d.plain(r"app-caf\xc3\xa9-1.scope") == "app-café-1.scope" and d.escape("visual-studio-code") == r"visual\x2dstudio\x2dcode"
assert d.app_id(r"app-visual\x2dstudio\x2dcode@ab.service") == "visual-studio-code"
assert d.menu_id("app-com.anthropic.Claude-77.scope") == "com.anthropic.Claude"
def tree(code):
    """A process whose children do what `code` says; its own and their pids."""
    p = _sp.Popen([sys.executable, "-c", code], stdout=_sp.PIPE, stdin=_sp.PIPE, text=True)
    return p, [p.pid] + [int(x) for x in p.stdout.readline().split()]
SLEEP = "import subprocess,sys; k=[subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)','--ty'+'pe=zygote']) for _ in range(%d)]; print(*(c.pid for c in k), flush=True); sys.stdin.read(); [c.kill() for c in k]"
def unit(name, pids, **more):
    mk(name); _real_open(os.path.join(tmp, name, "cgroup.procs"), "w").write("".join(f"{p}\n" for p in pids))
    for p in pids: pidmap[p] = name
    for f, v in more.items(): _real_open(os.path.join(tmp, name, f.replace("_", ".", 1) if f.startswith("memory") else f), "w").write(str(v))
app, (main_, kid1, kid2) = tree(SLEEP % 2)
SCOPE, HOME_UNIT = f"app-org.chromium.Chromium-{main_}.scope", "app-vesktop@5e0c.service"
unit(SCOPE, [main_], memory_current=200 << 20); unit(HOME_UNIT, [kid1, kid2], memory_current=700 << 20)
def win(pid, vis, cls, title="t", desk="Desktop 2", kind="normal", ids=("id2",), wid=None, small=False, app_=""):
    return [pid, vis, desk, cls, title, kind, False, list(ids), wid or f"{{{pid}}}", small, app_]
def upd6(wins, cur="Desktop 1", **more):
    out = d.SaveState().Update(json.dumps(dict({"current": cur, "desktops": DESKS, "windows": wins, "script": 5}, **more)))
    return json.loads(out) if out else None
VES = win(main_, False, "vesktop", "Discord", app_="vesktop")
assert d.kin_of(SCOPE) == [HOME_UNIT], d.kin_of(SCOPE)
upd6([VES])
assert fz(SCOPE) == "1" and fz(HOME_UNIT) == "1", "the whole app freezes, not only its main process"
assert d.frozen[SCOPE]["kin"] == [HOME_UNIT] and f"freeze {SCOPE}  (with {HOME_UNIT})" in logs
# its memory counts, and moves to swap, as one app
d._desktop_entries.clear(); _real_open(f"{data}/applications/vesktop.desktop", "w").write("[Desktop Entry]\nName=Vesktop\nIcon=ves\n")
o = json.loads(d.SaveState().Overview())["apps"]
assert len(o) == 1 and o[0]["ram"] == 900 << 20 and o[0]["name"] == "Vesktop" and o[0]["id"] == "vesktop", o
assert "vesktop " in d.explain() and "org.chromium" not in d.explain()
amounts = []; _spawn = d.spawn_reclaim
d.spawn_reclaim = lambda work, go: amounts.append([(p.split("/")[-2], a >> 20) for p, a in work]) or _spawn(work, go)
d.SWAP_JOBS = 4; d.queue_swap(SCOPE); finish_children()
assert len(amounts) == 3 and sum(a for w in amounts for _n, a in w) == 900, amounts
assert {n for w in amounts for n, _a in w} == {SCOPE, HOME_UNIT}, "both of its groups"
assert d.frozen[SCOPE]["reclaimed"] and f"swap   {SCOPE}  900 MiB -> 900 MiB in RAM" in logs
d.spawn_reclaim = _spawn
# two apps move at once, and systemd puts the first one's helper in its group before the
# second's: that one starts, though the other is still waiting
asked = []; d.session_bus = types.SimpleNamespace(call_async=lambda *a, **k: asked.append(a))
for n in ("app-tiny-3.scope", "app-mid-2.scope"):
    d.set_frozen(n, True); d.frozen[n] = {"since": clock[0], "reclaimed": False, "reclaim_timer": 0, "kin": []}
    _real_open(os.path.join(tmp, n, "memory.reclaim"), "w").close(); d.swap_queue.append(n)
d.start_swaps(); assert len(asked) == 2 and len(child_watches) >= 2, "each app's helpers get a group"
assert asked[0][3] == "StartTransientUnit" and asked[0][5][2][0] == ("Slice", "savestate.slice") and \
    asked[0][5][2][1] == ("PIDs", sorted(d.swaps["app-tiny-3.scope"]["pids"])), asked[0]
_time.sleep(0.2); assert not _real_open(os.path.join(tmp, "app-tiny-3.scope", "memory.reclaim")).read(), "waiting for systemd"
asked[0][6]()
for _ in range(200):
    if _real_open(os.path.join(tmp, "app-tiny-3.scope", "memory.reclaim")).read(): break
    _time.sleep(0.01)
assert _real_open(os.path.join(tmp, "app-tiny-3.scope", "memory.reclaim")).read(), "it starts by itself"
assert not _real_open(os.path.join(tmp, "app-mid-2.scope", "memory.reclaim")).read(); asked[1][7]("no systemd"); finish_children()
assert _real_open(os.path.join(tmp, "app-mid-2.scope", "memory.reclaim")).read() and not d.gates, "an error: it runs where it is"
for n in ("app-tiny-3.scope", "app-mid-2.scope"): d.unfreeze(n)
# messages piling up for a process in its other unit: the whole app gets to read them
assert d.frozen_app(HOME_UNIT) == SCOPE and d.frozen_app("app-other-1.scope") is None and d.frozen_app(None) is None
d.drain(SCOPE, "a test"); assert fz(SCOPE) == "0" and fz(HOME_UNIT) == "0"
answer[0] = stats(drained=True); d.session_bus = types.SimpleNamespace(call_blocking=bus_call)
while refreeze_timers: refreeze_timers.pop()()
assert fz(SCOPE) == "1" and fz(HOME_UNIT) == "1" and d.frozen[SCOPE]["reclaimed"]
# ...and if that brought much of it back into RAM, it can move again
_real_open(os.path.join(tmp, SCOPE, "memory.current"), "w").write(str(10 << 20)); d.frozen[SCOPE]["left"] = 710 << 20
_real_open(os.path.join(tmp, HOME_UNIT, "memory.current"), "w").write(str(900 << 20))
d.drain(SCOPE, "a test"); mem_timers.clear(); d.memwatch["timer"] = 0
while refreeze_timers: refreeze_timers.pop()()
assert not d.frozen[SCOPE]["reclaimed"] and len(mem_timers) == 1
# something else thawed only its other unit: frozen again (looked at every 5 s)
_real_open(os.path.join(tmp, HOME_UNIT, "cgroup.freeze"), "w").write("0"); clock[0] += 6; upd6([VES])
assert fz(HOME_UNIT) == "1"
upd6([win(main_, True, "vesktop")]); assert fz(SCOPE) == "0" and fz(HOME_UNIT) == "0", "and thaws whole"
# the never-freeze list and rules go by all its names: the unit it was started in...
_real_open(d.EXCLUDE_FILE, "w").write("vesktop\n"); upd6([VES]); assert fz(SCOPE) == "0" and fz(HOME_UNIT) == "0"
assert 'on never-freeze list ("vesktop")' in d.explain()
_real_open(d.EXCLUDE_FILE, "w").write("discord\nspotify\n"); _real_open(d.RULES_FILE, "w").write("vesktop keep-in-ram\n")
upd6([VES]); assert fz(SCOPE) == "1" and d.app_rules(SCOPE) == {"keep-in-ram": True}
# launching it again wakes it: its menu entry is known by its other unit...
d.on_unit_new("app-vesktop@77aa.service"); assert fz(SCOPE) == "0" and fz(HOME_UNIT) == "0"
d.grace.clear(); d.reapply(); assert fz(SCOPE) == "1"
# ...and an Electron app started from a terminal, by the program it runs
twin = _sp.Popen([sys.executable, "-c", "import time; time.sleep(60)"]); other = _sp.Popen(["sleep", "60"])
d.on_unit_new(f"app-org.chromium.Chromium-{other.pid}.scope"); assert fz(SCOPE) == "1", "another program"
d.on_unit_new(f"app-org.chromium.Chromium-{twin.pid}.scope"); assert fz(SCOPE) == "0", "the same one"
assert any("you launched Vesktop again" in l for l in logs), logs[-3:]
twin.kill(); other.kill(); twin.wait(); other.wait()
upd6([])
assert SCOPE not in d.apps, "closed: forgotten"
# only what's the app's own: not a terminal or a launcher it was started from
term, (tmain, tkid) = tree(SLEEP % 1)
unit(f"app-org.chromium.Chromium-{tmain}.scope", [tmain]); unit("app-term@1.service", [tkid, os.getpid()])
assert d.kin_of(f"app-org.chromium.Chromium-{tmain}.scope") == [], "something else lives in that unit"
unit("app-term@1.service", [tkid])
assert d.kin_of(f"app-org.chromium.Chromium-{tmain}.scope") == ["app-term@1.service"]
assert d.kin_of(f"app-org.chromium.Chromium-{tmain}.scope", {"app-term@1.service"}) == [], "it has windows of its own"
helper = _sp.Popen(["sleep", "60"]); unit("app-helper@1.service", [helper.pid]); unit(f"app-org.chromium.Chromium-{os.getpid()}.scope", [os.getpid()])
assert d.kin_of(f"app-org.chromium.Chromium-{os.getpid()}.scope") == [], "a program it started isn't a piece of it"
helper.kill(); helper.wait(); del pidmap[os.getpid()]
assert d.kin_of("app-steam@autostart.service") == [] and d.kin_of(f"app-foo-{os.getpid()}.scope") == [], "not one of those apps"
term.stdin.close(); term.wait()
# a script the app was started with counts as its own (Arch's /usr/bin/vesktop is one)
script = os.path.join(tempfile.mkdtemp(), "vesktop"); _real_open(script, "w").write(f"#!/bin/bash\nsleep 60 &\necho $!\n{sys.executable} -c \"{SLEEP % 1}\"\nkill %1\n"); os.chmod(script, 0o755)
wrap = _sp.Popen([script], stdout=_sp.PIPE, stdin=_sp.PIPE, text=True)
beside, wkid = int(wrap.stdout.readline()), int(wrap.stdout.readline()); wmain = d.parent_of(wkid)
unit(f"app-org.chromium.Chromium-{wmain}.scope", [wmain]); unit("app-wrapped@1.service", [wrap.pid, wkid])
assert d.parent_of(wmain) == wrap.pid and d.kin_of(f"app-org.chromium.Chromium-{wmain}.scope") == ["app-wrapped@1.service"]
unit("app-wrapped@1.service", [wrap.pid, wkid, beside])
assert d.kin_of(f"app-org.chromium.Chromium-{wmain}.scope") == [], "the script started something else, too"
wrap.stdin.close(); wrap.wait(); wrap.stdout.close()
# ...but not a launcher that happens to have a browser inside (Steam)
steam = _sp.Popen([sys.executable, "-c", f"import subprocess,sys; subprocess.run([sys.executable, '-c', {SLEEP % 1!r}])"], stdout=_sp.PIPE, stdin=_sp.PIPE, text=True)
skid = int(steam.stdout.readline()); smain = d.parent_of(skid)
unit(f"app-org.chromium.Chromium-{smain}.scope", [smain]); unit("app-steam@1.service", [steam.pid, skid])
assert d.kin_of(f"app-org.chromium.Chromium-{smain}.scope") == [], "Steam isn't a piece of its browser"
steam.stdin.close(); steam.wait(); steam.stdout.close()
# ...and two apps started by one script (they share an Electron, too) aren't pieces of each other
two = _sp.Popen(["bash", "-c", f"{sys.executable} -c \"{SLEEP % 1}\" < /dev/fd/9 & {sys.executable} -c \"{SLEEP % 1}\" < /dev/fd/9 & wait"],
                stdout=_sp.PIPE, stdin=_sp.PIPE, text=True, preexec_fn=lambda: os.dup2(0, 9), pass_fds=(9,))
k1, k2 = int(two.stdout.readline()), int(two.stdout.readline()); m1, m2 = d.parent_of(k1), d.parent_of(k2)
for m in (m1, m2): unit(f"app-org.chromium.Chromium-{m}.scope", [m])
unit("app-both@1.service", [two.pid, k1, k2]); assert m1 != m2 and d.parent_of(m1) == d.parent_of(m2) == two.pid
assert [d.kin_of(f"app-org.chromium.Chromium-{m}.scope") for m in (m1, m2)] == [[], []], "the other one's pages would freeze with it"
two.stdin.close(); two.wait(); two.stdout.close()
# one that only has the name Electron apps share goes by its window class
unit(f"app-org.chromium.Chromium-{main_}.scope", [main_]); shutil.rmtree(os.path.join(tmp, HOME_UNIT)); unit(SCOPE, [main_, kid1, kid2])
_real_open(d.EXCLUDE_FILE, "w").write("vesk\n"); _real_open(d.RULES_FILE, "w").write("")
upd6([VES]); assert fz(SCOPE) == "0" and d.app_word(SCOPE) == "vesktop" and d.app_label(SCOPE) == "Vesktop"
# ...but apps with a name of their own don't: a word can still let a game freeze with "steam" on the list
mk("run-p77-i77.scope"); pidmap[901] = "run-p77-i77.scope"
_real_open(d.EXCLUDE_FILE, "w").write("steam\nobs\n"); mk("app-obsidian-5.scope"); mk("app-com.obsproject.Studio-6.scope")
pidmap.update({902: "app-obsidian-5.scope", 903: "app-com.obsproject.Studio-6.scope"})
upd6([win(901, False, "steam_app_730"), win(902, False, "obsidian"), win(903, False, "obs")])
assert fz("run-p77-i77.scope") == "1", "its class isn't its name"
assert fz("app-obsidian-5.scope") == "1", '"obs" on the list is OBS Studio, not Obsidian'
assert fz("app-com.obsproject.Studio-6.scope") == "0"
_real_open(d.EXCLUDE_FILE, "w").write("obsidian\n"); upd6([win(902, False, "obsidian")]); assert fz("app-obsidian-5.scope") == "0"
app.stdin.close(); app.wait(); app.stdout.close(); term.stdout.close()
_real_open(d.EXCLUDE_FILE, "w").write(""); upd6([])
print("apps in several pieces OK")

# --- 1.6: rules for apps on several desktops, and minimized ones --------------------------
_real_open(d.RULES_FILE, "w").write("claude all-desktops\nmail desktops=1,Desktop 9,4\ndolphin desktops=99\nmid freeze-minimized\n")
assert d.parse_rules("a desktops=\nb all-desktops=1\n") == [], "not settings"
assert d.parse_rules("a desktops=2,General freeze-minimized\n") == [("a", {"desktops": ["2", "general"], "freeze-minimized": True})]
_real_open(d.RULES_FILE, "w").write("claude all-desktops\nmail desktops=1,4\ndolphin desktops=99\nmid freeze-minimized\n")
news = upd6([], heard=0)
assert news == {"heard": d.script_news["heard"], "pins": [["claude", "all"], ["mail", ["id1", "id4"]]],
                "minimized": True, "prompts": True}, news
assert upd6([], heard=news["heard"]) is None, "told once"
assert upd6([], heard=0) == news, "and again to a script that was reloaded"
assert upd6([], heard=news["heard"], script=4) is None, "an older script: it wouldn't know what to do"
_time.sleep(0.02); _real_open(d.RULES_FILE, "w").write("mid freeze-minimized\n")
again = upd6([], heard=news["heard"]); assert again["pins"] == [] and again["heard"] > news["heard"], "rules changed"
MID = lambda **k: win(801, True, "mid", desk="All desktops", ids=(), **k)
upd6([MID()]); assert fz("app-mid-2.scope") == "0", "on every desktop: always in sight"
upd6([MID(small=True)]); assert fz("app-mid-2.scope") == "1", "minimized: it freezes, on this desktop too"
assert "all its windows are minimized (rules.txt)" in d.explain()
upd6([MID(small=True), win(801, True, "mid", wid="{2}")]); assert fz("app-mid-2.scope") == "0", "another window of it isn't"
_real_open(d.RULES_FILE, "w").write(""); upd6([MID(small=True)]); assert fz("app-mid-2.scope") == "0", "only with the rule"
# Meta+Shift+K: the script moves the windows, the service writes the rule down (one at a time)
os.environ["SAVESTATE_DATA_DIR"] = os.path.abspath("share"); told = []; d.osd = told.append; asks = []; _ask = d.ask_report; d.ask_report = lambda: asks.append(1)
d.keep_everywhere(801, "Mid", True); d.keep_everywhere(800, "huge", True)
assert len(child_watches) == 1, "one change to rules.txt at a time"; finish_children()
assert rule_lines() == ["mid all-desktops", "huge all-desktops"] and asks == [1], (rule_lines(), asks)
assert told == ["mid: on every desktop, also next time", "Huge App: on every desktop, also next time"], told
o = json.loads(d.SaveState().Overview())["shared"]
assert o == [{"scope": "app-mid-2.scope", "name": "mid", "icon": "mid", "desktop": "All desktops", "rule": True, "all": True, "fixed": False}], o
d.SaveState().Everywhere("app-mid-2.scope", False); finish_children(); assert rule_lines() == ["huge all-desktops"], rule_lines()
d.SaveState().Everywhere("app-nope.scope", True); assert not child_watches
_real_open(d.RULES_FILE, "w").write("hu all-desktops\n"); d.keep_everywhere(800, "huge", False); finish_children()
assert rule_lines() == [] and told[-1] == "Huge App: only on this desktop", "whatever word had put it there"
mk("app-floorp-desktop-2-9.scope"); pidmap[909] = "app-floorp-desktop-2-9.scope"; upd6([win(909, True, "floorp")])
d.keep_everywhere(909, "floorp", True); assert not child_watches and told[-1].endswith(": on every desktop"), "every copy has that name"
d.ask_report = _ask; os.environ.pop("SAVESTATE_DATA_DIR"); _real_open(d.RULES_FILE, "w").write("")
print("apps on several desktops OK")

# --- 1.6: a frozen app is woken when something's asked of it --------------------------------
upd6([win(802, False, "tiny")]); assert fz("app-tiny-3.scope") == "1"
delay_timers.clear(); d.recheck.update(id=0, due=0.0)
d.SaveState().NotResponding(802); assert fz("app-tiny-3.scope") == "0" and "woken a moment ago" in d.explain()
assert len(delay_timers) == 1 and timer_secs["_recheck"] == d.GRACE + 0.1
upd6([win(802, False, "tiny")]); assert fz("app-tiny-3.scope") == "0", "for a few seconds"
clock[0] += d.GRACE + 0.1; delay_timers.pop()(); assert fz("app-tiny-3.scope") == "1"
names_asked = []
def who(_n, _p, _i, method, _s="", args=(), **k):
    names_asked.append(args[0])
    if args[0] == "org.nobody": raise RuntimeError("no such name")
    return 802
d.session_bus = types.SimpleNamespace(call_blocking=who)
call_ = lambda i, m, dest=":1.7": types.SimpleNamespace(get_interface=lambda: i, get_member=lambda: m, get_args_list=lambda: [],
                                                         get_destination=lambda: dest)
d.on_monitor_message(None, call_("org.kde.StatusNotifierItem", "Activate", "org.nobody")); assert fz("app-tiny-3.scope") == "1"
assert d.on_monitor_message(None, call_("org.kde.StatusNotifierItem", "Activate")) == dbus.lowlevel.HANDLER_RESULT_HANDLED
assert fz("app-tiny-3.scope") == "0", "a click on its tray icon"
names_asked.clear(); d.on_monitor_message(None, call_("com.canonical.dbusmenu", "Event")); assert not names_asked, "nothing frozen: nothing to look up"
d.grace.clear(); upd6([])
print("woken when asked OK")

# --- 1.6: what you copied can be pasted: the app it's in stays awake ------------------------
d.FREEZE_DELAY = 0; clock[0] += 100
d.on_copy(); assert d.clip["scope"] is None
clock[0] += 3
upd6([win(802, False, "tiny"), win(801, False, "mid")], used=[[801, 1000], [802, 60000]])
assert fz("app-tiny-3.scope") == "0" and fz("app-mid-2.scope") == "1", "copied in the app used at that moment"
assert "you copied something in it: awake 4 min 57 s to paste it" in d.explain(), d.explain()
clock[0] += d.PASTE_FOR; d.reapply(); assert fz("app-tiny-3.scope") == "1", "not forever"
upd6([win(802, True, "tiny")]); d.on_copy(); upd6([win(802, False, "tiny")], used=[[802, 10]]); assert fz("app-tiny-3.scope") == "0"
d.on_copy(); clock[0] += 1; upd6([win(802, False, "tiny")], used=[[999, 1100]]); assert fz("app-tiny-3.scope") == "1", "copied elsewhere since"
d.on_copy(); upd6([win(802, False, "tiny")]); assert fz("app-tiny-3.scope") == "1", "a script that doesn't say: as before"
d.clip.update(at=-1e9, scope=None); upd6([])
print("copy and paste OK")

# --- 1.6: an app that plays through PipeWire itself leaves the sound card first -------------
tool = tempfile.mktemp(); calls = tempfile.mktemp()
_real_open(tool, "w").write(f"#!/bin/sh\necho $1 $(basename $2) >> {calls}\nmkdir -p $(dirname $2)\n[ $1 = park ] && : > $2 || rm -f $2\n"); os.chmod(tool, 0o755)
d.SOUND_TOOL = tool; said = lambda: _real_open(calls).read().split("\n")[:-1] if os.path.exists(calls) else []
player = _sp.Popen([sys.executable, "-c", "import ctypes,time; ctypes.CDLL(None).prctl(15, b'data-loop.0', 0, 0, 0); print('x', flush=True); time.sleep(60)"], stdout=_sp.PIPE)
player.stdout.readline()
assert not d.plays_itself("app-tiny-3.scope")
_real_open(os.path.join(tmp, "app-tiny-3.scope", "cgroup.threads"), "w").write(f"{player.pid}\n"); assert d.plays_itself("app-tiny-3.scope")
TINY = win(802, False, "tiny")
upd6([TINY]); assert fz("app-tiny-3.scope") == "0" and "app-tiny-3.scope" in d.pending, "not yet: its sound first"
upd6([TINY]); assert len(child_watches) == 1, "asked once"
finish_children(); assert fz("app-tiny-3.scope") == "1" and said() == ["park app-tiny-3.scope"], said()
upd6([win(802, True, "tiny")]); assert fz("app-tiny-3.scope") == "0", "thawed at once"
finish_children(); assert said()[1:] == ["back app-tiny-3.scope"] and not d.sound, "and its sound comes back"
# you're back before its sound is out of the way: never frozen, sound back
upd6([TINY]); upd6([win(802, True, "tiny")]); finish_children()
assert fz("app-tiny-3.scope") == "0" and said()[2:] == ["park app-tiny-3.scope", "back app-tiny-3.scope"] and not d.sound
# nothing of it on the sound card after all: frozen, nothing to bring back
_real_open(tool, "w").write(f"#!/bin/sh\necho $1 $(basename $2) >> {calls}\n"); upd6([TINY]); finish_children(); assert fz("app-tiny-3.scope") == "1"
n = len(said()); upd6([win(802, True, "tiny")]); finish_children(); assert len(said()) == n and not d.sound
# a service that ended in the middle: the next one (or savestate thaw-all) puts it back
os.makedirs(d.SOUND_DIR, exist_ok=True); _real_open(os.path.join(d.SOUND_DIR, "app-x-1.scope"), "w").close()
d.sound_back(); assert said()[n:] == ["back app-x-1.scope"]; shutil.rmtree(d.SOUND_DIR)
# it can't be taken off the sound card: frozen, it would hold up all other sound, so it runs on
_real_open(tool, "w").write(f"#!/bin/sh\necho $1 $(basename $2) >> {calls}\nexit 1\n"); n = len(said())
upd6([TINY]); finish_children(); upd6([TINY]); assert fz("app-tiny-3.scope") == "0" and not child_watches and len(said()) == n + 1, "asked once"
assert "frozen, it would hold up all other sound" in d.explain() and any("keeps running: it couldn't be taken off" in l for l in logs)
assert json.loads(d.SaveState().Overview())["apps"][0]["why"] == "Frozen, it would hold up all other sound"
upd6([win(802, True, "tiny")]); assert not d.sound and not child_watches, "nothing to put back"
upd6([TINY]); finish_children(); assert len(said()) == n + 2, "tried again the next time"
d.SOUND_TOOL = "/nonexistent/tool"; upd6([win(802, True, "tiny")]); upd6([TINY]); assert fz("app-tiny-3.scope") == "0", "nothing to do it with"
upd6([]); assert not d.sound; player.kill(); player.wait(); player.stdout.close(); os.remove(os.path.join(tmp, "app-tiny-3.scope", "cgroup.threads"))
print("sound out of the way OK")

# --- 1.6: sleep, and logging in after a session that broke off -------------------------------
saved_now = lambda: json.load(_real_open(d.LAYOUT_FILE))
class Fd:
    def __init__(self): self.r, self.w = os.pipe()
    def take(self): return self.w
    def open(self):
        try: os.fstat(self.w); return True
        except OSError: return False
locks = []
def ask_logind(*a, **k): locks.append(Fd()); a[6](locks[-1])
d.system_bus[0] = types.SimpleNamespace(call_async=ask_logind); d.take_sleep_lock(); d.take_sleep_lock()
assert len(locks) == 1 and locks[0].open() and d.sleep_lock[0] == locks[0].w, "logind waits for this file to close"
saver, ran = tempfile.mktemp(), tempfile.mktemp(); _real_open(saver, "w").write(f"#!/bin/sh\necho saved >> {ran}\n"); os.chmod(saver, 0o755)
d.PLASMA_SAVERS = ("/nonexistent", saver); d.session_bus = types.SimpleNamespace(call_blocking=no_bus)
upd6([win(800, False, "huge", app_="huge"), win(801, True, "mid")]); assert fz("app-huge-1.scope") == "1"
d.SWAP_WHEN = "frozen"; os.remove(os.path.join(tmp, "app-huge-1.scope", "memory.reclaim")); os.mkfifo(os.path.join(tmp, "app-huge-1.scope", "memory.reclaim"))
d.queue_swap("app-huge-1.scope"); assert "app-huge-1.scope" in d.swaps
d.on_prepare_sleep(True)
assert saved_now()["asleep"] == wall[0] and locks[0].open(), "saved at once; Plasma's list next"
assert timer_secs["_let_go_late"] == d.SLEEP_SAVE_MAX
finish_children(); assert not locks[0].open() and _real_open(ran).read() == "saved\n", "done: it may sleep now"
assert not d.swaps and not d.frozen["app-huge-1.scope"]["reclaimed"] and not any("stopped by signal" in l for l in logs)
os.remove(os.path.join(tmp, "app-huge-1.scope", "memory.reclaim")); mk("app-huge-1.scope"); d.set_frozen("app-huge-1.scope", True)
d.on_prepare_sleep(False); assert saved_now()["asleep"] is None and len(locks) == 2 and locks[1].open(), "awake: ready for the next time"
finish_children(); assert d.frozen["app-huge-1.scope"]["reclaimed"], "the move to swap it broke off goes on"
_real_open(plasma_rc, "w").write("[General]\nloginMode=restoreSavedSession\n"); d.on_prepare_sleep(True)
assert not locks[1].open() and _real_open(ran).read() == "saved\n", "a session you saved by hand stays as it is"
d.on_prepare_sleep(False); _real_open(plasma_rc, "w").write(saved_rc)
d.on_prepare_shutdown(True); assert not d.frozen and saved_now()["session_end"] and not locks[2].open(), "shutdown: thawed, saved, go"
d.on_prepare_shutdown(False); assert d.session_end[0] is None and d.ending["until"] == 0.0 and locks[3].open(), "called off"
# a logout that was called off, and nobody told us: it doesn't count as the end for ever
d.session_ending(True, "ending"); clock[0] += d.ENDING_HOLD + 1; upd6([win(800, False, "huge", app_="huge")]); assert d.session_end[0] is None
# the computer never woke up: the next login knows, and offers what Plasma didn't reopen
def session(asleep=None, end=None):
    wins = [{"cls": c, "title": c, "desktops": ["id2"], "all": False, "floorp": f, "removed_at": None, "order": i, "app": a}
            for i, (c, a, f) in enumerate([("huge", "huge", None), ("vesktop", "vesktop", None), ("floorp", "floorp", 2),
                                           ("org.kde.kcm", "kcm_hidden", None), ("noentry", "noentry", None), ("mail", "mail", None)])]
    return {"session_end": end, "asleep": asleep, "saved_at": 5, "desktops": DESKS, "windows": wins}
_real_open(f"{data}/applications/kcm_hidden.desktop", "w").write("[Desktop Entry]\nName=Hidden\nNoDisplay=true\n")
_real_open(f"{data}/applications/mail.desktop", "w").write("[Desktop Entry]\nName=Mail\n"); d._desktop_entries.clear()
d.SWAP_WHEN = "low-ram"; offers = []; d.notify = lambda *a, **k: offers.append((a, k)) or 41
sigs = []; d.session_bus = types.SimpleNamespace(call_blocking=no_bus, add_signal_receiver=lambda f, **k: sigs.append(f) or types.SimpleNamespace(remove=lambda: sigs.remove(f)))
d.tracked.clear(); timers.clear(); relogin(3, session(asleep=4)); assert d.restore["lost"] == "sleep" and len(timers) == 1 and timer_secs["offer_reopen"] == d.OFFER_AFTER - 3
relogin(3, session(end=5)); assert d.restore["lost"] == "" and len(timers) == 1, "a normal logout: nothing to offer"
relogin(3, session()); assert d.restore["lost"] == "crash"
upd6([win(800, True, "huge", app_="huge")])
assert list(d.missing_apps()) == ["mail"], "Vesktop's unit is there: it's on its way"
shutil.rmtree(os.path.join(tmp, "app-vesktop-3.scope"))
assert d.missing_apps() == {"vesktop": ("Vesktop", f"{data}/applications/vesktop.desktop"), "mail": ("Mail", f"{data}/applications/mail.desktop")}, d.missing_apps()
_real_open(plasma_rc, "w").write("[General]\nexcludeApps=floorp,mail\n"); assert list(d.missing_apps()) == ["vesktop"], "left out in Plasma's settings"
timers.pop()(); assert len(offers) == 1 and offers[0][0] == ("Your last session broke off: not everything is open again", "Vesktop"), offers
assert "savestate reopen" in d.layout_text() and len(sigs) == 2
started = []; _sd = d.spawn_detached; d.spawn_detached = lambda argv, env, on_exit=None: started.append(argv); d.ask_report = lambda: None
d.on_notification(7, "reopen"); assert not started, "another notification"
d.on_notification(41, "reopen"); assert len(started) == 1 and not sigs and not d.offer["id"]
assert started[0][:6] == ["systemd-run", "--user", "--scope", "--collect", "--quiet", "--slice=app.slice"] and started[0][-3:] == ["gio", "launch", f"{data}/applications/vesktop.desktop"]
assert d.app_id(started[0][6].removeprefix("--unit=")) == "vesktop", started
pidmap[910] = "app-vesktop-1a.scope"; mk("app-vesktop-1a.scope")
assert d.place(910, "vesktop", "Discord", "{ves}", False) == "id2", "and it goes back where it was"
assert d.missing_apps() == {} and list(d.SaveState().Reopen()) == [], "nothing left to open"
d.spawn_detached = _sd; d.ask_report = _ask; _real_open(plasma_rc, "w").write(saved_rc)
print("sleep and broken-off sessions OK")

# --- 1.6: logging in -------------------------------------------------------------------------
# apps the login opens get a while to open all their windows before they freeze
for n in list(d.frozen): d.unfreeze(n)
d.apps.clear(); d.pending.clear(); delay_timers.clear(); d.recheck.update(id=0, due=0.0); d.FREEZE_DELAY = 2.0
d.restore.update(settle=clock[0] + 60); upd6([win(800, False, "huge")]); clock[0] += 5; d.reapply()
assert fz("app-huge-1.scope") == "0" and "opened at login, freezes in 15 s" in d.explain(), d.explain()
clock[0] += 15.1; d.reapply(); assert fz("app-huge-1.scope") == "1"
d.restore.update(settle=0.0); upd6([win(801, False, "mid")]); clock[0] += 2.1; d.reapply(); assert fz("app-mid-2.scope") == "1", "later: the usual 2 s"
d.FREEZE_DELAY = 0
# a slow app's first window still goes back after the usual time; what you open yourself doesn't move
early = _sp.Popen(["sleep", "60"]); relogin(3, session(end=5)); d.restore["login"] = d.started_at(early.pid) - 5
pidmap[early.pid] = "app-mail-1.scope"; clock[0] += d.RESTORE_WINDOW + 30
assert d.place(early.pid, "mail", "mail", "{m}", False) == "id2"
d.last_windows = [d.normalize([win(early.pid, True, "huge", wid="{x}")])[1][0]]
assert d.place(early.pid, "huge", "huge", "{y}", False) == "", "a second window: you opened that"
d.restore["login"] -= 1000; d.last_windows = []; assert d.place(early.pid, "vesktop", "x", "{z}", False) == "", "started later"
clock[0] += d.RESTORE_LATE; assert d.place(early.pid, "vesktop", "x", "{z}", False) == "done"
early.kill(); early.wait()
# windows go back to every desktop they were on (with a KWin script that can do that)
several = {"desktops": ["id2", "id4"], "all": False}; d.report["script_level"] = 5
assert d.target_for(several) == "id2,id4" and d.desktop_name("id2,id4") == "Desktop 2, Desktop 4"
d.report["script_level"] = 4; assert d.target_for(several) == "id2"; d.report["script_level"] = 5
# a Floorp copy's window you had moved, or put on every desktop, goes back there; others to their own
moved_ = session(end=5); moved_["windows"] = [dict(moved_["windows"][2], desktops=["id3"], title="A — Floorp"),
                                             dict(moved_["windows"][2], all=True, title="B — Floorp"), dict(moved_["windows"][2], desktops=["gone"], title="C — Floorp")]
relogin(3, moved_); pidmap[911] = "app-floorp-desktop-2-77.scope"
assert d.place(911, "floorp", "Floorp", "{1}", False) == "id2" and d.place(911, "floorp", "A — Floorp", "{1}", True) == "id3"
assert d.place(911, "floorp", "B — Floorp", "{2}", False) == "all" and d.place(911, "floorp", "C — Floorp", "{3}", False) == "id2"
assert d.place(911, "floorp", "New", "{4}", False) == "done"
# Meta+K outlives a restart of the service
upd6([win(801, False, "mid")]); d.keep_running("app-mid-2.scope", True); d.kept.clear(); d.load_kept(); assert d.kept == {"app-mid-2.scope"}
d.keep_running("app-mid-2.scope", False); d.kept.clear(); d.load_kept(); assert not d.kept
upd6([]); d.log = _log
assert not [l for l in logs if "[error]" in l], [l for l in logs if "[error]" in l]
print("logging in OK")

# --- turned off ('savestate off'): it doesn't start, and says why ---
os.makedirs(d.CONF_DIR, exist_ok=True)
open(d.OFF_FILE, "w").close()
said = []; d.log = lambda *a: said.append(" ".join(map(str, a)))
try:
    d.main(); raise AssertionError("it started while turned off")
except SystemExit as e:
    assert e.code == 0, "a clean exit: systemd mustn't restart it"
assert said == ["turned off ('savestate off'): not starting. Turn it back on with: savestate on"], said
assert not d.frozen, "nothing touched"
os.remove(d.OFF_FILE); d.log = _log
print("turned off OK")
print("daemon tests OK")
