pragma Singleton
// Shared look, paths and helpers for both Glasswing processes.
import QtQuick
import Quickshell
import Quickshell.Io

Singleton {
    id: root
    readonly property string home: Quickshell.env("HOME")
    readonly property string rice: home + "/.config/rice"
    readonly property string scripts: rice + "/scripts/"
    readonly property string dataDir: Quickshell.env("GLASSWING_DATA") || home + "/.local/share/glasswing"

    // ---- colours: the rice palette, so the theme switcher keeps working
    property var pal: ({})
    function col(n, f) { return pal[n] || f; }
    readonly property color bg: col("bg", "#14161c")
    readonly property color fg: "#f6f7fb"
    readonly property color dim: Qt.rgba(0.98, 0.98, 1, 0.88)
    readonly property color faint: Qt.rgba(1, 1, 1, 0.14)
    readonly property color hover: Qt.rgba(1, 1, 1, 0.22)
    readonly property color accent: col("accent", "#aec6ff")
    readonly property color green: col("green", "#9ece6a")
    readonly property color orange: col("orange", "#ff9e64")
    readonly property color red: col("red", "#f7768e")
    readonly property color yellow: col("yellow", "#e0af68")
    readonly property color cyan: col("cyan", "#7dcfff")
    // Each study subject keeps one colour everywhere: card, calendar, week.
    function subject(k) { return ({ aws: orange, red: red, blue: cyan, build: green })[k] || accent; }
    // First installed family wins. Apple's fonts are not shipped here; they are
    // only used if you installed them yourself. Inter is the free default.
    readonly property var families: Qt.fontFamilies()
    function pick(names) { return names.find(n => families.includes(n)) || "sans-serif"; }
    readonly property string font: pick(["SF Pro Text", "SF Pro", "Inter"])
    readonly property string display: pick(["SF Pro Display", "SF Pro", "Inter Display", "Inter"])
    readonly property string icons: "JetBrainsMono Nerd Font"

    // ---- widget column (shell.qml and study.qml each draw part of it)
    readonly property int colX: 28
    readonly property int colY: 54
    readonly property int colW: 420
    readonly property int gap: 12
    readonly property int inset: 20              // the one margin inside every widget
    readonly property int tileH: 204
    readonly property int calH: 324
    readonly property int studyH: 180
    readonly property int notesH: 180
    readonly property int studyY: colY + tileH + calH + gap * 2

    FileView {
        path: root.rice + "/theme/quickshell.json"
        watchChanges: true
        printErrors: false
        onFileChanged: reload()
        onLoaded: {
            try { root.pal = JSON.parse(text()).colors || {}; } catch (e) { console.warn("theme:", e); }
            findWall.running = true;
        }
    }

    // ---- wallpaper: follow the `current` symlink the rice already repoints
    property string wallpaper: Quickshell.env("GLASSWING_WALL") || ""
    Process {
        id: findWall
        running: !Quickshell.env("GLASSWING_WALL")
        command: ["readlink", "-f", root.rice + "/wallpapers/current"]
        stdout: StdioCollector { onStreamFinished: if (text.trim() && !Quickshell.env("GLASSWING_WALL")) root.wallpaper = text.trim() }
    }
    Process {
        running: true
        command: ["inotifywait", "-mq", "-e", "create,moved_to", "--format", "%f", root.rice + "/wallpapers"]
        stdout: SplitParser { onRead: name => { if (name === "current") findWall.running = true; } }
    }

    // Start a program in its own scope: a child of this service would be
    // killed whenever the service restarts. argv only, never a shell string.
    function launch(argv) {
        if (argv && argv.length)
            Quickshell.execDetached(["systemd-run", "--user", "--scope", "--quiet", "--collect", "--slice=app.slice", "--"].concat(argv));
    }
}
