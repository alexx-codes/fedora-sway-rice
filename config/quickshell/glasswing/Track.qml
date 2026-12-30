// Slider: icon, bar, value. Emits moved(0..1).
import QtQuick
Item {
    id: s
    property string icon: ""
    property real value: 0
    property bool dimmed: false
    signal moved(real v)
    signal iconClicked()
    implicitHeight: 34
    Btn { id: ic; size: 34; icon: s.icon; on: s.dimmed; onColor: Theme.orange; onClicked: s.iconClicked() }
    Label { id: num; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; width: 38; horizontalAlignment: Text.AlignRight; text: Math.round(s.value * 100) + "%"; color: Theme.dim; font.pixelSize: 12 }
    Rectangle {
        id: bar
        anchors { left: ic.right; leftMargin: 12; right: num.left; rightMargin: 8; verticalCenter: parent.verticalCenter }
        height: 12; radius: 6; color: Theme.faint
        Rectangle { height: parent.height; radius: 6; width: Math.max(height, parent.width * Math.min(1, s.value)); color: s.dimmed ? Theme.dim : Theme.accent }
        MouseArea {
            anchors.fill: parent; anchors.margins: -9; cursorShape: Qt.PointingHandCursor
            function set(x) { s.moved(Math.max(0, Math.min(1, (x - 9) / bar.width))); }
            onPressed: e => set(e.x)
            onPositionChanged: e => { if (pressed) set(e.x); }
            onWheel: w => s.moved(Math.max(0, Math.min(1, s.value + (w.angleDelta.y > 0 ? 0.05 : -0.05))))
        }
    }
}
