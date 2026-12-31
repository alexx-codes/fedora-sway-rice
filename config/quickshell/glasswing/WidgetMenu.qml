// Right-click menu for a desktop widget. Fill the widget window with it.
import QtQuick
Item {
    id: menu
    property var target: null            // the Movable that was clicked
    property point at
    property size scr
    readonly property bool open: target !== null
    signal removed(string key)
    function show(widget, x, y) { target = widget; at = Qt.point(x, y); }
    anchors.fill: parent
    visible: open
    z: 20
    MouseArea { anchors.fill: parent; acceptedButtons: Qt.AllButtons; onPressed: menu.target = null }
    Glass {
        id: pane
        width: 220; height: 74; radius: 18; strength: 0.55
        x: Math.max(8, Math.min(menu.width - width - 8, menu.at.x)); y: Math.max(40, Math.min(menu.height - height - 8, menu.at.y))
        gx: x; gy: y; screenSize: menu.scr
        MouseArea { anchors.fill: parent; acceptedButtons: Qt.AllButtons }
        Rectangle {
            x: 8; y: 8; width: parent.width - 16; height: 32; radius: 11
            color: ma.containsMouse ? Theme.hover : "transparent"
            Label { x: 12; anchors.verticalCenter: parent.verticalCenter; text: "Remove widget"; font.weight: Font.Medium }
            MouseArea { id: ma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: { const k = menu.target.key; menu.target = null; menu.removed(k); } }
        }
        Label { x: 20; y: 46; text: "Add it back in quick controls"; color: Theme.dim; font.pixelSize: 11 }
    }
}
