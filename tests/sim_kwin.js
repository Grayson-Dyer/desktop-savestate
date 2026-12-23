// Runs the KWin script against a fake KWin and checks what it sends and does.
const fs = require("fs");
const assert = require("assert");

function Sig() {
    const h = [];
    return { connect: f => { h.push(f); }, disconnect: f => { const i = h.indexOf(f); if (i >= 0) h.splice(i, 1); },
             emit: (...a) => h.slice().forEach(f => f(...a)), get count() { return h.length; } };
}
const D1 = { id: "d1", name: "Desktop 1" }, D2 = { id: "d2", name: "Desktop 2" }, D3 = { id: "d3", name: "Desktop 3" };
let nextId = 1;
// A window as KWin's scripts see it: changing its desktops (or fullscreen, minimized) says so
function W(pid, desktops, opts = {}) {
    const w = Object.assign({ pid, normalWindow: true, dialog: false, transient: false, modal: false,
                              resourceClass: "floorp", desktopFileName: "", caption: "t" + pid,
                              internalId: "{w" + (nextId++) + "}", output: null, unresponsive: false,
                              desktopsChanged: Sig(), captionChanged: Sig(), fullScreenChanged: Sig(),
                              minimizedChanged: Sig(), windowClassChanged: Sig(), outputChanged: Sig(),
                              unresponsiveChanged: Sig() }, opts);
    let ds = opts.onAllDesktops ? [] : desktops, full = !!opts.fullScreen, min = !!opts.minimized;
    const same = (a, b) => a.length === b.length && a.every((d, i) => d === b[i]);
    const set = v => { if (!same(v, ds)) { ds = v; w.desktopsChanged.emit(); } };
    Object.defineProperties(w, {
        desktops: { get: () => ds, set, enumerable: true },
        onAllDesktops: { get: () => ds.length === 0, enumerable: true,
                         set: v => { if (v !== (ds.length === 0)) set(v ? [] : [global.workspace.currentDesktop]); } },
        fullScreen: { get: () => full, set: v => { full = v; w.fullScreenChanged.emit(); } },
        minimized: { get: () => min, set: v => { min = v; w.minimizedChanged.emit(); } } });
    return w;
}
global.workspace = { currentDesktop: D1 };
const wins = [W(10, [D1]), W(20, [D2]), W(30, [], { onAllDesktops: true }),
              W(40, [D2], { normalWindow: false }), W(0, [D1]), W(60, [D1, D2])];
const calls = [];
let placeAnswer = "";
global.workspace = { currentDesktop: D1, desktops: [D1, D2, D3], windowList: () => wins,
                     windowAdded: Sig(), windowRemoved: Sig(), currentDesktopChanged: Sig() };
let updateAnswer = "";
global.callDBus = (...a) => {
    calls.push(a);
    const cb = a[a.length - 1];
    if (a[3] === "Place" && typeof cb === "function") cb(placeAnswer);   // service replies
    if (a[3] === "Update" && typeof cb === "function") { const u = updateAnswer; updateAnswer = ""; cb(u); }
};
const shortcuts = {};
global.registerShortcut = (n, t, k, f) => { shortcuts[k || n] = f; };
eval(fs.readFileSync("kwin/contents/code/main.js", "utf8"));

