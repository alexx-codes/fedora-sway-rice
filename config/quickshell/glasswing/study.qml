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
            readonly property color tone: next ? Theme.subject(next.track) : Theme.green
            readonly property int mins: S.weekMinutes(store.d, date)
            Glass { anchors.fill: parent; radius: 38; gx: card.x; gy: card.y; screenSize: small.scr }
            MouseArea { anchors.fill: parent; cursorShape: card.dragging ? Qt.ClosedHandCursor : Qt.PointingHandCursor; onClicked: root.large = true }
            Rectangle {
                id: badge
                x: 22; y: 20; width: 50; height: 50; radius: 16
                gradient: Gradient { GradientStop { position: 0; color: Qt.lighter(card.tone, 1.15) } GradientStop { position: 1; color: Qt.darker(card.tone, 1.2) } }
                Text { anchors.centerIn: parent; font.family: Theme.icons; font.pixelSize: 25; color: "#14161c"
                       text: !card.next ? "\uf00c" : ({ aws: "\uf0c2", red: "\uf0e7", blue: "\uf132", build: "\uf0ad" })[card.next.track] || "\uf02d" }
            }
            Column {
                anchors { left: badge.right; leftMargin: 14; right: ring.left; rightMargin: 10 } y: 20; spacing: 2
                Label { width: parent.width; font.weight: Font.Bold; font.pixelSize: 14; color: Theme.dim
                        text: !card.next ? "Study" : (card.before ? "Starts " + Qt.formatDate(new Date(card.date + "T12:00:00"), "ddd d MMM") + "  ·  " : "") + store.d.tracks[card.next.track].name }
                Label { width: parent.width; font.pixelSize: 19; font.weight: Font.Bold; wrapMode: Text.Wrap; maximumLineCount: 2; lineHeight: 0.95
                        text: card.next ? S.topic(store.d, card.next.track, card.date) : card.list.length ? "Done for today" : "Free day" }
            }
            Canvas {               // hours this week against the goal
                id: ring
                anchors { right: parent.right; rightMargin: 20 } y: 18; width: 58; height: 58
                property real frac: Math.min(1, card.mins / Math.max(1, store.d.goal))
                property color c: card.tone
                onFracChanged: requestPaint()
                onCChanged: requestPaint()
                onPaint: { const x = getContext("2d"), m = width / 2; x.reset(); x.lineWidth = 6; x.lineCap = "round";
                    x.strokeStyle = "rgba(255,255,255,0.25)"; x.beginPath(); x.arc(m, m, m - 4, 0, 7); x.stroke();
                    if (frac > 0) { x.strokeStyle = c; x.beginPath(); x.arc(m, m, m - 4, -Math.PI / 2, -Math.PI / 2 + 2 * Math.PI * frac); x.stroke(); } }
                Label { anchors.centerIn: parent; text: S.hours(card.mins); font.pixelSize: 14; font.weight: Font.Bold }
            }
            StudyWeek { x: 14; anchors.bottom: parent.bottom; anchors.bottomMargin: 16; width: parent.width - 28; store: store; date: card.date; compact: true; onPicked: root.large = true }
        }
    }
    StudyPanel { id: panel; store: store; shown: root.large; screen: Quickshell.screens[0] || null; onDismissed: root.large = false }
}
