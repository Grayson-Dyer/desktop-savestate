// Desktop Save States (KWin script, Plasma 6)
// Tells the desktop-savestate service about every window and whether it is
// visible on the current virtual desktop. The service does the freezing.
// An app is only frozen when NONE of its windows (including popups, overlays
// and other helper windows) is showing on the desktop you're on.
// After you log in, the service also says which desktop each reopened window
// was on, and this script puts it back there; and which apps you want on every
// desktop (or on some), and this script opens them there.
// It also keeps private desktops' windows out of screenshots and screen recordings
// (see "Private desktops" below); that part doesn't need the service.
//
// All of this runs inside the compositor, so it reads as little as it can: what never
// changes about a window once, the rest when KWin says it changed.

// What the service can expect from this script: 2 = window ids (1.1), 3 = reports
// windows going fullscreen (1.3), 4 = private desktops (1.5), 5 = several desktops at once,
// apps on every desktop, screens with their own desktop, minimized windows (1.6)
const SCRIPT_LEVEL = 5;
const SVC = "local.savestate";
const OBJ = "/local/savestate";
const IFACE = "local.savestate";

const known = new Map();     // window id -> what we know about that window (see track())
let perScreen = false;       // each screen shows its own desktop (a KWin setting, off by default)

// What the service last told us (see onReply()): apps that open on every desktop or on some,
// whether minimized windows matter, and which version of all that it was
let pins = [];               // [[word, "all" or [desktop ids]], ...]
let minimizedCounts = false;
let promptsEverywhere = true;
let heard = 0;

// The windows you used last, newest first: [process id, when]. If you copied something,
// this tells the service which app has it (see "clipboard" in the service)
const used = [];

// Private desktops (see "Private desktops" below)
let privateIds = {};         // desktop id -> true
let anyPrivate = false;
let privateShown = false;    // screenshots and recordings may see private desktops now
const hiddenByUs = {};       // window id -> true: windows this script hid
const shownByYou = {};       // window id -> true: shown by you while on a private desktop
let changingCapture = false; // (this script changing a window's setting, not you)

const KINDS = [
    ["normalWindow", "normal"], ["dialog", "dialog"], ["utility", "utility"],
    ["splash", "splash"], ["dropdownMenu", "menu"], ["popupMenu", "menu"],
    ["comboBox", "menu"], ["tooltip", "tooltip"], ["notification", "notification"],
    ["criticalNotification", "notification"], ["onScreenDisplay", "osd"],
    ["popupWindow", "popup"], ["toolbar", "toolbar"], ["menu", "menu"],
    ["dock", "dock"], ["desktopWindow", "desktop"]
];

function kind(w) {
    for (let i = 0; i < KINDS.length; i++) if (w[KINDS[i][0]]) return KINDS[i][1];
    return "other";
}

function winId(w) {
    return String(w.internalId);
}

// ---- What we know about every window ---------------------------------------------

function readDesktops(r) {
    r.pinned = !!r.w.onAllDesktops;       // pinned to all desktops = keep running
    r.desks = [];
    const ds = r.pinned ? [] : r.w.desktops || [];
    for (let i = 0; i < ds.length; i++) if (ds[i]) r.desks.push(String(ds[i].id));
    r.row = null;
}

