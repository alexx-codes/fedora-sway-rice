//@ pragma IconTheme Papirus-Dark
// Glasswing desktop: dock, widgets and quick controls for Sway.
//   qs -c glasswing ipc call controls toggle
// The study planner is a separate process (study.qml), so neither can take
// the other down. Waybar still owns the bar, swaync the notifications.
import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Wayland

ShellRoot {
    id: root
    property var empty: ({})      // output name -> is its visible workspace empty?
    Process {
        id: ask
        running: true
        command: ["swaymsg", "-r", "-t", "get_workspaces"]
        stdout: StdioCollector {
            onStreamFinished: {
                try {
                    const e = {};
                    for (const w of JSON.parse(text)) if (w.visible) e[w.output] = !(w.focus && w.focus.length);
                    root.empty = e;
                } catch (err) { console.warn("workspaces:", err); }
            }
        }
    }
    Timer { id: soon; interval: 60; onTriggered: { if (ask.running) restart(); else ask.running = true; } }
    // Quickshell 0.2.1's own i3 event socket drops right after connecting, so
    // sway's client does the listening. If it exits, it is started again.
    Process {
        id: events
        running: true
        command: ["swaymsg", "-r", "-m", "-t", "subscribe", '["window","workspace","output"]']
        stdout: SplitParser { onRead: soon.restart() }
        onExited: again.start()
    }
    Timer { id: again; interval: 3000; onTriggered: { events.running = true; soon.restart(); } }

    Widgets { id: widgets; screen: Quickshell.screens[0] || null; live: !screen || root.empty[screen.name] !== false }
    Variants { id: docks; model: Quickshell.screens; Dock { workspaceEmpty: root.empty[modelData.name] === true } }
    // Follow the wallpaper: bar text colour, and the login screen's copy.
    Connections { target: Theme; function onWallpaperChanged() { greeter.restart(); } function onPalChanged() { greeter.restart(); } }
    Timer { id: greeter; interval: 3000; running: true; onTriggered: { Quickshell.execDetached([Theme.scripts + "bar-contrast.sh"]); Quickshell.execDetached([Theme.scripts + "sync-login-screen.sh"]); } }
    Variants { model: Quickshell.screens; Corners {} }
    Launcher { id: launcher; pins: docks.instances[0] ? docks.instances[0].pinned : [] }
    PowerMenu { id: power }
    Osd { id: osd }
    // The study card belongs to the other process; its file says whether it is shown.
    FileView {
        id: studyPlace
        property var hidden: []
        path: Theme.dataDir + "/study-place.json"
        watchChanges: true; printErrors: false
        onFileChanged: reload()
        onLoaded: { try { hidden = JSON.parse(text()).hidden || []; } catch (e) {} }
    }
    ControlCentre {
        id: controls
        onResetWidgets: widgets.reset()
        hidden: widgets.hidden.concat(studyPlace.hidden)
        onShowWidget: (k, on) => {
            if (k !== "study") return widgets.show(k, on);
            Quickshell.execDetached(["qs", "-p", Quickshell.shellDir + "/study.qml", "ipc", "call", "study", "card", on ? "true" : "false"]);
        }
    }
    // The dock surface is always mapped, so the inhibitor outlives the panel.
    IdleInhibitor { enabled: controls.awake; window: docks.instances[0] || null }
    IpcHandler {
        target: "controls"
        function toggle(): void { controls.shown = !controls.shown; }
        function hide(): void { controls.shown = false; }
    }
    IpcHandler {
        target: "launcher"
        function toggle(): void { launcher.shown = !launcher.shown; }
    }
    IpcHandler {
        target: "powermenu"
        function toggle(): void { power.shown = !power.shown; }
    }
    IpcHandler {
        target: "osd"
        function display(kind: string, value: int): void { osd.display(kind, value); }
    }
}
