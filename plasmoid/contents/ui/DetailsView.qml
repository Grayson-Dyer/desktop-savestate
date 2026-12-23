/*
    The widget's details (on hover, on the desktop, or kept open): whether it's freezing,
    what's wrong if anything is, how full RAM and swap are and how much of that is frozen
    apps, every app on other desktops with what it's doing, and the apps on several.
*/
import QtQuick
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.plasma.components as PlasmaComponents
import "format.js" as Format

Item {
    id: view

    property string mode: "on"        // on, paused, off, stopped or unknown
    property var summary: ({})
    property var overview: null
    property var problems: []
    property string problem: ""       // the worst ("" if none): the icon's badge
    property bool inToolTip: false    // say what clicking the icon does
    signal toggle()
    signal start()
    signal keepRunning(string scope, bool on)
    signal keepInRam(string app, bool on)
    signal everywhere(string scope, bool on)
    signal privateShow(bool show)

    readonly property var info: overview || ({})
    readonly property var privateDesktops: info.private ? info.private.desktops || [] : []
    readonly property var apps: info.apps || []
    readonly property var sharedApps: info.shared || []
    readonly property bool working: mode === "on" || mode === "paused"
    readonly property int shownApps: 8

    readonly property color iceColor: "#56c2f5"
    readonly property color swapColor: "#3d6dff"
    readonly property color otherColor: Qt.rgba(Kirigami.Theme.textColor.r, Kirigami.Theme.textColor.g,
                                                Kirigami.Theme.textColor.b, 0.45)

    readonly property real ramTotal: info.total || 0
    readonly property real ramUsed: Math.max(0, ramTotal - (info.free || 0))
    readonly property real ramFrozen: Math.min(info.frozen_ram || 0, ramUsed)
    readonly property real swapTotal: info.swap_total || 0
    readonly property real swapUsed: Math.max(0, swapTotal - (info.swap_free || 0))
    readonly property real swapFrozen: Math.min(info.frozen_swap || 0, swapUsed)

    readonly property int frozen: summary.frozen || 0
    readonly property string title: {
        switch (mode) {
        case "on":
            if (summary.ending) return "Your session is ending"
            return frozen > 0 ? "Freezing apps on other desktops" : "On, nothing frozen right now"
        case "paused": return "Paused"
        case "off": return "Turned off"
        case "stopped": return "Not running"
        default: return "Desktop Save States"
        }
    }
    readonly property string subtitle: {
        switch (mode) {
        case "on":
            if (summary.ending) return "Nothing is frozen, so apps can save and close"
            if (frozen === 0) return "Apps freeze when all their windows are on other desktops"
            if (summary.moving) return Format.count(frozen, "app", "apps") + " frozen, moving some to swap"
            if (summary.swapped) return Format.count(frozen, "app", "apps") + " frozen, "
                                        + summary.swapped + " of them in swap"
            return Format.count(frozen, "app", "apps") + " frozen"
        case "paused": return "Nothing gets frozen until you start it again"
        case "off": return "Nothing of it runs. To turn it back on, run: savestate on"
        case "stopped": return "The background service isn't running, so nothing gets frozen. "
                               + "If it keeps stopping, savestate doctor says why."
        default: return "Checking…"
        }
    }

    implicitWidth: Kirigami.Units.gridUnit * 24
    implicitHeight: column.implicitHeight

    ColumnLayout {
        id: column
        width: view.width
        spacing: Kirigami.Units.largeSpacing

        // --- what it's doing, and the switch ---------------------------------------
        RowLayout {
            Layout.fillWidth: true
            spacing: Kirigami.Units.largeSpacing
            IceIcon {
                Layout.preferredWidth: Kirigami.Units.iconSizes.large
                Layout.preferredHeight: Kirigami.Units.iconSizes.large
                mode: view.mode
                problem: view.problem
                active: iconHover.hovered && (view.working || view.mode === "stopped")
                HoverHandler { id: iconHover }
                TapHandler {
                    onTapped: {
                        if (view.working)
                            view.toggle()
                        else if (view.mode === "stopped")
                            view.start()
                    }
                }
            }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 0
                Kirigami.Heading {
                    Layout.fillWidth: true
                    level: 3
                    text: view.title
                    elide: Text.ElideRight
                }
                PlasmaComponents.Label {
                    Layout.fillWidth: true
                    text: view.subtitle
                    wrapMode: Text.Wrap
                    opacity: 0.75
                }
            }
            PlasmaComponents.Switch {
                visible: view.working
                checked: view.mode === "on"
                Accessible.name: "Freezing"
                onToggled: {
                    view.toggle()
                    checked = Qt.binding(() => view.mode === "on")
                }
            }
            PlasmaComponents.Button {
                visible: view.mode === "stopped"
                text: "Start"
                icon.name: "media-playback-start"
                onClicked: view.start()
            }
        }

        PlasmaComponents.Label {
            Layout.fillWidth: true
            visible: text !== ""
            text: !view.working || view.summary.ending ? ""
                  : view.info.note ? view.info.note
                  : view.mode === "on" && view.summary.low ? "RAM is getting full: moving frozen apps to swap, biggest first"
                  : ""
            wrapMode: Text.Wrap
            color: Kirigami.Theme.neutralTextColor
        }

        // Private desktops (while they're hidden; shown, they're a warning below)
        RowLayout {
            Layout.fillWidth: true
            visible: view.working && view.privateDesktops.length > 0 && !view.info.private.shown
            spacing: Kirigami.Units.smallSpacing
            Kirigami.Icon {
                Layout.preferredWidth: Kirigami.Units.iconSizes.small
                Layout.preferredHeight: Kirigami.Units.iconSizes.small
                source: "view-private"
            }
            PlasmaComponents.Label {
                Layout.fillWidth: true
                text: "Private: " + view.privateDesktops.join(", ") + ", hidden from screenshots and recordings"
                wrapMode: Text.Wrap
                font: Kirigami.Theme.smallFont
                opacity: 0.85
            }
            PlasmaComponents.ToolButton {
                text: "Show"
                icon.name: "view-visible"
                font: Kirigami.Theme.smallFont
                Accessible.name: "Let screenshots and recordings see private desktops for now"
                onClicked: view.privateShow(true)
            }
        }

        // --- what's wrong --------------------------------------------------------------
        Repeater {
            model: view.problems
            delegate: Rectangle {
                id: banner
                required property var modelData
                readonly property bool bad: modelData.level === "error"
                Layout.fillWidth: true
                implicitHeight: message.implicitHeight + Kirigami.Units.largeSpacing
                radius: Kirigami.Units.smallSpacing
                color: bad ? Kirigami.Theme.negativeBackgroundColor : Kirigami.Theme.neutralBackgroundColor
                border.width: 1
                border.color: bad ? Kirigami.Theme.negativeTextColor : Kirigami.Theme.neutralTextColor
                RowLayout {
                    id: message
                    anchors.fill: parent
                    anchors.margins: Kirigami.Units.smallSpacing
                    spacing: Kirigami.Units.smallSpacing * 2
                    Kirigami.Icon {
                        Layout.alignment: Qt.AlignTop
                        Layout.preferredWidth: Kirigami.Units.iconSizes.smallMedium
                        Layout.preferredHeight: Kirigami.Units.iconSizes.smallMedium
                        source: banner.bad ? "dialog-error" : "dialog-warning"
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 0
                        PlasmaComponents.Label {
                            Layout.fillWidth: true
                            text: banner.modelData.text
                            wrapMode: Text.Wrap
                        }
                        PlasmaComponents.Label {
                            Layout.fillWidth: true
                            visible: !!banner.modelData.fix
                            text: banner.modelData.fix || ""
                            wrapMode: Text.Wrap
                            font: Kirigami.Theme.smallFont
                            opacity: 0.8
                        }
                    }
                    PlasmaComponents.Button {
                        Layout.alignment: Qt.AlignVCenter
                        visible: banner.modelData.action === "hide-private"
                        text: "Hide them"
                        icon.name: "view-private"
                        onClicked: view.privateShow(false)
                    }
                }
            }
        }

        // --- RAM and swap -----------------------------------------------------------------
        GridLayout {
            Layout.fillWidth: true
            visible: view.working && view.ramTotal > 0
            columns: 3
            columnSpacing: Kirigami.Units.smallSpacing * 2
            rowSpacing: Kirigami.Units.smallSpacing

            PlasmaComponents.Label { text: "RAM"; font.weight: Font.DemiBold }
            UsageBar {
                Layout.fillWidth: true
                total: view.ramTotal
                parts: [{value: view.ramUsed - view.ramFrozen, color: view.otherColor},
                        {value: view.ramFrozen, color: view.iceColor}]
                mark: view.info.keep_free > 0 ? view.ramTotal - view.info.keep_free : -1
            }
            PlasmaComponents.Label {
                Layout.minimumWidth: Kirigami.Units.gridUnit * 2
                horizontalAlignment: Text.AlignRight
                text: Format.percent(view.ramUsed, view.ramTotal)
            }

            Item { implicitWidth: 1 }
            ColumnLayout {
                Layout.fillWidth: true
                Layout.columnSpan: 2
                spacing: Kirigami.Units.smallSpacing
                Flow {
                    Layout.fillWidth: true
                    spacing: Kirigami.Units.largeSpacing
                    Legend {
                        visible: view.ramFrozen > 0
                        color: view.iceColor
                        text: "Frozen apps " + Format.size(view.ramFrozen)
                    }
                    Legend {
                        color: view.otherColor
                        text: (view.ramFrozen > 0 ? "Everything else " : "In use ")
                              + Format.size(view.ramUsed - view.ramFrozen)
                    }
                    Legend { text: Format.size(view.info.free || 0) + " free" }
                }
                RowLayout {
                    Layout.fillWidth: true
                    visible: view.info.keep_free > 0
                    spacing: Kirigami.Units.smallSpacing
                    Rectangle {
                        Layout.alignment: Qt.AlignTop
                        Layout.topMargin: 2
                        implicitWidth: 2
                        implicitHeight: Math.round(Kirigami.Units.gridUnit * 0.7)
                        radius: 1
                        color: Kirigami.Theme.textColor
                    }
                    PlasmaComponents.Label {
                        Layout.fillWidth: true
                        text: "Past this line, frozen apps move to swap"
                              + (view.info.game ? " (it comes sooner while a game or other fullscreen app is open)" : "")
                        wrapMode: Text.Wrap
                        font: Kirigami.Theme.smallFont
                        opacity: 0.85
                    }
                }
            }

            PlasmaComponents.Label { text: "Swap"; font.weight: Font.DemiBold }
            UsageBar {
                Layout.fillWidth: true
                visible: view.swapTotal > 0
                total: view.swapTotal
                parts: [{value: view.swapUsed - view.swapFrozen, color: view.otherColor},
                        {value: view.swapFrozen, color: view.swapColor}]
            }
            PlasmaComponents.Label {
                visible: view.swapTotal > 0
                Layout.minimumWidth: Kirigami.Units.gridUnit * 2
                horizontalAlignment: Text.AlignRight
                text: Format.percent(view.swapUsed, view.swapTotal)
            }
            PlasmaComponents.Label {
                visible: view.swapTotal <= 0
                Layout.columnSpan: 2
                Layout.fillWidth: true
                text: "No swap set up: frozen apps stay in RAM"
                wrapMode: Text.Wrap
                opacity: 0.75
            }

            Item { implicitWidth: 1; visible: view.swapTotal > 0 }
            Flow {
                Layout.fillWidth: true
                Layout.columnSpan: 2
                visible: view.swapTotal > 0
                spacing: Kirigami.Units.largeSpacing
                Legend {
                    visible: view.swapFrozen > 0
                    color: view.swapColor
                    text: "Frozen apps " + Format.size(view.swapFrozen)
                }
                Legend {
                    color: view.otherColor
                    text: (view.swapFrozen > 0 ? "Everything else " : "In use ")
                          + Format.size(view.swapUsed - view.swapFrozen)
                }
                Legend { text: Format.size(view.info.swap_free || 0) + " free" }
            }
        }

        // --- the apps on other desktops -----------------------------------------------
        ColumnLayout {
            Layout.fillWidth: true
            visible: view.working && view.overview !== null
            spacing: 0

            PlasmaComponents.Label {
                Layout.fillWidth: true
                Layout.bottomMargin: Kirigami.Units.smallSpacing
                text: view.apps.length ? "On other desktops (" + view.apps.length + ")"
                                       : "Every app is on this desktop"
                font.weight: view.apps.length ? Font.DemiBold : Font.Normal
                opacity: view.apps.length ? 1 : 0.75
            }
            Repeater {
                model: view.apps.slice(0, view.shownApps)
                AppRow {
                    required property var modelData
                    Layout.fillWidth: true
                    app: modelData
                    onKeepRunning: on => view.keepRunning(modelData.scope, on)
                    onKeepInRam: on => view.keepInRam(modelData.id, on)
                    onEverywhere: on => view.everywhere(modelData.scope, on)
                }
            }
            PlasmaComponents.Label {
                visible: view.apps.length > view.shownApps
                Layout.fillWidth: true
                Layout.topMargin: Kirigami.Units.smallSpacing
                text: "and " + (view.apps.length - view.shownApps) + " more (savestate why lists them all)"
                font: Kirigami.Theme.smallFont
                opacity: 0.75
            }
        }

        // --- the apps on several desktops ------------------------------------------------
        ColumnLayout {
            Layout.fillWidth: true
            visible: view.working && view.sharedApps.length > 0
            spacing: 0

            PlasmaComponents.Label {
                Layout.fillWidth: true
                text: "On several desktops (" + view.sharedApps.length + ")"
                font.weight: Font.DemiBold
            }
            Repeater {
                model: view.sharedApps
                RowLayout {
                    id: sharedRow
                    required property var modelData
                    Layout.fillWidth: true
                    Layout.leftMargin: Kirigami.Units.smallSpacing
                    spacing: Kirigami.Units.smallSpacing * 2
                    Kirigami.Icon {
                        Layout.preferredWidth: Kirigami.Units.iconSizes.small
                        Layout.preferredHeight: Kirigami.Units.iconSizes.small
                        source: sharedRow.modelData.icon || "application-x-executable"
                        fallback: "application-x-executable"
                    }
                    PlasmaComponents.Label {
                        text: sharedRow.modelData.name
                        elide: Text.ElideRight
                        Layout.maximumWidth: Kirigami.Units.gridUnit * 11
                    }
                    PlasmaComponents.Label {
                        Layout.fillWidth: true
                        text: (sharedRow.modelData.all ? "every desktop" : sharedRow.modelData.desktop)
                              + (sharedRow.modelData.rule ? "" : ", for now")
                        font: Kirigami.Theme.smallFont
                        elide: Text.ElideRight
                        opacity: 0.75
                    }
                    PlasmaComponents.ToolButton {
                        // (its rule in rules.txt; a Floorp copy can't have one of its own)
                        visible: sharedRow.modelData.all && !sharedRow.modelData.fixed
                        text: sharedRow.modelData.rule ? "Only here" : "Always"
                        icon.name: sharedRow.modelData.rule ? "window-unpin" : "window-pin"
                        font: Kirigami.Theme.smallFont
                        Accessible.name: sharedRow.modelData.rule ? "Show it only on this desktop"
                                                                  : "Open it on every desktop from now on"
                        onClicked: view.everywhere(sharedRow.modelData.scope, !sharedRow.modelData.rule)
                    }
                }
            }
        }

        PlasmaComponents.Label {
            Layout.fillWidth: true
            visible: view.inToolTip && text !== ""
            text: view.mode === "on" ? "Click the ice cube to pause. Middle-click keeps this open."
                  : view.mode === "paused" ? "Click the drop to start freezing again. Middle-click keeps this open."
                  : view.mode === "stopped" ? "Click the cube to start it."
                  : ""
            wrapMode: Text.Wrap
            font: Kirigami.Theme.smallFont
            opacity: 0.6
        }
    }

    // A coloured square (or none) and what it stands for
    component Legend: Row {
        property color color: "transparent"
        property alias text: label.text
        spacing: Kirigami.Units.smallSpacing
        Rectangle {
            anchors.verticalCenter: parent.verticalCenter
            visible: parent.color.a > 0
            width: Math.round(Kirigami.Units.gridUnit / 2)
            height: width
            radius: 2
            color: parent.color
        }
        PlasmaComponents.Label {
            id: label
            font: Kirigami.Theme.smallFont
            opacity: 0.85
        }
    }
}
