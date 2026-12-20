// Desktop Save States (KWin script, Plasma 6)
// Tells the desktop-savestate service about every window and whether it is
// visible on the current virtual desktop. The service does the freezing.
// An app is only frozen when NONE of its windows (including popups, overlays
// and other helper windows) is showing on the desktop you're on.
// After you log in, the service also says which desktop each reopened window
// was on, and this script puts it back there.
// It also keeps private desktops' windows out of screenshots and screen recordings
// (see "Private desktops" below); that part doesn't need the service.

// What the service can expect from this script: 2 = window ids (1.1), 3 = reports
// windows going fullscreen (1.3), 4 = private desktops (1.5)
const SCRIPT_LEVEL = 4;
const SVC = "local.savestate";
const OBJ = "/local/savestate";
const IFACE = "local.savestate";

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

function isMain(w) {   // windows whose opening/closing should trigger a re-check
    return !!w && w.pid > 0 && (w.normalWindow || w.dialog);
}

function winId(w) {
    return String(w.internalId);
}

// Everything is read from KWin once per window: this runs inside the compositor, and
// each read of a window's desktop list makes KWin build a new list.
function sync() {
    const cur = workspace.currentDesktop;
    const curId = cur ? cur.id : null;
    const wins = workspace.windowList();
    const out = [];
    for (let i = 0; i < wins.length; i++) {
        const w = wins[i];
        if (!w) continue;
        const pid = w.pid;
        if (!(pid > 0) || w.deleted) continue;
        const pinned = !!w.onAllDesktops;     // pinned to all desktops = keep running
        const ds = w.desktops || [];
        let here = pinned;
        const names = [], ids = [];
        for (let j = 0; j < ds.length; j++) {
            const d = ds[j];
            if (!d) continue;
            const id = d.id;
            if (curId !== null && id === curId) here = true;
            names.push(d.name);
            ids.push(String(id));
        }
        out.push([pid, here, pinned ? "All desktops" : names.join(", "),
                  String(w.resourceClass || ""), String(w.caption || ""),
                  kind(w), !!w.fullScreen, ids, winId(w)]);
    }
    const desks = [];
    const all = workspace.desktops || [];
    for (let i = 0; i < all.length; i++) desks.push([String(all[i].id), String(all[i].name)]);
    const priv = [];
    for (let i = 0; i < all.length; i++) {
        if (privateIds[all[i].id]) priv.push([String(all[i].id), String(all[i].name)]);
    }
    const payload = { script: SCRIPT_LEVEL, current: cur ? cur.name : "", desktops: desks, windows: out,
                      "private": { desktops: priv, shown: privateShown } };
    callDBus(SVC, OBJ, IFACE, "Update", JSON.stringify(payload));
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

// ---- Putting reopened windows back on their desktop after login ----------------

const asked = {};       // window id -> how many times we asked where it belongs
let restoring = true;   // until the service answers "done" (then we never ask again)

function desktopById(id) {
    const ds = workspace.desktops || [];
    for (let i = 0; i < ds.length; i++) if (String(ds[i].id) === id) return ds[i];
    return null;
}

function applyPlacement(w, answer) {
    if (answer === "done") {        // nothing left to put back after login
        restoring = false;
        return;
    }
    if (answer === "wait") {        // its title doesn't say which window it is yet:
        const id = winId(w);        // that ask doesn't count, ask again on the next title
        asked[id] = Math.max(0, (asked[id] || 1) - 1);
        return;
    }
    if (!answer || typeof answer !== "string") return;   // "" = leave it where it is
    try {
        if (answer === "all") {
            w.onAllDesktops = true;
            return;
        }
        const d = desktopById(answer);
        if (d) w.desktops = [d];
    } catch (e) {
        // window already gone
    }
}

function askPlace(w, refine) {
    if (!restoring || !w || !w.normalWindow || !(w.pid > 0)) return;
    const id = winId(w);
    const n = asked[id] || 0;
    if (n >= 3) return;          // first sighting + up to two title updates
    asked[id] = n + 1;
    callDBus(SVC, OBJ, IFACE, "Place", w.pid, String(w.resourceClass || ""),
             String(w.caption || ""), id, !!refine,
             function (answer) { applyPlacement(w, answer); });
}

function watch(w) {
    if (!w || !w.desktopsChanged) return;
    w.desktopsChanged.connect(requestSync);
    // A window going fullscreen (usually a game) is the service's cue to make room in RAM
    if (w.fullScreenChanged) w.fullScreenChanged.connect(requestSync);
    watchPrivacy(w);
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
        const cur = workspace.currentDesktop;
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

function watchPrivacy(w) {
    if (!managedForPrivacy(w)) return;
    w.desktopsChanged.connect(function () { updatePrivacy(w); });
    if (w.excludeFromCaptureChanged) w.excludeFromCaptureChanged.connect(function () { captureChanged(w); });
}

function updateAllPrivacy(adopt) {
    const wins = workspace.windowList();
    for (let i = 0; i < wins.length; i++) updatePrivacy(wins[i], adopt);
}

function updatePinnedPrivacy() {   // you went to another desktop: private or not?
    if (!anyPrivate) return;       // (no desktop private: nothing of this script's is hidden)
    const wins = workspace.windowList();
    for (let i = 0; i < wins.length; i++) if (wins[i] && wins[i].onAllDesktops) updatePrivacy(wins[i]);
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
    const text = !anyPrivate ? "No private desktops yet: make one with savestate private on"
        : show ? "Private desktops show in screenshots and recordings"
        : "Private desktops are hidden from screenshots and recordings";
    callDBus("org.kde.plasmashell", "/org/kde/osdService", "org.kde.osdService", "showText",
             show && anyPrivate ? "view-visible" : "view-private", text);
}

// Meta+K: keep the app you're looking at running when you leave its desktop
// (press again to let it freeze). Change the key in System Settings > Shortcuts > KWin.
registerShortcut("DesktopSaveStateKeep", "Desktop Save States: keep this app running (toggle)",
                 "Meta+K", function () {
    const w = workspace.activeWindow;
    if (w && w.pid > 0) {
        callDBus(SVC, OBJ, IFACE, "ToggleKeep", w.pid, String(w.resourceClass || ""));
    }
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

loadPrivate();
if (typeof options !== "undefined" && options && options.configChanged) {
    options.configChanged.connect(function () {
        if (loadPrivate()) {
            updateAllPrivacy(false);
            requestSync();
        }
    });
}

workspace.windowList().forEach(watch);
updateAllPrivacy(true);
workspace.windowAdded.connect(function (w) {
    watch(w);
    updatePrivacy(w);
    // (a window that opens on all desktops, from a KWin window rule or because the app
    // asked for it, stays there: the service isn't asked where it goes)
    if (restoring && w && w.normalWindow && !w.onAllDesktops) {
        askPlace(w, false);
        // Apps often set their real title a moment after opening; that helps
        // tell several windows of the same app apart.
        if (w.captionChanged) w.captionChanged.connect(function () { askPlace(w, true); });
    }
    if (isMain(w)) requestSync();
});
workspace.windowRemoved.connect(function (w) {
    let main = true;
    try {
        main = isMain(w);
        const id = winId(w);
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