const last = name => calls.filter(c => c[3] === name).at(-1);
let p = JSON.parse(last("Update")[4]);
assert.deepStrictEqual(p.desktops, [["d1", "Desktop 1"], ["d2", "Desktop 2"], ["d3", "Desktop 3"]]);
assert.strictEqual(p.windows.length, 5, "pid 0 is skipped");
assert.deepStrictEqual(p.windows[0].slice(7), [["d1"], "{w1}", false, ""], "desktop ids, window id, minimized, app id");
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
// it was on two desktops (not all): back on both; one that's gone is left out
placeAnswer = "d1,d3,gone";
nw.captionChanged.emit();
assert.deepStrictEqual(nw.desktops, [D1, D3], "back on every desktop it was on");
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
assert.ok(nw.captionChanged.count === 0 && w1.captionChanged.count === 0 && bw.captionChanged.count === 0,
          "and titles are no longer listened to");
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
    list[0].desktops = [D2];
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
    g.fullScreen = true; flush();
    assert.strictEqual(updates().length, before + 1, "going fullscreen is reported");
    const last = JSON.parse(updates().at(-1)[4]);
    assert.strictEqual(last.script, 5);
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
    list[0].desktops = [D2]; assert.ok(hid(list[0]), "moved onto it: hidden");
    list[0].desktops = [D1]; assert.ok(!hid(list[0]), "moved off: shown again");
    list[3].desktops = [D3];
    assert.ok(!hid(list[3]), "one hidden before a reload counts as this script's: shown when it leaves");
    // a window you hid yourself stays hidden wherever it goes
    const mine = PW(60, [D1]); list.push(mine); ws.windowAdded.emit(mine);
    mine.excludeFromCapture = true;
    mine.desktops = [D2]; mine.desktops = [D1];
    assert.ok(hid(mine), "yours stays hidden");
    // one you show yourself on a private desktop stays shown there, until it leaves
    list[1].excludeFromCapture = false;
    list[1].desktops = [D2, D3];
    assert.ok(!hid(list[1]), "you showed it: it stays shown");
    list[1].desktops = [D1]; list[1].desktops = [D2];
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
// Everything new in 1.6: several desktops, rules, screens with their own desktop, prompts
{
    const vm = require("vm");
    function load(list, extra = {}) {
        const s = { sent: [], keys: {}, reply: "", list };
        s.ws = Object.assign({ currentDesktop: D1, desktops: [D1, D2, D3], windowList: () => list, activeWindow: null,
                               windowAdded: Sig(), windowRemoved: Sig(), currentDesktopChanged: Sig(),
                               windowActivated: Sig(), desktopsChanged: Sig(), screensChanged: Sig() }, extra.ws);
        global.workspace = s.ws;
        vm.runInNewContext(fs.readFileSync("kwin/contents/code/main.js", "utf8"), {
            workspace: s.ws, options: extra.options, Date: extra.Date || Date,
            readConfig: (k, d) => d,
            callDBus: (...a) => {
                s.sent.push(a);
                const cb = a.at(-1);
                if (a[3] === "Update" && typeof cb === "function") { const r = s.reply; s.reply = ""; cb(r); }
                if (a[3] === "Place" && typeof cb === "function") s.late ? s.late.push(cb) : cb("");
            },
            registerShortcut: (n, t, k, f) => { s.keys[n] = [k, f]; } });
        s.report = () => JSON.parse(s.sent.filter(c => c[3] === "Update").at(-1)[4]);
        s.count = n => s.sent.filter(c => c[3] === n).length;
        s.add = w => { list.push(w); s.ws.windowAdded.emit(w); return w; };
        s.here = pid => s.report().windows.find(w => w[0] === pid)[1];
        return s;
    }
    const on = w => Array.from(w.desktops, d => d.id).join("+");
    // Rules (all-desktops, desktops=): the service sends them with its answer to a report
    const vesk = W(10, [D2], { resourceClass: "vesktop" }), edit = W(20, [D1], { resourceClass: "code" });
    let s = load([vesk, edit]);
    s.reply = JSON.stringify({ heard: 7, pins: [["vesktop", "all"], ["claude", ["d1", "d3"]]] });
    s.keys.DesktopSaveStateReport[1]();
    assert.ok(vesk.onAllDesktops, "a rule for every desktop: its open window goes there");
    assert.strictEqual(on(edit), "d1", "others stay where they are");
    assert.strictEqual(s.report().heard, 7, "the next report says which rules it has");
    const places = s.count("Place");
    const cl = s.add(W(30, [D2], { resourceClass: "Claude", desktopFileName: "com.anthropic.Claude" }));
    assert.strictEqual(on(cl), "d1+d3", "a new window opens on the desktops its rule names");
    assert.strictEqual(s.count("Place"), places, "and the service isn't asked where it goes");
    assert.ok(s.add(W(31, [D2], { resourceClass: "vesktop" })).onAllDesktops, "a new window on every desktop");
    const dlg = s.add(W(31, [D2], { resourceClass: "vesktop", transient: true, normalWindow: false, dialog: true }));
    assert.strictEqual(on(dlg), "d2", "its dialogs go where their window is");
    vesk.desktops = [D2];
    s.ws.currentDesktop = D3; s.ws.currentDesktopChanged.emit();
    assert.strictEqual(on(vesk), "d2", "you can move it elsewhere for now");
    vesk.onAllDesktops = true;
    s.reply = JSON.stringify({ heard: 8, pins: [["claude", ["d1", "d3"]]] }); s.keys.DesktopSaveStateReport[1]();
    assert.strictEqual(on(vesk), "d3", "its rule is gone: only on the desktop you're on");
    assert.strictEqual(on(cl), "d1+d3", "the other rule still holds, nothing moved");
    // At login: a rule comes in while the service still works out where a window was. The
    // rule wins, whichever answer is the last
    const back = load([]); back.late = [];
    const both = back.add(W(32, [D1], { resourceClass: "vesktop" })), other = back.add(W(33, [D1], { resourceClass: "code" }));
    back.reply = JSON.stringify({ heard: 3, pins: [["vesktop", "all"]] }); back.keys.DesktopSaveStateReport[1]();
    assert.strictEqual(back.late.length, 2); back.late.forEach(f => f("d2"));
    assert.deepStrictEqual([on(both), on(other)], ["", "d2"], "its rule isn't undone by a later answer");
    global.workspace = s.ws;
    // Meta+Shift+K: this app on every desktop, and back
    s.ws.activeWindow = edit; s.keys.DesktopSaveStateEverywhere[1]();
    assert.strictEqual(s.keys.DesktopSaveStateEverywhere[0], "Meta+Shift+K");
    assert.ok(edit.onAllDesktops, "pinned at once");
    assert.deepStrictEqual(s.sent.filter(c => c[3] === "KeepEverywhere").at(-1).slice(4), [20, "code", true], "and written down");
    s.keys.DesktopSaveStateEverywhere[1]();
    assert.strictEqual(on(edit), "d3", "again: only on this desktop");
    s.ws.activeWindow = dlg; dlg.transientFor = vesk; s.keys.DesktopSaveStateEverywhere[1]();
    assert.ok(vesk.onAllDesktops, "from a dialog: the window it belongs to");
    // Minimized windows are reported, and only make a report when a rule cares
    let n = s.count("Update"); cl.minimized = true;
    assert.strictEqual(s.count("Update"), n, "no rule needs it: no report");
    s.reply = JSON.stringify({ heard: 9, pins: [], minimized: true }); s.keys.DesktopSaveStateReport[1]();
    assert.strictEqual(s.report().windows.find(w => w[0] === 30)[9], true, "minimized");
    n = s.count("Update"); cl.minimized = false;
    assert.strictEqual(s.count("Update"), n + 1, "a rule needs it: reported");
    // A window that doesn't answer (you closed a frozen app from the task bar)
    cl.unresponsive = true; cl.unresponsiveChanged.emit();
    assert.deepStrictEqual(s.sent.filter(c => c[3] === "NotResponding").at(-1).slice(4), [30]);
    // Password prompts: on every desktop, unless that would take another window along
    const ask = s.add(W(40, [D2], { resourceClass: "org.kde.polkit-kde-authentication-agent-1", normalWindow: false, dialog: true }));
    assert.ok(ask.onAllDesktops, "a password prompt shows wherever you are");
    const held = s.add(W(41, [D2], { resourceClass: "org.kde.ksecretd", dialog: true, transient: true, modal: true }));
    assert.strictEqual(on(held), "d2", "one that holds its app's window stays with it");
    s.reply = JSON.stringify({ heard: 10, pins: [], prompts: false }); s.keys.DesktopSaveStateReport[1]();
    assert.ok(!s.add(W(42, [D2], { resourceClass: "pinentry-qt" })).onAllDesktops, "turned off in the settings");
    // The windows you used last, for the clipboard
    let clock = 1000;
    s = load([W(10, [D1]), W(20, [D1])], { Date: { now: () => clock }, ws: { activeWindow: { pid: 5 } } });
    clock += 100;
    s.ws.windowActivated.emit(s.list[0]); clock += 500; s.ws.windowActivated.emit(null);
    s.ws.windowActivated.emit(s.list[1]); clock += 200; s.keys.DesktopSaveStateReport[1]();
    assert.deepStrictEqual(s.report().used, [[20, 200], [10, 700], [5, 800]],
                           "newest first and how long ago, from the one in use when the script starts");
    // Screens that each have their own desktop (a KWin setting): what's on the other screen
    // is on screen too
    const left = { name: "left" }, right = { name: "right" }, shows = new Map([[left, D1], [right, D2]]);
    const opts = { perOutputVirtualDesktops: true, configChanged: Sig() };
    s = load([W(10, [D1], { output: left }), W(20, [D2], { output: right }), W(30, [D2], { output: left }),
              W(40, [D3], { output: right })],
             { options: opts, ws: { screens: [left, right], currentDesktopForScreen: o => shows.get(o) } });
    assert.deepStrictEqual([10, 20, 30, 40].map(s.here), [true, true, false, false],
                           "each window by the desktop its own screen shows");
    assert.strictEqual(s.report().current, "Desktop 1 and Desktop 2");
    shows.set(right, D3); s.ws.currentDesktopChanged.emit(D2, D3, right);
    assert.deepStrictEqual([10, 20, 30, 40].map(s.here), [true, false, false, true], "the right screen went to Desktop 3");
    s.list[2].output = right; shows.set(right, D2); s.list[2].outputChanged.emit(left);
    assert.ok(s.here(30), "a window moved to the other screen");
    opts.perOutputVirtualDesktops = false; opts.configChanged.emit();
    assert.deepStrictEqual([10, 20, 30, 40].map(s.here), [true, false, false, false], "the setting off again: one desktop for all");
    // Desktops added, renamed or removed are reported; Plasma's own windows aren't
    n = s.count("Update"); s.ws.desktops = [D1, D2]; s.ws.desktopsChanged.emit();
    assert.strictEqual(s.count("Update"), n + 1); assert.strictEqual(s.report().desktops.length, 2);
    s.add(W(50, [], { onAllDesktops: true, normalWindow: false, dock: true, resourceClass: "plasmashell" }));
    s.keys.DesktopSaveStateReport[1]();
    assert.ok(!s.report().windows.some(w => w[0] === 50), "panels aren't reported");
    // Each window's line in the report is kept until something in it changes: a renamed
    // desktop, a window moved, minimized or fullscreen, a new title or class
    const kept = W(60, [D1], { resourceClass: "kept" }), still = W(61, [D2], { resourceClass: "still" });
    const E2 = { id: "d2", name: "Work" };
    s = load([kept, still]);
    const line = pid => s.report().windows.find(w => w[0] === pid);
    s.ws.desktops = [D1, E2, D3]; s.ws.desktopsChanged.emit();
    assert.strictEqual(line(61)[2], "Work", "a renamed desktop");
    kept.desktops = [D1, D3]; assert.strictEqual(line(60)[2], "Desktop 1, Desktop 3"); assert.deepStrictEqual(line(60)[7], ["d1", "d3"]);
    kept.fullScreen = true; kept.fullScreenChanged.emit(); assert.strictEqual(line(60)[6], true);
    kept.minimized = true; kept.caption = "another title"; kept.resourceClass = "Renamed"; kept.windowClassChanged.emit();
    s.keys.DesktopSaveStateReport[1]();
    assert.strictEqual(line(60)[9], true); assert.strictEqual(line(60)[4], "another title"); assert.strictEqual(line(60)[3], "Renamed");
    kept.onAllDesktops = true; assert.deepStrictEqual([line(60)[1], line(60)[2], line(60)[7]], [true, "All desktops", []]);
    // What a desktop switch costs inside the compositor: one read per window (its title)
    let reads = 0;
    const many = Array.from({ length: 30 }, (_, i) => new Proxy(W(100 + i, [i % 2 ? D1 : D2], { captionNormal: "title " + i }), {
        get: (w, k) => { if (typeof k === "string" && !k.endsWith("Changed")) reads++; return w[k]; },
        set: (w, k, v) => { w[k] = v; return true; } }));
    s = load(many); s.ws.currentDesktop = D2; reads = 0; s.ws.currentDesktopChanged.emit();
    assert.ok(reads <= 30, "a desktop switch reads " + reads + " properties of 30 windows");
    assert.strictEqual(s.report().windows.filter(w => w[1]).length, 15);
    console.log("several desktops, rules, screens, prompts ok; a switch reads", reads, "properties of 30 windows");
}
console.log("kwin script tests OK");
