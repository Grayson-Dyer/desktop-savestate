// Desktop Save States (KWin script, Plasma 6)
// Tells the desktop-savestate service about every window and whether it is
// visible on the current virtual desktop. The service does the freezing.
// An app is only frozen when NONE of its windows (including popups, overlays
// and other helper windows) is showing on the desktop you're on.
// After you log in, the service also says which desktop each reopened window
// was on, and this script puts it back there.

const SVC = "local.savestate";
const OBJ = "/local/savestate";
const IFACE = "local.savestate";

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

function onCurrentDesktop(w, cur) {
    if (w.onAllDesktops) return true;           // pinned to all desktops = keep running
    const ds = w.desktops || [];
    for (let i = 0; i < ds.length; i++) {
        if (ds[i] && cur && ds[i].id === cur.id) return true;
    }
    return false;
}

function desktopLabel(w) {
    if (w.onAllDesktops) return "All desktops";
    const ds = w.desktops || [];
    const names = [];
    for (let i = 0; i < ds.length; i++) if (ds[i]) names.push(ds[i].name);
    return names.join(", ");
}

function desktopIds(w) {
    const ds = w.desktops || [];
    const ids = [];
    for (let i = 0; i < ds.length; i++) if (ds[i]) ids.push(String(ds[i].id));
    return ids;
}

function winId(w) {
    return String(w.internalId);
}

function sync() {
    const cur = workspace.currentDesktop;
    const wins = workspace.windowList();
    const out = [];
    for (let i = 0; i < wins.length; i++) {
        const w = wins[i];
        if (!w || !(w.pid > 0) || w.deleted) continue;
        out.push([w.pid, onCurrentDesktop(w, cur), desktopLabel(w),
                  String(w.resourceClass || ""), String(w.caption || ""),
                  kind(w), !!w.fullScreen, desktopIds(w), winId(w)]);
    }
    const desks = [];
    const all = workspace.desktops || [];
    for (let i = 0; i < all.length; i++) desks.push([String(all[i].id), String(all[i].name)]);
    const payload = { current: cur ? cur.name : "", desktops: desks, windows: out };
    callDBus(SVC, OBJ, IFACE, "Update", JSON.stringify(payload));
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
    w.desktopsChanged.connect(sync);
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

workspace.windowList().forEach(watch);
workspace.windowAdded.connect(function (w) {
    watch(w);
    if (restoring && w && w.normalWindow) {
        askPlace(w, false);
        // Apps often set their real title a moment after opening; that helps
        // tell several windows of the same app apart.
        if (w.captionChanged) w.captionChanged.connect(function () { askPlace(w, true); });
    }
    if (isMain(w)) sync();
});
workspace.windowRemoved.connect(function (w) {
    let main = true;
    try {
        main = isMain(w);
        delete asked[winId(w)];
    } catch (e) {
        main = true;
    }
    if (main) sync();
});
workspace.currentDesktopChanged.connect(function () { sync(); });
sync();
