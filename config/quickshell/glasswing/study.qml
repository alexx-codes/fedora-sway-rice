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
        function edit(): void { root.large = true; panel.editing = true; }
    }

    // ---- small card
    PanelWindow {
        id: small
        screen: Quickshell.screens[0] || null
        visible: !root.large
        anchors { top: true; left: true }
        implicitWidth: Theme.colX + Theme.colW + 24
        implicitHeight: Theme.studyY + Theme.studyH + 24
        exclusionMode: ExclusionMode.Ignore
        color: "transparent"
        WlrLayershell.layer: WlrLayer.Bottom
        WlrLayershell.namespace: "glasswing-study-card"
        mask: Region { item: card }
        Glass {
            id: card
            x: Theme.colX; y: Theme.studyY; width: Theme.colW; height: Theme.studyH; radius: 28
            gx: x; gy: y; screenSize: Qt.size(small.screen ? small.screen.width : 1920, small.screen ? small.screen.height : 1200)
            readonly property bool before: S.num(store.today) < S.num(store.d.start)
            readonly property var list: S.sessions(store.d, store.today, store.today)
            readonly property var next: list.find(s => !S.isDone(store.d, store.today, s.id) && !S.isSkipped(store.d, store.today, s.id)) || null
            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.large = true }
            Column {
                x: 20; y: 16; width: parent.width - 40; spacing: 4
                Label { text: card.next ? store.d.tracks[card.next.track].name + "  ·  " + card.next.minutes + " min" : "Study"; font.weight: Font.Bold; font.pixelSize: 15 }
                Label { width: parent.width; font.pixelSize: 21; font.weight: Font.Bold; maximumLineCount: 1
                        text: card.next ? S.topic(store.d, card.next.track, store.today) : card.before ? "Starts " + Qt.formatDate(new Date(store.d.start + "T12:00:00"), "dddd d MMMM") : card.list.length ? "Done for today" : "Free day" }
                Label { width: parent.width; color: Theme.dim; font.pixelSize: 15; font.weight: Font.Medium; text: card.next ? card.next.title : card.before ? "Click to look over the plan" : "Nothing left on today's plan" }
            }
            StudyWeek { x: 20; anchors.bottom: parent.bottom; anchors.bottomMargin: 16; width: parent.width - 40; store: store; date: store.today; compact: true; onPicked: root.large = true }
        }
    }
    StudyPanel { id: panel; store: store; shown: root.large; screen: Quickshell.screens[0] || null; onDismissed: root.large = false }
}
