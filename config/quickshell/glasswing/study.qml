//@ pragma IconTheme Papirus-Dark
// Study planner. Opens large once per login and once per new day, then lives
// in the widget column.   qs -p <this file> ipc call study toggle
import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import "study.js" as S

ShellRoot {
    id: root
    property bool large: false
    StudyStore { id: store }

    // ---- when to open by itself. The marker names this Sway session and the
    // day, so a restart of this process stays quiet. A new day starts at 04:00.
    FileView { id: mark; path: Quickshell.env("GLASSWING_MARK") || Quickshell.env("XDG_RUNTIME_DIR") + "/glasswing-study"; blockLoading: true; printErrors: false }
    function greet() {
        const now = (Quickshell.env("SWAYSOCK") || "") + " " + S.iso(new Date(Date.now() - 4 * 3600000));
        if (mark.text().trim() === now) return;
        mark.setText(now + "\n");
        root.large = true;
    }
    Component.onCompleted: greet()
    SystemClock { precision: SystemClock.Minutes; onDateChanged: root.greet() }
    IpcHandler {
        target: "study"
        function toggle(): void { root.large = !root.large; }
        function open(): void { root.large = true; }
        function day(date: string): void {
            if (!S.isDate(date)) return;
            root.large = true; panel.editing = false; panel.date = date;
        }
        function home(): void { spots.reset(); }
        function card(on: bool): void { spots.show("study", on); }
        function edit(): void { root.large = true; panel.editing = true; }
    }

    // ---- small card
    PanelWindow {
        id: small
        screen: Quickshell.screens[0] || null
        readonly property size scr: Qt.size(screen ? screen.width : 1920, screen ? screen.height : 1200)
        visible: !root.large && card.shown
        anchors { top: true; left: true; right: true; bottom: true }
        exclusionMode: ExclusionMode.Ignore
        color: "transparent"
        WlrLayershell.layer: WlrLayer.Bottom
        WlrLayershell.namespace: "glasswing-study-card"
        mask: Region { item: menu.open ? menu : card }
        Places { id: spots; name: "study-place.json" }
        WidgetMenu { id: menu; scr: small.scr; onRemoved: k => spots.show(k, false) }
        Movable {
            id: card
            key: "study"; places: spots.map; scr: small.scr; homeY: Theme.studyY
            width: Theme.colW; height: Theme.studyH
            onMoved: (k, x, y) => spots.put(k, x, y)
            onMenuAsked: (x, y) => menu.show(card, x, y)
            readonly property bool before: S.num(store.today) < S.num(store.d.start)
            readonly property string date: before ? store.d.start : store.today
            readonly property var list: S.sessions(store.d, date, store.today)
            readonly property var next: list.find(s => !S.isDone(store.d, date, s.id) && !S.isSkipped(store.d, date, s.id)) || null
            readonly property int mins: S.weekMinutes(store.d, date)
            Pane { anchors.fill: parent; gx: card.x; gy: card.y; screenSize: small.scr }
            MouseArea { anchors.fill: parent; cursorShape: card.dragging ? Qt.ClosedHandCursor : Qt.PointingHandCursor; onClicked: root.large = true }
            Item {
                anchors { fill: parent; margins: Theme.inset }
                WText { size: 13; font.weight: Font.Medium; level: 1
                        text: card.next ? "Up next, " + (card.date === store.today ? "today" : Qt.formatDate(new Date(card.date + "T12:00:00"), "ddd d MMM")) : "Study" }
                WText { anchors.right: parent.right; size: 13; level: 2; text: S.hours(card.mins) + " of " + S.hours(store.d.goal) }
                WText { y: 22; width: parent.width; size: 22; font.weight: Font.Medium
                        text: card.next ? S.topic(store.d, card.next.track, card.date) : card.list.length ? "Done for today" : "Free day" }
                WText { y: 54; width: parent.width; level: 1; visible: card.next !== null; text: card.next ? store.d.tracks[card.next.track].name + ", " + card.next.minutes + " min" : "" }
                Row {               // the week: accent = done, grey = planned, faint = free
                    id: week
                    anchors.bottom: parent.bottom; width: parent.width; spacing: 6
                    Repeater {
                        model: 7
                        Column {
                            id: wd
                            required property int index
                            readonly property string day: S.add(S.monday(card.date), index)
                            readonly property var l: S.sessions(store.d, day, store.today).filter(s => !S.isSkipped(store.d, day, s.id))
                            readonly property bool done: l.length > 0 && l.every(s => S.isDone(store.d, day, s.id))
                            width: (week.width - 36) / 7; spacing: 6
                            Rectangle { width: parent.width; height: 6; radius: 3; color: wd.done ? Theme.accent : Qt.rgba(1, 1, 1, wd.l.length ? 0.38 : 0.10) }
                            WText { width: parent.width; horizontalAlignment: Text.AlignHCenter; size: 13; font.weight: wd.day === store.today ? Font.DemiBold : Font.Normal; level: wd.day === store.today ? 0 : 2; text: S.DAYS[wd.index].charAt(0) }
                        }
                    }
                }
            }
        }
    }
    StudyPanel { id: panel; store: store; shown: root.large; screen: Quickshell.screens[0] || null; onDismissed: root.large = false }
}
