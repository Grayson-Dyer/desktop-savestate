/*
    One app on another desktop: what it is, whether it's frozen (and for how long) or why
    not, how much memory it holds and how much of that is in swap. Hovering over it shows
    its buttons: keep it running, keep it in RAM, open it on every desktop.
*/
import QtQuick
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.plasma.components as PlasmaComponents
import "format.js" as Format

Item {
    id: row

    property var app: ({})
    signal keepRunning(bool on)
    signal keepInRam(bool on)
    signal everywhere(bool on)

    readonly property bool isFrozen: app.state === "frozen" || app.state === "swapping" || app.state === "swapped"
    readonly property real total: (app.ram || 0) + (app.swap || 0)
    readonly property bool hovered: hover.hovered
    // (apps on the never-freeze list, or with a piece of the desktop inside: nothing to change)
    readonly property bool canChange: app.state !== "never"

    readonly property color iceColor: "#56c2f5"
    readonly property color swapColor: "#3d6dff"

    readonly property color stateColor: {
        switch (app.state) {
        case "frozen": return iceColor
        case "swapping": return Kirigami.Theme.neutralTextColor
        case "swapped": return swapColor
        case "freezing": return "#9adfff"
        case "kept":
        case "awake": return Kirigami.Theme.positiveTextColor
        default: return Kirigami.Theme.disabledTextColor
        }
    }
    readonly property string stateText: {
        const time = Format.age(app.frozen_s || 0)
        switch (app.state) {
        case "frozen": return "Frozen for " + time
        case "swapping": return "Frozen, moving to swap…"
        case "swapped": return "Frozen for " + time + ", in swap"
        case "paused": return "Running: freezing is paused"
        case "running": return "Running"
        default: return app.why || app.state || ""
        }
    }

    implicitHeight: lines.implicitHeight + Kirigami.Units.smallSpacing * 2
    implicitWidth: lines.implicitWidth + Kirigami.Units.smallSpacing * 2

    HoverHandler { id: hover }

    Rectangle {
        anchors.fill: parent
        radius: Kirigami.Units.smallSpacing
        color: Kirigami.Theme.highlightColor
        opacity: hover.hovered ? 0.15 : 0
    }

    RowLayout {
        id: lines
        anchors.fill: parent
        anchors.margins: Kirigami.Units.smallSpacing
        spacing: Kirigami.Units.smallSpacing * 2

        Kirigami.Icon {
            Layout.alignment: Qt.AlignTop
            Layout.preferredWidth: Kirigami.Units.iconSizes.smallMedium
            Layout.preferredHeight: Kirigami.Units.iconSizes.smallMedium
            source: row.app.icon || "application-x-executable"
            fallback: "application-x-executable"
        }

        ColumnLayout {
            Layout.fillWidth: true
            spacing: 2

            RowLayout {
                Layout.fillWidth: true
                PlasmaComponents.Label {
                    Layout.fillWidth: true
                    text: row.app.name || row.app.id || ""
                    elide: Text.ElideRight
                    font.weight: Font.DemiBold
                }
                PlasmaComponents.Label {
                    visible: row.total > 0
                    text: Format.size(row.total)
                    opacity: 0.8
                }
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: Kirigami.Units.smallSpacing
                Rectangle {
                    Layout.alignment: Qt.AlignVCenter
                    implicitWidth: Math.round(Kirigami.Units.gridUnit / 2)
                    implicitHeight: implicitWidth
                    radius: implicitWidth / 2
                    color: row.stateColor
                }
                PlasmaComponents.Label {
                    Layout.fillWidth: true
                    text: row.stateText + (row.app.desktop ? "  ·  " + row.app.desktop : "")
                          + (row.app.keep_in_ram ? "  ·  kept in RAM" : "")
                    font: Kirigami.Theme.smallFont
                    elide: Text.ElideRight
                    opacity: 0.85
                }
            }

            // How much of it is in RAM (light) and in swap (dark)
            RowLayout {
                Layout.fillWidth: true
                visible: row.isFrozen && row.total > 0
                spacing: Kirigami.Units.smallSpacing
                UsageBar {
                    Layout.fillWidth: true
                    implicitHeight: Math.round(Kirigami.Units.gridUnit / 4)
                    total: row.total
                    parts: [{value: row.app.ram || 0, color: row.iceColor},
                            {value: row.app.swap || 0, color: row.swapColor}]
                }
                PlasmaComponents.Label {
                    text: row.app.swap > 0 ? Format.percent(row.app.swap, row.total) + " in swap" : "all in RAM"
                    font: Kirigami.Theme.smallFont
                    opacity: 0.7
                }
            }
        }
    }

    // The buttons, over the right-hand side while you point at the app
    Rectangle {
        visible: hover.hovered && row.canChange
        anchors.right: parent.right
        anchors.verticalCenter: parent.verticalCenter
        anchors.rightMargin: Kirigami.Units.smallSpacing
        width: buttons.implicitWidth + Kirigami.Units.smallSpacing * 2
        height: buttons.implicitHeight + Kirigami.Units.smallSpacing
        radius: Kirigami.Units.smallSpacing
        color: Kirigami.Theme.backgroundColor

        RowLayout {
            id: buttons
            anchors.centerIn: parent
            spacing: Kirigami.Units.smallSpacing
            PlasmaComponents.ToolButton {
                text: row.app.kept ? "Let it freeze" : "Keep running"
                icon.name: row.app.kept ? "media-playback-pause" : "media-playback-start"
                font: Kirigami.Theme.smallFont
                onClicked: row.keepRunning(!row.app.kept)
            }
            PlasmaComponents.ToolButton {
                text: row.app.keep_in_ram ? "Allow swap" : "Keep in RAM"
                icon.name: row.app.keep_in_ram ? "object-unlocked" : "object-locked"
                font: Kirigami.Theme.smallFont
                onClicked: row.keepInRam(!row.app.keep_in_ram)
            }
            PlasmaComponents.ToolButton {
                visible: row.app.movable === true
                text: "Every desktop"
                icon.name: "window-pin"
                font: Kirigami.Theme.smallFont
                Accessible.name: "Show it on every desktop, now and whenever it opens"
                onClicked: row.everywhere(true)
            }
        }
    }
}
