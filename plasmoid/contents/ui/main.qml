/*
    Desktop Save States panel widget: what's frozen and how much memory it holds, with
    freezing on/off, and per app: keep it running (like Meta+K) or keep it in RAM.

    It costs nothing while closed: the service is only asked (one busctl call) when
    Plasma starts, when you hover over the icon, and every 2 seconds while it's open.
    (On the desktop instead of a panel it's always open: every 10 seconds.)
*/
import QtQuick
import QtQuick.Layouts
import org.kde.plasma.plasmoid
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.components as PlasmaComponents3
import org.kde.plasma.extras as PlasmaExtras
import org.kde.plasma.plasma5support as P5Support
import org.kde.kirigami as Kirigami

PlasmoidItem {
    id: root

    // The service's last Overview (see the daemon), or null when it isn't running
    property var info: null
    // Turned off with 'savestate off': then the service isn't even asked
    property bool off: false
    property bool busy: false
    readonly property var apps: info ? info.apps : []
    readonly property int frozenCount: apps.filter(a => a.state !== "running").length
    readonly property string overviewCommand:
        "test -e \"$HOME/.config/desktop-savestate/off\" && echo off || "
        + "busctl --user --auto-start=no --json=short call local.savestate /local/savestate local.savestate Overview"

    Plasmoid.icon: off ? "media-playback-stop" : info && info.paused ? "media-playback-pause" : "desktop-savestate"
    toolTipMainText: "Desktop Save States"
    toolTipSubText: summary()

    function size(bytes) {
        if (bytes >= 1073741824) return (bytes / 1073741824).toFixed(1) + " GiB"
        return Math.round(bytes / 1048576) + " MiB"
    }
    function age(seconds) {
        if (seconds < 60) return seconds + " s"
        if (seconds < 3600) return Math.floor(seconds / 60) + " min"
        return Math.floor(seconds / 3600) + " h " + Math.floor(seconds % 3600 / 60) + " min"
    }
    function quote(text) {
        return "'" + String(text).replace(/'/g, "'\\''") + "'"
    }
    function summary() {
        if (off) return "Turned off: nothing of it runs (turn it back on with: savestate on)"
        if (!info) return "Not running (start it with: savestate start)"
        if (info.paused) return "Paused: nothing gets frozen"
        let ram = 0, swapped = 0
        for (const a of apps) {
            if (a.state !== "running") { ram += a.ram; swapped += a.swap }
        }
        let text = frozenCount === 1 ? "1 app frozen" : frozenCount + " apps frozen"
        if (frozenCount > 0) text += " (" + size(ram) + " in RAM, " + size(swapped) + " in swap)"
        if (info.total > 0) text += " · " + size(info.free) + " of RAM free"
        return text
    }
    function details(app) {
        const parts = []
        if (app.desktop) parts.push(app.desktop)
        if (app.state === "running") parts.push("kept running")
        else if (app.state === "swapping") parts.push("frozen, moving to swap")
        else parts.push("frozen " + age(app.frozen_s) + (app.state === "swapped" ? ", in swap" : ""))
        parts.push(size(app.ram) + (app.swap > 0 ? " + " + size(app.swap) + " swap" : ""))
        return parts.join(" · ")
    }

    function refresh() {
        commands.connectSource(overviewCommand)
    }
    function run(command) {
        busy = true
        commands.connectSource(command)
    }

    P5Support.DataSource {
        id: commands
        engine: "executable"
        connectedSources: []
        onNewData: (source, data) => {
            disconnectSource(source)
            if (source === root.overviewCommand) {
                const out = (data["stdout"] || "").trim()
                root.off = out === "off"
                try {
                    root.info = root.off ? null : JSON.parse(JSON.parse(out).data[0])
                } catch (e) {
                    root.info = null           // the service isn't running
                }
            } else {
                root.busy = false
                root.refresh()
            }
        }
    }

    readonly property bool onDesktop: Plasmoid.formFactor === PlasmaCore.Types.Planar
                                      || Plasmoid.formFactor === PlasmaCore.Types.MediaCenter
    // (Plasma counts a widget on the desktop as always expanded: it shows its full view)
    Timer {
        interval: root.onDesktop ? 10000 : 2000
        repeat: true
        running: root.expanded || root.onDesktop
        triggeredOnStart: true
        onTriggered: root.refresh()
    }
    Component.onCompleted: refresh()

    compactRepresentation: MouseArea {
        id: compact
        hoverEnabled: true
        acceptedButtons: Qt.LeftButton | Qt.MiddleButton
        onContainsMouseChanged: if (containsMouse) root.refresh()
        onClicked: mouse => {
            if (mouse.button === Qt.MiddleButton && root.info)
                root.run(root.info.paused ? "savestate resume" : "savestate pause")
            else
                root.expanded = !root.expanded
        }
        Kirigami.Icon {
            anchors.fill: parent
            source: Plasmoid.icon
            active: compact.containsMouse
        }
    }

    fullRepresentation: PlasmaExtras.Representation {
        Layout.minimumWidth: Kirigami.Units.gridUnit * 20
        Layout.minimumHeight: Kirigami.Units.gridUnit * 16
        Layout.preferredWidth: Kirigami.Units.gridUnit * 26
        Layout.preferredHeight: Kirigami.Units.gridUnit * 24
        collapseMarginsHint: true

        header: PlasmaExtras.PlasmoidHeading {
            RowLayout {
                anchors.fill: parent
                PlasmaExtras.Heading {
                    Layout.fillWidth: true
                    level: 1
                    text: "Desktop Save States"
                    elide: Text.ElideRight
                }
                PlasmaComponents3.Switch {
                    visible: !root.off
                    text: "Freezing"
                    enabled: root.info !== null && !root.busy
                    checked: root.info !== null && !root.info.paused
                    onToggled: root.run(checked ? "savestate resume" : "savestate pause")
                }
            }
        }

        ColumnLayout {
            anchors.fill: parent
            spacing: Kirigami.Units.smallSpacing

            PlasmaComponents3.Label {
                Layout.fillWidth: true
                Layout.leftMargin: Kirigami.Units.largeSpacing
                Layout.rightMargin: Kirigami.Units.largeSpacing
                wrapMode: Text.WordWrap
                text: root.summary()
            }
            PlasmaComponents3.Label {
                Layout.fillWidth: true
                Layout.leftMargin: Kirigami.Units.largeSpacing
                Layout.rightMargin: Kirigami.Units.largeSpacing
                visible: root.info !== null && !root.info.paused && text !== ""
                wrapMode: Text.WordWrap
                opacity: 0.7
                font: Kirigami.Theme.smallFont
                text: root.info ? root.info.swap_text.charAt(0).toUpperCase() + root.info.swap_text.slice(1)
                                  + (root.info.low ? ". RAM is low: moving frozen apps now" : "") : ""
            }

            PlasmaComponents3.ScrollView {
                Layout.fillWidth: true
                Layout.fillHeight: true

                ListView {
                    id: list
                    model: root.apps
                    clip: true
                    spacing: Kirigami.Units.smallSpacing

                    PlasmaExtras.PlaceholderMessage {
                        anchors.centerIn: parent
                        width: parent.width - Kirigami.Units.gridUnit * 4
                        visible: list.count === 0
                        iconName: root.off ? "media-playback-stop" : "desktop-savestate"
                        text: root.off ? "Turned off" : root.info === null ? "Not running"
                              : root.info.paused ? "Paused" : "Nothing frozen"
                        explanation: root.off ? "Nothing of it runs. Turn it back on with: savestate on"
                                     : root.info === null ? "Start it with: savestate start"
                                     : root.info.paused ? "Switch freezing back on to pause apps on other desktops"
                                     : "Apps on desktops you're not looking at pause here"
                    }

                    delegate: PlasmaComponents3.ItemDelegate {
                        id: row
                        required property var modelData
                        width: ListView.view.width
                        hoverEnabled: false
                        down: false

                        contentItem: RowLayout {
                            spacing: Kirigami.Units.smallSpacing
                            Kirigami.Icon {
                                Layout.preferredWidth: Kirigami.Units.iconSizes.medium
                                Layout.preferredHeight: Kirigami.Units.iconSizes.medium
                                source: row.modelData.icon
                                fallback: "application-x-executable"
                            }
                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 0
                                PlasmaComponents3.Label {
                                    Layout.fillWidth: true
                                    text: row.modelData.name
                                    elide: Text.ElideRight
                                }
                                PlasmaComponents3.Label {
                                    Layout.fillWidth: true
                                    text: root.details(row.modelData)
                                    elide: Text.ElideRight
                                    opacity: 0.7
                                    font: Kirigami.Theme.smallFont
                                }
                            }
                            PlasmaComponents3.ToolButton {
                                icon.name: "window-pin"
                                display: PlasmaComponents3.AbstractButton.IconOnly
                                text: "Keep in RAM"
                                checkable: true
                                checked: row.modelData.keep_in_ram
                                enabled: !root.busy
                                PlasmaComponents3.ToolTip {
                                    text: parent.checked
                                        ? "Kept in RAM: never moved to swap (savestate rules)"
                                        : "Keep in RAM: never move it to swap, so coming back is always instant"
                                }
                                onClicked: root.run("savestate rule " + (checked ? "add " : "remove ")
                                                    + root.quote(row.modelData.id) + " keep-in-ram")
                            }
                            PlasmaComponents3.ToolButton {
                                icon.name: "media-playback-start"
                                display: PlasmaComponents3.AbstractButton.IconOnly
                                text: "Keep running"
                                checkable: true
                                checked: row.modelData.kept
                                enabled: !root.busy
                                PlasmaComponents3.ToolTip {
                                    text: parent.checked
                                        ? "Kept running until it closes (like Meta+K)"
                                        : "Keep running: don't freeze it until it closes (like Meta+K)"
                                }
                                onClicked: root.run("busctl --user call local.savestate /local/savestate local.savestate KeepRunning sb "
                                                    + root.quote(row.modelData.scope) + (checked ? " true" : " false"))
                            }
                        }
                    }
                }
            }
        }
    }
}
