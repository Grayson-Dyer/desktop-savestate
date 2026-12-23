/*
    Desktop Save States panel widget. An ice cube while apps on other desktops freeze, a
    drop of water when it's paused (thawed): click it to pause or start again. Hover over
    it for the details: RAM and swap, every app on other desktops and what it's doing,
    and anything that's wrong. Middle-click keeps the details open.

    It costs nothing while you don't look at it: no polling and no programs started (see
    Backend.qml).
*/
import QtQuick
import QtQuick.Layouts
import org.kde.plasma.plasmoid
import org.kde.plasma.core as PlasmaCore
import org.kde.kirigami as Kirigami

PlasmoidItem {
    id: root

    property bool tipShown: false     // the details are showing on hover
    property bool fullShown: false    // ...or the full view is (on the desktop, or kept open)
    readonly property bool inPanel: Plasmoid.formFactor === PlasmaCore.Types.Horizontal
                                    || Plasmoid.formFactor === PlasmaCore.Types.Vertical

    Backend {
        id: service
        looking: root.tipShown || (root.inPanel ? root.expanded : root.fullShown)
        quick: root.tipShown || (root.inPanel && root.expanded)
    }

    // Plasma's own tooltip can't hold buttons: ours is in the icon (see compactRepresentation)
    toolTipMainText: ""
    toolTipSubText: ""
    // In a panel always the icon (the details open on hover); on the desktop the details
    // once there's room for them (Plasma counts that as expanded, for good)
    switchWidth: inPanel ? 0 : Kirigami.Units.gridUnit * 14
    switchHeight: inPanel ? 0 : Kirigami.Units.gridUnit * 12

    Plasmoid.contextualActions: [
        PlasmaCore.Action {
            text: service.mode === "paused" ? "Start freezing again" : "Pause freezing"
            icon.name: service.mode === "paused" ? "media-playback-start" : "media-playback-pause"
            visible: service.running
            onTriggered: service.toggle()
        },
        PlasmaCore.Action {
            text: "Start the service"
            icon.name: "media-playback-start"
            visible: service.mode === "stopped"
            onTriggered: service.start()
        },
        PlasmaCore.Action {
            text: "Show details"
            icon.name: "view-list-details"
            visible: root.inPanel
            onTriggered: root.expanded = true
        }
    ]

    // --- in a panel: the icon, with the details on hover --------------------------------
    compactRepresentation: MouseArea {
        id: compact
        acceptedButtons: Qt.LeftButton | Qt.MiddleButton
        activeFocusOnTab: true
        Accessible.role: Accessible.Button
        Accessible.name: Plasmoid.title
        Accessible.description: details.title + ". " + details.subtitle

        onClicked: mouse => {
            if (mouse.button === Qt.MiddleButton)
                root.expanded = !root.expanded
            else
                service.toggle()
        }
        Keys.onPressed: event => {
            if (event.key === Qt.Key_Space || event.key === Qt.Key_Return
                    || event.key === Qt.Key_Enter || event.key === Qt.Key_Select) {
                service.toggle()
                event.accepted = true
            }
        }

        IceIcon {
            anchors.fill: parent
            mode: service.mode
            problem: service.problem
            active: tip.containsMouse
        }

        PlasmaCore.ToolTipArea {
            id: tip
            anchors.fill: parent
            interactive: true
            location: Plasmoid.location
            active: !root.expanded
            mainItem: Item {
                implicitWidth: details.implicitWidth + Kirigami.Units.largeSpacing * 2
                implicitHeight: details.implicitHeight + Kirigami.Units.largeSpacing * 2
                Kirigami.Theme.colorSet: Kirigami.Theme.Window
                Kirigami.Theme.inherit: false
                // On screen: in the tooltip's own window, while that's showing and still ours
                readonly property bool shown: Window.window !== null && Window.window.visible
                                              && Window.window !== compact.Window.window
                onShownChanged: root.tipShown = shown

                DetailsView {
                    id: details
                    anchors.fill: parent
                    anchors.margins: Kirigami.Units.largeSpacing
                    mode: service.mode
                    summary: service.summary
                    overview: service.overview
                    problems: service.problems
                    problem: service.problem
                    inToolTip: true
                    onToggle: service.toggle()
                    onStart: service.start()
                    onKeepRunning: (scope, on) => service.keepRunning(scope, on)
                    onKeepInRam: (app, on) => service.keepInRam(app, on)
                    onEverywhere: (scope, on) => service.everywhere(scope, on)
                    onPrivateShow: show => service.privateShow(show)
                }
            }
        }
    }

    // --- on the desktop, or kept open from the panel ------------------------------------
    fullRepresentation: Item {
        Layout.preferredWidth: full.implicitWidth + Kirigami.Units.largeSpacing * 2
        Layout.preferredHeight: full.implicitHeight + Kirigami.Units.largeSpacing * 2
        Layout.minimumWidth: Layout.preferredWidth
        Layout.minimumHeight: Layout.preferredHeight

        readonly property bool shown: visible && Window.window !== null && Window.window.visible
        onShownChanged: root.fullShown = shown
        Component.onCompleted: root.fullShown = shown

        DetailsView {
            id: full
            anchors.fill: parent
            anchors.margins: Kirigami.Units.largeSpacing
            mode: service.mode
            summary: service.summary
            overview: service.overview
            problems: service.problems
            problem: service.problem
            onToggle: service.toggle()
            onStart: service.start()
            onKeepRunning: (scope, on) => service.keepRunning(scope, on)
            onKeepInRam: (app, on) => service.keepInRam(app, on)
            onEverywhere: (scope, on) => service.everywhere(scope, on)
            onPrivateShow: show => service.privateShow(show)
        }
    }
}