// Start keeping track of a window; null for KWin's own (they have no process id).
// "main" ones, app windows and dialogs, make a report when they open, close or change.
function track(w) {
    if (!w || !(w.pid > 0)) return null;
    const id = winId(w);
    const before = known.get(id);
    if (before) return before;
    const r = { w: w, id: id, pid: w.pid, main: !!(w.normalWindow || w.dialog), kind: null,
                cls: "", app: "", desks: [], pinned: false, full: false, min: false,
                desktopPart: false, title: null, watched: false,
                row: null };           // its line in the report, until something in it changes
    known.set(id, r);
    if (!r.main) return r;
    readDesktops(r);
    w.desktopsChanged.connect(function () {
        readDesktops(r);
        updatePrivacy(w);
        requestSync();
    });
    // A window going fullscreen (usually a game) is the service's cue to make room in RAM
    if (w.fullScreenChanged) w.fullScreenChanged.connect(function () {
        r.full = !!w.fullScreen;
        r.row = null;
        requestSync();
    });
    if (w.minimizedChanged) w.minimizedChanged.connect(function () {
        r.min = !!w.minimized;
        r.row = null;
        if (minimizedCounts) requestSync();
    });
    if (w.windowClassChanged) w.windowClassChanged.connect(function () { r.kind = null; });
    if (w.outputChanged) w.outputChanged.connect(function () { if (perScreen) requestSync(); });
    // Not answering, though you asked it something (to close, say): if that's because it's
    // frozen, the service lets it run for a few seconds
    if (w.unresponsiveChanged) w.unresponsiveChanged.connect(function () {
        if (w.unresponsive) callDBus(SVC, OBJ, IFACE, "NotResponding", r.pid);
    });
    return r;
}

// What doesn't change while a window is open, read when it's first needed (menus and
// tooltips come and go between two reports)
function describe(r) {
    r.kind = kind(r.w);
    r.cls = String(r.w.resourceClass || "");
    r.app = String(r.w.desktopFileName || "");
    r.full = !!r.w.fullScreen;
    r.min = !!r.w.minimized;
    r.row = null;
    // Panels, wallpaper and the like: never frozen, so nothing the service needs to hear
    r.desktopPart = /(^|\.)plasmashell$/.test(r.cls);
}

// The desktop showing on this window's screen (one for all screens, unless KWin is set to
// let each screen have its own)
function currentFor(w) {
    if (perScreen && w.output) {
        const own = workspace.currentDesktopForScreen(w.output);
        if (own) return own;
    }
    return workspace.currentDesktop;
}

function checkScreens() {
    perScreen = typeof options !== "undefined" && !!options && !!options.perOutputVirtualDesktops
                && typeof workspace.currentDesktopForScreen === "function"
                && !!workspace.screens && workspace.screens.length > 1;
}

function currentNames() {
    if (!perScreen) return workspace.currentDesktop ? workspace.currentDesktop.name : "";
    const names = [];
    for (let i = 0; i < workspace.screens.length; i++) {
        const d = workspace.currentDesktopForScreen(workspace.screens[i]);
        if (d && names.indexOf(d.name) < 0) names.push(d.name);
    }
    return names.join(" and ");
}

// ---- The report -------------------------------------------------------------------

let namesWere = "";          // the desktops' names in the last report

function sync() {
    const desks = [], names = {}, priv = [];
    const all = workspace.desktops || [];
    for (let i = 0; i < all.length; i++) {
        const id = String(all[i].id), name = String(all[i].name);
        names[id] = name;
        desks.push([id, name]);
        if (privateIds[id]) priv.push([id, name]);
    }
    const renamed = namesWere !== (namesWere = JSON.stringify(desks));
    const cur = workspace.currentDesktop;
    const curId = cur ? String(cur.id) : null;
    const out = [];
    known.forEach(function (r) {
        const w = r.w;
        if (r.kind === null) describe(r);
        if (r.desktopPart) return;
        if (!r.main) {                 // (menus, popups: few, and gone soon)
            readDesktops(r);
            r.full = !!w.fullScreen;
        }
        if (r.row === null || renamed)
            r.row = [r.pid, false, r.pinned ? "All desktops" : r.desks.map(function (id) { return names[id] || ""; }).join(", "),
                     r.cls, "", r.kind, r.full, r.desks, r.id, r.min, r.app];
        let here = r.pinned;
        if (!here) {
            const c = perScreen ? currentFor(w) : null;
            here = r.desks.indexOf(c ? String(c.id) : curId) >= 0;
        }
        r.row[1] = here;
        r.row[4] = String(w.captionNormal || w.caption || "");
        out.push(r.row);
    });
    const now = Date.now();
    const payload = { script: SCRIPT_LEVEL, current: currentNames(), desktops: desks, windows: out,
                      "private": { desktops: priv, shown: privateShown }, heard: heard,
                      used: used.map(function (u) { return [u[0], now - u[1]]; }) };
    callDBus(SVC, OBJ, IFACE, "Update", JSON.stringify(payload), onReply);
}

