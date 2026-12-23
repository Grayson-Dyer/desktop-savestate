// Drives the panel widget's line to the service (plasmoid/contents/ui/Backend.qml) on a
// test bus and prints what it sees, one "STEP ..." line at a time; tests/plasma_widget.sh
// checks those and what the stand-ins (tests/fake_service.py) were asked.
//   qml6 tests/widget_service.qml              with the stand-in service: Summary, pausing
//                                              at a click, the details, the buttons, and
//                                              the Changed message the service sends
//   qml6 tests/widget_service.qml -- alone     no service on the bus: turned off, or not
//                                              running (then a click starts it)
import QtQuick
import "../plasmoid/contents/ui" as Widget

Item {
    id: test

    readonly property bool alone: Qt.application.arguments.indexOf("alone") >= 0
    property int step: 0
    property int waited: 0

    Widget.Backend { id: s }

    function say(what) {
        console.log("STEP " + what)
    }
    function done() {
        say("done")
        Qt.quit()
    }

    Timer {
        interval: 100
        repeat: true
        running: true
        onTriggered: {
            test.waited += interval
            if (test.waited > 20000) {
                test.say("timed out at step " + test.step + " (mode " + s.mode + ")")
                Qt.exit(1)
                return
            }
            if (test.alone)
                test.alone_step()
            else
                test.service_step()
        }
    }

    function service_step() {
        switch (step) {
        case 0:     // it finds the service and gets its Summary
            if (s.running && s.summary.frozen === 2) {
                say("summary mode=" + s.mode + " problem=" + s.problem)
                s.toggle()
                say("clicked mode=" + s.mode)            // (the icon doesn't wait for the reply)
                step = 1
            }
            break
        case 1:     // the reply to SetPaused
            if (s.summary.frozen === 0) {
                say("paused mode=" + s.mode)
                s.looking = true
                step = 2
            }
            break
        case 2:     // looking: the details come
            if (s.overview && s.overview.apps) {
                say("details apps=" + s.overview.apps.length + " problems=" + s.problems.length
                    + " problem=" + s.problem)
                s.keepRunning("app-code-1.scope", true)
                s.keepInRam("code", false)
                s.everywhere("app-code-1.scope", true)
                step = 3
            }
            break
        case 3:     // the service's own message: the icon changed (a problem now)
            if (s.summary.rev === 1) {
                say("changed problem=" + s.summary.problem)
                step = 4
            }
            break
        case 4:     // private desktops: the widget's Hide button (KWin's shortcut for it)
            s.privateShow(false)
            step = 5
            break
        case 5:     // (a moment for that, and the details it asked for after Changed)
            s.looking = false
            done()
            break
        }
    }

    function alone_step() {
        switch (step) {
        case 0:     // not on the bus: after a moment it asks systemd why
            if (s.mode !== "unknown") {
                say("mode=" + s.mode + " problem=" + s.problem)
                s.toggle()
                step = 1
            }
            break
        case 1:
            if (waited > 5000)
                done()
            break
        }
    }
}
