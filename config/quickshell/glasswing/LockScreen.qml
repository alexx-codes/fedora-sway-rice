// What the lock screen looks like. Adapted from MacLock's LockScreen.qml (see
// macshell/README.md): glass clock, music card, avatar and password pill.
// Left out on purpose: anything that goes online (lyrics, album videos, remote
// cover art) and notifications, which would be readable while locked.
// No authentication in here; that is lock.qml.
import QtQuick
import QtQuick.Effects
import Quickshell
import Quickshell.Services.Mpris
import Quickshell.Services.UPower
import "macshell"

Item {
    id: ls
    required property var st
    readonly property real u: Math.max(0.6, height / 1200)
    readonly property size scr: Qt.size(width, height)
    property bool shown: false
    Timer { interval: 450; running: true; onTriggered: ls.shown = true }
    SystemClock { id: clock; precision: SystemClock.Minutes }

    opacity: shown && !st.leaving ? 1 : 0
    Behavior on opacity { NumberAnimation { duration: ls.st.leaving ? 220 : 650; easing.type: Easing.OutQuint } }

    // ---- backdrop: softens while you are signing in
    Item {
        id: scene
        anchors.fill: parent
        Rectangle { anchors.fill: parent; color: "#0b0b10" }
        Image {
            id: wall
            anchors.fill: parent
            source: Theme.wallpaper ? "file://" + encodeURI(Theme.wallpaper).replace(/#/g, "%23").replace(/\?/g, "%3F") : ""
            sourceSize.width: 1920
            fillMode: Image.PreserveAspectCrop
            asynchronous: true
            onStatusChanged: if (status === Image.Ready || status === Image.Error) ls.shown = true
        }
        MultiEffect {
            source: wall; anchors.fill: wall
            blurEnabled: true; blurMax: 48; blur: ls.st.engaged ? 0.55 : 0
            opacity: ls.st.engaged ? 1 : 0; visible: opacity > 0.002
            Behavior on blur { NumberAnimation { duration: 650; easing.type: Easing.OutQuint } }
            Behavior on opacity { NumberAnimation { duration: 650; easing.type: Easing.OutQuint } }
        }
        Rectangle {
            anchors.fill: parent
            gradient: Gradient {
                GradientStop { position: 0.0; color: Qt.rgba(0, 0, 0, 0.30) }
                GradientStop { position: 0.35; color: Qt.rgba(0, 0, 0, 0.0) }
                GradientStop { position: 0.68; color: Qt.rgba(0, 0, 0, 0.0) }
                GradientStop { position: 1.0; color: Qt.rgba(0, 0, 0, 0.45) }
            }
        }
    }
    ShaderEffectSource { id: sceneTex; sourceItem: scene; visible: false; mipmap: true; textureSize: Qt.size(Math.max(1, Math.round(ls.width / 2)), Math.max(1, Math.round(ls.height / 2))) }

    // ---- date and glass clock
    MorphText {
        id: date
        anchors.horizontalCenter: parent.horizontalCenter
        y: Math.round(0.075 * ls.height)
        horizontalAlignment: Text.AlignHCenter
        text: Qt.formatDateTime(clock.date, "dddd, d MMMM")
        color: Qt.rgba(1, 1, 1, 0.94)
        font.family: Theme.font; font.pixelSize: 26 * ls.u; font.weight: Font.DemiBold
        layer.enabled: true
        layer.effect: MultiEffect { shadowEnabled: true; shadowBlur: 0.6; shadowOpacity: 0.5; shadowVerticalOffset: 1 }
    }
    Item {
        id: time
        readonly property real pad: 60 * ls.u
        x: Math.round((ls.width - width) / 2); y: date.y + date.height - 8 * ls.u
        width: digits.implicitWidth; height: digits.implicitHeight
        MorphText {
            id: digits
            anchors.centerIn: parent
            horizontalAlignment: Text.AlignHCenter
            duration: 560; useBlur: false; animateWidth: false; stretch: false; scaleIn: 1.03; scaleOut: 0.97
            text: Qt.formatDateTime(clock.date, "HH:mm")
            font.family: Theme.display; font.pixelSize: 184 * ls.u; font.weight: Font.Bold; font.letterSpacing: -3 * ls.u
            visible: false
        }
        ShaderEffectSource {
            id: raw
            sourceItem: digits; hideSource: true; visible: false; smooth: true
            sourceRect: Qt.rect(-time.pad, -time.pad, digits.width + 2 * time.pad, digits.height + 2 * time.pad)
        }
        MultiEffect { id: maskFx; width: raw.sourceRect.width; height: raw.sourceRect.height; source: raw; blurEnabled: true; blurMax: 48; blur: digits.morphBlur; autoPaddingEnabled: false; visible: false }
        ShaderEffectSource { id: maskTex; sourceItem: maskFx; visible: false; smooth: true }
        MultiEffect { id: heightFx; width: maskFx.width; height: maskFx.height; source: maskTex; blurEnabled: true; blurMax: 16; blur: 0.45; autoPaddingEnabled: false; visible: false }
        ShaderEffectSource { id: heightTex; sourceItem: heightFx; visible: false; smooth: true }
        MultiEffect {              // shadow, so the digits lift off a light wallpaper
            x: glass.x; y: glass.y + 6 * ls.u; width: glass.width; height: glass.height
            source: maskTex; blurEnabled: true; blurMax: 48; blur: 1; colorization: 1; colorizationColor: "black"; brightness: -1; opacity: 0.45
        }
        ShaderEffect {
            id: glass
            x: digits.x - time.pad; y: digits.y - time.pad; width: maskFx.width; height: maskFx.height
            fragmentShader: "macshell/glasstext.frag.qsb"
            property var src: sceneTex
            property var mask: maskTex
            property var hmap: heightTex
            property vector2d itemSize: Qt.vector2d(width, height)
            property vector2d srcSize: Qt.vector2d(ls.width, ls.height)
            property vector2d srcOffset: Qt.vector2d(time.x + x, time.y + y)
            property real mode: 1
            property real intensity: 1
            property real refract: 7 * ls.u
            property real bevel: 4.5
            property color tint: "white"
            property vector2d lightDir: Qt.vector2d(-0.6, -0.8)
        }
        Text { visible: glass.status === ShaderEffect.Error; anchors.fill: digits; text: digits.text; font: digits.font; color: "white" }
    }

    Label {
        anchors { right: parent.right; rightMargin: 24 } y: 14; font.pixelSize: 15; font.weight: Font.DemiBold
        visible: UPower.displayDevice.ready && UPower.displayDevice.isLaptopBattery
        text: Math.round(UPower.displayDevice.percentage * 100) + "%" + (UPower.onBattery ? "" : "  charging")
    }

    // ---- music
    Glass {
        id: media
        readonly property var pl: Mpris.players.values.find(p => p.isPlaying) || Mpris.players.values.find(p => p.trackTitle) || null
        readonly property real len: pl && pl.lengthSupported ? pl.length : 0
        property real pos: 0
        function mmss(s) { s = Math.max(0, Math.floor(s)); return Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0"); }
        visible: pl !== null && (pl.trackTitle || "") !== ""
        width: 372 * ls.u; height: 152 * ls.u; radius: 28 * ls.u
        x: Math.round((ls.width - width) / 2); y: Math.round(login.y - height - 26 * ls.u)
        gx: x; gy: y; screenSize: ls.scr; strength: 0.32; blur: 14
        Timer { interval: 1000; repeat: true; triggeredOnStart: true; running: media.visible; onTriggered: if (media.pl && media.pl.positionSupported) { media.pl.positionChanged(); media.pos = media.pl.position; } }
        Rectangle {
            id: art
            x: 16 * ls.u; y: 16 * ls.u; width: 58 * ls.u; height: width; radius: 11 * ls.u; color: Qt.rgba(1, 1, 1, 0.14)
            Text { anchors.centerIn: parent; text: "\uf001"; font.family: Theme.icons; font.pixelSize: 22 * ls.u; color: Theme.dim }
            Rounded { anchors.fill: parent; radius: parent.radius; source: media.pl && String(media.pl.trackArtUrl).startsWith("file://") ? media.pl.trackArtUrl : "" }
        }
        Column {
            anchors { left: art.right; leftMargin: 13 * ls.u; right: parent.right; rightMargin: 18 * ls.u; verticalCenter: art.verticalCenter }
            spacing: 2 * ls.u
            Label { width: parent.width; text: media.pl ? media.pl.trackTitle : ""; font.pixelSize: 15 * ls.u; font.weight: Font.DemiBold }
            Label { width: parent.width; text: media.pl ? media.pl.trackArtist || media.pl.identity : ""; font.pixelSize: 13 * ls.u; color: Theme.dim }
        }
        Item {
            x: 18 * ls.u; y: 84 * ls.u; width: parent.width - 36 * ls.u; height: 16 * ls.u
            Label { id: tl; anchors.verticalCenter: parent.verticalCenter; text: media.mmss(media.pos); font.pixelSize: 11 * ls.u; color: Theme.dim }
            Label { id: tr; anchors { right: parent.right; verticalCenter: parent.verticalCenter } text: media.len > 0 ? "-" + media.mmss(media.len - media.pos) : "--:--"; font.pixelSize: 11 * ls.u; color: Theme.dim }
            Rectangle {
                anchors { left: tl.right; right: tr.left; margins: 10 * ls.u; verticalCenter: parent.verticalCenter } height: 5 * ls.u; radius: height / 2; color: Qt.rgba(1, 1, 1, 0.22)
                Rectangle { height: parent.height; radius: height / 2; color: Qt.rgba(1, 1, 1, 0.88); width: media.len > 0 ? Math.max(height, parent.width * Math.min(1, media.pos / media.len)) : 0 }
            }
        }
        Row {
            anchors.horizontalCenter: parent.horizontalCenter; y: 106 * ls.u; spacing: 22 * ls.u
            Btn { size: 34 * ls.u; icon: "\uf048"; color: "transparent"; enabled: media.pl !== null && media.pl.canGoPrevious; onClicked: media.pl.previous() }
            Btn { size: 34 * ls.u; icon: media.pl && media.pl.isPlaying ? "\uf04c" : "\uf04b"; color: "transparent"; enabled: media.pl !== null && media.pl.canTogglePlaying; onClicked: media.pl.togglePlaying() }
            Btn { size: 34 * ls.u; icon: "\uf051"; color: "transparent"; enabled: media.pl !== null && media.pl.canGoNext; onClicked: media.pl.next() }
        }
    }

    // ---- you
    Item {
        id: login
        width: 420 * ls.u; height: 170 * ls.u
        x: Math.round((ls.width - width) / 2); y: Math.round(ls.height - height - 70 * ls.u)
        Rectangle {
            id: face
            anchors.horizontalCenter: parent.horizontalCenter
            width: 70 * ls.u; height: width; radius: width / 2; color: Qt.rgba(1, 1, 1, 0.18); border.width: 1; border.color: Qt.rgba(1, 1, 1, 0.24)
            scale: ls.st.engaged ? 1 : 0.94
            Behavior on scale { NumberAnimation { duration: 650; easing.type: Easing.OutQuint } }
            Label { anchors.centerIn: parent; visible: !pic.ready; text: ls.st.who.charAt(0).toUpperCase(); font.pixelSize: 30 * ls.u; font.weight: Font.DemiBold }
            Rounded { id: pic; anchors.fill: parent; radius: width / 2; source: "file://" + Quickshell.env("HOME") + "/.face" }
        }
        Label { id: name; anchors.horizontalCenter: parent.horizontalCenter; y: 79 * ls.u; text: ls.st.who; font.pixelSize: 15 * ls.u; font.weight: Font.DemiBold }

        Glass {
            id: pill
            width: Math.round((ls.st.typed || ls.st.engaged ? 250 : 220) * ls.u); height: Math.round(38 * ls.u); radius: height / 2
            Behavior on width { NumberAnimation { duration: 450; easing.type: Easing.OutQuint } }
            x: (login.width - width) / 2; y: Math.round(106 * ls.u)
            gx: login.x + x; gy: login.y + y; screenSize: ls.scr; strength: 0.34; blur: 12; liquid: 0.7
            transform: Translate { id: nudge }
            SequentialAnimation {
                id: shake
                NumberAnimation { target: nudge; property: "x"; to: -16 * ls.u; duration: 55; easing.type: Easing.OutQuint }
                NumberAnimation { target: nudge; property: "x"; to: 14 * ls.u; duration: 80; easing.type: Easing.InOutQuad }
                NumberAnimation { target: nudge; property: "x"; to: -10 * ls.u; duration: 75; easing.type: Easing.InOutQuad }
                NumberAnimation { target: nudge; property: "x"; to: 7 * ls.u; duration: 70; easing.type: Easing.InOutQuad }
                NumberAnimation { target: nudge; property: "x"; to: 0; duration: 90; easing.type: Easing.OutQuint }
            }
            Connections { target: ls.st; function onFailsChanged() { shake.restart(); } }

            // Collects the keys (so dead keys and other layouts work); the dots below are what you see.
            // Every monitor has one, kept in step through st.typed.
            TextInput {
                id: input
                anchors.fill: parent; opacity: 0; focus: true
                echoMode: TextInput.Password; passwordMaskDelay: 0
                inputMethodHints: Qt.ImhSensitiveData | Qt.ImhNoPredictiveText
                readOnly: ls.st.busy || ls.st.leaving
                onTextEdited: { ls.st.typed = text; ls.st.message = ""; }
                onAccepted: ls.st.submit()
                Keys.onEscapePressed: { ls.st.typed = ""; ls.st.message = ""; }
                Keys.onPressed: e => { ls.st.poke(); if (e.key === Qt.Key_CapsLock) ls.st.checkCaps(); e.accepted = false; }
                Component.onCompleted: forceActiveFocus()
                Connections { target: ls.st; function onTypedChanged() { if (input.text !== ls.st.typed) input.text = ls.st.typed; } }
            }
            Label { x: 16 * ls.u; anchors.verticalCenter: parent.verticalCenter; visible: !ls.st.typed; text: "Enter Password"; color: Theme.dim; font.pixelSize: 14 * ls.u }
            Item {
                anchors { left: parent.left; leftMargin: 16 * ls.u; right: go.left; rightMargin: 8 * ls.u; verticalCenter: parent.verticalCenter }
                height: 12 * ls.u; clip: true
                Row {
                    x: Math.min(0, parent.width - width); anchors.verticalCenter: parent.verticalCenter; spacing: 5 * ls.u
                    Repeater { model: ls.st.typed.length; Rectangle { width: 7 * ls.u; height: width; radius: width / 2; color: "white" } }
                }
            }
            Btn {
                id: go
                anchors { right: parent.right; rightMargin: 5 * ls.u; verticalCenter: parent.verticalCenter } size: 28 * ls.u
                visible: ls.st.typed !== "" || ls.st.busy; enabled: !ls.st.busy; icon: "\uf061"; onClicked: ls.st.submit()
            }
        }
        Label {
            anchors.horizontalCenter: parent.horizontalCenter; y: 154 * ls.u; font.pixelSize: 13 * ls.u; font.weight: Font.Medium
            color: ls.st.message ? "#ffc7c2" : ls.st.caps ? Theme.orange : Qt.rgba(1, 1, 1, 0.78)
            text: ls.st.message || (ls.st.busy ? "Checking…" : ls.st.caps ? "Caps Lock is on" : ls.st.finger ? "Enter your password or touch the reader" : "Enter your password to unlock")
        }
    }

    MouseArea {
        anchors.fill: parent; z: -1; hoverEnabled: true
        property point last: Qt.point(-1, -1)
        onPositionChanged: e => { if (last.x >= 0 && Math.abs(e.x - last.x) + Math.abs(e.y - last.y) > 2) ls.st.poke(); last = Qt.point(e.x, e.y); }
        onClicked: { input.forceActiveFocus(); ls.st.poke(); }
    }
}
