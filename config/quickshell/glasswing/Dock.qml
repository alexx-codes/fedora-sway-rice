// Dock: pinned apps, then anything else that is running.
import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Wayland

PanelWindow {
    id: win
    required property var modelData
    screen: modelData
    property bool workspaceEmpty: true
    readonly property int base: 48
    readonly property int slot: 58
    readonly property int barH: 66
    readonly property bool open: workspaceEmpty || hot.hovered || hover.hovered || menuFor !== null
    property var menuFor: null
    property real menuX: 0

    anchors { bottom: true; left: true; right: true }
    implicitHeight: 330
    exclusionMode: ExclusionMode.Ignore
    color: "transparent"
    WlrLayershell.layer: WlrLayer.Top
    WlrLayershell.namespace: "glasswing-dock"
    mask: Region {
        item: win.menuFor ? everything : win.open ? catcher : hot.parent
    }
    Item { id: everything; anchors.fill: parent; MouseArea { anchors.fill: parent; enabled: win.menuFor !== null; acceptedButtons: Qt.AllButtons; onClicked: win.menuFor = null } }
    Item { anchors { bottom: parent.bottom; horizontalCenter: parent.horizontalCenter } width: Math.max(pane.width, 500); height: 3; HoverHandler { id: hot } }

    // ---- pins
    property var pins: []
    FileView {
        id: pinFile
        path: Theme.dataDir + "/dock.json"
        printErrors: false
        watchChanges: true
        onFileChanged: reload()
        onLoaded: { try { const p = JSON.parse(text()); if (Array.isArray(p)) win.pins = p.filter(x => typeof x === "string"); } catch (e) { console.warn("dock.json:", e); } }
        onLoadFailed: win.pins = ["kitty", "io.gitlab.librewolf-community", "code", "thunar", "virt-manager", "org.keepassxc.KeePassXC", "org.signal.Signal", "rice-settings"]
    }
    function setPins(p) { pins = p; pinFile.setText(JSON.stringify(p, null, 2) + "\n"); }

    // Pinned ids as shown, i.e. without apps that are not installed.
    readonly property var pinned: apps.filter(a => a.pinned).map(a => a.id)
    function movePin(at, by) { const p = pinned.slice(); p.splice(at + by, 0, p.splice(at, 1)[0]); setPins(p); }

    function entryFor(appId) { return DesktopEntries.byId(appId) || DesktopEntries.heuristicLookup(appId); }
    readonly property var apps: {
        const all = DesktopEntries.applications.values;       // re-run when the app list loads
        const out = [], at = {};
        for (const id of pins) {
            const e = DesktopEntries.byId(id);
            if (e && !at[e.id]) { at[e.id] = { id: e.id, entry: e, pinned: true, windows: [] }; out.push(at[e.id]); }
        }
        for (const t of ToplevelManager.toplevels.values) {
            if (!t.appId) continue;
            const e = entryFor(t.appId), id = e ? e.id : t.appId;
            if (!at[id]) { at[id] = { id: id, entry: e, pinned: false, windows: [], appId: t.appId }; out.push(at[id]); }
            at[id].windows.push(t);
        }
        return out;
    }
    function start(app) {
        if (!app.entry) return;
        const c = Array.from(app.entry.command);
        Theme.launch(app.entry.runInTerminal ? ["kitty", "-e"].concat(c) : c);
    }
    function activate(app) {
        if (!app.windows.length) return start(app);
        const i = app.windows.findIndex(w => w.activated);
        app.windows[(i + 1) % app.windows.length].activate();   // click again to cycle
    }

    // ---- the bar
    Item {
        id: catcher
        anchors.horizontalCenter: parent.horizontalCenter
        width: pane.width + 24
        height: win.barH + 14
        y: win.open ? win.height - height : win.height + 24
        Behavior on y { NumberAnimation { duration: 230; easing.type: Easing.OutCubic } }
        HoverHandler { id: hover }

        Glass {
            id: pane
            anchors.horizontalCenter: parent.horizontalCenter
            width: Math.max(row.width + 20, 90)
            height: win.barH
            radius: 22
            gx: catcher.x + x
            gy: win.screen.height - win.height + catcher.y
            screenSize: Qt.size(win.screen.width, win.screen.height)
        }
        Row {
            id: row
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.bottom: pane.bottom
            anchors.bottomMargin: 9
            Repeater {
                model: win.apps
                delegate: Item {
                    id: cell
                    required property var modelData
                    required property int index
                    // Distance is measured on the unmagnified layout, or icons would chase the pointer.
                    readonly property real home: catcher.width / 2 + (index + 0.5 - win.apps.length / 2) * win.slot
                    readonly property real near: hover.hovered ? Math.max(0, 1 - Math.abs(hover.point.position.x - home) / (win.slot * 2.2)) : 0
                    readonly property real zoom: 1 + 0.62 * near * near * (3 - 2 * near)
                    width: win.slot * (1 + (zoom - 1) * 0.8)
                    height: win.base
                    Behavior on width { NumberAnimation { duration: 90 } }
                    Rectangle {            // every app sits on the same tile, so mixed icon styles read as one set
                        id: tile
                        anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: 4 }
                        width: (win.base - 1) * cell.zoom; height: width; radius: width * 0.27
                        gradient: Gradient {
                            GradientStop { position: 0; color: Qt.rgba(1, 1, 1, 0.46) }
                            GradientStop { position: 1; color: Qt.rgba(1, 1, 1, 0.16) }
                        }
                        border.width: 1; border.color: Qt.rgba(1, 1, 1, 0.42)
                        opacity: tap.pressed ? 0.75 : 1
                        Behavior on width { NumberAnimation { duration: 90 } }
                        Image {
                            anchors.centerIn: parent
                            width: parent.width * 0.76; height: width
                            sourceSize: Qt.size(128, 128)
                            source: Quickshell.iconPath((cell.modelData.entry && cell.modelData.entry.icon) || cell.modelData.appId || "", "application-x-executable")
                            asynchronous: true
                        }
                    }
                    Rectangle {
                        anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: -4 }
                        visible: cell.modelData.windows.length > 0
                        width: cell.modelData.windows.some(w => w.activated) ? 16 : 5; height: 4; radius: 2
                        color: cell.modelData.windows.some(w => w.activated) ? Theme.accent : Theme.dim
                        Behavior on width { NumberAnimation { duration: 140 } }
                    }
                    Rectangle {
                        visible: tap.containsMouse && !win.menuFor
                        anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.top; bottomMargin: 40 }
                        width: tip.implicitWidth + 20; height: 26; radius: 13
                        color: Qt.alpha(Theme.bg, 0.9); border.color: Theme.faint
                        Label { id: tip; anchors.centerIn: parent; font.pixelSize: 12; text: cell.modelData.entry ? cell.modelData.entry.name : cell.modelData.id }
                    }
                    MouseArea {
                        id: tap
                        anchors.fill: parent
                        hoverEnabled: true
                        acceptedButtons: Qt.LeftButton | Qt.MiddleButton | Qt.RightButton
                        onClicked: m => {
                            if (m.button === Qt.RightButton) { win.menuX = cell.mapToItem(everything, cell.width / 2, 0).x; win.menuFor = cell.modelData; }
                            else if (m.button === Qt.MiddleButton) win.start(cell.modelData);
                            else win.activate(cell.modelData);
                        }
                    }
                }
            }
        }
    }

    // ---- right-click menu
    Item {
        id: menu
        visible: win.menuFor !== null
        width: 210; height: items.height + 16
        x: Math.max(12, Math.min(win.width - width - 12, win.menuX - width / 2))
        y: win.height - win.barH - 30 - height
        Glass { anchors.fill: parent; radius: 18; strength: 0.55; gx: menu.x; gy: win.screen.height - win.height + menu.y; screenSize: Qt.size(win.screen.width, win.screen.height) }
        Column {
            id: items
            x: 8; y: 8; width: parent.width - 16
            Repeater {
                model: {
                    const a = win.menuFor; if (!a) return [];
                    const l = [];
                    if (a.entry) l.push({ t: a.windows.length ? "New window" : "Open", f: () => win.start(a) });
                    if (a.entry) l.push(a.pinned ? { t: "Unpin from dock", f: () => win.setPins(win.pins.filter(p => { const e = DesktopEntries.byId(p); return !e || e.id !== a.id; })) }
                                                 : { t: "Pin to dock", f: () => win.setPins(win.pins.concat([a.id])) });
                    const at = win.pinned.indexOf(a.id);
                    if (at > 0) l.push({ t: "Move left", f: () => win.movePin(at, -1) });
                    if (at >= 0 && at < win.pinned.length - 1) l.push({ t: "Move right", f: () => win.movePin(at, 1) });
                    if (a.windows.length) l.push({ t: a.windows.length > 1 ? "Close " + a.windows.length + " windows" : "Close window", f: () => a.windows.slice().forEach(w => w.close()) });
                    return l;
                }
                delegate: Rectangle {
                    required property var modelData
                    width: items.width; height: 32; radius: 11
                    color: ma.containsMouse ? Theme.hover : "transparent"
                    Label { text: modelData.t; anchors.verticalCenter: parent.verticalCenter; x: 12 }
                    MouseArea { id: ma; anchors.fill: parent; hoverEnabled: true; onClicked: { const f = modelData.f; win.menuFor = null; f(); } }
                }
            }
        }
    }
}
