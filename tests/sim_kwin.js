// Runs the KWin script against a fake KWin and checks what it sends and does.
const fs = require("fs");
const assert = require("assert");

function Sig() { const h = []; return { connect: f => h.push(f), emit: (...a) => h.forEach(f => f(...a)) }; }
const D1 = { id: "d1", name: "Desktop 1" }, D2 = { id: "d2", name: "Desktop 2" }, D3 = { id: "d3", name: "Desktop 3" };
let nextId = 1;
function W(pid, desktops, opts = {}) {
    return Object.assign({ pid, desktops, onAllDesktops: false, normalWindow: true, dialog: false,
                           resourceClass: "floorp", caption: "t" + pid, internalId: "{w" + (nextId++) + "}",
                           fullScreen: false, desktopsChanged: Sig(), captionChanged: Sig(),
                           fullScreenChanged: Sig() }, opts);
}
const wins = [W(10, [D1]), W(20, [D2]), W(30, [], { onAllDesktops: true }),
              W(40, [D2], { normalWindow: false }), W(0, [D1]), W(60, [D1, D2])];
const calls = [];
let placeAnswer = "";
global.workspace = { currentDesktop: D1, desktops: [D1, D2, D3], windowList: () => wins,
                     windowAdded: Sig(), windowRemoved: Sig(), currentDesktopChanged: Sig() };
global.callDBus = (...a) => {
    calls.push(a);
    const cb = a[a.length - 1];
    if (a[3] === "Place" && typeof cb === "function") cb(placeAnswer);   // service replies
};
const shortcuts = {};
global.registerShortcut = (n, t, k, f) => { shortcuts[k || n] = f; };
eval(fs.readFileSync("kwin/contents/code/main.js", "utf8"));

const last = name => calls.filter(c => c[3] === name).at(-1);
let p = JSON.parse(last("Update")[4]);
assert.deepStrictEqual(p.desktops, [["d1", "Desktop 1"], ["d2", "Desktop 2"], ["d3", "Desktop 3"]]);
assert.strictEqual(p.windows.length, 5, "pid 0 is skipped");
assert.deepStrictEqual(p.windows[0].slice(7), [["d1"], "{w1}"], "desktop ids + window id reported");
assert.strictEqual(p.windows[0][1], true);
console.log("initial:", JSON.stringify(p.windows.map(w => [w[0], w[1], w[2]])));

workspace.currentDesktop = D2; workspace.currentDesktopChanged.emit(D1);
p = JSON.parse(last("Update")[4]);
assert.deepStrictEqual(p.windows.map(w => w[1]), [false, true, true, true, true]);
console.log("switch ok");