// One report per burst of changes: when many windows open or close together (logging
// in or out, an app closing all its windows, a window moved to another desktop that you
// follow), KWin sends one report instead of one per window. A zero-length timer fires as
// soon as KWin has handled the events at hand, so a desktop switch still goes out at once.
let syncTimer = null;
try {
    syncTimer = new QTimer();
    syncTimer.singleShot = true;
    syncTimer.interval = 0;
    syncTimer.timeout.connect(sync);
} catch (e) {
    syncTimer = null;               // no timers here: report every change right away
}

function requestSync() {
    if (syncTimer === null) {
        sync();
    } else if (!syncTimer.active) {
        syncTimer.start();
    }
}

// The service's answer to a report: nothing, or news for us (your rules changed, or this
// script was just loaded)
function onReply(text) {
    if (!text || typeof text !== "string") return;
    let news = null;
    try {
        news = JSON.parse(text);
    } catch (e) {
        return;
    }
    if (typeof news.heard === "number") {
        const old = pins;
        heard = news.heard;
        pins = news.pins || [];
        promptsEverywhere = news.prompts !== false;
        const counted = minimizedCounts;
        minimizedCounts = !!news.minimized;
        known.forEach(function (r) { applyPin(r, old); });
        if (minimizedCounts && !counted) requestSync();
    }
}

// ---- Apps on every desktop, or on some ---------------------------------------------
// Rules in rules.txt ("all-desktops", "desktops=1,3"), which Meta+Shift+K and the panel
// widget write too. A window opens where its app's rule says; you can move it elsewhere
// for now, and it's back when it opens next.

function pinOf(r, list) {
    let where = null;
    const names = (r.cls + " " + r.app).toLowerCase();
    for (let i = 0; i < list.length; i++) if (names.indexOf(list[i][0]) >= 0) where = list[i][1];
    return where;
}

function putOn(w, ids) {               // true if at least one of those desktops exists
    const ds = [];
    for (let i = 0; i < ids.length; i++) {
        const d = desktopById(ids[i]);
        if (d) ds.push(d);
    }
    if (ds.length) w.desktops = ds;
    return ds.length > 0;
}

function pinnable(r) {
    return !!r && r.main && r.w.normalWindow && !r.w.transient;
}

// A window opened, or the rules changed (old: what they said before)
function applyPin(r, old) {
    if (!pinnable(r) || (!pins.length && !(old && old.length))) return false;
    if (r.kind === null) describe(r);
    const where = pinOf(r, pins);
    const before = old ? pinOf(r, old) : null;
    if (before !== null && String(before) === String(where)) return where !== null;   // (nothing new for it)
    if (where === "all") {
        if (!r.w.onAllDesktops) r.w.onAllDesktops = true;
    } else if (where) {
        return putOn(r.w, where);
    } else if (before === "all" && r.w.onAllDesktops) {
        r.w.onAllDesktops = false;     // (its rule is gone: only on this desktop now)
    }
    return where !== null;
}

// Password prompts (admin rights, KDE's wallet, SSH and GPG keys) show on every desktop:
// what waits for one looks stuck, and it could wait on a desktop you've left
const PROMPTS = ["polkit", "ksecretd", "kwalletd", "askpass", "pinentry", "gcr-prompter", "gcr.prompter", "kdesu"];

