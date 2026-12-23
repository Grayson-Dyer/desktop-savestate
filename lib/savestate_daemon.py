"""
The Desktop Save States service (started by desktop-savestate-daemon)

Freezes apps whose windows are all on virtual desktops you are not looking at,
thaws them the moment you switch back, and when RAM runs low pushes frozen apps'
memory into (compressed) swap, biggest first, before anything has to wait for memory.

The KWin script "desktop-savestate" reports every app window and whether it is
visible on the current desktop. We freeze per systemd scope (the app-*.scope /
app-*.service / run-*.scope groups under app.slice) with the cgroup v2 freezer:
frozen processes use no CPU and resume exactly where they were.

Safety: an app is never frozen while any of its windows (menus, popups, panels)
is on screen, and never if its group contains a piece of the desktop itself
(plasmashell, KWin, Xwayland, portals, PipeWire...), e.g. when plasmashell was
restarted from a terminal and ended up living inside that terminal's group.

If you launch an app again while its running copy is frozen on another desktop
(Floorp, VS Code, System Settings... hand new windows to the running copy), we
wake that copy for a few seconds so the new window can open where you are.

Desktop memory: we remember which desktop every window is on (layout.json). After
you log in, Plasma reopens your apps on one desktop; for a minute and a half we tell
the KWin script where each reopened window belongs, reopen every desktop's Floorp that
was open, and the usual freezing then pauses whatever isn't on your desktop.
When KDE starts saving or closing the session, or the machine shuts down, we
unfreeze everything so apps can save and close normally.
"""
import errno
import fcntl
import json
import os
import re
import resource
import signal
import socket
import struct
import sys
import threading
import time
import warnings

import dbus
import dbus.lowlevel
import dbus.service
from dbus.mainloop.glib import DBusGMainLoop
from gi.repository import GLib

UID = os.getuid()
APP_SLICE = os.environ.get(
    "SAVESTATE_APP_SLICE",
    f"/sys/fs/cgroup/user.slice/user-{UID}.slice/user@{UID}.service/app.slice",
)
CONF_DIR = os.path.expanduser("~/.config/desktop-savestate")
DATA_DIR = os.environ.get("SAVESTATE_DATA_DIR", "/usr/share/desktop-savestate")
EXCLUDE_FILE = os.path.join(CONF_DIR, "never-freeze.txt")
PAUSE_FILE = os.path.join(CONF_DIR, "paused")
RULES_FILE = os.path.join(CONF_DIR, "rules.txt")
OFF_FILE = os.path.join(CONF_DIR, "off")         # 'savestate off'

# When frozen apps' memory moves to (compressed) swap. SAVESTATE_SWAP_WHEN:
#   low-ram  (default) only when free RAM drops below SAVESTATE_KEEP_FREE percent of it:
#            biggest apps first, early enough that what you're running (a game loading
#            a level) never waits for memory. While there's room, coming back to an
#            app is instant.
#   frozen   once an app has been frozen SAVESTATE_RECLAIM_AFTER seconds, needed or not
#            (how it worked before 1.3)
#   never
RECLAIM_AFTER = int(os.environ.get("SAVESTATE_RECLAIM_AFTER", "120"))


def _swap_when():
    when = os.environ.get("SAVESTATE_SWAP_WHEN", "").strip().lower()
    if when in ("low-ram", "frozen", "never"):
        return when
    # Not set (settings from before 1.3): RECLAIM_AFTER=0 meant never, and a delay other
    # than the old default was someone's choice. The default itself gets the new way.
    if RECLAIM_AFTER <= 0:
        return "never"
    return "low-ram" if RECLAIM_AFTER == 120 else "frozen"


def _percent(var, default):
    try:
        return min(90.0, max(0.0, float(os.environ.get(var, default).strip().rstrip("%"))))
    except ValueError:
        return float(default)


