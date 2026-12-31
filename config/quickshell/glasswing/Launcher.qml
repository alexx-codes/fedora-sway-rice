// App launcher: type, arrow keys, Enter.
import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import "search.js" as Search

PanelWindow {
    id: win
    property bool shown: false
    visible: shown
    anchors { top: true; bottom: true; left: true; right: true }
    exclusionMode: ExclusionMode.Ignore
    color: "transparent"
    WlrLayershell.layer: WlrLayer.Overlay
    WlrLayershell.namespace: "glasswing-launcher"
    WlrLayershell.keyboardFocus: shown ? WlrKeyboardFocus.Exclusive : WlrKeyboardFocus.None
    onShownChanged: if (shown) { input.text = ""; list.currentIndex = 0; list.positionViewAtBeginning(); input.forceActiveFocus(); }

    property var pins: []                 // dock apps lead the list until you have used it a while
    property var uses: ({})
    FileView {
        id: usesFile
        path: Theme.dataDir + "/launches.json"
        printErrors: false
        onLoaded: { try { const u = JSON.parse(text()); if (u && typeof u === "object") win.uses = u; } catch (e) { console.warn("launches.json:", e); } }
    }
    readonly property var apps: DesktopEntries.applications.values.filter(e => !e.noDisplay)
        .map(e => ({ id: e.id, name: e.name, generic: e.genericName, keywords: (e.keywords || []).join(" "), entry: e }))
    readonly property var found: shown ? Search.rank(apps, input.text, Object.assign({}, ...pins.map((p, i) => ({ [p]: 0.9 - i / 100 })), uses)) : []
    function open(app) {
        if (!app) return;
        shown = false;
        const c = Array.from(app.entry.command);
        Theme.launch(app.entry.runInTerminal ? ["kitty", "-e"].concat(c) : c);
        const u = Object.assign({}, uses); u[app.id] = (u[app.id] || 0) + 1;
        uses = u; usesFile.setText(JSON.stringify(u) + "\n");
    }
    function step(by) { if (found.length) list.currentIndex = (list.currentIndex + by + found.length) % found.length; }

    MouseArea { anchors.fill: parent; onClicked: win.shown = false }

    Glass {
        id: pane
        width: 620; height: 64 + (win.found.length ? list.height + 12 : input.text ? 48 : 0); radius: 32
        x: Math.round((parent.width - width) / 2); y: Math.round(parent.height * 0.2)
        gx: x; gy: y; strength: 0.5; screenSize: Qt.size(win.width, win.height)
        MouseArea { anchors.fill: parent }

        Text { x: 24; height: 64; verticalAlignment: Text.AlignVCenter; text: "\u{f0349}"; color: Theme.dim; font.family: Theme.icons; font.pixelSize: 24 }
        TextInput {
            id: input
            x: 62; width: parent.width - 86; height: 64
            verticalAlignment: TextInput.AlignVCenter
            clip: true; selectByMouse: true; focus: true
            color: Theme.fg; selectionColor: Theme.accent; selectedTextColor: "#101218"
            font.family: Theme.display; font.pixelSize: 23
            onTextChanged: list.currentIndex = 0
            Keys.onPressed: e => {
                const ctrl = e.modifiers & Qt.ControlModifier;
                if (e.key === Qt.Key_Escape) win.shown = false;
                else if (e.key === Qt.Key_Down || e.key === Qt.Key_Tab || (ctrl && e.key === Qt.Key_N)) win.step(1);
                else if (e.key === Qt.Key_Up || e.key === Qt.Key_Backtab || (ctrl && e.key === Qt.Key_P)) win.step(-1);
                else if (e.key === Qt.Key_Return || e.key === Qt.Key_Enter) win.open(win.found[list.currentIndex]);
                else return;
                e.accepted = true;
            }
            Label { anchors.fill: parent; verticalAlignment: Text.AlignVCenter; visible: !input.text; text: "Search apps"; color: Theme.dim; font: input.font }
        }
        Label { x: 62; y: 66; height: 32; verticalAlignment: Text.AlignVCenter; visible: input.text && !win.found.length; text: "No app matches"; color: Theme.dim }
        ListView {
            id: list
            x: 12; y: 64; width: parent.width - 24; height: Math.min(count, 7) * 50
            clip: true; model: win.found; boundsBehavior: Flickable.StopAtBounds
            highlightMoveDuration: 0
            delegate: Rectangle {
                id: row
                required property var modelData
                required property int index
                width: list.width; height: 50; radius: 18
                color: ListView.isCurrentItem ? Theme.hover : "transparent"
                Image { id: pic; x: 12; anchors.verticalCenter: parent.verticalCenter; width: 32; height: 32; sourceSize: Qt.size(64, 64); asynchronous: true
                        source: Quickshell.iconPath(row.modelData.entry.icon, "application-x-executable") }
                Label { x: 58; width: Math.min(implicitWidth, 300); anchors.verticalCenter: parent.verticalCenter; text: row.modelData.name; font.pixelSize: 15; font.weight: Font.Medium }
                Label { anchors { right: parent.right; rightMargin: 16; verticalCenter: parent.verticalCenter } width: Math.min(implicitWidth, 190); text: row.modelData.generic; color: Theme.dim; font.pixelSize: 12 }
                MouseArea { anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                            onPositionChanged: list.currentIndex = row.index; onClicked: win.open(row.modelData) }
            }
        }
    }
}