function showPrompt(r) {
    if (!promptsEverywhere || !r.main || r.w.onAllDesktops) return;
    if (r.kind === null) describe(r);
    const names = (r.cls + " " + r.app).toLowerCase();
    // (a modal dialog takes its app's window along wherever it goes: leave those)
    if (r.w.modal && r.w.transient) return;
    for (let i = 0; i < PROMPTS.length; i++) {
        if (names.indexOf(PROMPTS[i]) >= 0) {
            r.w.onAllDesktops = true;
            return;
        }
    }
}

function osd(icon, text) {
    callDBus("org.kde.plasmashell", "/org/kde/osdService", "org.kde.osdService", "showText", icon, text);
}

// ---- Putting reopened windows back on their desktop after login ----------------

const asked = {};       // window id -> how many times we asked where it belongs
let restoring = true;   // until the service answers "done" (then we never ask again)

function desktopById(id) {
    const ds = workspace.desktops || [];
    for (let i = 0; i < ds.length; i++) if (String(ds[i].id) === id) return ds[i];
    return null;
}

function doneRestoring() {
    restoring = false;
    known.forEach(function (r) {       // no more need to hear about titles
        if (r.title && r.w.captionChanged.disconnect) r.w.captionChanged.disconnect(r.title);
        r.title = null;
    });
}

function applyPlacement(r, answer) {
    if (answer === "done") {        // nothing left to put back after login
        doneRestoring();
        return;
    }
    if (answer === "wait") {        // its title doesn't say which window it is yet:
        asked[r.id] = Math.max(0, (asked[r.id] || 1) - 1);  // that ask doesn't count, ask
        return;                                             // again on the next title
    }
    if (!answer || typeof answer !== "string") return;   // "" = leave it where it is
    if (pinOf(r, pins) !== null) return;                 // (your rules came in meanwhile: they win)
    try {
        if (answer === "all") r.w.onAllDesktops = true;
        else putOn(r.w, answer.split(","));              // (it may have been on several)
    } catch (e) {
        // window already gone
    }
}

function askPlace(r, refine) {
    if (!restoring || !known.has(r.id)) return;
    const n = asked[r.id] || 0;
    if (n >= 3) return;          // first sighting + up to two title updates
    asked[r.id] = n + 1;
    callDBus(SVC, OBJ, IFACE, "Place", r.pid, String(r.w.resourceClass || ""),
             String(r.w.captionNormal || r.w.caption || ""), r.id, !!refine,
             function (answer) { applyPlacement(r, answer); });
}

// ---- Private desktops ------------------------------------------------------------
// Windows on a private desktop stay out of screenshots and screen recordings: KWin
// leaves windows marked "exclude from capture" out of everything captured through it
// (Spectacle, and the screen sharing of OBS, Discord, browsers...), and their menus and
// dialogs with them. Which desktops are private is in KWin's settings for this script
// ("savestate private on" puts it there), read again whenever KWin's settings change.
// Only windows this script hid are ever shown again by it: one you hid yourself (window
// menu > More Actions > Hide from Screenshots and Screen Recordings) stays hidden, and
// one you show that way stays shown while it's on a private desktop. A window pinned to
// all desktops (a chat app, say) is on the private ones too: it's hidden while you're on
// one of them, and shown again when you go to a desktop that isn't private.
// Nothing runs for this while no desktop is private. (Its state is at the top.)

function readPrivate() {
    const ids = {};
    const conf = typeof readConfig === "function" ? readConfig("PrivateDesktops", "") : "";
    String(conf || "").split(",").forEach(function (id) {
        id = id.trim();
        if (id) ids[id] = true;
    });
    return ids;
}

function managedForPrivacy(w) {   // top-level app windows (KWin passes it on to the rest)
    return !!w && !w.deleted && !w.transient && (w.normalWindow || w.dialog || w.utility);
}

