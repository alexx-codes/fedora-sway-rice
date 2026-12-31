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
    property bool live: true             // is the desktop in view?
    readonly property size scr: Qt.size(screen ? screen.width : 1920, screen ? screen.height : 1200)
    anchors { top: true; left: true; right: true; bottom: true }
    exclusionMode: ExclusionMode.Ignore
    color: "transparent"
    WlrLayershell.layer: WlrLayer.Bottom
    WlrLayershell.namespace: "glasswing-widgets"
    WlrLayershell.keyboardFocus: WlrKeyboardFocus.OnDemand     // for typing in the note
    mask: Region {
        item: menu.open ? menu : null
        Region { item: clockW.shown ? clockW : null }
        Region { item: dateW.shown ? dateW : null }
        Region { item: calW.shown ? calW : null }
        Region { item: noteW.shown ? noteW : null }
    }
    readonly property var hidden: spots.hidden
    function show(key, on) { spots.show(key, on); }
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
        signal tapped()
        width: (Theme.colW - Theme.gap) / 2; height: Theme.tileH
        places: spots.map; scr: win.scr
        onMoved: (k, x, y) => spots.put(k, x, y)
            onMenuAsked: (x, y) => menu.show(this, x, y)
        Pane { anchors.fill: parent; gx: t.x; gy: t.y; screenSize: win.scr }
        Rectangle { anchors.fill: parent; radius: 28; color: "white"; opacity: t.dragging ? 0.12 : ma.containsMouse ? 0.06 : 0; Behavior on opacity { NumberAnimation { duration: 120 } } }
        MouseArea { id: ma; anchors.fill: parent; hoverEnabled: true; cursorShape: t.dragging ? Qt.ClosedHandCursor : Qt.PointingHandCursor; onClicked: t.tapped() }
    }

    Item {
        anchors.fill: parent

        WidgetMenu { id: menu; scr: win.scr; onRemoved: k => spots.show(k, false) }

        // ---- clock
        Tile {
            key: "clock"
            onTapped: { win.hands = !win.hands; win.keep(); }
            id: clockW
            SystemClock { id: secs; precision: SystemClock.Seconds; enabled: win.live && win.hands && clockW.shown }     // no ticking behind windows
            Item {
                anchors { fill: parent; margins: Theme.inset }
                opacity: win.hands ? 0 : 1
                Behavior on opacity { NumberAnimation { duration: 180 } }
                WText { text: Qt.formatDateTime(clock.date, "dddd"); size: 13; font.weight: Font.Medium; level: 1 }
                WText { anchors { bottom: parent.bottom; bottomMargin: -10 } text: Qt.formatDateTime(clock.date, "HH:mm"); size: 60; font.weight: Font.ExtraLight }
            }
            Rectangle {
                id: face
                anchors { fill: parent; margins: 14 }
                radius: width / 2; color: "#f5f5f3"
                opacity: win.hands ? 1 : 0
                Behavior on opacity { NumberAnimation { duration: 180 } }
                component Hand: Rectangle {
                    property real turn; property real tail: 0
                    x: face.width / 2 - width / 2; y: face.height / 2 - height + tail
                    radius: width / 2; color: "#1b1c1f"; antialiasing: true
                    transform: Rotation { origin.x: width / 2; origin.y: height - tail; angle: turn * 360 }
                }
                Repeater {
                    model: 12
                    WText {
                        required property int index
                        readonly property real a: (index + 1) * Math.PI / 6
                        x: face.width / 2 + Math.sin(a) * (face.width / 2 - 17) - width / 2; y: face.height / 2 - Math.cos(a) * (face.height / 2 - 17) - height / 2
                        text: index + 1; color: "#1b1c1f"
                    }
                }
                Hand { width: 5; height: face.height * 0.25; turn: (clock.hours % 12 + clock.minutes / 60) / 12 }
                Hand { width: 4; height: face.height * 0.37; turn: clock.minutes / 60 }
                Hand { width: 1.5; height: face.height * 0.42 + 12; tail: 12; turn: secs.seconds / 60; color: Qt.darker(Theme.accent, 1.35) }
                Rectangle { anchors.centerIn: parent; width: 7; height: 7; radius: 3.5; color: Qt.darker(Theme.accent, 1.35) }
            }
        }

        // ---- date
        Tile {
            id: dateW
            key: "date"
            homeX: Theme.colX + width + Theme.gap
            onTapped: win.plan(before ? win.study.start : win.today)
            readonly property var todo: win.planned(win.today)
            readonly property bool before: win.study !== null && S.num(win.today) < S.num(win.study.start)
            Item {
                anchors { fill: parent; margins: Theme.inset }
                WText { text: Qt.formatDateTime(clock.date, "MMMM"); size: 13; font.weight: Font.Medium; level: 1 }
                WText { y: 14; text: clock.date.getDate(); size: 60; font.weight: Font.ExtraLight }
                WText {
                    anchors.bottom: parent.bottom; width: parent.width; level: 1
                    text: dateW.before ? "Plan starts " + Qt.formatDate(new Date(win.study.start + "T12:00:00"), "d MMM")
                        : dateW.todo.length ? win.study.tracks[dateW.todo[0].track].name + (dateW.todo.length > 1 ? " +" + (dateW.todo.length - 1) : "") : "Free day"
                }
            }
        }

        // ---- calendar
        Movable {
            id: calW
            key: "calendar"; places: spots.map; scr: win.scr
            homeY: Theme.colY + Theme.tileH + Theme.gap
            width: Theme.colW; height: Theme.calH
            onMoved: (k, x, y) => spots.put(k, x, y)
            onMenuAsked: (x, y) => menu.show(this, x, y)
            Pane {
            id: cal
            anchors.fill: parent
            gx: calW.x; gy: calW.y; screenSize: win.scr
            property int shift: 0                                    // months away from today
            readonly property date first: new Date(clock.date.getFullYear(), clock.date.getMonth() + shift, 1)
            readonly property string start: S.monday(S.iso(first))
            readonly property real cw: (width - 2 * Theme.inset) / 7
            // Only the weeks this month needs, spread over the same height.
            readonly property int weeks: Math.ceil((S.num(S.iso(first)) - S.num(start) + new Date(first.getFullYear(), first.getMonth() + 1, 0).getDate()) / 7)
            Connections { target: win; function onTodayChanged() { cal.shift = 0; } }
            WheelHandler { property real sum: 0; acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
                onWheel: e => { sum += e.angleDelta.y; if (Math.abs(sum) >= 120) { cal.shift += sum > 0 ? -1 : 1; sum = 0; } } }

            WText {
                x: Theme.inset; y: 16; text: Qt.formatDate(cal.first, "MMMM yyyy"); size: 22; font.weight: Font.Medium
                TapHandler { onTapped: cal.shift = 0 }
            }
            Row {
                anchors { right: parent.right; rightMargin: Theme.inset - 6 } y: 16; spacing: 2
                component Step: Item {
                    property alias text: g.text
                    signal clicked()
                    width: 28; height: 28
                    Rectangle { anchors.fill: parent; radius: 14; color: sm.containsMouse ? Theme.faint : "transparent" }
                    WText { id: g; anchors.centerIn: parent; font.family: Theme.icons; size: 13; level: 1 }
                    MouseArea { id: sm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: parent.clicked() }
                }
                Step { text: "\uf053"; onClicked: cal.shift-- }
                Step { text: "\uf054"; onClicked: cal.shift++ }
            }
            Row {
                x: Theme.inset; y: 58
                Repeater { model: ["M", "T", "W", "T", "F", "S", "S"]
                    WText { required property string modelData; width: cal.cw; horizontalAlignment: Text.AlignHCenter; text: modelData; level: 2; size: 13; font.weight: Font.Medium } }
            }
            Grid {
                x: Theme.inset; y: 82; columns: 7
                Repeater {
                    model: cal.weeks * 7
                    Item {
                        id: c
                        required property int index
                        readonly property string day: S.add(cal.start, index)
                        readonly property bool inMonth: Number(day.slice(5, 7)) === cal.first.getMonth() + 1
                        readonly property bool now: day === win.today
                        readonly property var l: inMonth ? win.planned(day) : []
                        readonly property bool done: l.length > 0 && l.every(s => S.isDone(win.study, day, s.id))
                        width: cal.cw; height: 228 / cal.weeks
                        opacity: inMonth ? 1 : 0; enabled: inMonth      // not `visible`: Grid would close the gap
                        Rectangle { anchors.centerIn: parent; width: 32; height: 32; radius: 16; color: c.now ? Theme.accent : dm.containsMouse ? Theme.faint : "transparent" }
                        WText { anchors.centerIn: parent; text: Number(c.day.slice(8)); font.weight: c.now ? Font.DemiBold : Font.Normal; level: c.index % 7 > 4 ? 2 : 0; color: c.now ? "#15161a" : ["#ffffff", "#d3d5da", "#a9acb3"][level] }
                        // study planned: grey dot. finished: accent dot.
                        Rectangle { visible: c.l.length > 0; anchors.horizontalCenter: parent.horizontalCenter; y: parent.height / 2 + 11; width: 4; height: 4; radius: 2
                                    color: c.now ? "#15161a" : c.done ? Theme.accent : Qt.rgba(1, 1, 1, 0.45) }
                        MouseArea { id: dm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: win.plan(c.day) }
                    }
                }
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
            onMenuAsked: (x, y) => menu.show(this, x, y)
            Pane { anchors.fill: parent; gx: noteW.x; gy: noteW.y; screenSize: win.scr }
            MouseArea { id: noteHead; width: parent.width; height: 42; hoverEnabled: true; cursorShape: noteW.dragging ? Qt.ClosedHandCursor : Qt.OpenHandCursor; onClicked: note.forceActiveFocus() }
            WText { x: Theme.inset; y: Theme.inset; text: "Notes"; size: 13; font.weight: Font.Medium; level: 1 }
            WText { anchors { right: parent.right; rightMargin: Theme.inset } y: Theme.inset; level: 2; size: 13; text: noteFile.bad ? "Can't save" : wait.running ? "Saving…" : note.activeFocus ? "Saved" : "" }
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
                x: Theme.inset; y: 44; width: parent.width - 2 * Theme.inset; height: parent.height - 44 - Theme.inset; clip: true
                contentHeight: note.height; boundsBehavior: Flickable.StopAtBounds; interactive: false
                WheelHandler { onWheel: e => page.contentY = Math.max(0, Math.min(page.contentHeight - page.height, page.contentY - e.angleDelta.y / 2)) }
                TextEdit {
                    id: note
                    width: page.width; height: Math.max(implicitHeight, page.height)
                    wrapMode: TextEdit.Wrap; textFormat: TextEdit.PlainText; selectByMouse: true
                    color: "white"; selectionColor: Theme.accent; selectedTextColor: "#101218"
                    font.family: Theme.font; font.pixelSize: 16; font.hintingPreference: Font.PreferNoHinting; renderType: TextEdit.NativeRendering
                    onTextChanged: if (activeFocus) wait.restart()
                    onActiveFocusChanged: if (!activeFocus && wait.running) { wait.stop(); noteFile.setText(text); }
                    onCursorRectangleChanged: { const r = cursorRectangle; if (r.y < page.contentY) page.contentY = r.y; else if (r.y + r.height > page.contentY + page.height) page.contentY = r.y + r.height - page.height; }
                    Keys.onEscapePressed: focus = false
                }
                WText { visible: !note.text && !note.activeFocus; text: "Click to write something"; level: 2 }
            }
        }
    }
}
