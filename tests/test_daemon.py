import os, sys, types, tempfile, json, shutil
dbus = types.ModuleType("dbus"); dbus.service = types.ModuleType("dbus.service")
class Obj:
    def __init__(self,*a,**k): pass
dbus.service.Object = Obj
dbus.service.method = lambda *a, **k: (lambda f: f)
dbus.mainloop = types.ModuleType("dbus.mainloop"); glibmod = types.ModuleType("dbus.mainloop.glib")
glibmod.DBusGMainLoop = lambda **k: None
timers = []
gi = types.ModuleType("gi"); repo = types.ModuleType("gi.repository")
delay_timers = []
repo.GLib = types.SimpleNamespace(timeout_add_seconds=lambda s, f: timers.append(f), timeout_add=lambda ms, f: delay_timers.append(f), SOURCE_REMOVE=False)
for n,m in {"dbus":dbus,"dbus.service":dbus.service,"dbus.mainloop":dbus.mainloop,"dbus.mainloop.glib":glibmod,"gi":gi,"gi.repository":repo}.items():
    sys.modules[n]=m
tmp = tempfile.mkdtemp(); os.environ["SAVESTATE_APP_SLICE"] = tmp; os.environ["HOME"] = tempfile.mkdtemp()
d = types.ModuleType("d"); exec(compile(open("lib/desktop-savestate-daemon").read(), "daemon", "exec"), d.__dict__)
UID = os.getuid()
d.FREEZE_DELAY = 0   # most tests: freeze immediately; the delay is tested at the end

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
assert len(timers)==1
# unrelated launches don't wake anything
d.on_unit_new("app-org.kde.kwrite@abc.service"); d.on_unit_new("run-p1-i1.scope"); d.on_unit_new("plasma-foo.service")
assert len(timers)==1
# Floorp opens the new window on Desktop 3 -> it stays awake after grace ends
upd("Desktop 3", [[101, False, "Desktop 1", "floorp", "GitHub"], [101, False, "Desktop 2", "floorp", "YouTube"],
                  [101, True, "Desktop 3", "floorp", "New Tab"], [102, True, "Desktop 3", "code", "main.py"], [104, False, "Desktop 4", "game", "Game"]])
d.grace.clear(); timers.pop()()
assert fz("app-floorp-1.scope")=="0"
# If instead no window appeared (e.g. link opened elsewhere), grace end re-freezes it
upd("Desktop 3", [[101, False, "Desktop 1", "floorp", "GitHub"], [102, True, "Desktop 3", "code", "main.py"]])
assert fz("app-floorp-1.scope")=="1"
d.on_unit_new("app-floorp-51.scope"); assert fz("app-floorp-1.scope")=="0"
d.grace.clear(); timers.pop()(); assert fz("app-floorp-1.scope")=="1", "re-frozen after grace"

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
upd("Desktop 1", [[101, False, "Desktop 2", "floorp", "y"]]); d.reclaim("app-floorp-1.scope"); assert d.frozen["app-floorp-1.scope"]["reclaimed"]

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
d.time = types.SimpleNamespace(monotonic=lambda: clock[0], sleep=lambda s: None)
d.FREEZE_DELAY = 2.0; d.recheck_armed = False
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
d.frozen.clear(); d.pending.clear(); delay_timers.clear(); d.recheck_armed = False
upd("Desktop 2", W_hidden); clock[0] += 0.5
upd("Desktop 1", [[101, True, "Desktop 1", "floorp", "x", "normal", False]])
clock[0] += 3; delay_timers.pop()()
assert fz("app-floorp-1.scope") == "0" and not d.pending, "flicking back cancels the freeze"
# thaw is instant
d.set_frozen("app-floorp-1.scope", True); d.frozen["app-floorp-1.scope"] = {"since": clock[0], "reclaimed": False}
upd("Desktop 1", [[101, True, "Desktop 1", "floorp", "x", "normal", False]])
assert fz("app-floorp-1.scope") == "0"
print("daemon tests OK")
