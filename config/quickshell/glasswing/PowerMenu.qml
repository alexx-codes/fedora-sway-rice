// Lock, log out, sleep, restart, shut down. Arrow keys and Enter work too.
import QtQuick
import Quickshell
import Quickshell.Wayland

PanelWindow {
    id: win
    property bool shown: false
    property int at: 0
    visible: shown
    anchors { top: true; bottom: true; left: true; right: true }
    exclusionMode: ExclusionMode.Ignore
    color: "transparent"
    WlrLayershell.layer: WlrLayer.Overlay
    WlrLayershell.namespace: "glasswing-power"
    WlrLayershell.keyboardFocus: shown ? WlrKeyboardFocus.Exclusive : WlrKeyboardFocus.None
    onShownChanged: if (shown) { at = 0; keys.forceActiveFocus(); }
    readonly property var acts: [
        { i: "\u{f033e}", t: "Lock", c: [Theme.scripts + "lock.sh"] },
        { i: "\u{f0343}", t: "Log Out", c: ["swaymsg", "exit"] },
        { i: "\u{f04b2}", t: "Sleep", c: ["systemctl", "suspend"] },
        { i: "\u{f0709}", t: "Restart", c: ["systemctl", "reboot"] },
        { i: "\u{f0425}", t: "Shut Down", c: ["systemctl", "poweroff"] }]
    function go(i) { shown = false; Theme.launch(acts[i].c); }

    Rectangle { anchors.fill: parent; color: "black"; opacity: 0.35 }
    MouseArea { anchors.fill: parent; onClicked: win.shown = false }
    Item {
        id: keys
        focus: true
        Keys.onPressed: e => {
            const n = win.acts.length;
            if (e.key === Qt.Key_Escape) win.shown = false;
            else if (e.key === Qt.Key_Right || e.key === Qt.Key_Tab) win.at = (win.at + 1) % n;
            else if (e.key === Qt.Key_Left || e.key === Qt.Key_Backtab) win.at = (win.at + n - 1) % n;
            else if ((e.key === Qt.Key_Return || e.key === Qt.Key_Enter) && !e.isAutoRepeat) win.go(win.at);
            else return;
            e.accepted = true;
        }
    }
    Glass {
        width: row.width + 56; height: 156; radius: 36
        x: Math.round((parent.width - width) / 2); y: Math.round((parent.height - height) / 2)
        gx: x; gy: y; strength: 0.5; screenSize: Qt.size(win.width, win.height)
        MouseArea { anchors.fill: parent }
        Row {
            id: row
            anchors.centerIn: parent
            spacing: 14
            Repeater {
                model: win.acts
                Item {
                    id: act
                    required property var modelData
                    required property int index
                    readonly property bool on: win.at === index
                    width: 88; height: 100
                    Rectangle {
                        anchors.horizontalCenter: parent.horizontalCenter
                        width: 68; height: 68; radius: 34
                        color: act.on ? (act.index === 4 ? Theme.red : Theme.accent) : Theme.faint
                        scale: tap.pressed ? 0.94 : 1
                        Behavior on color { ColorAnimation { duration: 120 } }
                        Text { anchors.centerIn: parent; text: act.modelData.i; font.family: Theme.icons; font.pixelSize: 28; color: act.on ? "#101218" : Theme.fg }
                    }
                    Label { anchors { bottom: parent.bottom; horizontalCenter: parent.horizontalCenter } text: act.modelData.t; font.weight: Font.Medium }
                    MouseArea { id: tap; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onPositionChanged: win.at = act.index; onClicked: win.go(act.index) }
                }
            }
        }
    }
}
