// Pill button: icon, text, or both.
import QtQuick
Rectangle {
    id: b
    property string icon: ""
    property string text: ""
    property bool on: false
    property color onColor: Theme.accent
    property int size: 32
    signal clicked()
    implicitHeight: size
    implicitWidth: text ? row.implicitWidth + 24 : size
    radius: height / 2
    opacity: enabled ? 1 : 0.4
    color: on ? onColor : ma.containsMouse ? Theme.hover : Theme.faint
    scale: ma.pressed ? 0.95 : 1
    Behavior on color { ColorAnimation { duration: 120 } }
    Behavior on scale { NumberAnimation { duration: 90 } }
    Row {
        id: row
        anchors.centerIn: parent
        spacing: 7
        Text {
            visible: b.icon; text: b.icon; anchors.verticalCenter: parent.verticalCenter
            font.family: Theme.icons; font.pixelSize: b.size * 0.5
            color: b.on ? "#101218" : Theme.fg
        }
        Label { visible: b.text; text: b.text; anchors.verticalCenter: parent.verticalCenter; font.weight: Font.DemiBold; font.pixelSize: 12; color: b.on ? "#101218" : Theme.fg }
    }
    MouseArea { id: ma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: b.clicked() }
}
