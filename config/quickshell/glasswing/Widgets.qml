// Desktop widgets: clock, date, calendar. Sits behind windows.
//   clock     click: digital / hands      right-click: 24h / 12h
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
    anchors { top: true; left: true }
    implicitWidth: Theme.colX + Theme.colW + 24
    implicitHeight: Theme.studyY + 8
    exclusionMode: ExclusionMode.Ignore
    color: "transparent"
    WlrLayershell.layer: WlrLayer.Bottom
    WlrLayershell.namespace: "glasswing-widgets"
    mask: Region { item: column }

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
    property bool h12: false
    FileView {
        id: prefs
        path: Theme.dataDir + "/clock.json"
        printErrors: false
        onLoaded: { try { const p = JSON.parse(text()); win.hands = p.hands === true; win.h12 = p.h12 === true; } catch (e) {} }
    }
    function keep() { prefs.setText(JSON.stringify({ hands: hands, h12: h12 }) + "\n"); }

    component Tile: Glass {
        id: t
        property alias hovered: ma.containsMouse
        signal tapped(var button)
        width: (column.width - Theme.gap) / 2; height: Theme.tileH; radius: 38
        gx: column.x + x; gy: column.y + y; screenSize: win.scr
        scale: ma.pressed ? 0.97 : 1
        Behavior on scale { NumberAnimation { duration: 110; easing.type: Easing.OutQuad } }
        Rectangle { anchors.fill: parent; radius: t.radius; color: "white"; opacity: ma.containsMouse ? 0.06 : 0; Behavior on opacity { NumberAnimation { duration: 120 } } }
        MouseArea { id: ma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; acceptedButtons: Qt.LeftButton | Qt.RightButton; onClicked: e => t.tapped(e.button) }
    }

    Item {
        id: column
        x: Theme.colX; y: Theme.colY; width: Theme.colW; height: Theme.tileH + Theme.calH + Theme.gap

        // ---- clock
        Tile {
            onTapped: b => { if (b === Qt.RightButton) win.h12 = !win.h12; else win.hands = !win.hands; win.keep(); }
            Column {
                anchors.centerIn: parent; spacing: 0
                opacity: win.hands ? 0 : 1
                Behavior on opacity { NumberAnimation { duration: 180 } }
                Label { anchors.horizontalCenter: parent.horizontalCenter; text: win.h12 ? Qt.formatDateTime(clock.date, "h:mm AP").split(" ")[0] : Qt.formatDateTime(clock.date, "HH:mm"); font.family: Theme.display; font.pixelSize: 58; font.weight: Font.DemiBold; font.letterSpacing: -1.5 }
                Label { anchors.horizontalCenter: parent.horizontalCenter; visible: win.h12; text: Qt.formatDateTime(clock.date, "AP"); color: Theme.dim; font.weight: Font.DemiBold }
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
            anchors.right: parent.right
            onTapped: win.plan(before ? win.study.start : win.today)
            readonly property var todo: win.planned(win.today)
            readonly property bool before: win.study !== null && S.num(win.today) < S.num(win.study.start)
            Column {
                x: 22; y: 20; width: parent.width - 40; spacing: -4
                Label { text: Qt.formatDateTime(clock.date, "dddd"); color: Theme.accent; font.weight: Font.Bold; font.pixelSize: 15 }
                Label { text: clock.date.getDate(); font.family: Theme.display; font.pixelSize: 64; font.weight: Font.Medium; font.letterSpacing: -2 }
            }
            Label {
                x: 22; anchors.bottom: parent.bottom; anchors.bottomMargin: 20; width: parent.width - 40
                color: Theme.dim; font.pixelSize: 12; font.weight: Font.Medium
                text: parent.before ? "Plan starts " + Qt.formatDate(new Date(win.study.start + "T12:00:00"), "d MMM")
                    : parent.todo.length ? win.study.tracks[parent.todo[0].track].name + (parent.todo.length > 1 ? " +" + (parent.todo.length - 1) : "") : "No study today"
            }
        }

        // ---- calendar
        Glass {
            id: cal
            y: Theme.tileH + Theme.gap; width: parent.width; height: Theme.calH; radius: 38
            gx: column.x; gy: column.y + y; screenSize: win.scr
            property int shift: 0                                    // months away from today
            readonly property date first: new Date(clock.date.getFullYear(), clock.date.getMonth() + shift, 1)
            readonly property string start: S.monday(S.iso(first))
            readonly property real cw: (width - 36) / 7
            Connections { target: win; function onTodayChanged() { cal.shift = 0; } }
            WheelHandler { property real sum: 0; acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
                onWheel: e => { sum += e.angleDelta.y; if (Math.abs(sum) >= 120) { cal.shift += sum > 0 ? -1 : 1; sum = 0; } } }

            Label {
                x: 24; y: 20; text: Qt.formatDate(cal.first, cal.first.getFullYear() === clock.date.getFullYear() ? "MMMM" : "MMMM yyyy"); font.pixelSize: 17; font.weight: Font.Bold
                color: back.containsMouse && cal.shift ? Theme.fg : Theme.accent
                MouseArea { id: back; anchors.fill: parent; anchors.margins: -6; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: cal.shift = 0 }
            }
            Row {
                anchors { right: parent.right; rightMargin: 18 } y: 16; spacing: 6
                Btn { visible: cal.shift !== 0; size: 28; text: "Today"; onClicked: cal.shift = 0 }
                Btn { size: 28; icon: "\uf053"; onClicked: cal.shift-- }
                Btn { size: 28; icon: "\uf054"; onClicked: cal.shift++ }
            }
            Row {
                x: 18; y: 56
                Repeater { model: ["M", "T", "W", "T", "F", "S", "S"]
                    Label { required property string modelData; required property int index; width: cal.cw; horizontalAlignment: Text.AlignHCenter; text: modelData; color: Theme.dim; opacity: index > 4 ? 0.7 : 1; font.pixelSize: 11; font.weight: Font.DemiBold } }
            }
            Grid {
                x: 18; y: 76; columns: 7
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
                        width: cal.cw; height: 34
                        Rectangle { anchors.centerIn: parent; anchors.verticalCenterOffset: -3; width: 29; height: 29; radius: 14.5; color: c.now ? Theme.accent : dm.containsMouse && c.inMonth ? Theme.hover : "transparent" }
                        Label { anchors.centerIn: parent; anchors.verticalCenterOffset: -3; text: Number(c.day.slice(8)); font.pixelSize: 14; font.weight: c.now ? Font.Bold : Font.Medium
                                color: c.now ? "#101218" : Theme.fg; opacity: c.now ? 1 : !c.inMonth ? 0.25 : c.index % 7 > 4 ? 0.65 : 1 }
                        Rectangle { visible: c.l.length > 0; anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: 6 } width: 4; height: 4; radius: 2
                                    color: c.now ? "#101218" : c.done ? Theme.green : S.num(c.day) < S.num(win.today) ? Theme.orange : Theme.accent }
                        MouseArea { id: dm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                    onClicked: { if (c.inMonth) win.plan(c.day); else cal.shift += c.index < 7 ? -1 : 1; } }
                    }
                }
            }
        }
    }
}
