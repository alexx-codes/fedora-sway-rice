// Desktop widgets: clock, date, calendar, note. Behind windows; drag to move.
//   clock     click: digital / hands
//   date      click: today's study plan
//   calendar  arrows or scroll: month     title: back to today     day: its plan
import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import "study.js" as S

PanelWindow {
    id: win
    readonly property size scr: Qt.size(screen ? screen.width : 1920, screen ? screen.height : 1200)
    anchors { top: true; left: true; right: true; bottom: true }
    exclusionMode: ExclusionMode.Ignore
    color: "transparent"
    WlrLayershell.layer: WlrLayer.Bottom
    WlrLayershell.namespace: "glasswing-widgets"
    WlrLayershell.keyboardFocus: WlrKeyboardFocus.OnDemand     // for typing in the note
    mask: Region { item: clockW; Region { item: dateW } Region { item: calW } Region { item: noteW } }
    Places { id: spots; name: "widgets.json" }
    function reset() { spots.reset(); Quickshell.execDetached(["qs", "-p", Quickshell.shellDir + "/study.qml", "ipc", "call", "study", "home"]); }

    SystemClock { id: clock; precision: SystemClock.Minutes }
    readonly property string today: S.iso(clock.date)
    function plan(date) { Quickshell.execDetached(["qs", "-p", Quickshell.shellDir + "/study.qml", "ipc", "call", "study", "day", date]); }

    // The planner owns this file; here it is only read, for the dots and the date tile.
    property var study: null
    FileView {
        path: Theme.dataDir + "/study.json"
        watchChanges: true
        printErrors: false
        onFileChanged: reload()
        onLoaded: { try { win.study = S.clean(JSON.parse(text())); } catch (e) {} }
    }
    function planned(date) { return study ? S.sessions(study, date, today).filter(s => !S.isSkipped(study, date, s.id)) : []; }

    property bool hands: false
    FileView {
        id: prefs
        path: Theme.dataDir + "/clock.json"
        printErrors: false
        onLoaded: { try { const p = JSON.parse(text()); win.hands = p.hands === true; } catch (e) {} }
    }
    function keep() { prefs.setText(JSON.stringify({ hands: hands }) + "\n"); }

    component Tile: Movable {
        id: t
        property color wash: "transparent"
        signal tapped()
        width: (Theme.colW - Theme.gap) / 2; height: Theme.tileH
        places: spots.map; scr: win.scr
        onMoved: (k, x, y) => spots.put(k, x, y)
        Glass { anchors.fill: parent; radius: 38; gx: t.x; gy: t.y; screenSize: win.scr; wash: t.wash }
        Rectangle { anchors.fill: parent; radius: 38; color: "white"; opacity: t.dragging ? 0.12 : ma.containsMouse ? 0.06 : 0; Behavior on opacity { NumberAnimation { duration: 120 } } }
        MouseArea { id: ma; anchors.fill: parent; hoverEnabled: true; cursorShape: t.dragging ? Qt.ClosedHandCursor : Qt.PointingHandCursor; onClicked: t.tapped() }
    }

    Item {
        anchors.fill: parent

        // ---- clock
        Tile {
            id: clockW
            key: "clock"
            wash: Qt.alpha(Theme.accent, 0.30)
            onTapped: { win.hands = !win.hands; win.keep(); }
            Column {
                anchors.centerIn: parent; spacing: 0
                opacity: win.hands ? 0 : 1
                Behavior on opacity { NumberAnimation { duration: 180 } }
                Label { anchors.horizontalCenter: parent.horizontalCenter; text: Qt.formatDateTime(clock.date, "HH:mm"); font.family: Theme.display; font.pixelSize: 68; font.weight: Font.Bold; font.letterSpacing: -1.5 }
                Item { width: 1; height: 8 }
                Rectangle {                // how much of the day has gone
                    anchors.horizontalCenter: parent.horizontalCenter; width: 130; height: 6; radius: 3; color: Qt.rgba(1, 1, 1, 0.25)
                    Rectangle { height: 6; radius: 3; width: Math.max(6, parent.width * (clock.hours * 60 + clock.minutes) / 1440); color: Theme.accent }
                }
            }
            Canvas {
                anchors.fill: parent; anchors.margins: 14
                opacity: win.hands ? 1 : 0
                Behavior on opacity { NumberAnimation { duration: 180 } }
                property int mins: clock.hours * 60 + clock.minutes
                property color c: Theme.accent
                onMinsChanged: requestPaint()
                onCChanged: requestPaint()
                onPaint: {
                    const x = getContext("2d"), m = width / 2;
                    x.reset(); x.translate(m, m); x.lineCap = "round";
                    for (let i = 0; i < 12; i++) {
                        const big = i % 3 === 0;
                        x.save(); x.rotate(i * Math.PI / 6);
                        x.strokeStyle = big ? "rgba(255,255,255,0.95)" : "rgba(255,255,255,0.4)"; x.lineWidth = big ? 4 : 2.5;
                        x.beginPath(); x.moveTo(0, -m + 4); x.lineTo(0, -m + (big ? 14 : 10)); x.stroke(); x.restore();
                    }
                    const hand = (a, len, w, col) => { x.save(); x.rotate(a); x.strokeStyle = col; x.lineWidth = w; x.beginPath(); x.moveTo(0, 0); x.lineTo(0, -len); x.stroke(); x.restore(); };
                    hand(mins / 720 * 2 * Math.PI, m * 0.48, 7, "#f6f7fb");
                    hand((mins % 60) / 60 * 2 * Math.PI, m * 0.74, 5, c);
                    x.fillStyle = "#f6f7fb"; x.beginPath(); x.arc(0, 0, 5.5, 0, 2 * Math.PI); x.fill();
                }
            }
        }

        // ---- date
        Tile {
            id: dateW
            key: "date"
            homeX: Theme.colX + width + Theme.gap
            wash: Qt.alpha(todo.length ? Theme.subject(todo[0].track) : Theme.cyan, 0.32)
            onTapped: win.plan(before ? win.study.start : win.today)
            readonly property var todo: win.planned(win.today)
            readonly property bool before: win.study !== null && S.num(win.today) < S.num(win.study.start)
            Column {
                x: 22; y: 20; width: parent.width - 40; spacing: -4
                Label { text: Qt.formatDateTime(clock.date, "dddd"); font.weight: Font.Bold; font.pixelSize: 19 }
                Label { text: clock.date.getDate(); font.family: Theme.display; font.pixelSize: 76; font.weight: Font.Bold; font.letterSpacing: -2 }
            }
            Label {
                x: 22; anchors.bottom: parent.bottom; anchors.bottomMargin: 20; width: parent.width - 40
                color: Theme.dim; font.pixelSize: 15; font.weight: Font.DemiBold
                text: parent.before ? "Plan starts " + Qt.formatDate(new Date(win.study.start + "T12:00:00"), "d MMM")
                    : parent.todo.length ? win.study.tracks[parent.todo[0].track].name + (parent.todo.length > 1 ? " +" + (parent.todo.length - 1) : "") : "No study today"
            }
        }

        // ---- calendar
        Movable {
            id: calW
            key: "calendar"; places: spots.map; scr: win.scr
            homeY: Theme.colY + Theme.tileH + Theme.gap
            width: Theme.colW; height: Theme.calH
            onMoved: (k, x, y) => spots.put(k, x, y)
            Glass {
            id: cal
            anchors.fill: parent; radius: 38
            gx: calW.x; gy: calW.y; screenSize: win.scr
            wash: Qt.alpha(Theme.accent, 0.18)
            property int shift: 0                                    // months away from today
            readonly property date first: new Date(clock.date.getFullYear(), clock.date.getMonth() + shift, 1)
            readonly property string start: S.monday(S.iso(first))
            readonly property real cw: (width - 36) / 7
            Connections { target: win; function onTodayChanged() { cal.shift = 0; } }
            WheelHandler { property real sum: 0; acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
                onWheel: e => { sum += e.angleDelta.y; if (Math.abs(sum) >= 120) { cal.shift += sum > 0 ? -1 : 1; sum = 0; } } }

            Label {
                x: 24; y: 20; text: Qt.formatDate(cal.first, cal.first.getFullYear() === clock.date.getFullYear() ? "MMMM" : "MMMM yyyy"); font.pixelSize: 21; font.weight: Font.Bold
                MouseArea { id: back; anchors.fill: parent; anchors.margins: -6; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: cal.shift = 0 }
            }
            Row {
                anchors { right: parent.right; rightMargin: 18 } y: 16; spacing: 6
                Btn { visible: cal.shift !== 0; size: 28; text: "Today"; onClicked: cal.shift = 0 }
                Btn { size: 28; icon: "\uf053"; onClicked: cal.shift-- }
                Btn { size: 28; icon: "\uf054"; onClicked: cal.shift++ }
            }
            // the week you are in
            Rectangle { visible: cal.shift === 0; x: 14; width: parent.width - 28; height: 38; radius: 19; color: Qt.rgba(1, 1, 1, 0.13)
                        y: 85 + 40 * Math.floor((S.num(win.today) - S.num(cal.start)) / 7) }
            Row {
                x: 18; y: 62
                Repeater { model: ["M", "T", "W", "T", "F", "S", "S"]
                    Label { required property string modelData; required property int index; width: cal.cw; horizontalAlignment: Text.AlignHCenter; text: modelData; color: Theme.dim; opacity: index > 4 ? 0.85 : 1; font.pixelSize: 13; font.weight: Font.Bold } }
            }
            Grid {
                x: 18; y: 86; columns: 7
                Repeater {
                    model: 42
                    Item {
                        id: c
                        required property int index
                        readonly property string day: S.add(cal.start, index)
                        readonly property bool inMonth: Number(day.slice(5, 7)) === cal.first.getMonth() + 1
                        readonly property bool now: day === win.today
                        readonly property var l: inMonth ? win.planned(day) : []
                        readonly property bool done: l.length > 0 && l.every(s => S.isDone(win.study, day, s.id))
                        width: cal.cw; height: 40
                        Rectangle { anchors.centerIn: parent; anchors.verticalCenterOffset: -3; width: 34; height: 34; radius: 17; color: c.now ? Theme.accent : dm.containsMouse && c.inMonth ? Theme.hover : "transparent" }
                        Label { anchors.centerIn: parent; anchors.verticalCenterOffset: -3; text: Number(c.day.slice(8)); font.pixelSize: 17; font.weight: c.now ? Font.Bold : Font.DemiBold
                                color: c.now ? "#101218" : Theme.fg; opacity: c.now ? 1 : !c.inMonth ? 0.4 : c.index % 7 > 4 ? 0.82 : 1 }
                        Rectangle { visible: c.l.length > 0; anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: 5 } width: c.done ? 12 : 6; height: 6; radius: 3; border.width: 0.5; border.color: Qt.rgba(0, 0, 0, 0.35)
                                    color: c.now ? "#101218" : c.done ? Theme.green : S.num(c.day) < S.num(win.today) ? Theme.dim : Theme.subject(c.l.length ? c.l[0].track : "") }
                        MouseArea { id: dm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                    onClicked: { if (c.inMonth) win.plan(c.day); else cal.shift += c.index < 7 ? -1 : 1; } }
                    }
                }
            }
            Label {
                x: 24; anchors.bottom: parent.bottom; anchors.bottomMargin: 18; width: parent.width - 48; font.pixelSize: 14; font.weight: Font.DemiBold; color: Theme.dim
                readonly property string next: { if (!win.study) return ""; for (let i = 0; i < 60; i++) { const d = S.add(win.today, i); if (win.planned(d).some(s => !S.isDone(win.study, d, s.id))) return d; } return ""; }
                text: next ? "Next: " + (next === win.today ? "today" : Qt.formatDate(new Date(next + "T12:00:00"), "ddd d MMM")) + "  ·  " + win.study.tracks[win.planned(next)[0].track].name : "Nothing planned"
            }
            }
        }

        // ---- quick note: plain text, saved shortly after you stop typing
        Movable {
            id: noteW
            key: "note"; places: spots.map; scr: win.scr
            homeY: Theme.studyY + Theme.studyH + Theme.gap
            width: Theme.colW; height: Theme.notesH
            grip: noteHead                 // dragging in the text selects it instead
            onMoved: (k, x, y) => spots.put(k, x, y)
            Glass { anchors.fill: parent; radius: 38; gx: noteW.x; gy: noteW.y; screenSize: win.scr; wash: Qt.alpha(Theme.yellow, 0.36) }
            MouseArea { id: noteHead; width: parent.width; height: 50; hoverEnabled: true; cursorShape: noteW.dragging ? Qt.ClosedHandCursor : Qt.OpenHandCursor; onClicked: note.forceActiveFocus() }
            Label { x: 24; y: 18; text: "Notes"; font.pixelSize: 19; font.weight: Font.Bold }
            Label { anchors { right: parent.right; rightMargin: 24 } y: 22; color: Theme.dim; font.pixelSize: 13; font.weight: Font.Medium; text: noteFile.bad ? "Can't save" : wait.running ? "Saving…" : note.activeFocus ? "Saved" : "" }
            FileView {
                id: noteFile
                property bool bad: false
                path: Theme.dataDir + "/note.txt"
                blockLoading: true; atomicWrites: true; watchChanges: true; printErrors: false
                onFileChanged: reload()
                onLoaded: if (!note.activeFocus && !wait.running && note.text !== text()) note.text = text()
                onSaved: bad = false
                onSaveFailed: bad = true
            }
            Timer { id: wait; interval: 500; onTriggered: noteFile.setText(note.text) }
            Flickable {
                id: page
                x: 24; y: 52; width: parent.width - 48; height: parent.height - 70; clip: true
                contentHeight: note.height; boundsBehavior: Flickable.StopAtBounds; interactive: false
                WheelHandler { onWheel: e => page.contentY = Math.max(0, Math.min(page.contentHeight - page.height, page.contentY - e.angleDelta.y / 2)) }
                TextEdit {
                    id: note
                    width: page.width; height: Math.max(implicitHeight, page.height)
                    wrapMode: TextEdit.Wrap; textFormat: TextEdit.PlainText; selectByMouse: true
                    color: Theme.fg; selectionColor: Theme.accent; selectedTextColor: "#101218"
                    font.family: Theme.font; font.pixelSize: 16; font.weight: Font.Medium
                    onTextChanged: if (activeFocus) wait.restart()
                    onActiveFocusChanged: if (!activeFocus && wait.running) { wait.stop(); noteFile.setText(text); }
                    onCursorRectangleChanged: { const r = cursorRectangle; if (r.y < page.contentY) page.contentY = r.y; else if (r.y + r.height > page.contentY + page.height) page.contentY = r.y + r.height - page.height; }
                    Keys.onEscapePressed: focus = false
                }
                Label { visible: !note.text && !note.activeFocus; text: "Click to write something"; color: Theme.dim; font.pixelSize: 16 }
            }
        }
    }
}
