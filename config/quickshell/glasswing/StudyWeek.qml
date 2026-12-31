// Seven days: filled = done, outlined = planned, dash = free, cross = missed.
import QtQuick
import "study.js" as S
Row {
    id: w
    required property var store
    property string date
    property string selected: ""
    property bool compact: false
    signal picked(string date)
    readonly property string first: S.monday(date)
    Repeater {
        model: 7
        Rectangle {
            id: c
            required property int index
            readonly property string day: S.add(w.first, index)
            readonly property var l: S.sessions(w.store.d, day, w.store.today).filter(s => !S.isSkipped(w.store.d, day, s.id))
            readonly property bool done: l.length > 0 && l.every(s => S.isDone(w.store.d, day, s.id))
            readonly property bool missed: l.length > 0 && !done && S.num(day) < S.num(w.store.today)
            width: w.width / 7; height: w.compact ? 48 : 78; radius: 16
            color: day === w.selected ? Theme.faint : ma.containsMouse ? Qt.rgba(1, 1, 1, 0.08) : "transparent"
            Column {
                anchors.centerIn: parent; spacing: w.compact ? 4 : 6
                Label { anchors.horizontalCenter: parent.horizontalCenter; text: S.DAYS[c.index]; font.pixelSize: 13; font.weight: c.day === w.store.today ? Font.Bold : Font.DemiBold; color: c.day === w.store.today ? Theme.fg : Theme.dim }
                Rectangle {
                    anchors.horizontalCenter: parent.horizontalCenter; width: 18; height: 18; radius: 7
                    color: c.done ? Theme.green : "transparent"
                    border.width: c.l.length && !c.done ? 2.5 : 0; border.color: c.missed ? Theme.dim : c.l.length ? Theme.subject(c.l[0].track) : Theme.dim
                    Text { anchors.centerIn: parent; font.family: Theme.icons; font.pixelSize: 11; text: c.done ? "\uf00c" : c.missed ? "\uf00d" : c.l.length ? "" : "–"; color: c.done ? "#101218" : c.missed ? Theme.red : Theme.dim }
                }
                Label { visible: !w.compact; anchors.horizontalCenter: parent.horizontalCenter; text: c.l.length ? c.l.reduce((a, s) => a + s.minutes, 0) + "m" : "free"; font.pixelSize: 10; color: Theme.dim }
            }
            MouseArea { id: ma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: w.picked(c.day) }
        }
    }
}