// A reopened window after login: the service says it belongs on Desktop 3
placeAnswer = "d3";
const nw = W(70, [D1], { caption: "Visual Studio Code", resourceClass: "code" });
wins.push(nw); workspace.windowAdded.emit(nw);
assert.deepStrictEqual(last("Place").slice(4, 9), [70, "code", "Visual Studio Code", nw.internalId, false]);
assert.deepStrictEqual(nw.desktops, [D3], "window moved to Desktop 3");
// its real title arrives: asked again as a refinement, answer "all" pins it
placeAnswer = "all";
nw.caption = "main.py - api"; nw.captionChanged.emit();
assert.strictEqual(last("Place")[8], true);
assert.strictEqual(nw.onAllDesktops, true);
// asks at most 3 times per window
nw.captionChanged.emit(); nw.captionChanged.emit(); nw.captionChanged.emit();
assert.strictEqual(calls.filter(c => c[3] === "Place" && c[7] === nw.internalId).length, 3);
// "" = leave it alone
placeAnswer = "";
const nw2 = W(80, [D2], { resourceClass: "gimp" });
wins.push(nw2); workspace.windowAdded.emit(nw2);
assert.deepStrictEqual(nw2.desktops, [D2]);
// popups/menus are never placed
const pop = W(81, [D2], { normalWindow: false, popupWindow: true });
const before = calls.filter(c => c[3] === "Place").length;
wins.push(pop); workspace.windowAdded.emit(pop);
assert.strictEqual(calls.filter(c => c[3] === "Place").length, before);
// a window that opens on all desktops (a KWin window rule, or the app asked) stays there
placeAnswer = "d2";
const ruled = W(83, [], { onAllDesktops: true, resourceClass: "vesktop", caption: "Discord" });
wins.push(ruled); workspace.windowAdded.emit(ruled);
ruled.caption = "#general - Discord"; ruled.captionChanged.emit();
assert.strictEqual(calls.filter(c => c[3] === "Place").length, before, "not asked where it goes");
assert.ok(ruled.onAllDesktops, "still on all desktops");
// A browser window before its page is back: "wait" answers don't use up its asks
placeAnswer = "wait";
const bw = W(82, [D1], { caption: "Ablaze Floorp" });
wins.push(bw); workspace.windowAdded.emit(bw);
bw.caption = ""; bw.captionChanged.emit();
bw.caption = "Ablaze Floorp"; bw.captionChanged.emit();
assert.deepStrictEqual(bw.desktops, [D1], "not moved while waiting");
placeAnswer = "d2";
bw.caption = "Some video - YouTube — Ablaze Floorp"; bw.captionChanged.emit();
assert.deepStrictEqual(bw.desktops, [D2], "placed once its real title is there");
const bwAsks = () => calls.filter(c => c[3] === "Place" && c[7] === bw.internalId).length;
assert.strictEqual(bwAsks(), 4);
bw.captionChanged.emit(); bw.captionChanged.emit(); bw.captionChanged.emit();
assert.strictEqual(bwAsks(), 6, "real answers still count: 3 at most");
console.log("placement ok");

// The service says restoring is over: one last question, then never again
placeAnswer = "done";
const placesBefore = () => calls.filter(c => c[3] === "Place").length;
const w1 = W(90, [D1], { resourceClass: "code" });
wins.push(w1); workspace.windowAdded.emit(w1);
const n1 = placesBefore();
const w2 = W(91, [D1], { resourceClass: "konsole" });
wins.push(w2); workspace.windowAdded.emit(w2);
w1.captionChanged.emit(); nw.captionChanged.emit();
assert.strictEqual(placesBefore(), n1, "no Place calls after done");
assert.deepStrictEqual(w1.desktops, [D1], "done never moves a window");
assert.ok(JSON.parse(last("Update")[4]).windows.some(w => w[0] === 91), "updates keep flowing");
console.log("done ok");

