// Desktop Save States (KWin script, Plasma 6)
// Tells the desktop-savestate daemon about every window and whether it is
// visible on the current virtual desktop. The daemon does the freezing.
// An app is only frozen when NONE of its windows (including popups, overlays
// and other helper windows) is showing on the desktop you're on.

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

function sync() {
    const cur = workspace.currentDesktop;
    const wins = workspace.windowList();
    const out = [];
    for (let i = 0; i < wins.length; i++) {
        const w = wins[i];
        if (!w || !(w.pid > 0) || w.deleted) continue;
        out.push([w.pid, onCurrentDesktop(w, cur), desktopLabel(w),
                  String(w.resourceClass || ""), String(w.caption || ""),
                  kind(w), !!w.fullScreen]);
    }
    const payload = { current: cur ? cur.name : "", windows: out };
    callDBus(SVC, OBJ, IFACE, "Update", JSON.stringify(payload));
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
    if (isMain(w)) sync();
});
workspace.windowRemoved.connect(function (w) {
    let main = true;
    try { main = isMain(w); } catch (e) { main = true; }
    if (main) sync();
});
workspace.currentDesktopChanged.connect(function () { sync(); });
sync();
