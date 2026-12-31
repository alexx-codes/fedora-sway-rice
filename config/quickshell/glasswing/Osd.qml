// Volume, microphone and brightness pop-up. Clicks pass through it.
import QtQuick
import Quickshell
import Quickshell.Wayland

PanelWindow {
    id: win
    property string kind: "volume"
    property int value: 0
    readonly property bool muted: kind.includes("muted")
    function display(k, v) { kind = k; value = Math.max(0, Math.min(100, v)); visible = true; hide.restart(); }
    visible: false
    anchors.bottom: true
    margins.bottom: 98 - pane.pad
    exclusionMode: ExclusionMode.Ignore
    color: "transparent"
    mask: Region {}
    WlrLayershell.layer: WlrLayer.Overlay
    WlrLayershell.namespace: "glasswing-osd"
    implicitWidth: 300 + pane.pad * 2
    implicitHeight: 54 + pane.pad * 2
    Timer { id: hide; interval: 1400; onTriggered: win.visible = false }

    Glass {
        id: pane
        anchors { fill: parent; margins: pad }
        radius: 27; strength: 0.5
        screenSize: win.screen ? Qt.size(win.screen.width, win.screen.height) : Qt.size(1920, 1200)
        gx: (screenSize.width - width) / 2; gy: screenSize.height - 98 - height
        Text {
            x: 20; anchors.verticalCenter: parent.verticalCenter
            text: win.kind.startsWith("mic") ? (win.muted ? "\u{f036d}" : "\u{f036c}") : win.muted ? "\u{f075f}" : win.kind === "brightness" ? "\u{f00df}" : "\u{f057e}"
            color: win.muted ? Theme.red : Theme.fg; font.family: Theme.icons; font.pixelSize: 21
        }
        Rectangle {
            x: 54; width: parent.width - 116; height: 8; radius: 4; anchors.verticalCenter: parent.verticalCenter; color: Theme.hover
            Rectangle { width: Math.max(win.value ? 8 : 0, parent.width * win.value / 100); height: 8; radius: 4; color: Theme.fg; Behavior on width { NumberAnimation { duration: 110 } } }
        }
        Label { anchors { right: parent.right; rightMargin: 20; verticalCenter: parent.verticalCenter } text: win.muted ? "Off" : win.value; font.weight: Font.DemiBold; font.pixelSize: 14 }
    }
}
