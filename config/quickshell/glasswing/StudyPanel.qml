// The large study view: a day, the week, and the editor.
import QtQuick
import Quickshell
import Quickshell.Wayland
import "study.js" as S

PanelWindow {
    id: win
    required property var store
    property bool shown: false
    property bool editing: false
    property string track: Object.keys(store.d.tracks)[0]
    property string date: S.num(store.today) < S.num(store.d.start) ? store.d.start : store.today
    signal dismissed()
    onShownChanged: if (shown) { date = S.num(store.today) < S.num(store.d.start) ? store.d.start : store.today; editing = false; keys.forceActiveFocus(); }
    visible: shown
    anchors { top: true; bottom: true; left: true; right: true }
    exclusionMode: ExclusionMode.Ignore
    color: "transparent"
    WlrLayershell.layer: WlrLayer.Top
    WlrLayershell.namespace: "glasswing-study"
    WlrLayershell.keyboardFocus: WlrKeyboardFocus.OnDemand
    mask: Region { item: pane }

    Glass {
        id: pane
        anchors.centerIn: parent
        width: Math.min(900, win.width - 60); height: Math.min(700, win.height - 140)
        radius: 36; strength: 0.5; blur: 16; liquid: 1.3
        gx: x; gy: y; screenSize: Qt.size(win.width, win.height)
        MouseArea { anchors.fill: parent; onClicked: keys.forceActiveFocus() }
        Item { id: keys; focus: true; Keys.onEscapePressed: win.editing ? win.editing = false : win.dismissed() }

        // ---- header
        Item {
            id: head
            x: 30; y: 24; width: parent.width - 60; height: 54
            Column {
                Label { text: win.editing ? "Edit your plan" : Qt.formatDate(new Date(win.date + "T12:00:00"), "dddd d MMMM"); font.family: Theme.display; font.pixelSize: 26; font.weight: Font.DemiBold }
                Label { color: Theme.dim; font.pixelSize: 12
                        text: win.editing ? "Changes save as you go. Past days keep their original plan." : S.num(win.date) < S.num(win.store.d.start) ? "Before your plan starts" : "Week " + (S.weekIndex(win.store.d, win.date) + 1) + (win.date === win.store.d.start ? "  ·  your plan starts here" : win.date === win.store.today ? "  ·  today" : "") }
            }
            Row {
                anchors.right: parent.right; spacing: 8
                Btn { text: win.editing ? "Done" : "Edit"; on: win.editing; onClicked: { keys.forceActiveFocus(); win.editing = !win.editing; } }
                Btn { icon: "\uf00d"; onClicked: { keys.forceActiveFocus(); win.dismissed(); } }
            }
        }
        Rectangle {
            id: note
            x: 30; anchors.top: head.bottom; width: parent.width - 60; height: visible ? 36 : 0; radius: 13
            visible: win.store.notice !== ""; color: Qt.alpha(Theme.orange, 0.25); border.color: Theme.orange
            Label { anchors.verticalCenter: parent.verticalCenter; x: 14; width: parent.width - 60; text: win.store.notice }
            Btn { anchors.right: parent.right; anchors.rightMargin: 4; anchors.verticalCenter: parent.verticalCenter; size: 28; icon: "\uf00d"; onClicked: win.store.notice = "" }
        }

        // ---- day view
        Item {
            anchors { top: note.bottom; topMargin: 12; left: parent.left; right: parent.right; bottom: parent.bottom; leftMargin: 30; rightMargin: 30; bottomMargin: 26 }
            visible: !win.editing
            StudyWeek { id: week; width: parent.width; store: win.store; date: win.date; selected: win.date; onPicked: d => win.date = d }
            Btn { anchors { left: parent.left; bottom: parent.bottom } text: "‹ Week"; onClicked: win.date = S.add(win.date, -7) }
            Btn { anchors { left: parent.left; leftMargin: 84; bottom: parent.bottom } text: "Week ›"; onClicked: win.date = S.add(win.date, 7) }

            Flickable {
                anchors { top: week.bottom; topMargin: 14; left: parent.left; right: parent.right; bottom: stats.top; bottomMargin: 14 }
                contentHeight: list.height; clip: true; boundsBehavior: Flickable.StopAtBounds
                Column {
                    id: list
                    width: parent.width; spacing: 12
                    readonly property var l: S.sessions(win.store.d, win.date, win.store.today)
                    Label { visible: !list.l.length; width: parent.width; height: 120; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter; text: "Nothing planned. Rest, or catch up on a day you missed."; color: Theme.dim; font.pixelSize: 15 }
                    Repeater {
                        model: list.l
                        Rectangle {
                            id: s
                            required property var modelData
                            readonly property var tr: win.store.d.tracks[modelData.track] || { name: modelData.track, link: "" }
                            readonly property bool done: S.isDone(win.store.d, win.date, modelData.id)
                            readonly property bool skipped: S.isSkipped(win.store.d, win.date, modelData.id)
                            readonly property bool future: S.num(win.date) > S.num(win.store.today)
                            width: list.width; height: inner.height + 40; radius: 24
                            color: Qt.rgba(1, 1, 1, 0.07); opacity: skipped ? 0.55 : 1
                            Column {
                                id: inner
                                x: 22; y: 20; width: parent.width - 44; spacing: 8
                                Label { text: s.tr.name + "  ·  " + s.modelData.title + "  ·  " + s.modelData.minutes + " min"; color: Theme.accent; font.weight: Font.Bold }
                                Label { width: parent.width; text: S.topic(win.store.d, s.modelData.track, win.date); font.pixelSize: 21; font.weight: Font.DemiBold; wrapMode: Text.Wrap; maximumLineCount: 2 }
                                Repeater {
                                    model: s.modelData.steps || []
                                    Item {
                                        id: step
                                        required property string modelData
                                        required property int index
                                        readonly property bool on: S.isChecked(win.store.d, win.date, s.modelData.id, index)
                                        width: inner.width; height: 26
                                        Rectangle { id: tick; anchors.verticalCenter: parent.verticalCenter; width: 20; height: 20; radius: 7; color: step.on ? Theme.accent : "transparent"; border.width: step.on ? 0 : 2; border.color: Theme.dim
                                            Text { anchors.centerIn: parent; visible: step.on; text: "\uf00c"; font.family: Theme.icons; font.pixelSize: 11; color: "#101218" } }
                                        Label { anchors { left: tick.right; leftMargin: 11; right: parent.right; verticalCenter: parent.verticalCenter } text: step.modelData; font.pixelSize: 14; color: step.on ? Theme.dim : Theme.fg; font.strikeout: step.on }
                                        MouseArea { anchors.fill: parent; enabled: !s.future; cursorShape: Qt.PointingHandCursor; onClicked: win.store.edit(c => S.toggleCheck(c, win.date, s.modelData.id, step.index)) }
                                    }
                                }
                                Item { width: 1; height: 2 }
                                Row {
                                    spacing: 8
                                    Btn { text: s.done ? "Done" : "Mark done"; icon: s.done ? "\uf00c" : ""; on: s.done; onColor: Theme.green; enabled: !s.future; onClicked: win.store.edit(c => S.setDone(c, win.date, s.modelData, !s.done)) }
                                    Btn { readonly property var argv: S.launchArgs(s.tr.link, Theme.home); visible: argv !== null; text: argv && argv[0] === "kitty" ? "Open folder" : "Open " + s.tr.name; onClicked: { Theme.launch(argv); win.dismissed(); } }
                                    Btn { readonly property var argv: S.launchArgs(s.tr.link, Theme.home); visible: argv !== null && argv[0] === "kitty"; text: "Open in VS Code"; onClicked: { Theme.launch(["code", argv[2]]); win.dismissed(); } }
                                    Btn { text: s.skipped ? "Un-skip" : "Skip"; enabled: !s.done; onClicked: win.store.edit(c => S.setSkipped(c, win.date, s.modelData.id, !s.skipped)) }
                                }
                            }
                        }
                    }
                }
            }
            Row {
                id: stats
                anchors { right: parent.right; bottom: parent.bottom }
                spacing: 18; height: 32
                readonly property int min: S.weekMinutes(win.store.d, win.date)
                Label { anchors.verticalCenter: parent.verticalCenter; readonly property int n: S.streak(win.store.d, win.store.today); text: n + (n === 1 ? " session" : " sessions") + " in a row"; font.weight: Font.DemiBold }
                Rectangle { anchors.verticalCenter: parent.verticalCenter; width: 150; height: 10; radius: 5; color: Theme.faint
                    Rectangle { height: 10; radius: 5; visible: stats.min > 0; width: Math.max(10, parent.width * Math.min(1, stats.min / Math.max(1, win.store.d.goal))); color: stats.min >= win.store.d.goal ? Theme.green : Theme.accent } }
                Label { anchors.verticalCenter: parent.verticalCenter; text: S.hours(stats.min) + " of " + S.hours(win.store.d.goal); font.weight: Font.DemiBold }
            }
        }

        // ---- editor. Rows look their session up by index, so saving a field
        // does not rebuild the row you are typing in.
        Flickable {
            anchors { top: note.bottom; topMargin: 12; left: parent.left; right: parent.right; bottom: parent.bottom; leftMargin: 30; rightMargin: 30; bottomMargin: 26 }
            visible: win.editing
            contentHeight: ed.height; clip: true; boundsBehavior: Flickable.StopAtBounds
            Column {
                id: ed
                width: parent.width; spacing: 10
                Label { text: "Weekly sessions"; font.weight: Font.Bold; font.pixelSize: 15 }
                Repeater {
                    model: win.store.d.week.length
                    Rectangle {
                        id: r
                        required property int index
                        readonly property var s: win.store.d.week[index] || { day: 1, track: "", title: "", minutes: 0, steps: [] }
                        function put(k, v) { const i = index; win.store.edit(c => { c.week[i][k] = v; }); }
                        width: ed.width; height: 126; radius: 20; color: Qt.rgba(1, 1, 1, 0.07)
                        Row {
                            x: 12; y: 10; spacing: 4
                            Repeater { model: 7; Btn { required property int index; size: 28; width: 40; text: S.DAYS[index]; on: r.s.day === index + 1; onClicked: r.put("day", index + 1) } }
                        }
                        Row {
                            anchors { right: parent.right; rightMargin: 12 } y: 10; spacing: 4
                            Btn { size: 28; text: (win.store.d.tracks[r.s.track] || { name: "" }).name; onClicked: { const k = Object.keys(win.store.d.tracks); r.put("track", k[(k.indexOf(r.s.track) + 1) % k.length]); } }
                            Btn { size: 28; icon: "\uf068"; onClicked: r.put("minutes", r.s.minutes - 15) }
                            Label { width: 54; height: 28; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter; text: r.s.minutes + " min" }
                            Btn { size: 28; icon: "\uf067"; onClicked: r.put("minutes", r.s.minutes + 15) }
                            Btn { size: 28; icon: "\uf1f8"; onClicked: { keys.forceActiveFocus(); const i = r.index; win.store.edit(c => c.week.splice(i, 1)); } }
                        }
                        Field { x: 12; y: 46; width: parent.width - 24; value: r.s.title; placeholder: "Session name"; onSubmitted: t => r.put("title", t) }
                        Field { x: 12; y: 84; width: parent.width - 24; value: r.s.steps.join("; "); placeholder: "Checklist, separated by semicolons"; onSubmitted: t => r.put("steps", t.split(";").map(x => x.trim()).filter(x => x)) }
                    }
                }
                Row {
                    spacing: 8
                    Btn { icon: "\uf067"; text: "Add session"; onClicked: win.store.edit(c => S.addSession(c, 5)) }
                    Item { width: 20; height: 1 }
                    Label { height: 32; verticalAlignment: Text.AlignVCenter; text: "Weekly goal"; color: Theme.dim }
                    Btn { icon: "\uf068"; onClicked: win.store.edit(c => { c.goal = Math.max(30, c.goal - 30); }) }
                    Label { height: 32; width: 46; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter; text: S.hours(win.store.d.goal) }
                    Btn { icon: "\uf067"; onClicked: win.store.edit(c => { c.goal += 30; }) }
                }
                Item { width: 1; height: 8 }
                Label { text: "Topics by week"; font.weight: Font.Bold; font.pixelSize: 15 }
                Row { spacing: 6; Repeater { model: Object.keys(win.store.d.tracks); Btn { required property string modelData; text: win.store.d.tracks[modelData].name; on: win.track === modelData; onClicked: { keys.forceActiveFocus(); win.track = modelData; } } } }
                Row {
                    spacing: 8
                    Field { width: 220; value: win.store.d.tracks[win.track].name; placeholder: "Name"; onSubmitted: t => { const k = win.track; win.store.edit(c => { c.tracks[k].name = t; }); } }
                    Field { width: ed.width - 228; value: win.store.d.tracks[win.track].link; placeholder: "Web address, or a folder such as ~/project"; onSubmitted: t => { const k = win.track; win.store.edit(c => { c.tracks[k].link = t; }); }
                            border.color: input.activeFocus ? Theme.accent : text && !S.launchArgs(text, Theme.home) ? Theme.orange : Theme.faint }
                }
                Repeater {
                    model: win.store.d.topics[win.track].length
                    Row {
                        id: tr
                        required property int index
                        spacing: 8
                        Label { width: 92; height: 32; verticalAlignment: Text.AlignVCenter; color: S.weekIndex(win.store.d, win.store.today) === tr.index ? Theme.accent : Theme.dim; text: "Week " + (tr.index + 1) + "  " + Qt.formatDate(new Date(S.add(S.monday(win.store.d.start), tr.index * 7) + "T12:00:00"), "d/M") }
                        Field { width: ed.width - 100; value: win.store.d.topics[win.track][tr.index] || ""; placeholder: "Topic"; onSubmitted: t => { const k = win.track, i = tr.index; win.store.edit(c => { c.topics[k][i] = t; }); } }
                    }
                }
                Btn { icon: "\uf067"; text: "Add week"; onClicked: { const k = win.track; win.store.edit(c => c.topics[k].push("")); } }
            }
        }
    }
}
