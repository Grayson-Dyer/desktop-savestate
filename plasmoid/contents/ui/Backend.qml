/*
    The widget's line to the Desktop Save States service, over D-Bus (no programs started,
    nothing polled while you aren't looking):
      - whether it's on the bus, and if not, whether it's turned off or just not running
      - its Summary (what the icon shows), which it sends again by itself (the Changed
        signal) whenever that changes
      - its Overview (the details), asked for only while `looking`: at once, then every
        2 seconds (every 15 on the desktop, where the details are always open)
      - pausing and starting again, keeping an app running, in RAM or on every desktop,
        starting it
*/
import QtQuick
import org.kde.plasma.workspace.dbus as DBus

Item {
    id: backend

    property bool looking: false      // the details are on screen
    property bool quick: true         // ...and someone's looking at them (not just on the desktop)

    property var summary: ({})        // its Summary, or its last Changed message
    property var overview: null       // its Overview, while the details are on screen
    property string unitState: ""     // systemd's word for it while it isn't on the bus
    property bool scriptLoaded: true  // whether KWin runs our script (checked with the details)
    property string trouble: ""       // the last call that went wrong
    property bool fetching: false

    readonly property bool running: watcher.registered
    // on, paused, off ('savestate off' masks it), stopped, or unknown (finding out)
    readonly property string mode: running ? (summary.paused ? "paused" : "on")
        : unitState.startsWith("masked") ? "off" : unitState === "" ? "unknown" : "stopped"
    // What's wrong, errors first: what only we can see, then what the service says
    readonly property var problems: {
        const list = []
        if (trouble !== "")
            list.push({level: "error", text: trouble, fix: ""})
        if (running && !scriptLoaded)
            list.push({level: "error", text: "KWin isn't running its part, so nothing gets frozen",
                       fix: "Run: savestate start (or log out and back in)"})
        const theirs = running && overview && overview.problems ? overview.problems : []
        return list.concat(theirs).sort((a, b) => (a.level === "error" ? 0 : 1) - (b.level === "error" ? 0 : 1))
    }
    // The worst of it, for the icon's badge (the Summary knows before the details are asked)
    readonly property string problem: {
        if (mode === "stopped" || problems.some(p => p.level === "error") || (running && summary.problem === "error"))
            return "error"
        return problems.length || (running && summary.problem) ? "warning" : ""
    }

    DBus.DBusServiceWatcher {
        id: watcher
        busType: DBus.BusType.Session
        watchedService: "local.savestate"
        onRegisteredChanged: backend.serviceChanged()
    }
    DBus.SignalWatcher {
        busType: DBus.BusType.Session
        service: "local.savestate"
        path: "/local/savestate"
        iface: "local.savestate"
        function dbusChanged(news) {
            backend.takeSummary(news)
            if (backend.looking)
                backend.fetchOverview()
        }
    }
    Timer {
        interval: backend.quick ? 2000 : 15000
        running: backend.looking && backend.running
        repeat: true
        onTriggered: backend.fetchOverview()
    }
    Timer {            // (not on the bus: wait a moment, it may be restarting or starting up)
        id: unitCheck
        interval: 3000
        onTriggered: if (!backend.running) backend.checkUnit()
    }
    onLookingChanged: if (backend.looking) backend.lookNow()
    Component.onCompleted: Qt.callLater(backend.serviceChanged)

    property var handled: null        // (whether it was on the bus when last looked at)
    function serviceChanged() {
        if (backend.handled === backend.running)
            return
        backend.handled = backend.running
        if (backend.running) {
            backend.unitState = ""
            backend.trouble = ""
            backend.call("Summary", "", [], backend.takeSummary)
            if (backend.looking)
                backend.lookNow()
        } else {
            backend.summary = {}
            backend.overview = null
            backend.unitState = ""
            unitCheck.restart()
        }
    }

    function lookNow() {
        if (backend.running) {
            backend.fetchOverview()
            backend.checkScript()
        } else {
            backend.checkUnit()
        }
    }

    function call(member, signature, args, done) {
        DBus.SessionBus.asyncCall({
            service: "local.savestate", path: "/local/savestate", iface: "local.savestate",
            member: member, signature: signature, arguments: args
        }, reply => {
            backend.trouble = ""
            if (done)
                done(reply.value)
        }, reply => {
            backend.trouble = reply.error.name === "org.freedesktop.DBus.Error.UnknownMethod"
                ? "The background service is older than this widget: run savestate start"
                : "Couldn't reach the background service: " + reply.error.message
        })
    }

    function parse(text) {
        try {
            return JSON.parse(text)
        } catch (e) {
            return null
        }
    }

    function takeSummary(text) {
        const news = backend.parse(text)
        if (news)
            backend.summary = news
    }

    function fetchOverview() {
        if (!backend.running || backend.fetching)
            return
        backend.fetching = true
        DBus.SessionBus.asyncCall({
            service: "local.savestate", path: "/local/savestate", iface: "local.savestate",
            member: "Overview", signature: "", arguments: []
        }, reply => {
            backend.fetching = false
            backend.trouble = ""
            const news = backend.parse(reply.value)
            if (news)
                backend.overview = news
        }, reply => {
            backend.fetching = false
            backend.trouble = "Couldn't reach the background service: " + reply.error.message
        })
    }

    // Clicking the icon: pause, or start freezing again (or start the service)
    function toggle() {
        if (!backend.running) {
            if (backend.mode === "stopped")
                backend.start()
            return
        }
        const pause = !backend.summary.paused
        backend.summary = Object.assign({}, backend.summary, {paused: pause})   // the icon answers at once
        backend.call("SetPaused", "(b)", [pause], backend.takeSummary)
    }

    function keepRunning(scope, on) {
        backend.call("KeepRunning", "(sb)", [scope, on], backend.fetchOverview)
    }

    function keepInRam(app, on) {
        backend.call("KeepInRam", "(sb)", [app, on])   // (it says when the rule is written)
    }

    function everywhere(scope, on) {
        backend.call("Everywhere", "(sb)", [scope, on])      // (the same)
    }

    // Not on the bus: turned off or just not running?
    function checkUnit() {
        DBus.SessionBus.asyncCall({
            service: "org.freedesktop.systemd1", path: "/org/freedesktop/systemd1",
            iface: "org.freedesktop.systemd1.Manager", member: "GetUnitFileState",
            signature: "(s)", arguments: ["desktop-savestate.service"]
        }, reply => backend.unitState = String(reply.value), () => backend.unitState = "unknown")
    }

    function start() {
        DBus.SessionBus.asyncCall({
            service: "org.freedesktop.systemd1", path: "/org/freedesktop/systemd1",
            iface: "org.freedesktop.systemd1.Manager", member: "StartUnit",
            signature: "(ss)", arguments: ["desktop-savestate.service", "replace"]
        }, () => backend.trouble = "", reply => backend.trouble = "Couldn't start it: " + reply.error.message)
    }

    // Private desktops: let screenshots and recordings see them for now, or hide them again
    // (the KWin script's own shortcuts, as "savestate private show" / "hide" use them)
    function privateShow(show) {
        DBus.SessionBus.asyncCall({
            service: "org.kde.kglobalaccel", path: "/component/kwin",
            iface: "org.kde.kglobalaccel.Component", member: "invokeShortcut", signature: "(s)",
            arguments: [show ? "DesktopSaveStatePrivateShow" : "DesktopSaveStatePrivateHide"]
        }, () => backend.trouble = "", reply => backend.trouble = "Couldn't reach KWin's shortcuts: " + reply.error.message)
    }

    function checkScript() {
        DBus.SessionBus.asyncCall({
            service: "org.kde.KWin", path: "/Scripting", iface: "org.kde.kwin.Scripting",
            member: "isScriptLoaded", signature: "(s)", arguments: ["desktop-savestate"]
        }, reply => backend.scriptLoaded = reply.value !== false, () => backend.scriptLoaded = true)
    }
}