function onPrivateDesktop(w) {
    if (w.onAllDesktops) {
        const cur = currentFor(w);
        return !!cur && !!privateIds[cur.id];
    }
    const ds = w.desktops || [];
    for (let i = 0; i < ds.length; i++) if (ds[i] && privateIds[ds[i].id]) return true;
    return false;
}

function setCapture(w, hide) {
    changingCapture = true;
    try {
        w.excludeFromCapture = hide;
    } finally {
        changingCapture = false;
    }
}

function updatePrivacy(w, adopt) {
    if (!anyPrivate && !hiddenAnything()) return;
    if (!managedForPrivacy(w)) return;
    const id = winId(w);
    if (!anyPrivate && !hiddenByUs[id] && !shownByYou[id]) return;
    const onPrivate = onPrivateDesktop(w);
    if (!onPrivate) delete shownByYou[id];
    if (onPrivate && !privateShown && !shownByYou[id]) {
        if (!w.excludeFromCapture) {
            setCapture(w, true);
            hiddenByUs[id] = true;
        } else if (adopt) {
            hiddenByUs[id] = true;     // (hidden by this script before it was reloaded)
        }
    } else if (hiddenByUs[id]) {
        setCapture(w, false);
        delete hiddenByUs[id];
    }
}

function hiddenAnything() {
    for (const _id in hiddenByUs) return true;
    for (const _id in shownByYou) return true;
    return false;
}

function captureChanged(w) {       // you (or a window rule) changed it
    if (changingCapture) return;
    const id = winId(w);
    delete hiddenByUs[id];
    if (!w.excludeFromCapture && onPrivateDesktop(w)) {
        shownByYou[id] = true;
    } else {
        delete shownByYou[id];
    }
}

// From when there's a private desktop on: notice you showing or hiding a window yourself
function watchPrivacy(r) {
    const w = r.w;
    if (r.watched || !managedForPrivacy(w)) return;
    r.watched = true;
    if (!r.main) w.desktopsChanged.connect(function () { updatePrivacy(w); });    // (a palette, say)
    if (w.excludeFromCaptureChanged) w.excludeFromCaptureChanged.connect(function () { captureChanged(w); });
}

function updateAllPrivacy(adopt) {
    known.forEach(function (r) {
        if (anyPrivate) watchPrivacy(r);
        updatePrivacy(r.w, adopt);
    });
}

function updatePinnedPrivacy() {   // you went to another desktop: private or not?
    if (!anyPrivate) return;       // (no desktop private: nothing of this script's is hidden)
    known.forEach(function (r) { if (r.w.onAllDesktops) updatePrivacy(r.w); });
}

function loadPrivate() {
    const ids = readPrivate();
    const before = Object.keys(privateIds).sort().join(",");
    privateIds = ids;
    anyPrivate = Object.keys(ids).length > 0;
    return before !== Object.keys(ids).sort().join(",");
}

function showPrivate(show) {
    if (privateShown !== show) {
        privateShown = show;
        updateAllPrivacy(false);
        requestSync();                 // (the service's panel widget shows it)
    }
    osd(show && anyPrivate ? "view-visible" : "view-private",
        !anyPrivate ? "No private desktops yet: make one with savestate private on"
        : show ? "Private desktops show in screenshots and recordings"
        : "Private desktops are hidden from screenshots and recordings");
}

// ---- Keys (change them in System Settings > Shortcuts > KWin) ------------------------

// Meta+K: keep the app you're looking at running when you leave its desktop
// (press again to let it freeze)
registerShortcut("DesktopSaveStateKeep", "Desktop Save States: keep this app running (toggle)",
                 "Meta+K", function () {
    const w = workspace.activeWindow;
    if (w && w.pid > 0) {
        callDBus(SVC, OBJ, IFACE, "ToggleKeep", w.pid, String(w.resourceClass || ""));
    }
});

