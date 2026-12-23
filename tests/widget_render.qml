// Pictures of the panel widget for a person to look at (the CI log carries them):
// its icon in each state at panel sizes, and its details in five situations.
//   qml6 tests/widget_render.qml -- OUT.png
import QtQuick
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import "../plasmoid/contents/ui" as Widget

Rectangle {
    id: sheet

    readonly property string out: Qt.application.arguments[Qt.application.arguments.length - 1]
    readonly property real gib: 1073741824
    readonly property var apps: [
        {scope: "app-floorp-desktop-2-a.scope", id: "floorp-desktop-2", name: "Floorp (Desktop 2)", icon: "floorp",
         desktop: "Desktop 2", state: "swapped", why: "", frozen_s: 4380, kept: false, keep_in_ram: false,
         ram: 0.9 * gib, swap: 2.3 * gib},
        {scope: "app-code-1.scope", id: "code", name: "Visual Studio Code", icon: "vscode", desktop: "Desktop 3",
         state: "frozen", why: "", frozen_s: 720, kept: false, keep_in_ram: true, ram: 1.4 * gib, swap: 0},
        {scope: "app-steam.scope", id: "steam", name: "Steam", icon: "steam", desktop: "Desktop 2",
         state: "swapping", why: "", frozen_s: 95, kept: false, keep_in_ram: false, ram: 0.6 * gib, swap: 0.3 * gib},
        {scope: "app-obs.scope", id: "com.obsproject.studio", name: "OBS Studio", icon: "com.obsproject.Studio",
         desktop: "Desktop 4", state: "kept", why: "You chose to keep it running", frozen_s: 0, kept: true,
         keep_in_ram: false, ram: 0.5 * gib, swap: 0},
        {scope: "app-vesktop.scope", id: "vesktop", name: "Vesktop", icon: "vesktop", desktop: "Desktop 3",
         state: "never", why: 'On your never-freeze list ("vesktop")', frozen_s: 0, kept: false,
         keep_in_ram: false, ram: 0.7 * gib, swap: 0},
        {scope: "app-dolphin.scope", id: "org.kde.dolphin", name: "Dolphin", icon: "system-file-manager",
         desktop: "Desktop 2", state: "freezing", why: "Freezes in a moment", frozen_s: 0, kept: false,
         keep_in_ram: false, ram: 0.1 * gib, swap: 0}
    ]
    readonly property var overview: ({version: "1.4.0", paused: false, note: "", swap_when: "low-ram",
        total: 31.2 * gib, free: 13.1 * gib, keep_free: 7.8 * gib, game: false, low: false,
        swap_total: 40 * gib, swap_free: 36.7 * gib, frozen_ram: 2.9 * gib, frozen_swap: 2.6 * gib,
        private: {desktops: ["Desktop 3"], shown: false}, problems: [], apps: apps,
        shared: [{scope: "app-a.scope", name: "Claude", icon: "claude", desktop: "All desktops", rule: true, all: true, fixed: false},
                 {scope: "app-b.scope", name: "Vesktop", icon: "vesktop", desktop: "All desktops", rule: false, all: true, fixed: false},
                 {scope: "app-c.scope", name: "Thunderbird", icon: "thunderbird", desktop: "Desktop 1, Desktop 3", rule: true, all: false, fixed: false}]})

    color: Kirigami.Theme.backgroundColor
    width: column.implicitWidth + 32
    height: column.implicitHeight + 32

    ColumnLayout {
        id: column
        x: 16
        y: 16
        spacing: 16

        Row {     // the icon in a panel, at the usual sizes, in each state
            spacing: 24
            Repeater {
                model: [["on", ""], ["paused", ""], ["on", "warning"], ["off", ""], ["stopped", "error"]]
                Row {
                    required property var modelData
                    spacing: 8
                    Repeater {
                        model: [16, 22, 32, 48]
                        Widget.IceIcon {
                            required property int modelData
                            anchors.bottom: parent.bottom
                            width: modelData
                            height: modelData
                            mode: parent.modelData[0]
                            problem: parent.modelData[1]
                        }
                    }
                }
            }
        }

        RowLayout {
            spacing: 16
            Repeater {
                model: [
                    {mode: "on", summary: {frozen: 3, swapped: 1, moving: 1}, overview: sheet.overview, problems: [], tip: true},
                    {mode: "paused", summary: {paused: true},
                     overview: Object.assign({}, sheet.overview, {paused: true, frozen_ram: 0, frozen_swap: 0,
                         apps: sheet.apps.slice(0, 4).map(a => Object.assign({}, a, {state: "paused", why: "Freezing is paused", swap: 0}))}),
                     problems: [], tip: true},
                    {mode: "on", summary: {frozen: 2, low: true},
                     overview: Object.assign({}, sheet.overview, {free: 5 * sheet.gib, low: true, game: true,
                         private: {desktops: ["Desktop 3"], shown: true},
                         keep_free: 15.6 * sheet.gib, swap_free: 1 * sheet.gib, apps: sheet.apps.slice(0, 2)}),
                     problems: [{level: "error", text: "Couldn't unfreeze Steam: Device or resource busy", fix: "Run: savestate thaw-all"},
                                {level: "warning", text: "Private desktops (Desktop 3) show in screenshots and recordings right now",
                                 fix: "Hide them again: Meta+Shift+P, or savestate private hide", action: "hide-private"},
                                {level: "warning", text: "Swap is almost full (1.0 GiB left), so frozen apps can't leave RAM",
                                 fix: "Add more swap, or close apps you don't need"}], tip: false},
                    {mode: "off", summary: {}, overview: null, problems: [], tip: true},
                    {mode: "stopped", summary: {}, overview: null, problems: [], tip: true}
                ]
                Rectangle {
                    required property var modelData
                    Layout.alignment: Qt.AlignTop
                    color: Kirigami.Theme.backgroundColor
                    border.color: Kirigami.Theme.disabledTextColor
                    radius: 6
                    implicitWidth: view.implicitWidth + 16
                    implicitHeight: view.implicitHeight + 16
                    Kirigami.Theme.colorSet: Kirigami.Theme.Window
                    Kirigami.Theme.inherit: false
                    Widget.DetailsView {
                        id: view
                        x: 8
                        y: 8
                        width: implicitWidth
                        mode: modelData.mode
                        summary: modelData.summary
                        overview: modelData.overview
                        problems: modelData.problems
                        problem: modelData.mode === "stopped" ? "error"
                                 : modelData.problems.length ? modelData.problems[0].level : ""
                        inToolTip: modelData.tip
                    }
                }
            }
        }
    }

    Timer {
        interval: 2000
        running: true
        onTriggered: sheet.grabToImage(result => {
            console.log("STEP saved " + result.saveToFile(sheet.out) + " " + sheet.out)
            Qt.quit()
        })
    }
}
