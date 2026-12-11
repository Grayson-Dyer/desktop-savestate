/*
    The widget's icon: an ice cube while apps on other desktops freeze, a drop of water
    once it's thawed (paused), a grey cube when it's turned off or not running. Changing
    between them melts or freezes it for a moment; nothing moves otherwise.
*/
import QtQuick
import org.kde.kirigami as Kirigami

Item {
    id: icon

    property string mode: "on"        // on, paused, off, stopped or unknown
    property string problem: ""       // "", "warning" or "error": a badge in the corner
    property bool active: false       // hovered

    // (no animation for the state it starts in)
    property bool ready: false
    Component.onCompleted: ready = true

    implicitWidth: Kirigami.Units.iconSizes.medium
    implicitHeight: implicitWidth

    state: mode === "on" ? "on" : mode === "paused" ? "paused" : "off"

    Kirigami.Icon {
        id: cube
        anchors.fill: parent
        source: Qt.resolvedUrl("../images/frozen.svg")
        active: icon.active
        transform: Scale { id: cubeScale; origin.x: cube.width / 2; origin.y: cube.height }
    }
    Kirigami.Icon {
        id: drop
        anchors.fill: parent
        source: Qt.resolvedUrl("../images/thawed.svg")
        active: icon.active
        transform: Translate { id: dropShift }
    }
    Kirigami.Icon {
        id: grey
        anchors.fill: parent
        source: Qt.resolvedUrl("../images/off.svg")
        active: icon.active
        opacity: 0
    }
    Kirigami.Icon {
        visible: icon.problem !== ""
        source: icon.problem === "error" ? "emblem-error" : "emblem-warning"
        width: Math.max(8, Math.round(icon.width * 0.45))
        height: width
        anchors.right: parent.right
        anchors.bottom: parent.bottom
    }

    states: [
        State {
            name: "on"
            PropertyChanges { target: cube; opacity: 1 }
            PropertyChanges { target: cubeScale; yScale: 1 }
            PropertyChanges { target: drop; opacity: 0 }
            PropertyChanges { target: dropShift; y: -icon.height * 0.2 }
            PropertyChanges { target: grey; opacity: 0 }
        },
        State {
            name: "paused"
            PropertyChanges { target: cube; opacity: 0 }
            PropertyChanges { target: cubeScale; yScale: 0.4 }
            PropertyChanges { target: drop; opacity: 1 }
            PropertyChanges { target: dropShift; y: 0 }
            PropertyChanges { target: grey; opacity: 0 }
        },
        State {
            name: "off"
            PropertyChanges { target: cube; opacity: 0 }
            PropertyChanges { target: drop; opacity: 0 }
            PropertyChanges { target: grey; opacity: icon.mode === "unknown" ? 0.5 : 1 }
        }
    ]
    transitions: [
        Transition {        // thawing: the cube melts down into a drop
            from: "on"; to: "paused"
            enabled: icon.ready
            ParallelAnimation {
                NumberAnimation { target: cubeScale; property: "yScale"; duration: Kirigami.Units.veryLongDuration; easing.type: Easing.InOutQuad }
                NumberAnimation { target: cube; property: "opacity"; duration: Kirigami.Units.veryLongDuration; easing.type: Easing.InQuad }
                SequentialAnimation {
                    PauseAnimation { duration: Kirigami.Units.veryLongDuration / 2 }
                    ParallelAnimation {
                        NumberAnimation { target: drop; property: "opacity"; duration: Kirigami.Units.longDuration }
                        NumberAnimation { target: dropShift; property: "y"; duration: Kirigami.Units.longDuration; easing.type: Easing.OutBounce }
                    }
                }
            }
        },
        Transition {        // freezing: the drop turns back into a cube
            from: "paused"; to: "on"
            enabled: icon.ready
            ParallelAnimation {
                NumberAnimation { target: drop; property: "opacity"; duration: Kirigami.Units.longDuration }
                NumberAnimation { target: dropShift; property: "y"; duration: Kirigami.Units.longDuration }
                NumberAnimation { target: cubeScale; property: "yScale"; duration: Kirigami.Units.veryLongDuration; easing.type: Easing.OutBack }
                NumberAnimation { target: cube; property: "opacity"; duration: Kirigami.Units.longDuration }
            }
        },
        Transition {
            enabled: icon.ready
            NumberAnimation { properties: "opacity"; duration: Kirigami.Units.longDuration }
        }
    ]
}
