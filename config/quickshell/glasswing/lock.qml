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
import Quickshell.Services.UPower
import "study.js" as S

ShellRoot {
    id: root
    settings.watchFiles: false            // an update must not reload a locked screen
    property string typed: ""
    property string message: ""
    property bool wrong: false
    property bool caps: false
    property bool finger: false
    readonly property string who: Quickshell.env("USER") || ""

    // lock.sh reads this to know the screen is covered, and how we ended.
    FileView { id: state; path: Quickshell.env("XDG_RUNTIME_DIR") + "/glasswing-lock-" + Quickshell.env("WAYLAND_DISPLAY") + ".state"; blockWrites: true; atomicWrites: true; printErrors: false }

    function unlock() {
        state.setText("unlocked\n");
        session.locked = false;
        Qt.quit();
    }
    function submit() {
        if (!typed || password.active) return;
        message = "Checking…"; wrong = false;
        password.start();
    }
    PamContext {
        id: password
        config: "hyprlock"
        onPamMessage: if (responseRequired) { respond(root.typed); root.typed = ""; }
        onCompleted: r => {
            root.typed = "";
            if (r === PamResult.Success) return root.unlock();
            root.wrong = true; root.message = "That password didn't work";
        }
        onError: { root.typed = ""; root.wrong = true; root.message = "Couldn't check the password. Try again."; }
    }
    PamContext {
        id: reader
        configDirectory: "pam"
        config: "fingerprint"
        property int misses: 0
        onCompleted: r => {
            if (r === PamResult.Success) return root.unlock();
            if ((r === PamResult.Failed || r === PamResult.MaxTries) && root.finger) { misses++; if (!password.active) root.message = "Fingerprint not recognised"; }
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
    Process {
        id: capsLed
        running: true
        command: ["sh", "-c", "cat /sys/class/leds/*capslock/brightness 2>/dev/null"]
        stdout: StdioCollector { onStreamFinished: root.caps = /[1-9]/.test(text) }
    }
    Timer { id: capsSoon; interval: 80; onTriggered: capsLed.running = true }

    SystemClock { id: clock; precision: SystemClock.Minutes }
    property var study: null
    FileView { path: Theme.dataDir + "/study.json"; printErrors: false; onLoaded: { try { root.study = S.clean(JSON.parse(text())); } catch (e) {} } }
    readonly property string day: S.iso(clock.date)
    readonly property var next: study ? S.sessions(study, day, day).find(s => !S.isDone(study, day, s.id) && !S.isSkipped(study, day, s.id)) || null : null

    WlSessionLock {
        id: session
        locked: true
        onSecureChanged: if (secure) state.setText("locked\n")

        WlSessionLockSurface {
            id: surf
            color: "#101218"
            readonly property size scr: Qt.size(width, height)
            Image {
                id: pic
                anchors.fill: parent
                source: Theme.wallpaper ? "file://" + encodeURI(Theme.wallpaper).replace(/#/g, "%23").replace(/\?/g, "%3F") : ""
                sourceSize.width: 1920
                fillMode: Image.PreserveAspectCrop
                asynchronous: true
                opacity: status === Image.Ready ? 1 : 0
                scale: opacity < 1 ? 1.04 : 1
                Behavior on opacity { NumberAnimation { duration: 350 } }
                Behavior on scale { NumberAnimation { duration: 700; easing.type: Easing.OutCubic } }
            }
            Rectangle {                       // shade under the text
                anchors.fill: parent
                gradient: Gradient {
                    orientation: Gradient.Horizontal
                    GradientStop { position: 0; color: Qt.rgba(0, 0, 0, 0.5) }
                    GradientStop { position: 0.55; color: Qt.rgba(0, 0, 0, 0.08) }
                    GradientStop { position: 1; color: Qt.rgba(0, 0, 0, 0) }
                }
            }
            MouseArea { anchors.fill: parent; onClicked: input.forceActiveFocus() }

            Column {
                x: Math.round(surf.width * 0.06); anchors.bottom: box.top; anchors.bottomMargin: 26
                Label { text: Qt.formatDateTime(clock.date, "dddd d MMMM"); font.pixelSize: 28; font.weight: Font.DemiBold; x: 8 }
                Label { text: Qt.formatDateTime(clock.date, "HH:mm"); font.family: Theme.display; font.pixelSize: 190; font.weight: Font.Bold; font.letterSpacing: -7; lineHeight: 0.92 }
            }

            // ---- sign-in card
            Glass {
                id: box
                x: Math.round(surf.width * 0.06); y: Math.round(surf.height * 0.90) - height
                width: 470; height: 126; radius: 40
                gx: x; gy: y; screenSize: surf.scr; strength: 0.34; wash: Qt.alpha(root.wrong ? Theme.red : Theme.accent, 0.28)
                transform: Translate { id: nudge }
                SequentialAnimation {
                    id: shake
                    loops: 3
                    NumberAnimation { target: nudge; property: "x"; to: 9; duration: 45 }
                    NumberAnimation { target: nudge; property: "x"; to: -9; duration: 80 }
                    NumberAnimation { target: nudge; property: "x"; to: 0; duration: 45 }
                }
                Connections { target: root; function onWrongChanged() { if (root.wrong) shake.start(); } }

                Rectangle {
                    id: face
                    x: 22; anchors.verticalCenter: parent.verticalCenter; width: 82; height: 82; radius: 28
                    gradient: Gradient { GradientStop { position: 0; color: Qt.lighter(Theme.accent, 1.12) } GradientStop { position: 1; color: Qt.darker(Theme.accent, 1.25) } }
                    Label { anchors.centerIn: parent; text: root.who.charAt(0).toUpperCase(); font.family: Theme.display; font.pixelSize: 42; font.weight: Font.Bold; color: "#14161c" }
                }
                Label { x: 122; y: 20; text: root.who; font.pixelSize: 17; font.weight: Font.Bold }
                Label { anchors { right: parent.right; rightMargin: 26 } y: 22; text: root.caps ? "Caps Lock is on" : ""; font.pixelSize: 13; font.weight: Font.DemiBold; color: Theme.orange }
                Rectangle {
                    x: 122; y: 46; width: parent.width - 144; height: 38; radius: 19
                    color: Qt.rgba(0, 0, 0, 0.30); border.width: 1; border.color: root.wrong ? Theme.red : input.activeFocus ? Qt.rgba(1, 1, 1, 0.5) : Theme.faint
                    TextInput {
                        id: input
                        anchors { fill: parent; leftMargin: 16; rightMargin: 42 }
                        focus: true
                        verticalAlignment: TextInput.AlignVCenter; clip: true
                        echoMode: TextInput.Password; passwordCharacter: "●"; passwordMaskDelay: 0
                        inputMethodHints: Qt.ImhSensitiveData | Qt.ImhNoPredictiveText
                        color: Theme.fg; font.family: Theme.font; font.pixelSize: 14; font.letterSpacing: 2
                        enabled: !password.active
                        onEnabledChanged: if (enabled) forceActiveFocus()
                        text: root.typed
                        onTextEdited: { root.typed = text; root.wrong = false; root.message = ""; }
                        Keys.onReturnPressed: root.submit()
                        Keys.onEnterPressed: root.submit()
                        Keys.onEscapePressed: { root.typed = ""; root.wrong = false; root.message = ""; }
                        Keys.onPressed: e => { if (e.key === Qt.Key_CapsLock) capsSoon.restart(); }
                        Component.onCompleted: forceActiveFocus()
                        // onTextEdited breaks nothing: both monitors stay in step through root.typed
                        Connections { target: root; function onTypedChanged() { if (input.text !== root.typed) input.text = root.typed; } }
                    }
                    Label { x: 16; anchors.verticalCenter: parent.verticalCenter; visible: !input.text; text: "Password"; color: Theme.dim; font.pixelSize: 14 }
                    Btn { anchors { right: parent.right; rightMargin: 4; verticalCenter: parent.verticalCenter } size: 30; icon: "\uf061"; on: root.typed !== ""; enabled: root.typed !== "" && !password.active; onClicked: root.submit() }
                }
                Label { x: 124; y: 93; width: parent.width - 146; font.pixelSize: 13; font.weight: Font.Medium; color: Theme.dim
                        text: root.message || (root.finger ? "Type your password or touch the fingerprint reader" : "Type your password, then press Enter") }
            }

            // ---- what is waiting for you
            Glass {
                visible: root.next !== null
                x: surf.width - width - Math.round(surf.width * 0.04); y: box.y + box.height - height
                width: info.implicitWidth + 44; height: 62; radius: 31
                gx: x; gy: y; screenSize: surf.scr; wash: root.next ? Qt.alpha(Theme.subject(root.next.track), 0.4) : "transparent"
                Label { id: info; anchors.centerIn: parent; font.pixelSize: 16; font.weight: Font.DemiBold; text: root.next ? "Today: " + root.study.tracks[root.next.track].name + "  ·  " + root.next.minutes + " min" : "" }
            }
            Label {
                anchors { right: parent.right; rightMargin: 30 } y: 22; font.pixelSize: 16; font.weight: Font.DemiBold
                visible: UPower.displayDevice.ready && UPower.displayDevice.isLaptopBattery
                text: Math.round(UPower.displayDevice.percentage * 100) + "%" + (UPower.onBattery ? "" : "  charging")
            }
        }
    }
}