// Meta+Shift+K: the app you're looking at on every desktop, now and whenever it opens
// (press again: only on this one). The service writes it down as a rule.
registerShortcut("DesktopSaveStateEverywhere", "Desktop Save States: this app on every desktop (toggle)",
                 "Meta+Shift+K", function () {
    let w = workspace.activeWindow;
    while (w && w.transient && w.transientFor) w = w.transientFor;      // (a dialog of the app's)
    const r = track(w);
    if (!pinnable(r)) return;
    if (r.kind === null) describe(r);
    const on = !w.onAllDesktops;
    known.forEach(function (o) {
        if (o.pid === r.pid && pinnable(o)) o.w.onAllDesktops = on;
    });
    callDBus(SVC, OBJ, IFACE, "KeepEverywhere", r.pid, r.cls || r.app, on);
});

// Meta+Shift+P: let screenshots and recordings see private desktops for now, or hide
// them again (also "savestate private show" / "hide", which use the other two)
registerShortcut("DesktopSaveStatePrivate",
                 "Desktop Save States: show or hide private desktops in screenshots and recordings",
                 "Meta+Shift+P", function () { showPrivate(!privateShown); });
registerShortcut("DesktopSaveStatePrivateShow",
                 "Desktop Save States: show private desktops in screenshots and recordings",
                 "", function () { showPrivate(true); });
registerShortcut("DesktopSaveStatePrivateHide",
                 "Desktop Save States: hide private desktops from screenshots and recordings",
                 "", function () { showPrivate(false); });

// (the service's way to ask for a report: it was restarted, your rules changed, or it's
// about to reopen apps, whose windows then go back to their desktops)
registerShortcut("DesktopSaveStateReport", "Desktop Save States: report windows to the service again",
                 "", function () {
    restoring = true;
    sync();
});

// ---- Start ------------------------------------------------------------------------

checkScreens();
loadPrivate();
if (typeof options !== "undefined" && options && options.configChanged) {
    options.configChanged.connect(function () {
        const each = perScreen;
        checkScreens();
        if (loadPrivate()) {
            updateAllPrivacy(false);
            requestSync();
        } else if (each !== perScreen) {
            requestSync();
        }
    });
}
if (workspace.screensChanged) workspace.screensChanged.connect(function () {
    const each = perScreen;
    checkScreens();
    if (each || perScreen) requestSync();
});
if (workspace.desktopsChanged) workspace.desktopsChanged.connect(requestSync);   // (added, removed, moved)
function noteUsed(w) {
    if (!w || !(w.pid > 0) || (used.length && used[0][0] === w.pid)) return;
    used.unshift([w.pid, Date.now()]);
    if (used.length > 10) used.pop();
}
if (workspace.windowActivated) workspace.windowActivated.connect(noteUsed);
noteUsed(workspace.activeWindow);

workspace.windowList().forEach(track);
updateAllPrivacy(true);
workspace.windowAdded.connect(function (w) {
    const r = track(w);
    if (r && r.main) {
        showPrompt(r);
        // (a window that opens on all desktops, from a rule here or in KWin or because the
        // app asked for it, stays there: the service isn't asked where it goes)
        if (!applyPin(r, null) && restoring && w.normalWindow && !w.onAllDesktops) {
            // Apps often set their real title a moment after opening; that helps
            // tell several windows of the same app apart.
            if (w.captionChanged) {
                r.title = function () { askPlace(r, true); };
                w.captionChanged.connect(r.title);
            }
            askPlace(r, false);
        }
        requestSync();
    }
    if (r && anyPrivate) {
        watchPrivacy(r);
        updatePrivacy(w);
    }
});
workspace.windowRemoved.connect(function (w) {
    let main = true;
    try {
        const id = winId(w), r = known.get(id);
        main = !!r && r.main;
        known.delete(id);
        delete asked[id];
        delete hiddenByUs[id];
        delete shownByYou[id];
    } catch (e) {
        main = true;
    }
    if (main) requestSync();
});
workspace.currentDesktopChanged.connect(function () {
    updatePinnedPrivacy();
    requestSync();
});
sync();
