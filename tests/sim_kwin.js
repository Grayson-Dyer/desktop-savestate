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
global.registerShortcut = (n, t, k, f) => { shortcuts[k] = f; };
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
    assert.strictEqual(last.script, 3);
    assert.strictEqual(last.windows.find(w => w[0] === 30)[6], true, "with the fullscreen flag");
    console.log("one report per burst ok");
}
console.log("kwin script tests OK");
