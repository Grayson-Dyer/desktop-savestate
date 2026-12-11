/*
    A bar split into coloured parts (RAM or swap) that add up to at most `total`; the
    rest is empty. `mark` draws a line at that value: where frozen apps start moving to
    swap.
*/
import QtQuick
import org.kde.kirigami as Kirigami

Item {
    id: bar

    property real total: 1
    property var parts: []            // [{value: bytes, color: a colour}, ...]
    property real mark: -1

    implicitWidth: Kirigami.Units.gridUnit * 10
    implicitHeight: Math.round(Kirigami.Units.gridUnit / 2)

    function share(value) {
        return total > 0 ? Math.max(0, Math.min(1, value / total)) : 0
    }

    Rectangle {
        anchors.fill: parent
        radius: 2
        color: Kirigami.Theme.textColor
        opacity: 0.13
    }
    Row {
        anchors.fill: parent
        clip: true
        Repeater {
            model: bar.parts
            Rectangle {
                required property var modelData
                width: Math.round(bar.share(modelData.value) * bar.width)
                height: bar.height
                color: modelData.color
            }
        }
    }
    Rectangle {
        visible: bar.mark > 0 && bar.mark < bar.total
        x: Math.round(bar.share(bar.mark) * bar.width) - 1
        y: -2
        width: 2
        height: bar.height + 4
        radius: 1
        color: Kirigami.Theme.textColor
    }
}