SWAP_WHEN = _swap_when()
# Percent of RAM kept free (low-ram): below it, frozen apps move to swap. While a
# fullscreen window is on screen (most likely a game) it can be more, set apart
# (SAVESTATE_GAME_KEEP_FREE); by default it's the same line, since 1.5: moving gigabytes
# to swap in the middle of a game costs the game memory bandwidth and CPU cache while
# there's plenty of room.
KEEP_FREE = _percent("SAVESTATE_KEEP_FREE", "25")
GAME_KEEP_FREE = max(KEEP_FREE, _percent("SAVESTATE_GAME_KEEP_FREE", str(KEEP_FREE)))
SWAP_MIN_FROZEN = 10   # s frozen before low RAM moves an app (you may just be passing by)
# Swap-outs at once, each a child process at idle CPU priority. An app alone in line
# gets them all, sharing its work: compressing gigabytes takes seconds per CPU core.
SWAP_JOBS = min(4, max(1, (os.cpu_count() or 4) // 4))
# How fast a game can fill RAM while loading (bytes/s). Sets how often free RAM is
# looked at while frozen apps could move: every 1 to 10 s, sooner the closer it is.
FILL_RATE = 2 << 30
SWAP_SLICE = "savestate.slice"     # the group they run in (systemd/savestate.slice)
MEMINFO = os.environ.get("SAVESTATE_MEMINFO", "/proc/meminfo")
MEM_TOTAL = 0          # bytes of RAM (read at startup)
GRACE = 8          # seconds an app stays awake when something's asked of it (see wake())
# Wait this long after an app's last window leaves your desktop before freezing it,
# so it can finish closing menus/popups/fullscreen transitions (thawing is instant).
FREEZE_DELAY = float(os.environ.get("SAVESTATE_FREEZE_DELAY", "2"))
# How often (seconds) a report from KWin checks that a frozen app is still frozen, in
# case something else thawed it. Only a read: writing cgroup.freeze takes the kernel's
# cgroup-wide lock even when nothing changes, and reports can come many times a second.
REASSERT_EVERY = 5
# What you copied stays with the app you copied it in until you paste it (that's how the
# clipboard works), so that app stays awake this many seconds after the copy, or until you
# copy something else. 0 = freeze it anyway (pasting then waits until you go back to it).
PASTE_FOR = float(os.environ.get("SAVESTATE_PASTE_FOR") or "300")
# A frozen app can't read its D-Bus messages, so they queue up in the message bus.
# All of your programs share one allowance there (about 264 MiB with dbus-broker's
# usual settings), and once it's used up dbus-broker disconnects programs that are
# still working, KWin included, which ends the session. So while anything is frozen
# we look at the bus's queues and let an app with messages piling up run for a
# moment to read them.
BUS_CHECK_EVERY = float(os.environ.get("SAVESTATE_BUS_CHECK_EVERY", "15"))  # seconds
BUS_DRAIN_ABOVE = 1 << 20   # bytes waiting for one app before it gets to read them
BUS_DRAIN_FDS = 0           # files waiting for one app (the bus holds them open, see below)
BUS_DRAIN_FOR = 1000        # ms the app runs to read them, again while more keep coming,
BUS_DRAIN_MAX = 10          # but at most this many seconds in a row
BUS_BREATHE_EVERY = 120     # if the bus can't show its queues: every frozen app reads this often
# dbus-broker (up to at least version 37) ends the whole session when the session bus
# runs out of open files (its issue #435, CVE-2026-16730). It keeps the 1024 that systemd
# gives user services and uses two per connected program, so about 500 connections are
# enough. 16384 (what its own system bus gets) wasn't enough either: a session ran out with
# the watch below never seeing a crowd. So it gets all the room the system allows (up to
# its hard limit): open files cost nothing until they're used.
BUS_OPEN_FILES = 1 << 19
# ...and how many it holds open is looked at once a minute, frozen apps or not (reading
# /proc, no D-Bus call). A desktop keeps a few hundred; from BUS_FILES_LOOK on (and every
# BUS_FILES_LOOK more) the service finds out who holds them (connections, files waiting
# to be read, or the bus itself) and says so in the log, the widget and `savestate doctor`;
# from BUS_FILES_ALERT on it also sends a notification (at most once an hour).
BUS_FILES_EVERY = float(os.environ.get("SAVESTATE_BUS_FILES_EVERY", "60"))   # seconds
BUS_FILES_LOOK = 1000
BUS_FILES_ALERT = 8192
# Connections on the session bus far beyond what a desktop needs (Plasma uses about 50-100):
# the service notes the most it sees and who holds them, in the log and `savestate doctor`.
# A program leaking connections is what used up those open files.
BUS_CROWDED = 300
VERSION = "1.6.0"
BUS_NAME = "local.savestate"
OBJ_PATH = "/local/savestate"
CLI = os.environ.get("SAVESTATE_CLI", "/usr/bin/savestate")
# The panel widget is told what its icon shows (paused, frozen, problems) when that
# changes, this long after the first change: a desktop switch thaws and freezes several
# apps in a row, and that's one message. Nothing is asked of the service in between.
WIDGET_DELAY = 150     # ms
TROUBLE_FOR = 600      # s a problem stays on show after it last happened

# Desktop memory (put windows back on their desktop after a restart)
LAYOUT_FILE = os.path.join(CONF_DIR, "layout.json")
RESTORE = os.environ.get("SAVESTATE_RESTORE_LAYOUT", "1").strip() not in ("0", "no", "false")
RESTORE_WINDOW = 90    # seconds after login (KWin starting) to put reopened windows back
CLOSED_KEEP = 90       # windows closed this close to the end of a session still count
# The Floorp profiles open at logout are reopened as soon as Plasma launches Floorp
# after login, or right away if it isn't going to; this long at most if it's late.
FLOORP_RELAUNCH_AFTER = 30
# Apps opened by the login get this long from their first window before they freeze: one
# with windows on several desktops would otherwise stop halfway through opening them
LOGIN_SETTLE = 20
RESTORE_LATE = 600     # a slow app started by the login may show its window this late
OFFER_AFTER = 30       # s after a login that follows a crash: which apps aren't back?
ENDING_HOLD = 300      # stop freezing for this long once KDE starts saving/closing the session
RUN_DIR = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{UID}"
RESTORED_MARK = os.path.join(RUN_DIR, "desktop-savestate.restored")
FLOORP_LAUNCHER = os.environ.get("SAVESTATE_FLOORP_LAUNCHER", "/usr/bin/savestate-floorp")
FLOORP_CONF = os.path.join(CONF_DIR, "floorp.conf")
FLOORP_SCOPE_RE = re.compile(r"^app-floorp-desktop-(\d+)-")
FLOORP_CLASSES = ("floorp", "one.ablaze.floorp")
KEPT_FILE = os.path.join(RUN_DIR, "desktop-savestate.kept")     # Meta+K, for a service restart
# Taking a frozen app's sound off the sound card, and back (see want_sound())
SOUND_TOOL = os.environ.get("SAVESTATE_SOUND", "/usr/lib/desktop-savestate/savestate-sound")
SOUND_DIR = os.path.join(RUN_DIR, "desktop-savestate-sound")
PROMPTS_EVERYWHERE = os.environ.get("SAVESTATE_PROMPTS_EVERYWHERE", "1").strip() not in ("0", "no", "false")
# What Plasma itself runs at logout to note which apps are open, for the next login
PLASMA_SAVERS = ("/usr/lib/plasma-fallback-session-save", "/usr/libexec/plasma-fallback-session-save",
                 "/usr/lib/libexec/plasma-fallback-session-save")
SLEEP_SAVE_MAX = 3     # seconds that may take before the computer goes to sleep
# The apps Plasma's Wayland session restore relaunches at login (one appId= per app)
PLASMA_RESTORE_LIST = os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"),
                                   "plasmasessionrestorestaterc")

# app-<id>-<random>.scope | app-<id>@<random>.service | app-flatpak-<id>-<pid>.scope
APPID_RE = re.compile(
    r"^app-(?:flatpak-)?(.+?)(?:-[0-9A-Za-z]+\.scope|@[0-9A-Za-z]*\.service|\.scope|\.service)$")
# A scope named after a process in it: how Chromium and Electron apps put themselves in one
SELF_SCOPED_RE = re.compile(r"^app-(.+)-(\d+)\.scope$")
NAMELESS = "org.chromium.chromium"    # ...and what many Electron apps call themselves there

# Desktop components that must never be frozen (as /proc/<pid>/comm, max 15 chars).
CRITICAL = {c[:15] for c in (
    "plasmashell", "kwin_wayland", "kwin_wayland_wrapper", "kwin_x11", "Xwayland",
    "krunner", "kded6", "kded5", "ksmserver", "kglobalacceld", "kglobalaccel5",
    "kactivitymanagerd", "xdg-desktop-portal", "xdg-desktop-portal-kde",
    "xdg-desktop-portal-gtk", "pipewire", "pipewire-pulse", "wireplumber",
    "polkit-kde-authentication-agent-1", "plasma_session", "startplasma-wayland",
    "ksecretd", "kwalletd6", "kwalletd5", "dbus-daemon", "dbus-broker",
    "dbus-broker-launch", "org_kde_powerdevil", "kscreen_backend_launcher",
    "xembedsniproxy", "gmenudbusmenuproxy", "kaccess", "ksplashqml", "systemd",
    "plasma-xdg-desktop-portal", "kwin_killer_helper", "kded", "ibus-daemon", "fcitx5",
)}

# scope name -> {"since": monotonic seconds, "reclaimed": bool, "checked": when a report
# last checked it's still frozen, "reclaim_timer": GLib id of its move to swap, or 0,
# "kin": the app's other units, frozen with it (see kin_of())}
frozen = {}
# Every app with windows, by scope name: {"settle": until when it's still opening its
# windows after a login, "classes": its window classes, "file": its menu entry as KWin has
# it, "kin": its other units (see kin_of()), "text": its names (see app_text())}
apps = {}
pending = {}       # scope name -> when it became fully hidden (waiting FREEZE_DELAY)
recheck = {"id": 0, "due": 0.0}   # the timer that freezes apps once their wait is over
grace = {}         # scope name -> monotonic time its wake-up grace ends
kept = set()       # scopes you told to keep running with Meta+K (until they close)
session_bus = None
# last report from KWin: (pid, on_current, desktops, class, caption, main, kind,
# fullscreen, desktop_ids, window_id, minimized, app)
last_windows = []
last_scopes = {}   # pid -> scope name, from that report
last_current = ""
protected = set()  # app groups found to contain a piece of the desktop: never frozen
lock = threading.RLock()
# Moving frozen apps' memory to swap (see start_swaps): app -> {"pids", "since", "before",
# "err"} while its child processes run, apps waiting for a free slot, child pid -> app
swaps = {}
swap_queue = []
swap_pids = {}
# Free-RAM watch (low-ram): its timer and when it's due, whether a fullscreen window is
# on screen, and whether RAM is low now (from below the line until 5% of RAM above it)
memwatch = {"timer": 0, "due": 0.0, "game": False, "low": False}

desktops_now = []  # [[id, name], ...] in KWin's order
tracked = {}       # window id -> {cls, title, desktops, all, floorp, removed_at, order}
order_counter = [0]
save_timer = {"id": 0, "due": 0.0}   # the pending write of layout.json, if any
SAVE_SOON = 5      # seconds: windows opened, closed or moved
SAVE_LATER = 60    # seconds: only titles changed (browsers retitle constantly)
session_end = [None]   # wall-clock time KDE started closing the session
ending = {"until": 0.0}
restore = {"until": 0.0, "pool": [], "saved_desktops": [], "floorp": [],
           "claimed": set(), "assigned": {}, "placed": set(),
           "late": 0.0,        # until when a slow app's window is still put back
           "login": None,      # when this login started, in seconds since boot
           "settle": 0.0,      # until when apps that show up count as opened by the login
           "lost": ""}         # the last session's bad end: "crash", "sleep" or ""
# Which login we're in, told apart by the KWin process (pid + start time). "recheck"
# is set whenever org.kde.KWin changes hands (a new KWin = you logged in again).
kwin = {"key": None, "recheck": True}
floorp_timer = {"id": 0}   # pending reopening of the remembered Floorp profiles
# Message bus watch (see BUS_*): its timer, whether the bus shows its queues (None =
# not looked yet), when every frozen app last got to read, and how often apps did.
bus_watch = {"timer": 0, "stats": None, "last_breath": 0.0, "drains": 0}
# The most connections seen on the bus (from BUS_CROWDED on), when, and who held the most
bus_peak = {"n": 0, "at": 0.0, "top": [], "logged": 0}
# The session bus's open files (see BUS_FILES_*): its broker's pid, the most reported, when,
# what was behind them, and when you were last notified
bus_files = {"pid": None, "high": 0, "at": 0.0, "text": "", "alerted": -1e9}
draining = {}      # scope name -> {"timer", "since"} while it's awake to read its messages
drain_logged = {}  # scope name -> monotonic time of its last "drain" line in the log
last_report = [0.0]    # wall-clock time of KWin's last report
# For `savestate doctor`
report = {"kwin_script": "not heard from yet", "restore": "waiting for KWin", "script_level": 0,
          "watch_launches": None, "watch_logout": False, "watch_shutdown": False, "watch_sleep": False}
# What the KWin script should know: which apps go on every desktop (rules.txt)... with a
# number it repeats in its reports, so it's told again only when something changed
script_news = {"heard": int(time.time()), "told": None}
# Apps whose sound is taken off the sound card, or on its way: scope name -> {"on": is it on
# the sound card, "want": should it be, "busy": a helper is at it, "stuck": it couldn't}
sound = {}
# The clipboard: when you last copied something (monotonic), the app it's in (None: not known
# yet, "?": none of ours), and the connection that tells us (see ClipboardWatch)
clip = {"at": -1e9, "scope": None, "watch": None}
# Going to sleep: logind waits for this file to close, the time it started, the helper
sleep_lock = [None]
asleep = {"since": None, "timer": 0}
offer = {"id": 0, "match": []}        # the "reopen them?" notification, if it's up
stopping = [False]
# The panel widget (see changed()): the pending message, the last one sent, a count of
# changes its icon doesn't show (so the message differs), and the pause it last saw
widget = {"timer": 0, "sent": None, "rev": 0, "paused": None}
service = [None]   # our object on the bus, which sends the widget's message
# What went wrong lately, for the widget: key -> (level, text, fix, monotonic time).
# Each stays until it's fixed or TROUBLE_FOR seconds after it last happened.
trouble = {}
trouble_timer = {"id": 0}
# Private desktops, as the KWin script last reported them (it does the hiding itself)
privacy = {"desktops": [], "shown": False}


def log(*args):
    print(*args, flush=True)


def notify(summary, body, icon="media-playback-pause", timeout=3000, actions=()):
    """Small desktop notification (the Meta+K toggle; a message bus filling up). With
    actions (key, label, ...), returns its id, to hear about clicks."""
    try:
        obj = session_bus.get_object("org.freedesktop.Notifications",
                                     "/org/freedesktop/Notifications")
        return int(dbus.Interface(obj, "org.freedesktop.Notifications").Notify(
            "Desktop Save States", dbus.UInt32(0), icon, summary, body,
            dbus.Array(actions, signature="s"), dbus.Dictionary({}, signature="sv"), timeout,
            **({"timeout": 5} if actions else {"ignore_reply": True})) or 0)
    except Exception as e:
        log(f"[warn] notification failed: {e!r}")
        return 0


def mib(n):
    return f"{n / 1048576:.0f} MiB"


_exclusions = {"key": None, "words": []}


def exclusions():
    """Words from the never-freeze list, re-read only when the file changes."""
    try:
        st = os.stat(EXCLUDE_FILE)
        key = (st.st_mtime_ns, st.st_size, st.st_ino)
        if key != _exclusions["key"]:
            with open(EXCLUDE_FILE, encoding="utf-8", errors="replace") as f:
                _exclusions["words"] = [ln.strip().lower() for ln in f
                                        if ln.strip() and not ln.lstrip().startswith("#")]
            _exclusions["key"] = key
    except FileNotFoundError:
        _exclusions.update(key=None, words=[])
    except OSError:
        pass                           # (unreadable for a moment: keep what we had)
    return _exclusions["words"]


_rules = {"key": None, "list": [], "mistakes": []}
RULE_SETTINGS = ("keep-in-ram, swap-first, swap-after=10m, freeze-after=30s, freeze-minimized, "
                 "all-desktops, desktops=1,3")


def duration(text):
    """'90', '90s', '5m', '1.5h' -> seconds; None if it isn't one."""
    m = re.fullmatch(r"(\d+(?:\.\d+)?)([smh]?)", text.strip().lower())
    return float(m.group(1)) * {"": 1, "s": 1, "m": 60, "h": 3600}[m.group(2)] if m else None


def parse_rules(text, mistakes=None):
    """rules.txt -> [(word, {setting: value})]. Each line: a word, matched like the
    never-freeze list against the app's scope name, then its settings. Settings it
    doesn't know are logged, and listed in `mistakes` (for the panel widget)."""
    out = []
    for n, line in enumerate(text.splitlines(), 1):
        words = line.split("#", 1)[0].split()
        if not words:
            continue
        got = {}
        for setting in words[1:]:
            key, _, val = setting.lower().partition("=")
            if key in ("keep-in-ram", "never-swap") and not val:
                got["keep-in-ram"] = True
            elif key in ("swap-first", "freeze-minimized", "all-desktops") and not val:
                got[key] = True
            elif key in ("swap-after", "freeze-after") and duration(val) is not None:
                got[key] = duration(val)
            elif key == "desktops" and val.strip(","):
                got[key] = [v for v in val.split(",") if v]     # (numbers, or names)
            else:
                log(f'[warn] {RULES_FILE} line {n}: "{setting}" isn\'t a setting '
                    f"(they are: {RULE_SETTINGS})")
                if mistakes is not None:
                    mistakes.append(f'rules.txt line {n}: "{setting}" isn\'t a setting')
        if got:
            out.append((words[0].lower(), got))
    return out


def rules():
    """Per-app rules from rules.txt, re-read only when the file changes."""
    try:
        st = os.stat(RULES_FILE)
        key = (st.st_mtime_ns, st.st_size, st.st_ino)
        if key != _rules["key"]:
            mistakes = []
            with open(RULES_FILE, encoding="utf-8", errors="replace") as f:
                _rules["list"] = parse_rules(f.read(), mistakes)
            _rules.update(key=key, mistakes=mistakes)
            changed(rev=True)              # (what the widget shows about apps may differ)
    except FileNotFoundError:
        if _rules["key"] is not None:
            changed(rev=True)
        _rules.update(key=None, list=[], mistakes=[])
    except OSError:
        pass                           # (unreadable for a moment: keep what we had)
    return _rules["list"]


def app_rules(name, rule_list=None):
    """The settings that apply to an app (scope name): from every line whose word is
    in one of its names, later lines winning."""
    got = {}
    text = None
    for word, settings in (rules() if rule_list is None else rule_list):
        if text is None:
            text = app_text(name)
        if word in text:
            got.update(settings)
    return got


def desktops_by(names):
    """Desktop ids for what a "desktops=" rule names: numbers (1 = the first) or names."""
    ids = {str(i): d[0] for i, d in enumerate(desktops_now, 1)}
    ids.update({d[1].lower(): d[0] for d in desktops_now if d[1].lower() not in ids})
    return [ids[n] for n in names if n in ids]


def news_for_script(data):
    """What the KWin script needs to know and doesn't yet, as its report shows: the rules it
    carries out (JSON), or ""."""
    if report["script_level"] < 5:
        return ""
    pins, minimized = [], False
    for word, settings in rules():
        minimized = minimized or "freeze-minimized" in settings
        if "all-desktops" in settings:
            pins.append([word, "all"])
        elif "desktops" in settings:
            pins.append([word, desktops_by(settings["desktops"])])
    news = {"pins": [p for p in pins if p[1]], "minimized": minimized, "prompts": PROMPTS_EVERYWHERE}
    if news != script_news["told"]:
        script_news.update(told=news, heard=script_news["heard"] + 1)
    if data.get("heard") == script_news["heard"]:
        return ""
    return json.dumps(dict(news, heard=script_news["heard"]))


def everywhere_rule(cls, app):
    """What rules.txt says about where a window with this class and menu entry opens: "all",
    [desktops as written], or None. (The KWin script goes by the same.)"""
    names, where = f"{cls} {app}".lower(), None
    for word, settings in rules():
        if word in names and ("all-desktops" in settings or "desktops" in settings):
            where = "all" if "all-desktops" in settings else settings["desktops"]
    return where


def plain(name):
    """A unit's name as you'd read it: systemd writes the dashes in a name as \\x2d."""
    if "\\x" not in name:
        return name
    return re.sub(r"(?:\\x[0-9a-f]{2})+", lambda m: bytes.fromhex(
        m.group().replace("\\x", "")).decode("utf-8", "replace"), name)


def escape(name):
    """...and back: a name as it's written in a unit's name (only the parts that need it)."""
    return "".join(c if c.isascii() and (c.isalnum() or c in ":_.") else
                   "".join(f"\\x{b:02x}" for b in c.encode()) for c in name)


def menu_id(name):
    """The menu entry an app was started from, as its unit's name has it."""
    m = APPID_RE.match(name or "")
    return plain(m.group(1)) if m else None


def app_id(name):
    i = menu_id(name)
    return i.lower() if i else None


def app_ids(name):
    """The ids an app was started under: its scope's and its other units', without the one
    many Electron apps share if there's a better one."""
    ids = {app_id(u) for u in units_of(name)} - {None}
    return ids - {NAMELESS} if len(ids) > 1 else ids


def app_word(name):
    """One word that means this app in rules.txt and never-freeze.txt: its id, or for an
    Electron app that has only the shared one, its window class."""
    ids = app_ids(name)
    if ids == {NAMELESS}:
        return next(iter(apps[name]["classes"] if name in apps else ()), NAMELESS)
    return min(ids, key=lambda i: (i != app_id(name), i), default=name.lower())


def app_text(name):
    """Every name an app goes by, in lower case, for the words in never-freeze.txt and
    rules.txt: its scope's and its other units', and if those only have the id Electron
    apps share, its window classes."""
    known = apps.get(name)
    return known["text"] if known else names_text(name)


def names_text(name, kin=(), classes=()):
    units = [name, *kin]
    names = units + [plain(u) for u in units if "\\x" in u]
    if all(app_id(u) == NAMELESS for u in units):
        names += sorted(classes)
    return " ".join(names).lower()


# Words that are part of another app's name: "obs" on the never-freeze list is OBS Studio
NOT_MEANT = {"obs": "obsidian"}


def on_list(name, excl=None):
    """The word on the never-freeze list that means this app, or None."""
    text = app_text(name)
    for word in exclusions() if excl is None else excl:
        if word in text and (word not in NOT_MEANT or word in text.replace(NOT_MEANT[word], "")):
            return word
    return None


def note_apps(windows, scopes):
    """Keep track of the apps behind the windows KWin reports."""
    now = time.monotonic()
    seen = {}                          # scope name -> (window classes, menu entry)
    for w in windows:
        name = scopes.get(w[0])
        if name:
            classes, entry = seen.get(name, ((), ""))
            if w[5]:                   # (its real windows, not menus)
                cls = w[3].lower()
                if cls and cls not in classes:
                    classes += (cls,)
                entry = entry or w[11]
            seen[name] = (classes, entry)
    for name, (classes, entry) in seen.items():
        app = apps.get(name)
        if app is None:
            app = apps[name] = {"classes": None, "file": "", "kin": kin_of(name, seen),
                                "settle": now + LOGIN_SETTLE if now < restore["settle"] else 0.0}
        if classes != app["classes"] or entry != app["file"]:
            app.update(classes=classes, file=entry, text=names_text(name, app["kin"], classes))
    for name in [n for n in apps if n not in seen and n not in frozen]:
        del apps[name]


def parse_scope(cgroup_text):
    """From the text of /proc/<pid>/cgroup, return the app unit directly under
    our app.slice (e.g. 'app-firefox-1234.scope'), or None if it isn't an app."""
    marker = f"/user@{UID}.service/app.slice/"
    for line in cgroup_text.splitlines():
        if not line.startswith("0::"):
            continue
        path = line[3:]
        i = path.find(marker)
        if i < 0:
            return None
        name = path[i + len(marker):].split("/", 1)[0]
        if name.startswith(("app-", "run-")) and name.endswith((".scope", ".service")):
            return name
        return None
    return None


def scope_of(pid):
    try:
        with open(f"/proc/{pid}/cgroup") as f:
            return parse_scope(f.read())
    except OSError:
        return None


def scopes_by_pid(windows):
    """Each window's app group, looking every process up only once."""
    return {pid: scope_of(pid) for pid in {w[0] for w in windows}}


def proc_text(pid, what):
    """A file in /proc/<pid>, or "" if it can't be read (the process ended)."""
    try:
        with open(f"/proc/{pid}/{what}", encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def parent_of(pid):
    try:
        return int(proc_text(pid, "stat").rsplit(")", 1)[1].split()[1])
    except (IndexError, ValueError):
        return 0


def started_at(pid):
    """When a process started, in seconds since boot; None if it's gone."""
    try:
        return int(proc_text(pid, "stat").rsplit(")", 1)[1].split()[19]) / os.sysconf("SC_CLK_TCK")
    except (IndexError, ValueError):
        return None


def children_of(pid):
    """The processes a process started (any of its threads may have)."""
    try:
        threads = os.listdir(f"/proc/{pid}/task")
    except OSError:
        return []
    return [int(p) for t in threads for p in proc_text(pid, f"task/{t}/children").split()]


def program_of(pid):
    """(the program file, and for a shared Electron the app it runs): two processes with the
    same are copies of the same app."""
    try:
        exe = os.readlink(f"/proc/{pid}/exe")
    except OSError:
        return None
    if not os.path.basename(exe).startswith("electron"):
        return exe, ""
    args = proc_text(pid, "cmdline").split("\0")[1:]
    return exe, next((a for a in args if a and not a.startswith("-")), "")


def unit_pids(name):
    """Every process in a unit, its sub-groups included."""
    pids = []
    for root, _dirs, _files in os.walk(os.path.join(APP_SLICE, name)):
        try:
            with open(os.path.join(root, "cgroup.procs")) as f:
                pids += [int(p) for p in f.read().split()]
        except (OSError, ValueError):
            pass
    return pids


SHELLS = {"sh", "bash", "dash", "zsh", "fish"}


def kin_of(name, windowed=()):
    """An app's other units, to be frozen, thawed and moved to swap along with it.
    Electron apps (Vesktop, Discord, VS Code, Claude...; some versions of Chromium, too)
    ask systemd for a scope named after their main process and move only that process
    there: its pages and its GPU and network processes stay in the unit it was started in,
    which has no window, so nothing would ever freeze them. That unit counts if everything
    in it is the app's: not a terminal or a launcher the app was started from.
    windowed: units with windows of their own."""
    m = SELF_SCOPED_RE.match(name)
    if not m or scope_of(int(m.group(2))) != name:
        return []
    main = int(m.group(2))
    # (--type=: how Chromium starts its helper processes. An app may start others, too)
    units = {scope_of(pid) for pid in children_of(main) if "--type=" in proc_text(pid, "cmdline")} - {None, name}
    return sorted(u for u in units if u not in windowed and all_belongs_to(u, main, name))


def all_belongs_to(unit, main, own):
    """Is every process in this unit part of the app with this main process (in `own`)?"""
    inside = set(unit_pids(unit))
    above, p = set(), parent_of(main)          # what started the app
    while p > 1 and p not in above:
        above.add(p)
        p = parent_of(p)
    program = program_of(main) or ("", "")
    folder = os.path.dirname(program[0])
    for pid in inside:
        if pid in above:
            if os.path.basename((program_of(pid) or ("",))[0]) in SHELLS:
                continue                       # the script the app was started with
            return False                       # a launcher, a terminal...
        parent = parent_of(pid)
        while parent in inside and parent not in above:
            pid, parent = parent, parent_of(parent)
        if parent and scope_of(parent) == own:
            continue                           # the app started it
        if parent in inside or scope_of(parent):
            return False                       # (something else did, like another app in there)
        # Left: what let go of the app, like its crash handler, if it's from the app's folder.
        # (Apps can share an Electron: not another one's, then)
        exe, what = program_of(pid) or ("", "")
        if not folder or os.path.dirname(exe) != folder or (what and what != program[1]):
            return False
    return bool(inside)


def units_of(name):
    """An app's scope and its other units (see kin_of())."""
    known = frozen.get(name) or apps.get(name)
    return [name, *known["kin"]] if known and known.get("kin") else [name]


def frozen_app(unit):
    """The frozen app a unit belongs to, or None."""
    if unit in frozen:
        return unit
    return next((n for n in frozen if unit in units_of(n)), None) if unit else None


def app_int(name, fname):
    """A figure of a whole app (memory.current...): the sum over its units."""
    return sum(cg_read_int(u, fname) for u in units_of(name))


def cgroup_tail(pid):
    try:
        with open(f"/proc/{pid}/cgroup") as f:
            path = f.read().strip().split("::", 1)[-1]
        return "/".join(path.rstrip("/").split("/")[-2:])
    except OSError:
        return "?"


def cg_path(name, fname):
    return os.path.join(APP_SLICE, name, fname)


def cg_read_int(name, fname):
    try:
        with open(cg_path(name, fname)) as f:
            return int(f.read().split()[0])
    except (OSError, ValueError, IndexError):
        return 0


def is_frozen(name):
    try:
        with open(cg_path(name, "cgroup.events")) as f:
            return "frozen 1" in f.read().splitlines()
    except OSError:
        return False


def set_frozen(name, on):
    try:   # (plain system calls: this runs for every app on every desktop switch)
        fd = os.open(cg_path(name, "cgroup.freeze"), os.O_WRONLY | os.O_TRUNC)
        try:
            os.write(fd, b"1" if on else b"0")
        finally:
            os.close(fd)
        if trouble:                    # (a failure earlier: it worked now)
            clear_trouble(f"freeze:{name}")
            clear_trouble(f"thaw:{name}")
        return True
    except OSError as e:
        if e.errno != errno.ENOENT:  # ENOENT = app already exited
            log(f"[warn] could not {'freeze' if on else 'thaw'} {name}: {e}")
            if on:
                note_trouble(f"freeze:{name}", "warning",
                             f"Couldn't freeze {app_label(name)}: {e.strerror or e}")
            else:                      # it may be stuck frozen: the worst there is
                note_trouble(f"thaw:{name}", "error",
                             f"Couldn't unfreeze {app_label(name)}: {e.strerror or e}",
                             "Run: savestate thaw-all")
        return False


def keep_frozen(name):
    """Freeze a frozen app again if something else thawed it. Only reads when it's still
    frozen (the usual case): see REASSERT_EVERY."""
    for unit in units_of(name):
        try:
            fd = os.open(cg_path(unit, "cgroup.freeze"), os.O_RDONLY)
            try:
                state = os.read(fd, 8)
            finally:
                os.close(fd)
        except OSError:
            continue                   # app gone: the next report thaws/forgets it
        if not state.startswith(b"1"):
            set_frozen(unit, True)


def freeze(name, now, rule_list, windowed):
    """Freeze an app whose wait is over; True if it's frozen (call with the lock held).
    windowed: every app with windows."""
    app, kin = apps.get(name), kin_of(name, windowed)
    if app and kin != app["kin"]:
        app.update(kin=kin, text=names_text(name, kin, app["classes"]))
        if on_list(name):
            return False               # (its other unit's name is on the never-freeze list)
    # Look for desktop parts right before freezing. A frozen app can't start anything
    # new, so there's no need to look again while it stays frozen.
    for unit in (name, *kin):
        comp = critical_in(unit)
        if comp:
            protected.add(name)
            log(f"skip   {name}  (contains {comp}, part of your desktop: never frozen)")
            return False
    if not set_frozen(name, True):
        return False
    for unit in kin:
        set_frozen(unit, True)
    frozen[name] = {"since": now, "reclaimed": False, "checked": now, "reclaim_timer": 0, "kin": kin}
    schedule_reclaim(name, now, rule_list)
    watch_bus()
    watch_memory(SWAP_MIN_FROZEN)
    changed()
    log(f"freeze {name}" + (f"  (with {', '.join(kin)})" if kin else ""))
    return True


def unfreeze(name, reason=""):
    """Thaw one of our frozen apps and forget it (call with the lock held)."""
    stop_draining(name)
    stop_reclaim(name)
    for unit in units_of(name):
        set_frozen(unit, False)
    del frozen[name]
    want_sound(name, True)
    changed()
    log(f"thaw   {name}" + (f"  ({reason})" if reason else ""))


def thaw_ours(reason):
    """Thaw every app of ours, and let the ones about to freeze be."""
    with lock:
        for name in list(frozen):
            unfreeze(name, reason)
        for name in list(pending):
            del pending[name]
            want_sound(name, True)


def thaw_leftovers():
    """Crash recovery: nothing in app.slice should be frozen when we start."""
    try:
        entries = os.listdir(APP_SLICE)
    except OSError:
        return
    for name in entries:
        p = cg_path(name, "cgroup.freeze")
        try:
            with open(p) as f:
                if f.read().strip() != "1":
                    continue
            with open(p, "w") as f:
                f.write("0")
            log(f"thaw   {name}  (left frozen from before)")
        except OSError:
            pass


def critical_in(name):
    """Return the name of a desktop component living inside this app's group, if any."""
    for root, _dirs, _files in os.walk(os.path.join(APP_SLICE, name)):
        try:
            with open(os.path.join(root, "cgroup.procs")) as f:
                pids = f.read().split()
        except OSError:
            continue
        for p in pids:
            try:
                with open(f"/proc/{p}/comm") as f:
                    comm = f.read().strip()
            except OSError:
                continue
            if comm in CRITICAL:
                return comm
    return None


def normalize(payload):
    """Accept {"current": name, "desktops": [[id, name]...], "windows": [[pid, visible,
    desktops, class, caption, kind, fullscreen, desktop_ids, window_id, minimized,
    app]]}. Older reports (bare [pid, visible] lists, a bool 'main' flag in place of
    kind, no ids) are still understood. Returns (current, windows, desktops)."""
    desks = []
    if isinstance(payload, dict):
        cur, items = str(payload.get("current", "")), payload.get("windows") or []
        try:
            desks = [[str(d[0]), str(d[1])] for d in payload.get("desktops") or []]
        except (TypeError, IndexError):
            desks = []
    else:
        cur, items = "", payload or []
    out = []
    for item in items:
        try:
            pid, vis = int(item[0]), bool(item[1])
            extra = [str(x) for x in item[2:5]] + ["", "", ""]
            k = item[5] if len(item) > 5 else "normal"
            if isinstance(k, bool):
                k = "normal" if k else "other"
            kind = str(k) or "normal"
            full = bool(item[6]) if len(item) > 6 else False
            ids = [str(x) for x in item[7]] if len(item) > 7 and isinstance(item[7], list) else []
            wid = str(item[8]) if len(item) > 8 else ""
            small = bool(item[9]) if len(item) > 9 else False
            app = str(item[10]) if len(item) > 10 else ""
        except (TypeError, ValueError, IndexError):
            continue
        main = kind in ("normal", "dialog")
        out.append((pid, vis, extra[0], extra[1], extra[2], main, kind, full, ids, wid, small, app))
    return cur, out, desks


def apply(windows, scopes=None):
    """Freeze what's out of sight and thaw what isn't, going by KWin's latest report."""
    global last_windows
    with lock:
        last_windows = windows
        paused = os.path.exists(PAUSE_FILE)
        if paused != widget["paused"]:     # (paused or resumed from outside: savestate pause)
            widget["paused"] = paused
            changed()
        now = time.monotonic()
        if paused or now < ending["until"]:
            thaw_ours("paused" if paused else "session ending")
            return
        if scopes is None:
            scopes = scopes_by_pid(windows)
        note_apps(windows, scopes)
        excl = exclusions()
        rule_list = rules()
        for a in [a for a, t in grace.items() if t <= now]:
            del grace[a]                      # wake-up grace is over
        gone = [n for n in kept | protected if not os.path.isdir(os.path.join(APP_SLICE, n))]
        if gone:                              # apps closed: forget them
            protected.difference_update(gone)
            set_kept(gone, False)
        visible, hidden = set(), set()
        for w in windows:
            name = scopes[w[0]]
            if name is not None:
                here = w[1] and not (w[10] and app_rules(name, rule_list).get("freeze-minimized"))
                (visible if here else hidden).add(name)
        # An app is frozen only if it has windows and none of them is on this desktop.
        target, waiting = set(), None         # waiting: seconds until the next app's wait is over
        for name in hidden - visible:
            if name in kept or name in protected or on_list(name, excl):
                continue
            awake = max(grace.get(name, 0.0), paste_until(name)) - now
            if awake > 0:
                waiting = awake if waiting is None else min(waiting, awake)
            else:
                target.add(name)
        # Thaw first so the desktop you just switched to comes back instantly.
        for name in [n for n in frozen if n not in target]:
            unfreeze(name)
        for name in [n for n in pending if n not in target]:
            del pending[name]
            want_sound(name, True)
        for name in target:
            state = frozen.get(name)
            if state is not None:
                # Still frozen? (unless it's reading its messages; see REASSERT_EVERY)
                if name not in draining and now - state.get("checked", 0.0) >= REASSERT_EVERY:
                    state["checked"] = now
                    keep_frozen(name)
                continue
            left = freeze_due(name, pending.setdefault(name, now), rule_list) - now
            if left > 0:                   # a moment to close menus/transitions (or its rule)
                waiting = left if waiting is None else min(waiting, left)
            elif want_sound(name, False):  # (else: once its sound is out of the way)
                del pending[name]
                if not freeze(name, now, rule_list, visible | hidden):
                    want_sound(name, True)
        if waiting is not None:
            arm_recheck(waiting)


def freeze_due(name, first, rule_list):
    """When an app that has been out of sight since `first` freezes."""
    due = first + app_rules(name, rule_list).get("freeze-after", FREEZE_DELAY)
    return max(due, apps[name]["settle"]) if name in apps else due


def arm_recheck(delay):
    """Look again once the next app's wait is over (unless that's planned already)."""
    due = time.monotonic() + delay
    if recheck["id"]:
        if recheck["due"] <= due + 0.05:
            return
        GLib.source_remove(recheck["id"])
    recheck.update(id=GLib.timeout_add(int(delay * 1000) + 100, _recheck), due=due)


def _recheck():
    recheck["id"] = 0
    return reapply()


def toggle_keep(pid, label=""):
    name = scope_of(int(pid))
    label = str(label) or (app_label(name) if name else "") or "this app"
    if name is None:
        notify(label, "Not a launched app, so it's never frozen anyway.")
        return
    hit = on_list(name)
    if hit:
        notify(label, f'Always kept running (on your never-freeze list as "{hit}").')
        return
    on = name not in kept
    keep_running(name, on)
    notify(label, "Keep running: ON. It keeps going on other desktops (until you close it)." if on
           else "Keep running: OFF. It will freeze when you leave its desktop.")


def keep_running(name, on):
    """Meta+K, or the panel widget's button: keep an app running, or let it freeze."""
    with lock:
        set_kept([name], on)
        log(f"keep   {name}  {'on' if on else 'off'}")
        changed(rev=True)
        apply(last_windows)


def set_kept(names, on):
    """Remember which apps you keep running (also for this service, if it's restarted)."""
    before = set(kept)
    (kept.update if on else kept.difference_update)(names)
    if kept != before:
        try:
            with open(KEPT_FILE, "w") as f:
                f.write("\n".join(sorted(kept)))
        except OSError as e:
            log(f"[warn] couldn't save {KEPT_FILE}: {e}")


def load_kept():
    try:
        with open(KEPT_FILE) as f:
            kept.update(n for n in f.read().split("\n") if n and os.path.isdir(os.path.join(APP_SLICE, n)))
    except (OSError, ValueError):
        pass


def reapply():
    with lock:
        apply(last_windows)
    return GLib.SOURCE_REMOVE


def wake(names, why):
    """Something's asked of these apps, frozen or about to be: let them run for GRACE seconds
    to deal with it (call with the lock held). They freeze after that if they're still out
    of sight."""
    for name in names:
        grace[name] = time.monotonic() + GRACE
        if name in frozen:
            log(f"wake   {name}  ({why})")
            unfreeze(name)
    if names:
        arm_recheck(GRACE)


def main_program(name):
    """The program a scope named after its main process runs (see program_of())."""
    m = SELF_SCOPED_RE.match(name)
    return program_of(int(m.group(2))) if m else None


def on_systemd(owner):
    """The systemd user manager is on the message bus (or not, or it's another one now): it
    tells us about new units if we ask it to."""
    if not owner:
        GLib.timeout_add_seconds(10, _no_systemd)      # (it may only be on its way)
        report["watch_launches"] = None
    elif not report["watch_launches"]:
        report["watch_launches"] = True
        changed()
    if owner:
        session_bus.call_async("org.freedesktop.systemd1", "/org/freedesktop/systemd1",
                               "org.freedesktop.systemd1.Manager", "Subscribe", "", (), None, None)


def _no_systemd():
    if report["watch_launches"] is None:
        report["watch_launches"] = False
        changed()
        log("[warn] can't see apps being opened (systemd isn't on the session bus): opening a "
            "frozen app again won't wake it")
    return GLib.SOURCE_REMOVE


def on_unit_new(unit_id, _path=None):
    """A new app was launched. If another copy of it is frozen, wake that copy
    briefly: single-window apps hand the new window to the running copy."""
    name = str(unit_id)
    new = app_id(name) if frozen or pending else None
    if not new:
        return
    with lock:
        others = [n for n in (*frozen, *pending) if name not in units_of(n)]
        if new == NAMELESS:            # (an Electron app started from a terminal, say)
            prog = main_program(name)
            same = [n for n in others if prog and main_program(n) == prog]
        else:
            same = [n for n in others if new in app_ids(n)]
        wake(same, f"you launched {new if new != NAMELESS else app_label(same[0])} again" if same else "")


def not_responding(pid):
    """KWin asked an app something (to close its window, say) and gets no answer. If that's
    because it's frozen, it gets to answer."""
    with lock:
        name = frozen_app(scope_of(int(pid)))
        if name:
            wake([name], "KWin is waiting for it")


# What asks an app to do something right away: a click on its tray icon or in that icon's
# menu, or another program handing it something to open
WAKING_CALLS = {"org.kde.StatusNotifierItem": (), "com.canonical.dbusmenu": ("AboutToShow", "Event"),
                "org.freedesktop.Application": (), "org.gtk.Application": (), "org.kde.KDBusService": ()}


def on_call(dest):
    """Such a call is on its way to the program with this name on the message bus."""
    try:
        pid = int(session_bus.call_blocking(
            "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
            "GetConnectionUnixProcessID", "s", (dest,)))
    except Exception:                  # (nothing has that name)
        return GLib.SOURCE_REMOVE
    with lock:
        name = frozen_app(scope_of(pid))
        if name:
            wake([name], "something's asked of it: its tray icon, or a file or link to open")
    return GLib.SOURCE_REMOVE


def timer(seconds, fn, *args):
    """A GLib timer. Whole seconds share their wakeups with the other whole-second
    timers (fewer CPU wakeups); anything finer gets a precise timer."""
    if seconds >= 1 and seconds == int(seconds):
        return GLib.timeout_add_seconds(int(seconds), fn, *args)
    return GLib.timeout_add(max(1, int(seconds * 1000)), fn, *args)


def start_swaps():
    """Start moving the queued apps' memory to swap (call with the lock held). Child
    processes do it with idle priority: compressing gigabytes into zram then only uses CPU
    time nothing else wants (a game keeps every cycle it asks for), the service stays free
    to thaw anything at once, and switching back to an app stops its move right away. Up
    to SWAP_JOBS processes at once; an app alone in line gets all that are free, each
    moving a share of it."""
    while swap_queue and len(swap_pids) < SWAP_JOBS:
        name = swap_queue.pop(0)
        state = frozen.get(name)
        if not state or state["reclaimed"] or name in swaps:
            continue
        sizes = [(cg_path(u, "memory.reclaim"), cg_read_int(u, "memory.current")) for u in units_of(name)]
        before = sum(size for _path, size in sizes)
        if before <= 0:                # app gone, or nothing in memory
            continue
        parts = 1 if swap_queue else SWAP_JOBS - len(swap_pids)
        parts = max(1, min(parts, before // (256 << 20)))    # (small apps: one is plenty)
        job = {"pids": set(), "since": state["since"], "before": before, "err": 0, "stopped": False}
        go = []                        # (each child waits for its gate to open)
        for share in shares(sizes, parts):
            try:
                pid = spawn_reclaim(share, go)
            except OSError as e:
                log(f"[warn] reclaim {name}: {e}")
                break
            job["pids"].add(pid)
            swap_pids[pid] = name
            GLib.child_watch_add(GLib.PRIORITY_DEFAULT, pid, _reclaim_done)
        idle_group(job["pids"], go)
        if job["pids"]:
            swaps[name] = job
            changed()


def shares(sizes, parts):
    """Split an app's memory, [(memory.reclaim file, bytes) per unit], over `parts` helpers."""
    total = sum(size for _path, size in sizes)
    out, sizes = [], [s for s in sizes if s[1] > 0]
    for i in range(parts):
        left, mine = total // parts + (total % parts if i == 0 else 0), []
        while left > 0 and sizes:
            path, size = sizes.pop(0)
            take = min(size, left)
            mine.append((path, take))
            left -= take
            if size > take:
                sizes.insert(0, (path, size - take))
        out.append(mine)
    return out


def queue_swap(name):
    """Line an app up to move to swap (call with the lock held)."""
    if name not in swap_queue and name not in swaps:
        swap_queue.append(name)
    start_swaps()


gates = set()        # what keeps children waiting: pipe ends to close (see spawn_reclaim())


def spawn_reclaim(work, go):
    """Fork a child that asks the kernel to move memory to swap, [(memory.reclaim file,
    bytes), ...], with idle priority, once its gate opens: a pipe, whose other end this adds
    to `go`, closes. Its exit code is the error number (0 = all done)."""
    ready, gate = os.pipe()
    with warnings.catch_warnings():    # (GLib's idle helper thread: nothing to share here)
        warnings.simplefilter("ignore", DeprecationWarning)
        try:
            pid = os.fork()
        except OSError:
            os.close(ready)
            os.close(gate)
            raise
    if pid:
        os.close(ready)
        go.append(gate)
        gates.add(gate)
        return pid
    code = 0                           # the child: plain system calls only, then exit
    try:
        signal.signal(signal.SIGTERM, signal.SIG_DFL)   # stopping the service stops it
        signal.signal(signal.SIGINT, signal.SIG_DFL)
        # (its own gate and the others' still closed ones would stay shut with a copy of them
        # in here, and the computer would wait for this one before it sleeps)
        for fd in (gate, *gates, *(fd for fd in sleep_lock if fd is not None)):
            os.close(fd)
        try:                           # its name in top/htop while it runs
            comm = os.open("/proc/self/comm", os.O_WRONLY)
            os.write(comm, b"savestate-swap")
            os.close(comm)
        except OSError:
            pass
        try:
            os.sched_setscheduler(0, os.SCHED_IDLE, os.sched_param(0))
        except (AttributeError, OSError):
            os.nice(19)
        os.read(ready, 1)
        for path, amount in work:
            try:
                fd = os.open(path, os.O_WRONLY)
                try:
                    os.write(fd, str(amount).encode())
                finally:
                    os.close(fd)
            except OSError as e:       # (EAGAIN: nothing more worth moving there)
                if e.errno != errno.EAGAIN and not code:
                    code = e.errno if e.errno and e.errno < 256 else 1
    except BaseException:
        code = code or 1
    finally:
        os._exit(code)


swap_group = [0]     # number of the last one (see idle_group())


def idle_group(pids, go):
    """Put these children in a group that only gets CPU time nothing else wants, and let them
    start. Idle priority alone doesn't do that: it only counts within the service's own group,
    whose share of a busy CPU they'd still take from a game."""
    def start(*_):
        while go:
            gates.discard(go[-1])
            os.close(go.pop())
    if not pids or session_bus is None:
        return start()
    swap_group[0] += 1
    try:
        session_bus.call_async(
            "org.freedesktop.systemd1", "/org/freedesktop/systemd1", "org.freedesktop.systemd1.Manager",
            "StartTransientUnit", "ssa(sv)a(sa(sv))",
            (f"savestate-swap-{os.getpid()}-{swap_group[0]}.scope", "fail",
             [("Slice", SWAP_SLICE), ("PIDs", dbus.Array([dbus.UInt32(p) for p in pids], signature="u")),
              ("CollectMode", "inactive-or-failed")], dbus.Array([], signature="(sa(sv))")),
            start, start, timeout=2)
    except Exception:                  # (no systemd here: they run where they are)
        start()


def _reclaim_done(pid, status, *_):
    with lock:
        name = swap_pids.pop(pid, None)
        job = swaps.get(name)
        if job is None:
            return
        job["pids"].discard(pid)
        code = os.waitstatus_to_exitcode(status)
        if code and not job["err"]:
            job["err"] = code
        if job["pids"]:
            return                     # its other processes are still at it
        del swaps[name]
        changed()
        state = frozen.get(name)
        err = job["err"]
        if (state and state["since"] == job["since"] and err != errno.ENOENT   # same freeze, app still there
                and not job["stopped"]):
            if err:
                why = os.strerror(err) if err > 0 else f"stopped by signal {-err}"
                log(f"[warn] reclaim {name}: {why}")
                note_trouble(f"swap:{name}", "warning", f"Couldn't move {app_label(name)} to swap: {why}")
            state["reclaimed"], state["left"] = True, app_int(name, "memory.current")
            log(f"swap   {name}  {mib(job['before'])} -> {mib(state['left'])} in RAM")
        start_swaps()


def stop_reclaim(name):
    """The app is thawing: forget its planned move to swap, stop one in progress."""
    state = frozen.get(name)
    if state and state.get("reclaim_timer"):
        GLib.source_remove(state["reclaim_timer"])
        state["reclaim_timer"] = 0
    if name in swap_queue:
        swap_queue.remove(name)
    if name in swaps:
        stop_swap(name)


def stop_swap(name):
    swaps[name]["stopped"] = True
    for pid in swaps[name]["pids"]:
        try:
            os.kill(pid, signal.SIGKILL)   # their ends are handled in _reclaim_done
        except OSError:
            pass


_meminfo = {"fd": None}


def meminfo(field=b"MemAvailable:"):
    """A /proc/meminfo figure in bytes, or None. Keeps the file open: the free-RAM
    watch reads it every few seconds while frozen apps could move to swap."""
    try:
        if _meminfo["fd"] is None:
            _meminfo["fd"] = os.open(MEMINFO, os.O_RDONLY | os.O_CLOEXEC)
        data = os.pread(_meminfo["fd"], 1024, 0)
        i = data.index(field) + len(field)
        return int(data[i:data.index(b"kB", i)]) * 1024
    except (OSError, ValueError):
        return None


def gib(n):
    return f"{n / 2**30:.1f} GiB"


def keep_free():
    """Bytes of RAM to keep free right now (low-ram)."""
    return MEM_TOTAL * (GAME_KEEP_FREE if memwatch["game"] else KEEP_FREE) / 100


def watch_memory(delay=0.0):
    """Look at free RAM within `delay` seconds (low-ram), unless that's planned sooner."""
    if SWAP_WHEN != "low-ram" or not MEM_TOTAL or KEEP_FREE <= 0:
        return
    due = time.monotonic() + delay
    if memwatch["timer"]:
        if memwatch["due"] <= due + 0.01:
            return
        GLib.source_remove(memwatch["timer"])
    memwatch["due"] = due
    memwatch["timer"] = timer(max(delay, 0.001), check_memory)


def check_memory():
    """Low-ram: keep KEEP_FREE percent of RAM free (GAME_KEEP_FREE while a fullscreen
    window is on screen) by moving frozen apps to swap, biggest first (swap-first rules
    before the rest), before anything has to wait for memory. Looks again sooner the
    closer free RAM is to the line, and not at all while there's nothing frozen left
    to move (a new freeze starts it again)."""
    memwatch["timer"] = 0
    with lock:
        now = time.monotonic()
        rule_list = rules()
        movable = {}
        for name, state in frozen.items():
            if not state["reclaimed"] and name not in swaps:
                r = app_rules(name, rule_list)
                if not r.get("keep-in-ram"):
                    movable[name] = r
        if not movable and not swaps:
            set_low(False)
            return GLib.SOURCE_REMOVE
        free = meminfo()
        if free is None:
            return GLib.SOURCE_REMOVE
        line = keep_free()
        if free < line and not memwatch["low"]:
            set_low(True)
            log(f"low RAM: {gib(free)} free, keeping {gib(line)} free"
                + (" while a fullscreen window is on screen" if game_line() else "")
                + ": moving frozen apps to swap, biggest first")
        elif free >= line + MEM_TOTAL * 0.05:
            set_low(False)
        if memwatch["low"]:
            note_swap_room()
            ready = [n for n, r in movable.items()
                     if r.get("swap-first") or now - frozen[n]["since"] >= SWAP_MIN_FROZEN]
            size = {n: app_int(n, "memory.current") for n in ready}
            ready.sort(key=lambda n: (not movable[n].get("swap-first"), -size[n]))
            for name in ready:
                if len(swap_pids) >= SWAP_JOBS:
                    break
                queue_swap(name)
            wait = 1
        else:
            wait = min(10, max(1, (free - line) / FILL_RATE))
    watch_memory(wait)
    return GLib.SOURCE_REMOVE


def set_low(low):
    if low != memwatch["low"]:
        memwatch["low"] = low
        changed()


def swap_room():
    """(swap in all, swap free) in bytes; (0, 0) if unknown."""
    return meminfo(b"SwapTotal:") or 0, meminfo(b"SwapFree:") or 0


def note_swap_room():
    """RAM is low: is there swap for frozen apps to move to? (for the widget)"""
    total, free = swap_room()
    if not total:
        note_trouble("swap-room", "warning", "There's no swap, so frozen apps can't leave RAM",
                     "Set up swap (zram, a swap file or partition)")
    elif free < max(256 << 20, total // 20):
        note_trouble("swap-room", "warning", f"Swap is almost full ({gib(free)} left), so frozen "
                     "apps can't leave RAM", "Add more swap, or close apps you don't need")
    else:
        clear_trouble("swap-room")


def game_line():
    """Is more RAM kept free right now because a fullscreen window is on screen?"""
    return memwatch["game"] and GAME_KEEP_FREE > KEEP_FREE


def note_game(wins):
    """A fullscreen window on screen (most likely a game) raises how much RAM is kept
    free if SAVESTATE_GAME_KEEP_FREE says so, and then that moment is the time to make
    room: games load right after they start."""
    game = any(w[1] and w[7] for w in wins)        # on this desktop, fullscreen
    if game != memwatch["game"]:
        memwatch["game"] = game
        if game and GAME_KEEP_FREE > KEEP_FREE:
            watch_memory(0)


def watch_bus():
    """Keep an eye on the message bus's queues while anything is frozen."""
    if BUS_CHECK_EVERY > 0 and not bus_watch["timer"]:
        bus_watch["timer"] = timer(BUS_CHECK_EVERY, check_bus)
        # (a bus that can't show its queues: the first look comes BUS_BREATHE_EVERY
        # seconds from now, not at once for apps frozen a moment ago)
        bus_watch["last_breath"] = time.monotonic()


def bus_backlog():
    """What the message bus is holding for each app: ({scope: (bytes, files)}, whether
    more than half of your allowance there is used), or None if the bus can't tell
    (only dbus-broker reports it)."""
    try:
        stats = session_bus.call_blocking(
            "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus.Debug.Stats",
            "GetStats", "", (), timeout=3)
        peers = stats["org.bus1.DBus.Debug.Stats.PeerAccounting"]
    except Exception:
        return None
    note_crowd(peers)
    uid = UID
    backlog = {}
    for peer in peers:            # (unique name, {"ProcessID": ..}, {"OutgoingBytes": ..})
        try:
            ident, acct = peer[1], peer[2]
            if int(ident.get("UnixUserID", -1)) != uid:
                continue
            queued, files = int(acct.get("OutgoingBytes", 0)), int(acct.get("OutgoingFds", 0))
            if queued < (64 << 10) and not files:
                continue          # nearly every connection: nothing worth looking up
            name = scope_of(int(ident.get("ProcessID", 0)))
        except (AttributeError, IndexError, KeyError, TypeError, ValueError):
            continue
        name = frozen_app(name) or name
        if name:
            b, f = backlog.get(name, (0, 0))
            backlog[name] = (b + queued, f + files)
    low = False
    for user in stats.get("org.bus1.DBus.Debug.Stats.UserAccounting", []):
        try:                      # (uid, [(resource, left, total), ...], usage)
            if int(user[0]) == uid:
                low = any(int(total) > 0 and int(left) < int(total) // 2
                          for _res, left, total in user[1])
        except (IndexError, TypeError, ValueError):
            pass
    return backlog, low


def check_bus():
    """Let frozen apps read the messages piling up for them (see BUS_*)."""
    with lock:
        if not frozen:
            bus_watch["timer"] = 0
            return GLib.SOURCE_REMOVE
    seen = bus_backlog()          # a D-Bus call: not under the lock
    with lock:
        bus_watch["stats"] = seen is not None
        if seen is None:          # can't see the queues: every frozen app reads now and then
            if time.monotonic() - bus_watch["last_breath"] >= BUS_BREATHE_EVERY:
                bus_watch["last_breath"] = time.monotonic()
                for name in [n for n in frozen if n not in draining]:
                    drain(name, "its regular look at its messages")
            return GLib.SOURCE_CONTINUE
        backlog, low = seen
        for name, (queued, files) in backlog.items():
            if name in frozen and name not in draining and (
                    low or queued > BUS_DRAIN_ABOVE or files > BUS_DRAIN_FDS):
                drain(name, f"{mib(queued)} of messages waiting"
                            + (f", {files} files" if files else ""))
    return GLib.SOURCE_CONTINUE


def drain(name, why):
    """Let a frozen app run for a moment so it reads what's waiting for it."""
    if not set_frozen(name, False):
        return
    for unit in units_of(name)[1:]:
        set_frozen(unit, False)
    draining[name] = {"timer": GLib.timeout_add(BUS_DRAIN_FOR, _end_drain, name),
                      "since": time.monotonic()}
    bus_watch["drains"] += 1
    now = time.monotonic()
    if now - drain_logged.get(name, -1e9) >= 600:     # at most every 10 min per app
        for n in [n for n, t in drain_logged.items() if now - t >= 600]:
            del drain_logged[n]                         # (apps come and go: keep it small)
        drain_logged[name] = now
        log(f"drain  {name}  ({why})")


def _end_drain(name):
    """Freeze it again once it has read its messages (or after BUS_DRAIN_MAX s)."""
    # A D-Bus call (not under the lock), unless the bus can't show its queues anyway
    seen = None if bus_watch["stats"] is False else bus_backlog()
    with lock:
        state = draining.get(name)
        if state is None:
            return GLib.SOURCE_REMOVE
        queued, files = seen[0].get(name, (0, 0)) if seen else (0, 0)
        if ((queued > BUS_DRAIN_ABOVE or files > BUS_DRAIN_FDS)
                and time.monotonic() - state["since"] < BUS_DRAIN_MAX):
            return GLib.SOURCE_CONTINUE      # still reading: another BUS_DRAIN_FOR ms
        del draining[name]
        state = frozen.get(name)
        if state is not None:
            for unit in units_of(name):
                set_frozen(unit, True)
            # What it needed came back from swap: that much can move again when RAM is low
            if state["reclaimed"] and app_int(name, "memory.current") > state.get("left", 0) + (128 << 20):
                state["reclaimed"] = False
                watch_memory(SWAP_MIN_FROZEN)
    return GLib.SOURCE_REMOVE


def stop_draining(name):
    state = draining.pop(name, None)
    if state:
        GLib.source_remove(state["timer"])


def bus_process():
    """The dbus-broker process behind the session bus, or None (other bus programs
    handle their limits themselves). The bus names its launcher; the broker is its child."""
    try:
        launcher = int(session_bus.call_blocking(
            "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
            "GetConnectionUnixProcessID", "s", ("org.freedesktop.DBus",)))
        with open(f"/proc/{launcher}/task/{launcher}/children") as f:
            children = f.read().split()
    except Exception:
        return None
    for pid in children:
        try:
            with open(f"/proc/{pid}/comm") as f:
                if f.read().strip() == "dbus-broker":
                    return int(pid)
        except OSError:
            pass
    return None


def give_bus_room():
    """Let the session bus keep BUS_OPEN_FILES files open, so a busy session can't make
    it run out (and end the session). Done while it runs: no restart, no logout."""
    pid = bus_process()
    if pid is None:
        return
    try:
        soft, hard = resource.prlimit(pid, resource.RLIMIT_NOFILE)
        room = BUS_OPEN_FILES if hard == resource.RLIM_INFINITY else min(BUS_OPEN_FILES, hard)
        if soft != resource.RLIM_INFINITY and soft < room:
            resource.prlimit(pid, resource.RLIMIT_NOFILE, (room, hard))
            log(f"message bus: room for {room} open files (it had {soft}, and running out "
                "of them ends the session)")
    except (OSError, ValueError) as e:
        log(f"[warn] couldn't give the message bus more room for open files ({e})")


def prog_of(pid):
    """A process's program name, or "?"."""
    try:
        with open(f"/proc/{int(pid)}/comm") as f:
            return f.read().strip()
    except (OSError, TypeError, ValueError):
        return "?"


def top_holders(peers, n=3):
    """The programs holding the most of these bus connections: [(name, count), ...]."""
    holders = {}
    for peer in peers:
        try:
            prog = prog_of(peer[1]["ProcessID"])
        except (KeyError, IndexError, TypeError):
            prog = "?"
        holders[prog] = holders.get(prog, 0) + 1
    return sorted(holders.items(), key=lambda kv: -kv[1])[:n]


def bus_open_files():
    """(files the session bus holds open, its limit or 0 for none), or (None, 0) when that
    can't be read (another bus program). Reads /proc; asks the bus which process is its
    broker only when that isn't known yet, or the bus was restarted."""
    for _attempt in range(2):
        pid = bus_files["pid"]
        if pid:
            try:
                with open(f"/proc/{pid}/comm") as f:
                    if f.read().strip() != "dbus-broker":
                        raise OSError("not the broker any more")
                n = len(os.listdir(f"/proc/{pid}/fd"))
                soft = resource.prlimit(pid, resource.RLIMIT_NOFILE)[0]
                return n, (0 if soft == resource.RLIM_INFINITY else soft)
            except (OSError, ValueError):
                pass
        bus_files["pid"] = bus_process()
        if not bus_files["pid"]:
            break
    return None, 0


def bus_files_text(n, limit):
    """What's behind the files the session bus holds open: its connections (two files
    each) and files waiting to be read, by program, and what the bus holds itself."""
    head = f"The message bus holds {n} open files" + (f" of {limit}" if limit else "")
    try:
        stats = session_bus.call_blocking(
            "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus.Debug.Stats",
            "GetStats", "", (), timeout=3)
        peers = stats["org.bus1.DBus.Debug.Stats.PeerAccounting"]
    except Exception:
        return head
    note_crowd(peers)
    waiting, total = {}, 0
    for peer in peers:
        try:
            fds = int(peer[2].get("OutgoingFds", 0))
            if fds:
                prog = prog_of(peer[1].get("ProcessID"))
                waiting[prog] = waiting.get(prog, 0) + fds
                total += fds
        except (AttributeError, IndexError, TypeError, ValueError):
            continue
    parts = [f"{len(peers)} connections (most: "
             + ", ".join(f"{prog} {c}" for prog, c in top_holders(peers)) + ")"]
    if total:
        parts.append(f"{total} files waiting to be read (most: " + ", ".join(
            f"{prog} {c}" for prog, c in sorted(waiting.items(), key=lambda kv: -kv[1])[:3]) + ")")
    own = n - 2 * len(peers) - total
    if own > n // 2:
        parts.append(f"{own} held by the bus itself")
    return f"{head}: " + "; ".join(parts)


def check_bus_files():
    """Once a minute: is the session bus holding far more files open than a desktop needs?
    Then find out who's behind it (on each new high), keep it in the widget while it lasts,
    and notify you before it gets near the end of its room (see BUS_FILES_*)."""
    n, limit = bus_open_files()
    if n is None or n < BUS_FILES_LOOK:
        if n is not None:
            bus_files["high"] = 0          # back to normal: the next climb is news again
        return GLib.SOURCE_CONTINUE
    if n >= bus_files["high"] + BUS_FILES_LOOK:
        text = bus_files_text(n, limit)    # a D-Bus call: not under the lock
        with lock:
            bus_files.update(high=n - n % BUS_FILES_LOOK, at=time.time(), text=text)
        log("message bus: " + text.removeprefix("The message bus "))
    danger = n >= BUS_FILES_ALERT or (limit and n >= limit // 2)
    with lock:
        note_trouble("busfiles", "error" if danger else "warning", bus_files["text"],
                     "A program holding hundreds of connections, or not reading its "
                     "messages, is the cause: restart it. If it's the bus itself, log out "
                     "and back in.")
    if danger and time.monotonic() - bus_files["alerted"] >= 3600:
        bus_files["alerted"] = time.monotonic()
        notify("The message bus is filling up", bus_files["text"] + ". Restart the program "
               "named there, or log out and back in soon: if the bus runs out, the session "
               "ends.", icon="dialog-warning", timeout=-1)
    return GLib.SOURCE_CONTINUE


def note_crowd(peers):
    """Remember the most connections the session bus has had and who held them, once
    that's far more than a desktop needs (BUS_CROWDED). Uses the bus figures the watch
    reads anyway; programs are only looked up when there's a new high."""
    n = len(peers)
    if n < BUS_CROWDED:
        return
    if n <= bus_peak["n"]:             # still crowded: still worth showing
        if "bus" in trouble:
            note_trouble("bus", *trouble["bus"][:3])
        return
    top = top_holders(peers)
    bus_peak.update(n=n, at=time.time(), top=top)
    note_trouble("bus", "warning", f"The message bus has {n} connections, far more than a "
                 "desktop needs (most: " + ", ".join(f"{prog} {c}" for prog, c in top) + ")",
                 "A program holding hundreds of them is leaking them: restart it")
    if n >= bus_peak["logged"] + 100:            # in the log at 300, 400, 500...
        bus_peak["logged"] = n - n % 100
        log(f"message bus: {n} connections, far more than a desktop needs (most: "
            + ", ".join(f"{prog} {c}" for prog, c in top)
            + "); a program holding hundreds of them is leaking them")


def bus_health():
    """For doctor: the session bus's connections, open files and limit, and the programs
    holding the most connections; None if that can't be read (not dbus-broker)."""
    pid = bus_process()
    try:
        stats = session_bus.call_blocking(
            "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus.Debug.Stats",
            "GetStats", "", (), timeout=3)
        peers = stats["org.bus1.DBus.Debug.Stats.PeerAccounting"]
        files = len(os.listdir(f"/proc/{pid}/fd"))
        limit = resource.prlimit(pid, resource.RLIMIT_NOFILE)[0]
    except Exception:
        return None
    note_crowd(peers)
    return {"connections": len(peers), "files": files,
            "limit": 0 if limit == resource.RLIM_INFINITY else limit, "top": top_holders(peers)}


def schedule_reclaim(name, since, rule_list=None):
    """Plan a frozen app's move to swap by time: as its swap-after rule says, or (frozen
    mode) SAVESTATE_RECLAIM_AFTER seconds after freezing. Thawing cancels it."""
    r = app_rules(name, rule_list)
    if r.get("keep-in-ram"):
        return
    after = r.get("swap-after", RECLAIM_AFTER if SWAP_WHEN == "frozen" and RECLAIM_AFTER > 0 else None)
    if after is not None:
        frozen[name]["reclaim_timer"] = timer(max(after, 0.001), _queue_reclaim, name, since)


def _queue_reclaim(name, since):
    with lock:
        state = frozen.get(name)
        # Still the same freeze (not thawed and frozen again meanwhile)?
        if state and state["since"] == since:
            state["reclaim_timer"] = 0
            if not state["reclaimed"]:
                queue_swap(name)
    return GLib.SOURCE_REMOVE


def swap_text():
    """How frozen apps move to swap, in a few words (log, savestate status and doctor)."""
    if SWAP_WHEN == "never":
        return "frozen apps stay in RAM (swap only by rules.txt)"
    if SWAP_WHEN == "frozen":
        return f"frozen apps move to swap after {RECLAIM_AFTER} s"
    if not MEM_TOTAL or KEEP_FREE <= 0:
        return "frozen apps stay in RAM (free RAM unknown)"
    return (f"frozen apps move to swap when free RAM drops below "
            f"{gib(MEM_TOTAL * KEEP_FREE / 100)} ({KEEP_FREE:g}%"
            + (f", {GAME_KEEP_FREE:g}% while a fullscreen window is on screen)"
               if GAME_KEEP_FREE > KEEP_FREE else ")"))


# ---------------------------------------------------------------------------
# Sound: an app that uses PipeWire itself is taken off the sound card (and the microphone)
# before it freezes, or everything else you hear would stutter (savestate-sound says why,
# and how). One that can't be taken off keeps running.
# ---------------------------------------------------------------------------

def plays_itself(name):
    """Is one of PipeWire's data threads running in this app?"""
    for unit in units_of(name):
        for root, _dirs, _files in os.walk(os.path.join(APP_SLICE, unit)):
            try:
                with open(os.path.join(root, "cgroup.threads")) as f:
                    threads = f.read().split()
            except OSError:
                continue
            for t in threads:
                try:                   # (plain system calls: a browser has a thousand)
                    fd = os.open(f"/proc/{t}/comm", os.O_RDONLY)
                    try:
                        if os.read(fd, 16).startswith((b"data-loop.", b"pw-data-loop")):
                            return True
                    finally:
                        os.close(fd)
                except OSError:
                    pass
    return False


def want_sound(name, on):
    """Take an app's sound off the sound card (on=False: it's about to freeze) or put it
    back. True once that's done, or if there's nothing to do."""
    state = sound.get(name)
    if state is None:
        if on or not plays_itself(name):
            return True
        state = sound[name] = {"on": True, "want": True, "busy": False, "stuck": False}
    state["want"] = on
    move_sound(name)
    return state["on"] == on and not state["busy"]


def sound_stuck(name):
    """Does this app stay awake because its sound couldn't be taken off the sound card?"""
    return name in sound and sound[name]["stuck"]


def move_sound(name):
    """Bring an app's sound to where it should be, one step at a time (see want_sound())."""
    state = sound[name]
    file = os.path.join(SOUND_DIR, name)
    if state["busy"]:
        return
    on = state["want"]
    if state["on"] == on or (on and not os.path.exists(file)):    # (no file: nothing was moved)
        state["on"] = on
        if on:
            del sound[name]
        return
    if state["stuck"]:                 # (tried again the next time you leave it)
        return
    state["busy"] = True
    try:
        spawn_detached([SOUND_TOOL, "back", file] if on else
                       [SOUND_TOOL, "park", file, *(str(p) for u in units_of(name) for p in unit_pids(u))],
                       dict(os.environ), on_exit=lambda _pid, status, *_: _sound_moved(name, on, status))
    except OSError as e:
        log(f"[warn] couldn't run {SOUND_TOOL}: {e}")
        if on:
            del sound[name]
        else:
            state.update(busy=False, stuck=True)


def _sound_moved(name, on, status=0):
    with lock:
        state = sound.get(name)
        if state is None:
            return
        state["busy"] = False
        if on or not status:
            state["on"] = on
        else:
            state["stuck"] = True
            log(f"[warn] {name} keeps running: it couldn't be taken off the sound card, and frozen, "
                "it would hold up all other sound")
        if state["on"] or state["want"]:
            move_sound(name)           # (back for good: forgotten; or you came back meanwhile)
        elif name in pending:
            apply(last_windows)        # its wait is over, and now nothing's in the way


def sound_back():
    """Every app's sound back on the sound card, at once: this service is stopping, or the
    one before it ended in the middle of something."""
    try:
        files = [os.path.join(SOUND_DIR, f) for f in os.listdir(SOUND_DIR) if not f.endswith(".tmp")]
    except OSError:
        return
    sound.clear()
    if files:
        import subprocess              # (rarely needed: not worth its memory from the start)
        try:
            subprocess.run([SOUND_TOOL, "back", *files], timeout=5, stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError) as e:
            log(f"[warn] couldn't put sound back: {e}")


# ---------------------------------------------------------------------------
# The clipboard: what you copy stays with the app you copied it in, which hands it over
# when you paste. If that app is frozen, the app you paste in waits for it. So the app
# keeps running a while after you copy something in it (PASTE_FOR).
# ---------------------------------------------------------------------------

class ClipboardWatch:
    """Hears from KWin that you copied something, the way clipboard managers do: just enough
    of the Wayland protocol for that. What you copied is never asked for."""
    MANAGERS = ("ext_data_control_manager_v1", "zwlr_data_control_manager_v1")

    def __init__(self, path, copied):
        self.copied, self.data, self.found = copied, b"", {}
        self.settled = False                      # (what was copied before we came isn't news)
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.connect(path)
        self.sock.setblocking(False)
        self.send(1, 1, struct.pack("=I", 2))     # wl_display.get_registry -> object 2
        self.send(1, 0, struct.pack("=I", 3))     # wl_display.sync -> object 3: all listed
        self.source = GLib.io_add_watch(self.sock.fileno(), GLib.PRIORITY_DEFAULT,
                                        GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR, self.readable)

    def send(self, obj, opcode, args=b""):
        self.sock.sendall(struct.pack("=II", obj, (8 + len(args)) << 16 | opcode) + args)

    def bind(self, interface, new_id):
        name = interface.encode() + b"\0"
        name = struct.pack("=I", len(name)) + name.ljust(-(-len(name) // 4) * 4, b"\0")
        self.send(2, 0, struct.pack("=I", self.found[interface]) + name + struct.pack("=II", 1, new_id))

    def readable(self, *_):
        try:
            news = self.sock.recv(65536)
        except BlockingIOError:
            return GLib.SOURCE_CONTINUE
        except OSError:
            news = b""
        if not news:                              # KWin is gone (you logged out)
            self.close(True)
            return GLib.SOURCE_REMOVE
        self.data += news
        try:
            while len(self.data) >= 8:
                obj, head = struct.unpack_from("=II", self.data)
                size = head >> 16
                if size < 8 or len(self.data) < size:
                    break
                args, self.data = self.data[8:size], self.data[size:]
                self.event(obj, head & 0xffff, args)
        except (OSError, struct.error, ValueError) as e:
            log(f"[warn] clipboard: {e!r}")
            self.close(True)
            return GLib.SOURCE_REMOVE
        return GLib.SOURCE_CONTINUE

    def event(self, obj, opcode, args):
        if obj == 1 and opcode == 0:              # wl_display.error
            raise ValueError(f"KWin says: {args[12:].split(bytes(1))[0].decode(errors='replace')}")
        if obj == 2 and opcode == 0:              # wl_registry.global: name, interface, version
            name, length = struct.unpack_from("=II", args)
            self.found.setdefault(args[8:8 + length - 1].decode(), name)
        elif obj == 3:                            # that was everything KWin has
            manager = next((m for m in self.MANAGERS if m in self.found), None)
            if manager is None or "wl_seat" not in self.found:
                raise ValueError("KWin doesn't offer it here")
            self.bind("wl_seat", 4)
            self.bind(manager, 5)
            self.send(5, 1, struct.pack("=II", 6, 4))   # get_data_device(object 6, the seat)
            self.send(1, 0, struct.pack("=I", 7))       # sync -> object 7: told what's there now
        elif obj == 7:
            self.settled = True
        elif obj == 6 and opcode in (1, 3):       # selection (1), or the middle-click one (3)
            offer = struct.unpack("=I", args)[0]
            if offer:
                self.send(offer, 1)               # (destroy it: all we wanted to know)
                if opcode == 1 and self.settled:
                    self.copied()

    def close(self, removed=False):
        if not removed:
            GLib.source_remove(self.source)
        self.sock.close()
        if clip["watch"] is self:
            clip["watch"] = None


def watch_clipboard():
    """Start hearing about copies, in this login."""
    if clip["watch"] is not None:
        clip["watch"].close()
    if PASTE_FOR <= 0:
        return
    display = session_environment().get("WAYLAND_DISPLAY")
    if display:
        try:
            clip["watch"] = ClipboardWatch(os.path.join(RUN_DIR, display), on_copy)
        except OSError as e:
            log(f"[warn] clipboard: {e}")


def on_copy():
    """You copied something: in the app you were using just now (note_used() works out which)."""
    with lock:
        if clip["scope"] is not None:
            arm_recheck(FREEZE_DELAY)      # (the app you copied from before needn't wait now)
        clip.update(at=time.monotonic(), scope=None)


def note_used(data):
    """The windows you used last, as the KWin script says: [[process id, ms ago], ...]."""
    used = data.get("used") if isinstance(data, dict) else None
    if clip["scope"] is not None or clip["at"] < 0 or not isinstance(used, list):
        return
    ago = (time.monotonic() - clip["at"]) * 1000
    try:
        pid = next((int(u[0]) for u in used if float(u[1]) >= ago - 300), None)
    except (IndexError, TypeError, ValueError):
        return
    clip["scope"] = (scope_of(pid) if pid else None) or "?"


def paste_until(name):
    """Until when an app stays awake because you copied something in it (0: it doesn't)."""
    return clip["at"] + PASTE_FOR if name == clip["scope"] else 0.0


def span(seconds):
    """90 -> '1 min 30 s'."""
    seconds = int(seconds)
    if seconds < 60:
        return f"{seconds} s"
    if seconds < 3600:
        return f"{seconds // 60} min" + (f" {seconds % 60} s" if seconds % 60 else "")
    return f"{seconds // 3600} h" + (f" {seconds % 3600 // 60} min" if seconds % 3600 // 60 else "")


def short(s, n=34):
    s = " ".join(s.split())
    return s if len(s) <= n else s[:n - 1] + "…"


def explain():
    """Human-readable reason for every app's state (for `savestate why`)."""
    with lock:
        wins, cur = list(last_windows), last_current
        now = time.monotonic()
        frozen_now = {n: dict(st) for n, st in frozen.items()}
        moving = set(swaps)
        excl, rule_list = exclusions(), rules()
        paused = os.path.exists(PAUSE_FILE)
        groups = {}
        for pid, vis, desks, cls, cap, main, kind, full, _ids, _wid, small, app in wins:
            name = scope_of(pid)
            g = groups.setdefault(name or f"pid:{pid}", {"scope": name, "pid": pid, "wins": []})
            tag = cls if kind == "normal" else f"{cls} {kind}"
            if full:
                tag += " fullscreen"
            if small:
                tag += " minimized"
                vis = vis and not (name and app_rules(name, rule_list).get("freeze-minimized"))
            g["wins"].append((vis, desks, tag, cap, main, everywhere_rule(cls, app) if main else None))
        rows = []
        for key, g in groups.items():
            name = g["scope"]
            mains = [w for w in g["wins"] if w[4]]
            if name is None and not mains:
                continue  # desktop parts (panels, wallpaper): not apps, never frozen
            if name is None:
                label, state = (g["wins"][0][2] or key), "running"
                why = f"not started as an app (lives in {cgroup_tail(g['pid'])})"
            else:
                label = app_word(name)
                state = "FROZEN" if is_frozen(name) else "running"
                hit, comp = on_list(name, excl), critical_in(name)
                rule = next((w[5] for w in mains if w[5]), None)
                if hit:
                    why = f'on never-freeze list ("{hit}")'
                elif name in kept:
                    why = "kept running (Meta+K)"
                elif comp:
                    why = f"contains {comp} (desktop part!)"
                elif any(v and d == "All desktops" for v, d, _, _, m, _r in g["wins"] if m):
                    why = "pinned to all desktops" + (" (rules.txt)" if rule == "all" else "")
                elif any(v for v, _, _, _, m, _r in g["wins"] if m):
                    why = "has a window on this desktop"
                elif any(v for v, _, _, _, m, _r in g["wins"] if not m):
                    why = "has a menu/popup/overlay on screen"
                elif paused:
                    why = "savestate is paused"
                elif sound_stuck(name):
                    why = "frozen, it would hold up all other sound"
                elif name in pending:
                    left = max(0, freeze_due(name, pending[name], rule_list) - now)
                    why = ("freezing in a moment" if left < 5 else
                           f"opened at login, freezes in {span(left)}" if apps[name]["settle"] > now else
                           f"freezes in {span(left)} (rules.txt)")
                elif grace.get(name, 0) > now:
                    why = "woken a moment ago, awake for a few seconds"
                elif paste_until(name) > now:
                    why = f"you copied something in it: awake {span(paste_until(name) - now)} to paste it"
                elif all(v is False and "minimized" in t for v, _, t, _, m, _r in g["wins"] if m):
                    why = "all its windows are minimized (rules.txt)"
                else:
                    why = "all its windows are on other desktops"
                tags = []
                if name in moving:
                    tags.append("moving to swap")
                elif name in frozen_now and frozen_now[name]["reclaimed"]:
                    tags.append("moved to swap")
                if app_rules(name, rule_list).get("keep-in-ram") and name in frozen_now:
                    tags.append("kept in RAM by rules.txt")
                if tags:
                    why += f" ({', '.join(tags)})"
            shown = mains + [w for w in g["wins"] if not w[4] and w[0]]  # + on-screen extras
            where = "; ".join(f"{d or '?'}: [{c}] {short(t)}" for _, d, c, t, _, _r in shown) or "(popups only)"
            rows.append((state != "FROZEN", label.lower(), label, state, why, where))
        rows.sort()
    out = [f"You're on: {cur or '?'}" + ("    (savestate is PAUSED)" if paused else "")]
    left = int(restore["until"] - time.monotonic())
    if left > 0:
        out.append(f"Putting reopened windows back on their desktops ({left} s left)")
    if time.monotonic() < ending["until"]:
        out.append("Your session is ending: nothing is frozen so apps can save and close")
    out.append("")
    out.append(f"{'APP':<26} {'STATE':<8} {'WHY':<44} WINDOWS (desktop: [class] title)")
    for *_, label, state, why, where in rows:
        out.append(f"{short(label, 26):<26} {state:<8} {why:<44} {where}")
    if not rows:
        out.append("(no window report from KWin yet: switch desktops once)")
    return "\n".join(out)

# ---------------------------------------------------------------------------
# Desktop memory: remember which desktop each window is on, and put reopened
# windows back after you log in.
# ---------------------------------------------------------------------------

def schedule_save(delay):
    """Write layout.json in `delay` seconds; an earlier planned write wins."""
    due = time.monotonic() + delay
    if save_timer["id"]:
        if save_timer["due"] <= due:
            return
        GLib.source_remove(save_timer["id"])
    save_timer["id"] = GLib.timeout_add_seconds(delay, _save_now)
    save_timer["due"] = due


def _save_now():
    save_timer["id"] = 0
    save_layout()
    return GLib.SOURCE_REMOVE


def save_layout():
    """Write layout.json; True if it was written. Only once KWin has reported windows to
    this run of the service: one that hasn't (e.g. restarted after the session crashed,
    before you logged in again) knows nothing about your windows, and the layout saved
    during the session is what should come back."""
    with lock:
        if not last_report[0]:
            return False
        data = {"version": 1, "saved_at": time.time(), "session_end": session_end[0],
                "asleep": asleep["since"], "desktops": desktops_now,
                "windows": sorted(tracked.values(), key=lambda e: e["order"])}
    try:
        os.makedirs(CONF_DIR, exist_ok=True)
        tmp = LAYOUT_FILE + ".tmp"
        with open(tmp, "w") as f:
            json.dump(data, f, indent=1)
        os.replace(tmp, LAYOUT_FILE)
        return True
    except OSError as e:
        log(f"[warn] couldn't save {LAYOUT_FILE}: {e}")
        return False


def track(windows, desks, scopes=None):
    """Keep the remembered layout in step with what KWin reports."""
    if desks:
        desktops_now[:] = desks
    if scopes is None:
        scopes = scopes_by_pid(windows)
    if session_end[0] is not None and time.monotonic() >= ending["until"]:
        session_end[0] = None          # (a logout that didn't go through after all)
    now = time.time()
    moved = renamed = False            # moved: opened/closed/changed desktop; renamed: title only
    seen = set()
    for pid, _vis, label, cls, cap, _main, kind, _full, ids, wid, _small, app in windows:
        if kind != "normal" or not wid:
            continue
        seen.add(wid)
        m = FLOORP_SCOPE_RE.match(scopes.get(pid) or "")
        where = {"cls": cls.lower(), "desktops": list(ids), "all": label == "All desktops",
                 "floorp": int(m.group(1)) if m else None, "app": app}
        e = tracked.get(wid)
        if e is None:
            order_counter[0] += 1
            tracked[wid] = dict(where, title=cap, removed_at=None, order=order_counter[0])
            moved = True
        elif e["removed_at"] is not None or any(e.get(k) != v for k, v in where.items()):
            e.update(where, title=cap, removed_at=None)
            moved = True
        elif e["title"] != cap:
            e["title"] = cap
            renamed = True
    for wid, e in tracked.items():
        if wid not in seen and e["removed_at"] is None:
            e["removed_at"] = now      # closed (or the session is ending)
            moved = True
    if session_end[0] is None:         # forget windows you closed a while ago
        for wid in [w for w, e in tracked.items()
                    if e["removed_at"] is not None and now - e["removed_at"] > CLOSED_KEEP]:
            del tracked[wid]
            moved = True
    if moved:
        schedule_save(SAVE_SOON)
    elif renamed:
        schedule_save(SAVE_LATER)


def kwin_identity():
    """(key, age) of the running KWin: its pid + start time, and seconds since it
    started; (None, None) if it isn't up. A new login always means a new KWin."""
    try:
        pid = int(session_bus.call_blocking(
            "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
            "GetConnectionUnixProcessID", "s", ("org.kde.KWin",)))
        with open(f"/proc/{pid}/stat") as f:
            start = int(f.read().rsplit(")", 1)[1].split()[19])   # field 22, in clock ticks
        with open("/proc/uptime") as f:
            uptime = float(f.read().split()[0])
        return f"{pid}:{start}", max(0.0, uptime - start / os.sysconf("SC_CLK_TCK"))
    except Exception:
        return None, None


def on_kwin_owner_changed(_name, _old, _new):
    kwin["recheck"] = True             # KWin went away or (re)appeared


def check_login():
    """Called before handling KWin's reports: notice when this is a new login."""
    if not kwin["recheck"]:
        return
    key, age = kwin_identity()
    if key is None:
        return                         # KWin not on the bus right now: look again next time
    kwin["recheck"] = False
    if key == kwin["key"]:
        return
    lost = ""
    if kwin["key"] is not None:        # we kept running while you logged out and back in
        log("new login: starting fresh")
        lost = "" if session_end[0] else "crash"     # (or KWin went down in the middle of one)
        start_fresh_session()
        give_bus_room()
    kwin["key"] = key
    restore.update(login=time.clock_gettime(time.CLOCK_BOOTTIME) - age,
                   settle=time.monotonic() + RESTORE_WINDOW - age)
    load_restore(key, age, lost)
    watch_clipboard()


def start_fresh_session():
    """You logged out and back in while the service kept running: save the session
    that ended (it's what gets restored) and forget everything about it."""
    if session_end[0] is None:
        session_end[0] = last_report[0] or time.time()
    save_layout()
    thaw_ours("new login")
    set_kept(list(kept), False)
    for state in (protected, grace, tracked, drain_logged, apps):
        state.clear()
    desktops_now[:] = []
    ending["until"] = 0.0
    session_end[0] = None
    clip.update(at=-1e9, scope=None)
    restore.update(until=0.0, late=0.0, pool=[], saved_desktops=[], floorp=[],
                   claimed=set(), assigned={}, placed=set(), lost="")
    if floorp_timer["id"]:             # the old login's Floorp relaunch is moot now
        GLib.source_remove(floorp_timer["id"])
        floorp_timer["id"] = 0


def load_restore(key, age=0.0, lost=""):
    """A login we haven't restored yet (KWin started `age` seconds ago): load the
    last session's layout. lost: how that session ended, if we know it ended badly."""
    if not RESTORE:
        report["restore"] = "turned off (SAVESTATE_RESTORE_LAYOUT=0)"
        return
    try:
        with open(RESTORED_MARK) as f:
            done_for = f.read().strip()
    except OSError:
        done_for = ""
    if done_for == key:                # the service restarted within this login
        report["restore"] = "already done for this login (the service was restarted)"
        log(f"restore: {report['restore']}")
        return
    try:
        os.makedirs(RUN_DIR, exist_ok=True)
        with open(RESTORED_MARK, "w") as f:
            f.write(key)
    except OSError:
        pass
    if age > RESTORE_WINDOW:           # e.g. started by an update in the middle of a session
        since = f"{int(age // 3600)} h" if age >= 7200 else f"{int(age // 60)} min"
        report["restore"] = (f"not needed: the service started {since} after you logged in "
                             "(an update or a manual start)")
        log(f"restore: {report['restore']}")
        return
    try:
        with open(LAYOUT_FILE, encoding="utf-8", errors="replace") as f:
            data = json.load(f)
        windows = data.get("windows") or []
    except (OSError, ValueError, AttributeError):
        report["restore"] = "nothing was saved from your last session"
        log(f"restore: {report['restore']}")
        return
    end = data.get("session_end") or data.get("saved_at") or 0
    pool = []
    for e in windows:
        if not isinstance(e, dict) or not e.get("cls"):
            continue
        ra = e.get("removed_at")
        if ra is None or end - ra <= CLOSED_KEEP:
            pool.append(dict(e, used=False))
    if not pool:
        report["restore"] = "nothing to put back (no windows were open at the end of your last session)"
        log(f"restore: {report['restore']}")
        return
    lost = lost or ("sleep" if data.get("asleep") else "" if data.get("session_end") else "crash")
    restore["pool"] = pool
    restore["saved_desktops"] = data.get("desktops") or []
    restore["floorp"] = floorp_profiles(pool)
    restore["until"] = time.monotonic() + RESTORE_WINDOW - age
    restore["late"] = restore["until"] + RESTORE_LATE
    restore["lost"] = lost
    report["restore"] = f"putting back {len(pool)} window(s) from your last session"
    log(f"restore: {len(pool)} window(s) from your last session"
        + {"sleep": ", which the computer didn't wake up to", "crash": ", which broke off"}.get(lost, "")
        + (f", Floorp for desktops {restore['floorp']}" if restore["floorp"] else ""))
    if restore["floorp"]:
        # Plasma launches Floorp once after login, and that opens all of them (see
        # floorp_restore_next). If Plasma isn't going to, open them right away.
        plan_floorp_relaunch(0 if plasma_reopens_floorp() is False else FLOORP_RELAUNCH_AFTER - age)
    if lost:                           # Plasma's own list of apps to reopen may be an old one
        GLib.timeout_add_seconds(max(1, round(OFFER_AFTER - age)), offer_reopen)


def floorp_profiles(pool):
    """Floorp profiles to reopen: the per-desktop copies that had windows, and, with
    per-desktop Floorp set up, Desktop 1's (your own profile) if it had any."""
    nums = {e["floorp"] for e in pool if e.get("floorp")}
    if os.path.exists(FLOORP_CONF) and any(e["cls"] in FLOORP_CLASSES and not e.get("floorp")
                                           for e in pool):
        nums.add(1)
    return sorted(nums)


def plasma_reopens_floorp():
    """Is Floorp on the list of apps Plasma relaunches at this login? None if unknown."""
    try:
        with open(PLASMA_RESTORE_LIST, encoding="utf-8", errors="replace") as f:
            return any(ln.startswith("appId=") and "floorp" in ln.lower() for ln in f)
    except OSError:
        return None


def plan_floorp_relaunch(delay):
    """Open the remembered Floorp profiles nobody has opened yet, `delay` s from now."""
    if floorp_timer["id"]:
        GLib.source_remove(floorp_timer["id"])
    floorp_timer["id"] = GLib.timeout_add_seconds(max(1, round(delay)), _relaunch_floorp)


def _relaunch_floorp():
    floorp_timer["id"] = 0
    launch_missing_floorp()
    return GLib.SOURCE_REMOVE


def words(s):
    return set(re.findall(r"\w+", (s or "").lower()))


def title_score(saved, now):
    if saved and saved == now:
        return 3
    a, b = words(saved), words(now)
    if a and b and len(a & b) / len(a | b) >= 0.5:
        return 2
    return 1


def target_for(e):
    """Where a remembered window belongs: "all", a desktop id (several with commas between
    them if it was on several), or "" (anywhere)."""
    if e.get("all"):
        return "all"
    now, saved = [d[0] for d in desktops_now], [d[0] for d in restore["saved_desktops"]]
    want = e.get("desktops") or []
    there = [i for i in want if i in now] if now else want
    if not there:                      # the desktops were recreated: the same positions
        there = [now[saved.index(i)] for i in want if i in saved and saved.index(i) < len(now)]
    return ",".join(there if report["script_level"] >= 5 else there[:1])   # (older scripts: just one)


def restore_active():
    """Still putting reopened windows back? Ends after RESTORE_WINDOW (RESTORE_LATE more for
    apps that are slow to open their first window), or as soon as every remembered window
    is back and no guess is waiting for its real title."""
    now = time.monotonic()
    if now > max(restore["until"], restore["late"]):
        return False
    unfinished = any(not e["used"] for e in restore["pool"]) or \
        (now <= restore["until"] and any(score < 3 for _e, score in restore["assigned"].values()))
    if not unfinished:
        restore.update(until=0.0, late=0.0)
        report["restore"] = f"done: all {len(restore['pool'])} remembered window(s) put back"
        log("restore: every remembered window is back in place")
    return unfinished


def slow_starter(pid, wid):
    """Is this the first window of an app the login opened, only slow to show it?"""
    if wid in restore["assigned"]:
        return True                    # (one we've placed: its title may say more now)
    start = started_at(pid)
    return (start is not None and restore["login"] is not None
            and start <= restore["login"] + RESTORE_WINDOW
            and not any(w[0] == pid and w[6] == "normal" and w[9] != wid for w in last_windows))


def place(pid, cls, title, wid, refine):
    """Where should this newly opened window go? Desktop ids, "all", "" (leave it), "wait"
    (ask again when its title changes) or "done" (restoring is over: the KWin script
    stops asking)."""
    with lock:
        check_login()
        if not restore_active():
            return "done"
        if time.monotonic() > restore["until"] and not slow_starter(int(pid), wid):
            return ""
        target = _place(pid, cls, title, wid, refine)
        if target and target != "wait":
            restore["placed"].add(wid)
        return target


def generic_title(title, titles):
    """True if `title` can't tell an app's windows apart: empty, or just the app name
    that its other windows' titles end with ("Ablaze Floorp" next to "Some video -
    YouTube — Ablaze Floorp"), as a browser window shows until its page is back."""
    title = (title or "").strip()
    if not title:
        return True
    app_name_at_end = re.compile(r"\s[-–—|·:]\s" + re.escape(title) + "$")
    return any(app_name_at_end.search(t or "") for t in titles)


def _place(pid, cls, title, wid, refine):
    """Work out the destination of one window (see place())."""
    m = FLOORP_SCOPE_RE.match(scope_of(int(pid)) or "")
    copy = int(m.group(1)) if m else None         # a per-desktop Floorp: its own desktop, unless...
    home = desktops_now[copy - 1][0] if copy and copy <= len(desktops_now) else ""
    cls = (cls or "").lower()
    pool = [e for e in restore["pool"] if (e.get("floorp") == copy if copy else
                                           e["cls"] == cls and not e.get("floorp"))]
    unsure = generic_title(title, [e.get("title") for e in pool])
    cur = restore["assigned"].get(wid)
    if cur is None:                # not placed yet
        cands = [e for e in pool if not e["used"]]
        if not cands:
            return "" if refine else home
        if unsure and len({target_for(e) for e in cands}) > 1:
            return "wait" if not home else "" if refine else home   # its title doesn't say which one it is yet
        best = max(cands, key=lambda e: (title_score(e.get("title"), title), -e.get("order", 0)))
        best["used"] = True
        sure = len({target_for(e) for e in pool}) == 1     # (they were all together: no title matters)
        restore["assigned"][wid] = (best, 3 if sure else title_score(best.get("title"), title))
        t = target_for(best) or home   # (...you had moved this window of it elsewhere)
        log(f"place  {cls}: '{short(title, 40)}' -> {desktop_name(t)}")
        return t
    if refine and not unsure and cur[1] < 3:   # the app set its real title: fix a guess
        if cur[0].get("title") == title:          # our guess was right after all
            restore["assigned"][wid] = (cur[0], 3)
            return target_for(cur[0])
        exact = next((e for e in pool if e is not cur[0] and e.get("title") == title), None)
        if exact is None:
            return ""
        owner = next((w for w, (e, _sc) in restore["assigned"].items() if e is exact), None)
        if owner is not None:
            if restore["assigned"][owner][1] >= 3:
                return ""                        # that one is taken for sure
            restore["assigned"][owner] = (cur[0], 1)   # swap guesses
        else:
            cur[0]["used"] = False
            exact["used"] = True
        restore["assigned"][wid] = (exact, 3)
        log(f"place  {cls}: '{short(title, 40)}' -> {desktop_name(target_for(exact))}")
        return target_for(exact)
    return ""


def desktop_name(did):
    if did == "all":
        return "all desktops"
    names = {d[0]: d[1] for d in desktops_now}
    return ", ".join(names.get(i, i) for i in did.split(",")) or "(stays)"


def floorp_restore_next():
    """Plasma is launching Floorp after login: hand it the first remembered profile
    and open the others alongside."""
    with lock:
        check_login()
        if not restore_active() or time.monotonic() > restore["until"]:
            return ""
        conf = read_floorp_conf()
        for n in restore["floorp"]:
            if n in restore["claimed"]:
                continue
            restore["claimed"].add(n)
            if conf and floorp_running(n, conf):
                continue               # already open: a new window there would be extra
            log(f"restore {floorp_label(n)}")
            plan_floorp_relaunch(0)
            return str(n)
        return ""


def floorp_label(n):
    return "Floorp for desktop 1 (your own profile)" if n == 1 else f"Floorp copy for desktop {n}"


def session_environment():
    """The desktop session's environment as systemd has it now (this service may have
    started before Plasma finished setting it up), on top of our own."""
    env = dict(os.environ)
    try:
        for kv in session_bus.call_blocking(
                "org.freedesktop.systemd1", "/org/freedesktop/systemd1",
                "org.freedesktop.DBus.Properties", "Get", "ss",
                ("org.freedesktop.systemd1.Manager", "Environment"), timeout=3):
            k, sep, v = str(kv).partition("=")
            if sep:
                env[k] = v
    except Exception:
        pass
    return env


def read_floorp_conf():
    conf = {}
    try:
        with open(FLOORP_CONF) as f:
            for ln in f:
                if "=" in ln:
                    k, v = ln.strip().split("=", 1)
                    conf[k] = v.strip().strip("'\"")
    except OSError:
        pass
    return conf


def floorp_running(n, conf):
    d = conf.get("FLOORP_MAIN_DIR") if n == 1 else \
        os.path.join(conf.get("FLOORP_ROOT", ""), "savestate-profiles", f"desktop-{n}")
    if not d or not os.path.isdir(d):
        return True                    # can't tell / doesn't exist: don't launch
    try:
        with open(os.path.join(d, ".parentlock"), "a") as f:
            fcntl.lockf(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.lockf(f, fcntl.LOCK_UN)
        return False
    except OSError:
        return True


def read_kde_entry(path, group, key):
    """(value or None, whether it's locked with [$i]) for one entry of a KDE config file."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
    except OSError:
        return None, False
    value, locked, here, first = None, False, None, True
    for ln in lines:
        s = ln.strip()
        if not s or s.startswith("#"):
            continue
        if s.startswith("["):
            if s == "[$i]" and first:             # the whole file is locked
                locked = True
            else:
                m = re.fullmatch(r"\[([^\]]*)\](\[\$i\])?", s)
                here = m.group(1) if m else None
                if here == group and m.group(2):
                    locked = True                 # the whole group is locked
            first = False
            continue
        first = False
        if here != group or "=" not in s:
            continue
        name, val = s.split("=", 1)
        name, _, flags = name.strip().partition("[")
        if name.rstrip() != key or (flags and not flags.startswith("$")):
            continue                              # another key, or a translation (key[de]=)
        value = val.strip()
        if flags.startswith("$i"):
            locked = True
    return value, locked


def kde_setting(name, group, key, env=None):
    """A KDE setting the way KDE reads it: your own file over the defaults in
    XDG_CONFIG_DIRS (where CachyOS keeps its own), unless one of those locks it. None if
    it isn't set anywhere."""
    env = os.environ if env is None else env
    dirs = [env.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")]
    dirs += [d for d in (env.get("XDG_CONFIG_DIRS") or "/etc/xdg").split(":") if d]
    value = None
    for d in reversed(dirs):           # the least important first: each next one overrides it
        found, locked = read_kde_entry(os.path.join(d, name), group, key)
        if found is not None:
            value = found
        if locked:                     # ...unless this one locks it
            break
    return value


def login_mode():
    """What Plasma does at login: restorePreviousLogout, restoreSavedSession or
    emptySession. Read the way Plasma reads it (CachyOS, for one, starts with an empty
    session in its own defaults, under XDG_CONFIG_DIRS)."""
    return kde_setting("ksmserverrc", "General", "loginMode", session_environment()) \
        or "restorePreviousLogout"


def plasma_restores_sessions():
    return login_mode() != "emptySession"


def launch_missing_floorp():
    """Open the remembered Floorp profiles that nobody has opened yet."""
    if not restore["floorp"] or not plasma_restores_sessions():
        return
    conf = read_floorp_conf()
    if not conf:
        return
    env = None
    for n in restore["floorp"]:
        with lock:
            if n in restore["claimed"]:
                continue
            restore["claimed"].add(n)
        if floorp_running(n, conf):
            continue
        env = env or session_environment()
        try:
            spawn_detached([FLOORP_LAUNCHER], dict(env, SAVESTATE_FLOORP_DESKTOP=str(n)))
            log(f"restore {floorp_label(n)} (opened by the service)")
        except OSError as e:
            log(f"[warn] couldn't open {floorp_label(n)}: {e}")


# ---------------------------------------------------------------------------
# After a session that broke off (a crash, or a sleep the computer didn't wake up from):
# Plasma reopens the apps it noted at your last logout, which may be other ones. So if apps
# you had open aren't back, offer to open them (or: savestate reopen).
# ---------------------------------------------------------------------------

def missing_apps():
    """The apps that were open at the end of the last session and aren't now: {menu entry:
    (its name, its file)}."""
    try:
        running = {app_id(n) for n in os.listdir(APP_SLICE)}
    except OSError:
        running = set()
    running |= {str(x).lower() for e in tracked.values() if e["removed_at"] is None
                for x in (e["cls"], e.get("app") or "")}
    left_out = re.split("[,:]", (kde_setting("ksmserverrc", "General", "excludeApps",
                                             session_environment()) or "").lower())
    out = {}
    for e in restore["pool"]:
        app = e.get("app") or ""
        if (not app or app in out or e["used"] or e.get("removed_at") is not None
                or (e["cls"] in FLOORP_CLASSES and os.path.exists(FLOORP_CONF))
                or {app.lower(), e["cls"]} & (running | set(left_out))):
            continue                   # (closed before the end; Floorp: see launch_missing_floorp())
        entry = desktop_entry(app)
        if entry and entry[2] and not entry[3]:
            out[app] = (entry[0], entry[2])
    return out


def offer_reopen():
    """Some seconds after such a login: are apps missing? Then a notification says so."""
    with lock:
        gone = missing_apps() if login_mode() == "restorePreviousLogout" else {}
        if not gone:
            return GLib.SOURCE_REMOVE
        names = ", ".join(name for name, _file in gone.values())
        log(f"restore: not reopened after the session that broke off: {names} (savestate reopen opens them)")
    why = ("The computer didn't wake up from sleep" if restore["lost"] == "sleep"
           else "Your last session broke off")
    offer["id"] = notify(f"{why}: not everything is open again", names, icon="view-refresh", timeout=0,
                         actions=["reopen", "Open them where they were"])
    if offer["id"]:
        for signal_name, fn in (("ActionInvoked", on_notification), ("NotificationClosed", on_notification)):
            offer["match"].append(session_bus.add_signal_receiver(
                fn, signal_name=signal_name, dbus_interface="org.freedesktop.Notifications",
                path="/org/freedesktop/Notifications"))
    return GLib.SOURCE_REMOVE


def on_notification(nid, what=None):
    """That notification was clicked, or it's gone."""
    if int(nid) != offer["id"]:
        return
    offer["id"] = 0
    while offer["match"]:
        offer["match"].pop().remove()
    if what == "reopen":
        reopen()


def reopen():
    """Open the apps that aren't back, on the desktops they were on. Returns their names."""
    with lock:
        gone = missing_apps()
        if not gone:
            return []
        restore["until"] = time.monotonic() + RESTORE_WINDOW     # (their windows go back, too)
        restore["late"] = restore["until"] + RESTORE_LATE
        restore["login"] = time.clock_gettime(time.CLOCK_BOOTTIME)
        restore["settle"] = restore["until"]
    ask_report()                       # (and the KWin script asks where windows go, again)
    env = session_environment()
    for app, (name, file) in gone.items():
        unit = f"app-{escape(app)}-{os.urandom(8).hex()}.scope"
        try:
            spawn_detached(["systemd-run", "--user", "--scope", "--collect", "--quiet", "--slice=app.slice",
                            f"--unit={unit}", "gio", "launch", file], env)
            log(f"reopen {name}")
        except OSError as e:
            log(f"[warn] couldn't open {name}: {e}")
    return [name for name, _file in gone.values()]


def spawn_detached(argv, env, on_exit=None):
    """Start a program in its own session with no input or output, and have GLib collect
    its exit status whenever it ends (no zombie left behind for the rest of the login),
    then call on_exit(pid, status) if given."""
    try:
        pid = os.posix_spawnp(argv[0], argv, env, setsid=True,
                              setsigdef=(signal.SIGPIPE, signal.SIGXFSZ),   # as Python set them
                              file_actions=[(os.POSIX_SPAWN_OPEN, 0, os.devnull, os.O_RDONLY, 0),
                                            (os.POSIX_SPAWN_OPEN, 1, os.devnull, os.O_WRONLY, 0),
                                            (os.POSIX_SPAWN_OPEN, 2, os.devnull, os.O_WRONLY, 0)])
    except NotImplementedError:        # a Python built without setsid there: the long way
        import subprocess
        p = subprocess.Popen(argv, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
        if on_exit is None:
            return p.pid               # (subprocess collects it itself)

        def ended(pid, status, *_):
            p.returncode = os.waitstatus_to_exitcode(status)   # (GLib collected it, not subprocess)
            on_exit(pid, status)
        GLib.child_watch_add(GLib.PRIORITY_DEFAULT, p.pid, ended)
        return p.pid
    GLib.child_watch_add(GLib.PRIORITY_DEFAULT, pid, on_exit or (lambda *_: None))
    return pid


def session_ending(on, why=""):
    """KDE is saving/closing the session or the machine is shutting down:
    unfreeze everything so apps can save their state and close properly."""
    with lock:
        changed()
        if on:
            first = time.monotonic() >= ending["until"]
            ending["until"] = time.monotonic() + ENDING_HOLD
            if first:
                log(f"session {why}: unfreezing everything so apps can save and close")
                if session_end[0] is None:
                    session_end[0] = time.time()
            thaw_ours(f"session {why}")
        else:
            if ending["until"]:
                log("session continues: freezing resumes")
            ending["until"] = 0.0
            session_end[0] = None
            apply(last_windows)
    if on:
        save_layout()
    return False


def on_monitor_message(_conn, msg):
    """Calls ksmserver makes to KWin while saving or ending the session, and calls that ask
    a program to do something now (see WAKING_CALLS).
    We only listen in: every message must be reported as handled, otherwise the
    D-Bus library answers it, and a listening ("monitor") connection that sends
    anything is disconnected by the bus."""
    try:
        interface = msg.get_interface()
        if interface == "org.kde.KWin.Session":
            member, args = msg.get_member(), msg.get_args_list()
            if member == "setState" and args:
                state = int(args[0])       # 0 normal, 1 saving, 2 quitting
                GLib.idle_add(session_ending, state != 0, "saving" if state == 1 else "ending")
            elif member in ("aboutToSaveSession", "quit"):
                GLib.idle_add(session_ending, True, "saving" if member != "quit" else "ending")
        elif frozen and interface in WAKING_CALLS:
            GLib.idle_add(on_call, str(msg.get_destination() or ""))
    except Exception as e:
        log(f"[warn] session monitor: {e!r}")
    return dbus.lowlevel.HANDLER_RESULT_HANDLED


def on_prepare_shutdown(starting, *_):
    if starting:
        session_ending(True, "shutting down")
        let_go()                       # (everything's thawed and saved: no need to wait for us)
    elif ending["until"]:              # it was called off
        session_ending(False)
        take_sleep_lock()


# Sleep and hibernation. If the computer doesn't wake up to this session again (an empty
# battery, a hibernation that can't be resumed), your next login should bring back what's
# open now, not what was open at your last logout. logind waits a few seconds for whoever
# asked it to: until this file is closed.

system_bus = [None]


def take_sleep_lock():
    if sleep_lock[0] is not None or system_bus[0] is None:
        return

    def taken(fd):
        if sleep_lock[0] is None and not ending["until"]:
            sleep_lock[0] = fd.take()  # (else it closes by itself)
            os.set_inheritable(sleep_lock[0], False)     # (not into programs started from here)

    def failed(e):
        log(f"[warn] can't have the computer wait before it sleeps ({e})")
    system_bus[0].call_async(
        "org.freedesktop.login1", "/org/freedesktop/login1", "org.freedesktop.login1.Manager",
        "Inhibit", "ssss", ("sleep:shutdown", "Desktop Save States",
                            "Saving which desktop your windows are on", "delay"), taken, failed)


def let_go():
    """We're done: the computer may sleep, or shut down, now."""
    if asleep["timer"]:
        GLib.source_remove(asleep["timer"])
        asleep["timer"] = 0
    if sleep_lock[0] is not None:
        os.close(sleep_lock[0])
        sleep_lock[0] = None


def _let_go_late():
    asleep["timer"] = 0
    let_go()
    return GLib.SOURCE_REMOVE


def on_prepare_sleep(starting, *_):
    if starting:
        with lock:
            asleep.update(since=time.time(), moving=[*swaps, *swap_queue])
            swap_queue.clear()
            for name in swaps:         # (nothing heavy while it goes down)
                stop_swap(name)
        saved = save_layout()
        log("going to sleep" + (": saved where your windows are" if saved else ""))
        if not (saved and save_plasma_session()):
            let_go()
        return
    with lock:
        asleep["since"] = None
        for state in frozen.values():
            state["checked"] = 0.0     # (still frozen? looked at with the next report)
        for name in asleep.pop("moving", ()):
            if name in frozen:
                queue_swap(name)
    log("awake again")
    let_go()                           # (in case it never went to sleep)
    take_sleep_lock()
    save_layout()
    reapply()


def save_plasma_session():
    """Have Plasma note which apps are open, as it does at logout (its next login reopens
    those). True if its helper is at it: the computer can sleep once that's done."""
    tool = next((t for t in PLASMA_SAVERS if os.access(t, os.X_OK)), None)
    if tool is None or not RESTORE or login_mode() != "restorePreviousLogout":
        return False
    try:
        # (if it ends only after the computer woke up again, there's a new lock by then)
        spawn_detached([tool], session_environment(), on_exit=lambda *_: asleep["since"] and let_go())
    except OSError as e:
        log(f"[warn] couldn't run {tool}: {e}")
        return False
    asleep["timer"] = GLib.timeout_add_seconds(SLEEP_SAVE_MAX, _let_go_late)
    return True


def watch_session_end():
    try:  # reboot, power off, sleep and hibernate, from anywhere
        system_bus[0] = dbus.SystemBus()
        for signal_name, fn, what in (("PrepareForShutdown", on_prepare_shutdown, "watch_shutdown"),
                                      ("PrepareForSleep", on_prepare_sleep, "watch_sleep")):
            system_bus[0].add_signal_receiver(fn, signal_name=signal_name,
                                              dbus_interface="org.freedesktop.login1.Manager")
            report[what] = True
        take_sleep_lock()
    except dbus.DBusException as e:
        log(f"[warn] can't watch for shutdown and sleep ({e})")
    try:  # KDE logout / restart from the menu, and what's asked of apps
        mon = dbus.SessionBus(private=True)
        mon.set_exit_on_disconnect(False)   # losing this connection must not stop the service
        rules_ = ["type='method_call',interface='org.kde.KWin.Session'"]
        for interface, members in WAKING_CALLS.items():
            rules_ += [f"type='method_call',interface='{interface}'" + (f",member='{m}'" if m else "")
                       for m in members or ("",)]
        mon.call_blocking("org.freedesktop.DBus", "/org/freedesktop/DBus",
                          "org.freedesktop.DBus.Monitoring", "BecomeMonitor", "asu", (rules_, 0))
        mon.add_message_filter(on_monitor_message)
        report["watch_logout"] = True
        return mon
    except dbus.DBusException as e:
        log(f"[warn] can't watch for logout ({e})")
        return None


# ---------------------------------------------------------------------------
# The KWin script
# ---------------------------------------------------------------------------

def ask_report():
    """Have the KWin script report now, and ask again where windows belong (its own shortcut,
    without a key, is how to reach it from here)."""
    try:
        msg = dbus.lowlevel.MethodCallMessage("org.kde.kglobalaccel", "/component/kwin",
                                              "org.kde.kglobalaccel.Component", "invokeShortcut")
        msg.append("DesktopSaveStateReport", signature="s")
        msg.set_no_reply(True)
        msg.set_auto_start(False)      # (nothing to ask if KWin isn't there)
        session_bus.send_message(msg)
    except Exception as e:
        log(f"[warn] couldn't ask KWin for a report: {e!r}")


def keep_everywhere(pid, cls, on):
    """Meta+Shift+K: the KWin script has put an app's windows on every desktop (or back on
    this one). Write that down as a rule, for when it opens next."""
    name = scope_of(int(pid)) or ""
    app = apps.get(name) or {"file": ""}
    kept_so = not FLOORP_SCOPE_RE.match(name) and open_everywhere(str(cls), app["file"], on)
    # (Floorp's copies all have the same name: one of them on every desktop, and they'd all be)
    osd((app_label(name) if name else str(cls)) + (": on every desktop" if on else ": only on this desktop")
        + (", also next time" if kept_so and on else ""))


def osd(text):
    """A short message in the middle of the screen, as Plasma shows for the volume."""
    try:
        session_bus.call_async("org.kde.plasmashell", "/org/kde/osdService", "org.kde.osdService",
                               "showText", "ss", ("window-pin", text), None, None)
    except Exception as e:
        log(f"[warn] {e!r}")


SCRIPT_MISSES = {          # what an older KWin script can't do, by its status
    "OLD": "desktops can't be remembered",
    "from before 1.3": "games going fullscreen aren't noticed",
    "from before 1.5": "private desktops aren't kept private",
    "from before 1.6": "rules for apps on several desktops don't work",
}


def script_misses(status):
    return next((v for k, v in SCRIPT_MISSES.items() if status.startswith(k)), "")


def note_script_version(wins, level=None):
    """Which KWin script is loaded: before 1.1 it sends no window ids (nothing can be
    remembered); before 1.3 it doesn't report windows going fullscreen (games); before
    1.5 it has no private desktops; before 1.6 it can't put apps on several desktops."""
    report["script_level"] = level if isinstance(level, int) else 0
    if not wins:
        return
    if report["script_level"] >= 5:
        status = "current"
    elif report["script_level"] >= 3:
        status = ("from before 1.6" if level == 4 else "from before 1.5") + \
            ": run 'savestate start' (or log out and in)"
    elif any(w[9] for w in wins):
        status = "from before 1.3: run 'savestate start' (or log out and in)"
    else:
        status = "OLD: run 'savestate start' or log out and in"
    if status != report["kwin_script"]:
        report["kwin_script"] = status
        changed()
        if status != "current":
            log("[warn] KWin is running an older Desktop Save States script: "
                + script_misses(status) + " until it's reloaded (savestate start, or log out and back in)")


def note_privacy(data):
    """What the KWin script says about private desktops: which there are (ids, names) and
    whether you've let screenshots and recordings see them for now."""
    p = data.get("private") if isinstance(data, dict) else None
    try:
        news = {"desktops": [[str(d[0]), str(d[1])] for d in (p or {}).get("desktops") or []],
                "shown": bool((p or {}).get("shown"))}
    except (AttributeError, IndexError, TypeError):
        return
    if news != privacy:
        privacy.update(news)
        changed(rev=True)


def doctor_report():
    """Everything `savestate doctor` needs from the service, as JSON."""
    bus = bus_health()                # D-Bus calls: not under the lock
    with lock:
        now = time.monotonic()
        restoring = restore_active() and now < restore["until"]    # (also notices "everything is back")
        status = report["restore"]
        if restoring:
            status = (f"in progress: {len(restore['placed'])} of {len(restore['pool'])} "
                      f"window(s) put back, {int(restore['until'] - now)} s left")
        elif restore["pool"] and not status.startswith("done"):
            status = (f"finished: {len(restore['placed'])} of {len(restore['pool'])} window(s) "
                      "put back (the others weren't reopened by Plasma)")
        if restore["lost"]:
            status += ("; the session before didn't come back from sleep" if restore["lost"] == "sleep"
                       else "; the session before broke off")
        open_windows = [e for e in tracked.values() if e["removed_at"] is None]
        try:
            with open(LAYOUT_FILE, encoding="utf-8", errors="replace") as f:
                saved = len(json.load(f).get("windows") or [])
        except (OSError, ValueError, AttributeError):
            saved = None
        return json.dumps({
            "version": VERSION, "kwin_script": report["kwin_script"],
            "remembering": len(open_windows),
            "desktops": len({d for e in open_windows for d in (e["desktops"] or ["all"])}),
            "saved_windows": saved, "restore": status, "restore_on": RESTORE,
            "watch_launches": report["watch_launches"], "watch_logout": report["watch_logout"],
            "watch_shutdown": report["watch_shutdown"], "watch_sleep": report["watch_sleep"],
            "clipboard": "off" if PASTE_FOR <= 0 else "on" if clip["watch"] else "no", "frozen": len(frozen),
            "paused": os.path.exists(PAUSE_FILE),
            "bus_watch": bus_watch_state(), "bus_drains": bus_watch["drains"], "bus": bus,
            "bus_peak": {k: bus_peak[k] for k in ("n", "at", "top")} if bus_peak["n"] else None,
            "bus_files": {k: bus_files[k] for k in ("high", "at", "text")} if bus_files["high"] else None,
            "swap": {"text": swap_text(), "when": SWAP_WHEN, "free": meminfo() or 0,
                     "low": memwatch["low"], "game": memwatch["game"],
                     "moved": sum(1 for st in frozen.values() if st["reclaimed"])},
            "rules": len(rules()),
            "private": {"desktops": [name for _id, name in privacy["desktops"]], "shown": privacy["shown"]}})


def bus_watch_state():
    """For doctor: off, "not yet" (nothing frozen so far), "queues" (the bus shows
    them) or "timer" (it doesn't: frozen apps read their messages regularly)."""
    if BUS_CHECK_EVERY <= 0:
        return "off"
    return {None: "not yet", True: "queues", False: "timer"}[bus_watch["stats"]]


def layout_text():
    """What will go back where after a restart (for `savestate layout`)."""
    with lock:
        names = {d[0]: d[1] for d in desktops_now}
        order = [d[1] for d in desktops_now] + ["All desktops"]
        groups = {}
        for e in sorted(tracked.values(), key=lambda e: e["order"]):
            if e["removed_at"] is not None:
                continue
            key = "All desktops" if e["all"] else \
                (", ".join(names.get(i, "?") for i in e["desktops"]) or "?")
            label = e["cls"] + (f" (Floorp copy {e['floorp']})" if e.get("floorp") else "")
            groups.setdefault(key, []).append(f"  {label}: {short(e['title'], 60)}")
        left = int(restore["until"] - time.monotonic())
        gone = [name for name, _file in missing_apps().values()] if restore["lost"] else []
    out = ["Desktop memory: " + ("ON" if RESTORE else "OFF (SAVESTATE_RESTORE_LAYOUT=0)")]
    if left > 0:
        out.append(f"Putting reopened windows back right now ({left} s left)")
    out += ["", "After a restart, these windows go back to their desktops:"]
    for key in sorted(groups, key=lambda k: order.index(k) if k in order else len(order)):
        out.append(f"{key}:")
        out += groups[key]
    if not groups:
        out.append("  (no windows yet: switch desktops once)")
    out += ["", "Apps come back only if Plasma reopens them (System Settings > Session >",
            "Desktop Session > On login, launch apps that were open)."]
    if gone:
        out += ["", "Your last session broke off, and these aren't open again: " + ", ".join(gone) + ".",
                "Open them with: savestate reopen"]
    return "\n".join(out)


_desktop_entries = {}


def desktop_entry(app):
    """(Name, Icon, file, whether it's hidden from menus) from an app's .desktop file, or
    None; remembered."""
    if app in _desktop_entries:
        return _desktop_entries[app]
    found = None
    dirs = [os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")]
    dirs += (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":")
    for d in dirs:
        path = os.path.join(d, "applications", f"{app}.desktop")
        entry, inside = {}, False
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                for line in f:
                    line = line.strip()
                    if line.startswith("["):
                        if inside:
                            break
                        inside = line == "[Desktop Entry]"
                    elif inside and "=" in line:
                        key, val = line.split("=", 1)
                        entry.setdefault(key.strip(), val.strip())
        except OSError:
            continue
        found = (entry.get("Name") or app, entry.get("Icon") or app, path,
                 "true" in (entry.get("NoDisplay", "").lower(), entry.get("Hidden", "").lower()))
        break
    _desktop_entries[app] = found
    return found


def app_entry(name):
    """An app's menu entry (see desktop_entry()), by its scope name: as KWin has it, or as its
    units are named, or its window class. (Its id, its id, "", False) if it has none."""
    app = apps.get(name) or {"file": "", "classes": ()}
    ids = [i for i in (menu_id(u) for u in units_of(name)) if i and i.lower() != NAMELESS]
    tries = [app["file"], *ids, *(app["classes"] or ())]
    for i in dict.fromkeys(t for t in tries if t):
        entry = desktop_entry(i)
        if entry:
            return entry
    plain_name = next((i for i in (*(app["classes"] or ()), *ids) if i), None) or app_id(name) or name
    return plain_name, plain_name, "", False


def overview():
    """Everything the panel widget's details show (JSON): RAM and swap, what's wrong,
    every app whose windows are all on other desktops (frozen, or why not), and the apps
    on several desktops. Only asked for while you're looking at them."""
    with lock:
        now = time.monotonic()
        rule_list = rules()
        excl = exclusions()
        paused = os.path.exists(PAUSE_FILE)
        ending_now = now < ending["until"]
        # scope -> [window class, [desktops], on this desktop, has a main window, on several, its rule]
        seen = {}
        for pid, vis, desks, cls, _cap, main, kind, _full, ids, _wid, small, app in last_windows:
            name = last_scopes.get(pid)
            if not name:
                continue
            e = seen.setdefault(name, ["", [], False, False, False, None])
            e[2] = e[2] or (vis and not (small and "freeze-minimized" in app_rules(name, rule_list)))
            if main:
                e[3] = True
                e[0] = e[0] or cls
                if desks and desks not in e[1]:
                    e[1].append(desks)
                if kind == "normal" and (desks == "All desktops" or len(ids) > 1):
                    e[4] = True
                    e[5] = e[5] or everywhere_rule(cls, app)
        found = []
        frozen_ram = frozen_swap = 0
        for name in set(frozen) | {n for n, e in seen.items() if e[3] and not e[2]}:
            state = frozen.get(name)
            desks = seen.get(name, ["", []])[1]
            entry = app_entry(name)
            ram, swap = app_int(name, "memory.current"), app_int(name, "memory.swap.current")
            if state is not None:
                st, why = ("swapping" if name in swaps else "swapped" if state["reclaimed"]
                           else "frozen"), ""
                frozen_ram += ram
                frozen_swap += swap
            else:
                st, why = why_running(name, excl, rule_list, paused, ending_now, now)
            found.append({
                "scope": name, "id": app_word(name), "name": entry[0], "icon": entry[1],
                "desktop": ", ".join(desks), "state": st, "why": why,
                "frozen_s": int(now - state["since"]) if state else 0,
                "kept": name in kept, "keep_in_ram": bool(app_rules(name, rule_list).get("keep-in-ram")),
                "movable": report["script_level"] >= 5 and not FLOORP_SCOPE_RE.match(name),
                "ram": ram, "swap": swap})
        found.sort(key=lambda a: (not FROZEN_STATES.get(a["state"]), -(a["ram"] + a["swap"])
                                  if FROZEN_STATES.get(a["state"]) else 0, a["name"].lower()))
        shared = [{"scope": name, "name": app_entry(name)[0], "icon": app_entry(name)[1],
                   "desktop": ", ".join(e[1]), "rule": bool(e[5]), "all": "All desktops" in e[1],
                   "fixed": bool(FLOORP_SCOPE_RE.match(name))}
                  for name, e in seen.items() if e[4]]
        shared.sort(key=lambda a: a["name"].lower())
        left = int(restore["until"] - now)
        note = ("Your session is ending: nothing is frozen, so apps can save and close" if ending_now
                else f"Putting reopened windows back on their desktops ({left} s left)" if left > 0
                else "")
        swap_total, swap_free = swap_room()
        return json.dumps({
            "version": VERSION, "paused": paused, "note": note, "swap_when": SWAP_WHEN,
            "swap_text": swap_text(), "free": meminfo() or 0, "total": MEM_TOTAL,
            "keep_free": int(keep_free()) if SWAP_WHEN == "low-ram" else 0,
            "game": game_line(), "low": memwatch["low"],
            "swap_total": swap_total, "swap_free": swap_free,
            "frozen_ram": frozen_ram, "frozen_swap": frozen_swap,
            "private": {"desktops": [name for _id, name in privacy["desktops"]],
                        "shown": privacy["shown"]},
            "problems": problems(), "apps": found, "shared": shared})


FROZEN_STATES = {"frozen": 1, "swapping": 1, "swapped": 1}


def why_running(name, excl, rule_list, paused, ending_now, now):
    """(state, reason) of an app on other desktops that isn't frozen, for the widget."""
    hit = on_list(name, excl)
    if hit:
        return "never", f'On your never-freeze list ("{hit}")'
    if name in kept:
        return "kept", "You chose to keep it running"
    if name in protected:
        return "never", "A piece of your desktop runs inside it"
    if paused:
        return "paused", "Freezing is paused"
    if ending_now:
        return "paused", "Your session is ending"
    if grace.get(name, 0) > now:
        return "awake", "Woken: awake for a few seconds"
    if paste_until(name) > now:
        return "awake", f"You copied something in it: awake {span(paste_until(name) - now)} so you can paste it"
    if sound_stuck(name):
        return "awake", "Frozen, it would hold up all other sound"
    if name in pending:
        left = freeze_due(name, pending[name], rule_list) - now
        return "freezing", ("Freezes in a moment" if left < 5 else
                            f"Opened at login: freezes in {span(left)}" if apps[name]["settle"] > now else
                            f"Freezes in {span(left)} (your rule)")
    return "running", ""


# ---------------------------------------------------------------------------
# The panel widget: what its icon shows, sent when that changes (nothing polls),
# and what's gone wrong
# ---------------------------------------------------------------------------

def changed(rev=False):
    """Something the panel widget shows changed: tell it, once, WIDGET_DELAY ms from
    now. rev: a change its icon doesn't show (an app kept running, a rule), which its
    list of apps still needs."""
    if rev:
        widget["rev"] += 1
    if not widget["timer"]:
        widget["timer"] = GLib.timeout_add(WIDGET_DELAY, _send_changed)


def _send_changed():
    widget["timer"] = 0
    news = summary()
    if news != widget["sent"] and service[0] is not None:
        widget["sent"] = news
        try:
            service[0].Changed(news)
        except Exception as e:         # (never at the service's expense)
            log(f"[warn] couldn't tell the panel widget: {e!r}")
    return GLib.SOURCE_REMOVE


def summary():
    """What the widget's icon shows (JSON): paused or not, how many apps are frozen and
    in swap, whether RAM is low or the session ending, and the worst problem."""
    with lock:
        probs = problems()
        return json.dumps({
            "paused": os.path.exists(PAUSE_FILE), "frozen": len(frozen),
            "swapped": sum(1 for st in frozen.values() if st["reclaimed"]),
            "moving": len(swaps), "low": memwatch["low"],
            "ending": time.monotonic() < ending["until"],
            "problem": probs[0]["level"] if probs else "", "problems": len(probs),
            "rev": widget["rev"]}, sort_keys=True)


def problems():
    """What's wrong now, worst first, for the widget: [{"level", "text", "fix"}]."""
    now = time.monotonic()
    out = [{"level": level, "text": text, "fix": fix}
           for level, text, fix, at in trouble.values() if now - at <= TROUBLE_FOR]
    script = report["kwin_script"]
    if script_misses(script):
        out.append({"level": "warning", "text": "KWin is running an older copy of its part, so "
                    + script_misses(script), "fix": "Run: savestate start (or log out and back in)"})
    if privacy["shown"] and privacy["desktops"]:
        out.append({"level": "warning", "text": "Private desktops ("
                    + ", ".join(name for _id, name in privacy["desktops"])
                    + ") show in screenshots and recordings right now",
                    "fix": "Hide them again: Meta+Shift+P, or savestate private hide",
                    "action": "hide-private"})
    missed = [what for what, ok in (("you log out", report["watch_logout"]),
                                    ("the computer shuts down", report["watch_shutdown"])) if not ok]
    if missed:
        out.append({"level": "warning", "text": "Can't tell when " + " or ".join(missed)
                    + ", so frozen apps might not get to save first",
                    "fix": "Restart it: savestate start"})
    if report["watch_launches"] is False:
        out.append({"level": "warning", "text": "Can't see apps being opened, so opening a "
                    "frozen app again won't wake it", "fix": "Restart it: savestate start"})
    out += [{"level": "warning", "text": m, "fix": "Fix it with: savestate rules"}
            for m in _rules["mistakes"]]
    out.sort(key=lambda p: p["level"] != "error")
    return out


def note_trouble(key, level, text, fix=""):
    """Something went wrong that the widget shows, until it's fixed (clear_trouble) or
    TROUBLE_FOR seconds after it last happened."""
    old = trouble.get(key)
    trouble[key] = (level, text, fix, time.monotonic())
    if old is None or old[:3] != (level, text, fix):
        changed()
    if not trouble_timer["id"]:
        trouble_timer["id"] = GLib.timeout_add_seconds(TROUBLE_FOR + 1, _expire_trouble)


def clear_trouble(key):
    if trouble.pop(key, None) is not None:
        changed()


def _expire_trouble():
    now = time.monotonic()
    for key in [k for k, t in trouble.items() if now - t[3] > TROUBLE_FOR]:
        del trouble[key]
        changed()
    trouble_timer["id"] = 0
    if trouble:
        due = min(t[3] for t in trouble.values()) + TROUBLE_FOR - now
        trouble_timer["id"] = GLib.timeout_add_seconds(max(1, int(due) + 1), _expire_trouble)
    return GLib.SOURCE_REMOVE


def app_label(name):
    """An app's name as you know it (from its menu entry), by its scope name."""
    return app_entry(name)[0]


def set_paused(on):
    """Pause (unfreeze everything, freeze nothing) or resume, like savestate pause/resume
    (which may have made or removed the file already)."""
    if on != os.path.exists(PAUSE_FILE):
        try:
            if on:
                os.makedirs(CONF_DIR, exist_ok=True)
                with open(PAUSE_FILE, "a"):
                    pass
            else:
                os.unlink(PAUSE_FILE)
        except OSError as e:
            log(f"[warn] couldn't {'pause' if on else 'resume'}: {e}")
            note_trouble("pause", "error", f"Couldn't {'pause' if on else 'resume'}: {e.strerror or e}")
            return
        clear_trouble("pause")
        log("paused: nothing is frozen until you resume" if on else "resumed")
    with lock:
        apply(last_windows)            # paused: thaws everything; resumed: freezes again


rule_edits = []            # changes to rules.txt, one after the other


def change_rule(app, setting, on):
    """Add or remove a setting in rules.txt for an app (a word in its name), as
    savestate rule does."""
    word = str(app).lower()
    if re.fullmatch(r"[a-z0-9._@+-]+", word):
        rule_edits.append((word, setting, on))
        if len(rule_edits) == 1:
            next_rule_edit()


def next_rule_edit():
    word, setting, on = rule_edits[0]
    log(f"rule   {word} {setting} {'on' if on else 'off'}")
    try:
        spawn_detached([CLI, "rule", "add" if on else "remove", word, setting],
                       dict(os.environ, SAVESTATE_FROM_SERVICE="1"), on_exit=_rule_edited)
    except OSError as e:
        log(f"[warn] couldn't change {RULES_FILE}: {e}")
        note_trouble("rules", "error", f"Couldn't change rules.txt: {e.strerror or e}")
        _rule_edited()


def _rule_edited(*_):
    del rule_edits[0]
    if rule_edits:
        next_rule_edit()
    else:
        rules_changed()


def open_everywhere(cls, app, on):
    """Write down (as a rule) that an app opens on every desktop, or doesn't. True if there
    is a word for it."""
    names = f"{cls} {app}".lower()
    if not on:                         # (whatever word made it so)
        words_ = [w for w, st in rules() if w in names and "all-desktops" in st]
    else:
        words_ = [w for w in (cls.lower(), app.lower()) if re.fullmatch(r"[a-z0-9._@+-]+", w)][:1]
    for w in words_:
        change_rule(w, "all-desktops", on)
    return bool(words_)


def rules_changed():
    """rules.txt was edited: have it take effect now, not at the next report."""
    ask_report()
    reapply()
    changed(rev=True)


class SaveState(dbus.service.Object):
    @dbus.service.method(BUS_NAME, out_signature="s")
    def Update(self, payload):
        """KWin's report (see kwin/contents/code/main.js); the answer is what the script
        needs to know that it doesn't yet, usually nothing."""
        global last_current, last_scopes
        try:
            data = json.loads(str(payload))
            cur, wins, desks = normalize(data)
            if not isinstance(data, dict):
                data = {}
            with lock:
                check_login()
                last_report[0] = time.time()
                last_current = cur
                note_script_version(wins, data.get("script"))
                note_privacy(data)
                note_used(data)
                scopes = last_scopes = scopes_by_pid(wins)
                track(wins, desks, scopes)
                apply(wins, scopes)
                note_game(wins)
                return news_for_script(data)
        except Exception as e:  # never let a bad message kill the daemon
            log(f"[error] {e!r}")
            return ""

    @dbus.service.method(BUS_NAME, out_signature="s")
    def Status(self):
        now = time.monotonic()
        with lock:
            return json.dumps({n: {"frozen_for_s": int(now - s["since"]),
                                   "swapped": s["reclaimed"]}
                               for n, s in frozen.items()})

    @dbus.service.method(BUS_NAME, out_signature="s")
    def Explain(self):
        return explain()

    @dbus.service.method(BUS_NAME)
    def ToggleKeep(self, pid, label=""):
        try:
            toggle_keep(pid, label)
        except Exception as e:
            log(f"[error] {e!r}")

    @dbus.service.method(BUS_NAME)
    def NotResponding(self, pid):
        try:
            not_responding(pid)
        except Exception as e:
            log(f"[error] {e!r}")

    @dbus.service.method(BUS_NAME)
    def KeepEverywhere(self, pid, cls="", on=True):
        try:
            keep_everywhere(pid, cls, bool(on))
        except Exception as e:
            log(f"[error] {e!r}")

    @dbus.service.method(BUS_NAME, out_signature="s")
    def Place(self, pid, cls="", title="", wid="", refine=False):
        try:
            return place(pid, str(cls), str(title), str(wid), bool(refine))
        except Exception as e:
            log(f"[error] {e!r}")
            return ""

    @dbus.service.method(BUS_NAME, out_signature="s")
    def FloorpRestoreNext(self):
        return floorp_restore_next()

    @dbus.service.method(BUS_NAME, out_signature="s")
    def Layout(self):
        return layout_text()

    @dbus.service.method(BUS_NAME, out_signature="s")
    def Doctor(self):
        return doctor_report()

    @dbus.service.method(BUS_NAME)
    def ThawAll(self):
        thaw_ours("requested")

    @dbus.service.method(BUS_NAME, out_signature="s")
    def Overview(self):
        return overview()

    @dbus.service.method(BUS_NAME, in_signature="sb")
    def KeepRunning(self, scope, on):
        """Keep an app running (like Meta+K) or let it freeze again, by scope name."""
        name = str(scope)
        if name and "/" not in name and os.path.isdir(os.path.join(APP_SLICE, name)):
            keep_running(name, bool(on))

    @dbus.service.method(BUS_NAME, in_signature="sb")
    def KeepInRam(self, app, on):
        """Keep an app's memory in RAM (its keep-in-ram rule), or not, by app id."""
        change_rule(app, "keep-in-ram", bool(on))

    @dbus.service.method(BUS_NAME, in_signature="sb")
    def Everywhere(self, scope, on):
        """Open an app on every desktop (its all-desktops rule), or not, by scope name; its
        windows that are open now go along."""
        app = apps.get(str(scope))
        if app and not FLOORP_SCOPE_RE.match(str(scope)):
            open_everywhere(next(iter(app["classes"]), ""), app["file"], bool(on))

    @dbus.service.method(BUS_NAME)
    def RulesChanged(self):
        rules_changed()

    @dbus.service.method(BUS_NAME, out_signature="as")
    def Reopen(self):
        """Open the apps that were open when the last session broke off and aren't back."""
        return dbus.Array(reopen(), signature="s")

    @dbus.service.method(BUS_NAME, out_signature="s")
    def Summary(self):
        return summary()

    @dbus.service.method(BUS_NAME, in_signature="b", out_signature="s")
    def SetPaused(self, on):
        """Pause or resume (like savestate pause/resume); returns the new Summary."""
        set_paused(bool(on))
        return summary()

    @dbus.service.signal(BUS_NAME, signature="s")
    def Changed(self, news):
        """What the panel widget's icon shows changed: news is the new Summary."""

    @dbus.service.method(BUS_NAME, out_signature="s")
    def SwapStatus(self):
        free = meminfo() if SWAP_WHEN == "low-ram" else None
        return swap_text() + (f"; {gib(free)} free now" if free is not None else "")


OLD_GAME_LINE = "SAVESTATE_GAME_KEEP_FREE=50"
OLD_GAME_NOTE = """# (low-ram) Percent of RAM to keep free. While a fullscreen window (usually a game) is
# on screen, SAVESTATE_GAME_KEEP_FREE is kept free instead, so the room is there
# before the game loads.
"""
NEW_GAME_NOTE = """# (low-ram) Percent of RAM to keep free: below it, frozen apps move to swap.
"""
NEW_GAME_LINE = """# More to keep free while a fullscreen window (usually a game) is on screen, e.g. 50.
# Empty = the same as SAVESTATE_KEEP_FREE (the default since 1.5: no moving gigabytes
# to swap in the middle of a game while there's room).
SAVESTATE_GAME_KEEP_FREE="""


def update_settings():
    """1.5: while a game is on screen the normal line counts, not half of RAM. A
    settings.conf copied from an older template still has that template's 50 (unless you
    changed it): switch it to the new default, in the file and for this run."""
    global GAME_KEEP_FREE
    path = os.path.realpath(os.path.join(CONF_DIR, "settings.conf"))   # (it may be a link)
    try:
        with open(path, encoding="utf-8", errors="surrogateescape") as f:
            text = f.read()
    except OSError:
        return
    lines = text.split("\n")
    if OLD_GAME_LINE not in lines:
        return
    text = "\n".join(NEW_GAME_LINE if ln == OLD_GAME_LINE else ln for ln in lines)
    text = text.replace(OLD_GAME_NOTE, NEW_GAME_NOTE)
    try:
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8", errors="surrogateescape") as f:
            f.write(text)
        os.replace(tmp, path)
    except OSError as e:
        log(f"[warn] couldn't update {path}: {e}")
        return
    if os.environ.get("SAVESTATE_GAME_KEEP_FREE", "").strip() == "50":
        GAME_KEEP_FREE = KEEP_FREE
    log(f"settings: games now keep the normal {KEEP_FREE:g}% free, not 50% (the old default; "
        "set SAVESTATE_GAME_KEEP_FREE with savestate settings to change it back)")


def first_run():
    """Give a new user the default never-freeze list."""
    if not os.path.exists(EXCLUDE_FILE):
        import shutil                  # (only ever needed here, once)
        try:
            os.makedirs(CONF_DIR, exist_ok=True)
            shutil.copyfile(os.path.join(DATA_DIR, "never-freeze.txt"), EXCLUDE_FILE)
            log(f"created {EXCLUDE_FILE}")
        except OSError as e:
            log(f"[warn] couldn't create {EXCLUDE_FILE}: {e}")


def signal_adder():
    """GLib 2.80 moved unix_signal_add to GLibUnix (as signal_add_full, renamed signal_add
    in later versions); the old name warns that it's deprecated."""
    try:
        import gi
        gi.require_version("GLibUnix", "2.0")
        from gi.repository import GLibUnix
        found = getattr(GLibUnix, "signal_add", None) or getattr(GLibUnix, "signal_add_full", None)
        if found:
            return found
    except (ImportError, ValueError, AttributeError):
        pass
    return GLib.unix_signal_add


def main():
    if os.path.exists(OFF_FILE):     # 'savestate off': nothing of it runs, whoever starts it
        log("turned off ('savestate off'): not starting. Turn it back on with: savestate on")
        sys.exit(0)
    if not os.path.isdir(APP_SLICE):
        log(f"[fatal] {APP_SLICE} not found")
        sys.exit(1)
    first_run()
    update_settings()
    thaw_leftovers()
    sound_back()
    load_kept()
    global session_bus
    DBusGMainLoop(set_as_default=True)
    bus = session_bus = dbus.SessionBus()
    give_bus_room()                # first: a busy session can fill the bus at any time
    if BUS_FILES_EVERY > 0:
        timer(BUS_FILES_EVERY, check_bus_files)
    name = dbus.service.BusName(BUS_NAME, bus, do_not_queue=True)  # noqa: F841
    service[0] = SaveState(bus, OBJ_PATH)
    # Every app launch, from the systemd user manager, once it's on the bus
    bus.add_signal_receiver(on_unit_new, signal_name="UnitNew",
                            dbus_interface="org.freedesktop.systemd1.Manager")
    bus.watch_name_owner("org.freedesktop.systemd1", on_systemd)
    # A new KWin on the bus means a new login (checked when KWin next reports)
    bus.add_signal_receiver(on_kwin_owner_changed, signal_name="NameOwnerChanged",
                            dbus_interface="org.freedesktop.DBus", arg0="org.kde.KWin")
    monitor = watch_session_end()  # noqa: F841 (keep the connection alive)
    global MEM_TOTAL
    MEM_TOTAL = meminfo(b"MemTotal:") or 0
    if SWAP_WHEN == "low-ram" and not MEM_TOTAL:
        log(f"[warn] can't read {MEMINFO}: frozen apps won't be moved to swap")
    when = os.environ.get("SAVESTATE_SWAP_WHEN", "").strip()
    if when and when.lower() not in ("low-ram", "frozen", "never"):
        log(f'[warn] SAVESTATE_SWAP_WHEN="{when}" isn\'t low-ram, frozen or never: using {SWAP_WHEN}')
    loop = GLib.MainLoop()
    ask_report()                      # (started while you're logged in: no need to wait for KWin)

    def stop(*_):
        thaw_ours("shutting down")    # (also stops a move to swap in progress)
        sound_back()
        with lock:
            if session_end[0] is None:
                session_end[0] = time.time()
            remembered = sum(1 for e in tracked.values()
                             if e["removed_at"] is None or session_end[0] - e["removed_at"] <= CLOSED_KEEP)
        if save_layout():
            log(f"saved layout: {remembered} window(s) to put back at your next login")
        else:
            log("kept the saved layout: no windows reported since the service started")
        loop.quit()
        return GLib.SOURCE_REMOVE

    on_signal = signal_adder()
    on_signal(GLib.PRIORITY_HIGH, signal.SIGTERM, stop)
    on_signal(GLib.PRIORITY_HIGH, signal.SIGINT, stop)
    log(f"desktop-savestate {VERSION} running ({swap_text()})")
    loop.run()