workspace.activeWindow = wins[1]; shortcuts["Meta+K"]();
assert.deepStrictEqual(last("ToggleKeep").slice(4), [20, "floorp"]);
console.log("Meta+K: ToggleKeep", last("ToggleKeep").slice(4).join(" "));
// With KWin's timers (QTimer, as in Plasma 6): a burst of changes goes out as one report
{
    const vm = require("vm");
    const due = [];
    function QTimer() {
        const t = this;
        Object.assign(t, { singleShot: false, interval: -1, active: false, timeout: Sig() });
        t.start = () => { t.active = true; due.push(t); };
    }
    const flush = () => { while (due.length) { const t = due.shift(); t.active = false; t.timeout.emit(); } };
    const sent = [];
    const ws = { currentDesktop: D1, desktops: [D1, D2], windowList: () => list,
                 windowAdded: Sig(), windowRemoved: Sig(), currentDesktopChanged: Sig() };
    const list = [W(10, [D1]), W(20, [D2])];
    vm.runInNewContext(fs.readFileSync("kwin/contents/code/main.js", "utf8"),
                       { workspace: ws, callDBus: (...a) => sent.push(a), registerShortcut: () => {}, QTimer });
    const updates = () => sent.filter(c => c[3] === "Update");
    assert.strictEqual(updates().length, 1, "the first report goes out right away");
    assert.ok(due.length === 0);
    for (let i = 0; i < 5; i++) { const w = W(100 + i, [D2]); list.push(w); ws.windowAdded.emit(w); }
    list[0].desktops = [D2]; list[0].desktopsChanged.emit();
    ws.currentDesktop = D2; ws.currentDesktopChanged.emit();
    assert.strictEqual(updates().length, 1, "nothing sent in the middle of a burst");
    assert.strictEqual(due.length, 1, "one timer for the whole burst");
    flush();
    assert.strictEqual(updates().length, 2, "one report for the whole burst");
    const q = JSON.parse(updates().at(-1)[4]);
    assert.strictEqual(q.current, "Desktop 2");
    assert.deepStrictEqual(q.windows.map(w => w[1]), [true, true, true, true, true, true, true]);
    ws.currentDesktop = D1; ws.currentDesktopChanged.emit(); flush();
    assert.strictEqual(updates().length, 3, "a desktop switch on its own: sent as soon as KWin is done with it");
    const gone = list.pop(); ws.windowRemoved.emit(gone); flush();
    assert.strictEqual(JSON.parse(updates().at(-1)[4]).windows.length, 6, "closed window no longer reported");
    // going fullscreen (a game) is reported too, and every report says what script it is
    const g = W(30, [D2]); list.push(g); ws.windowAdded.emit(g); flush();
    const before = updates().length;
    g.fullScreen = true; g.fullScreenChanged.emit(); flush();
    assert.strictEqual(updates().length, before + 1, "going fullscreen is reported");
    const last = JSON.parse(updates().at(-1)[4]);
    assert.strictEqual(last.script, 4);
    assert.strictEqual(last.windows.find(w => w[0] === 30)[6], true, "with the fullscreen flag");
    console.log("one report per burst ok");
}
// Private desktops: their windows stay out of screenshots and screen recordings
{
    const vm = require("vm");
    function PW(pid, desktops, opts = {}) {      // a window with KWin's "exclude from capture"
        const w = W(pid, desktops, Object.assign({ utility: false, transient: false }, opts));
        let hidden = !!opts.excludeFromCapture;
        w.excludeFromCaptureChanged = Sig();
        Object.defineProperty(w, "excludeFromCapture", {
            get: () => hidden,
            set: v => {
                v = w.forced === undefined ? !!v : w.forced;     // (a window rule that forces it wins)
                if (v !== hidden) { hidden = v; w.excludeFromCaptureChanged.emit(); }
            } });
        return w;
    }
    let conf = "d2";
    const options = { configChanged: Sig() };
    const osd = [], sent = [], keys = {};
    const list = [PW(10, [D1]), PW(20, [D2]), PW(30, [], { onAllDesktops: true }),
                  PW(40, [D2], { excludeFromCapture: true }),          // hidden before the script was reloaded
                  PW(50, [D2], { normalWindow: false, popupWindow: true })];
    const ws = { currentDesktop: D1, desktops: [D1, D2, D3], windowList: () => list,
                 windowAdded: Sig(), windowRemoved: Sig(), currentDesktopChanged: Sig() };
    vm.runInNewContext(fs.readFileSync("kwin/contents/code/main.js", "utf8"), {
        workspace: ws, options, readConfig: (k, d) => (k === "PrivateDesktops" ? conf : d),
        callDBus: (...a) => (a[3] === "showText" ? osd : sent).push(a),
        registerShortcut: (n, t, k, f) => { keys[n] = [k, f]; } });
    const hid = w => w.excludeFromCapture;
    const report = () => JSON.parse(sent.filter(c => c[3] === "Update").at(-1)[4]);
    const press = n => keys[n][1]();
    assert.ok(hid(list[1]) && !hid(list[0]), "Desktop 2 is private: its window is hidden, Desktop 1's isn't");
    assert.ok(!hid(list[2]), "a window pinned to all desktops isn't hidden on a desktop that isn't private");
    ws.currentDesktop = D2; ws.currentDesktopChanged.emit();
    assert.ok(hid(list[2]) && hid(list[1]), "...but while you're on a private desktop it's hidden too");
    ws.currentDesktop = D3; ws.currentDesktopChanged.emit();
    assert.ok(!hid(list[2]), "and shown again on one that isn't");
    ws.currentDesktop = D1; ws.currentDesktopChanged.emit();
    assert.ok(!hid(list[4]), "popups get it from their window, from KWin: not set here");
    assert.deepStrictEqual(report().private, { desktops: [["d2", "Desktop 2"]], shown: false });
    assert.strictEqual(keys.DesktopSaveStatePrivate[0], "Meta+Shift+P");
    // moving windows on and off it
    list[0].desktops = [D2]; list[0].desktopsChanged.emit(); assert.ok(hid(list[0]), "moved onto it: hidden");
    list[0].desktops = [D1]; list[0].desktopsChanged.emit(); assert.ok(!hid(list[0]), "moved off: shown again");
    list[3].desktops = [D3]; list[3].desktopsChanged.emit();
    assert.ok(!hid(list[3]), "one hidden before a reload counts as this script's: shown when it leaves");
    // a window you hid yourself stays hidden wherever it goes
    const mine = PW(60, [D1]); list.push(mine); ws.windowAdded.emit(mine);
    mine.excludeFromCapture = true;
    mine.desktops = [D2]; mine.desktopsChanged.emit(); mine.desktops = [D1]; mine.desktopsChanged.emit();
    assert.ok(hid(mine), "yours stays hidden");
    // one you show yourself on a private desktop stays shown there, until it leaves
    list[1].excludeFromCapture = false;
    list[1].desktops = [D2, D3]; list[1].desktopsChanged.emit();
    assert.ok(!hid(list[1]), "you showed it: it stays shown");
    list[1].desktops = [D1]; list[1].desktopsChanged.emit(); list[1].desktops = [D2]; list[1].desktopsChanged.emit();
    assert.ok(hid(list[1]), "back on the private desktop later: hidden again");
    // a window opening there is hidden right away
    const nw = PW(70, [D2]); list.push(nw); ws.windowAdded.emit(nw);
    assert.ok(hid(nw), "a new window there: hidden at once");
    // Meta+Shift+P: recordings may see them, with a message on screen; again: hidden
    press("DesktopSaveStatePrivate");
    assert.ok(!hid(nw) && !hid(list[1]) && hid(mine), "shown for now (yours stays hidden)");
    ws.currentDesktop = D2; ws.currentDesktopChanged.emit();
    assert.ok(!hid(list[2]), "a pinned window too, while they're shown");
    ws.currentDesktop = D1; ws.currentDesktopChanged.emit();
    assert.deepStrictEqual(osd.at(-1).slice(4), ["view-visible", "Private desktops show in screenshots and recordings"]);
    assert.strictEqual(report().private.shown, true, "and the service is told");
    const nw2 = PW(80, [D2]); list.push(nw2); ws.windowAdded.emit(nw2);
    assert.ok(!hid(nw2), "while shown, new windows there aren't hidden either");
    press("DesktopSaveStatePrivate");
    assert.ok(hid(nw) && hid(nw2) && hid(list[1]), "hidden again");
    assert.strictEqual(osd.at(-1)[5], "Private desktops are hidden from screenshots and recordings");
    press("DesktopSaveStatePrivateShow"); press("DesktopSaveStatePrivateShow");
    assert.ok(!hid(nw), "show (savestate private show)"); press("DesktopSaveStatePrivateHide");
    assert.ok(hid(nw), "hide (savestate private hide)");
    // the setting changes (savestate private on/off): KWin's settings are read again
    conf = "d3"; options.configChanged.emit();
    assert.ok(!hid(nw) && !hid(list[1]) && hid(list[3]), "Desktop 3 private now, Desktop 2 not");
    assert.deepStrictEqual(report().private.desktops, [["d3", "Desktop 3"]]);
    // a window rule that forces it wins, and nothing breaks
    const forced = PW(90, [D3], { forced: false }); list.push(forced); ws.windowAdded.emit(forced);
    assert.ok(!hid(forced), "a window rule that says no wins");
    // no private desktop: everything this script hid is shown, and the key says how to make one
    conf = ""; options.configChanged.emit();
    assert.ok(!hid(list[3]) && hid(mine), "only what this script hid");
    press("DesktopSaveStatePrivate");
    assert.strictEqual(osd.at(-1)[5], "No private desktops yet: make one with savestate private on");
    console.log("private desktops ok");
}
console.log("kwin script tests OK");
