//@ pragma IconTheme Papirus-Dark
// Glasswing lock screen. Start it with scripts/lock.sh, never directly: that
// script falls back to hyprlock if this one fails to lock or dies.
//
// The compositor keeps the session locked if this process crashes, so no error
// path in here may ever set `locked` to false. Only a PAM success does.
import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import Quickshell.Services.Pam

ShellRoot {
    id: root
    settings.watchFiles: false            // an update must not reload a locked screen
    property string typed: ""
    property string message: ""
    property int fails: 0
    property bool caps: false
    property bool finger: false
    property bool engaged: false          // somebody is typing or moving the pointer
    property bool leaving: false
    readonly property bool busy: password.active
    readonly property string who: Quickshell.env("USER") || ""

    // lock.sh reads this to know the screen is covered, and how we ended.
    FileView { id: state; path: Quickshell.env("XDG_RUNTIME_DIR") + "/glasswing-lock-" + Quickshell.env("WAYLAND_DISPLAY") + ".state"; blockWrites: true; atomicWrites: true; printErrors: false }

    function poke() { engaged = true; idle.restart(); }
    function unlock() { if (!leaving) { leaving = true; release.start(); } }
    function fail(text) { typed = ""; message = text; fails++; forget.restart(); }
    function submit() {
        if (!typed || busy || leaving) return;
        message = "";
        if (!password.start()) fail("Couldn't check the password. Try again.");
    }
    Timer { id: idle; interval: 9000; onTriggered: if (!root.typed && !root.busy) root.engaged = false }
    Timer { id: forget; interval: 3500; onTriggered: root.message = "" }
    Timer { id: release; interval: 240; onTriggered: { state.setText("unlocked\n"); session.locked = false; Qt.quit(); } }

    PamContext {
        id: password
        config: "hyprlock"
        onPamMessage: if (responseRequired) respond(root.typed)
        onCompleted: r => { if (r === PamResult.Success) { root.typed = ""; root.unlock(); } else root.fail("Incorrect password"); }
        onError: root.fail("Couldn't check the password. Try again.")
    }
    PamContext {
        id: reader
        configDirectory: "pam"
        config: "fingerprint"
        property int misses: 0
        onCompleted: r => {
            if (r === PamResult.Success) return root.unlock();
            if (r === PamResult.Failed || r === PamResult.MaxTries) { misses++; if (!root.busy) { root.message = "Fingerprint not recognised"; forget.restart(); } }
            if (misses < 5) retry.start(); else root.finger = false;
        }
        onError: retry.start()
    }
    Timer { id: retry; interval: 1500; onTriggered: if (session.locked && root.finger) reader.start() }
    Process {
        running: true
        command: ["fprintd-list", root.who]
        stdout: StdioCollector { onStreamFinished: if (/#\d+:/.test(text)) { root.finger = true; reader.start(); } }
    }
    function checkCaps() { capsSoon.restart(); }
    Timer { id: capsSoon; interval: 80; running: true; onTriggered: capsLed.running = true }
    Process {
        id: capsLed
        command: ["sh", "-c", "cat /sys/class/leds/*capslock/brightness 2>/dev/null"]
        stdout: StdioCollector { onStreamFinished: root.caps = /[1-9]/.test(text) }
    }

    WlSessionLock {
        id: session
        locked: true
        onSecureChanged: if (secure) state.setText("locked\n")
        WlSessionLockSurface {
            color: "#0b0b10"
            LockScreen { anchors.fill: parent; st: root }
        }
    }
}
