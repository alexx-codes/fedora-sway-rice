// Glasswing login screen for SDDM. Same design as ../../quickshell/glasswing/
// LockScreen.qml (adapted from MacLock, see macshell/README.md), plus what only
// a login screen needs: session, user and power. SDDM does the authentication.
import QtQuick
import QtQuick.Effects
import "macshell"

Item {
    id: ls
    width: 1920; height: 1200
    readonly property real u: Math.max(0.6, height / 1200)
    readonly property size scr: Qt.size(width, height)
    property int user: Math.max(0, userModel.lastIndex)
    property int session: Math.max(0, sessionModel.lastIndex)
    readonly property string who: userModel.data(userModel.index(user, 0), 257) || userModel.lastUser || ""
    readonly property string sessionName: sessionModel.data(sessionModel.index(session, 0), 260) || ""
    property string message: ""
    property bool busy: false
    property bool engaged: false
    property date now: new Date()

    Component.onCompleted: { if (config.accent) Theme.accent = config.accent; if (config.bg) Theme.bg = config.bg; input.forceActiveFocus(); }
    Timer { interval: 1000; running: true; repeat: true; onTriggered: { const d = new Date(); if (d.getMinutes() !== ls.now.getMinutes()) ls.now = d; } }
    Timer { id: idle; interval: 9000; onTriggered: if (!input.text && !ls.busy) ls.engaged = false }
    Timer { id: forget; interval: 4000; onTriggered: ls.message = "" }
    Timer { id: noAnswer; interval: 20000; onTriggered: ls.failed("No answer from the login service. Try again.") }
    function poke() { engaged = true; idle.restart(); }
    function failed(text) { noAnswer.stop(); busy = false; input.text = ""; message = text; forget.restart(); shake.restart(); input.forceActiveFocus(); }
    function submit() {
        if (busy || !who || !input.text) return;
        busy = true; message = ""; noAnswer.restart();
        sddm.login(who, input.text, session);
    }
    Connections {
        target: sddm
        function onLoginFailed() { ls.failed("Incorrect password"); }
        function onLoginSucceeded() { noAnswer.stop(); fade.start(); }
        function onInformationMessage(text) { ls.message = text; forget.restart(); }
    }

    // ---- backdrop: softens while you are signing in
    Item {
        id: scene
        anchors.fill: parent
        Rectangle { anchors.fill: parent; color: "#0b0b10" }
        Image {
            id: wall
            anchors.fill: parent
            source: "user/wallpaper.jpg"
            sourceSize.width: 1920
            fillMode: Image.PreserveAspectCrop
            asynchronous: true
        }
        MultiEffect {
            source: wall; anchors.fill: wall
            blurEnabled: true; blurMax: 48; blur: ls.engaged ? 0.55 : 0
            opacity: ls.engaged ? 1 : 0; visible: opacity > 0.002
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

    MouseArea {
        anchors.fill: parent; hoverEnabled: true
        property point last: Qt.point(-1, -1)
        onPositionChanged: e => { if (last.x >= 0 && Math.abs(e.x - last.x) + Math.abs(e.y - last.y) > 2) ls.poke(); last = Qt.point(e.x, e.y); }
        onClicked: { input.forceActiveFocus(); ls.poke(); }
    }

    // ---- date and glass clock
    MorphText {
        id: date
        anchors.horizontalCenter: parent.horizontalCenter
        y: Math.round(0.075 * ls.height)
        horizontalAlignment: Text.AlignHCenter
        text: Qt.formatDateTime(ls.now, "dddd, d MMMM")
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
            text: Qt.formatDateTime(ls.now, "HH:mm")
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

    // ---- you
    Item {
        id: login
        width: 420 * ls.u; height: 170 * ls.u
        x: Math.round((ls.width - width) / 2); y: Math.round(ls.height - height - 70 * ls.u)
        Rectangle {
            id: face
            anchors.horizontalCenter: parent.horizontalCenter
            width: 70 * ls.u; height: width; radius: width / 2; color: Qt.rgba(1, 1, 1, 0.18); border.width: 1; border.color: Qt.rgba(1, 1, 1, 0.24)
            scale: ls.engaged ? 1 : 0.94
            Behavior on scale { NumberAnimation { duration: 650; easing.type: Easing.OutQuint } }
            Label { anchors.centerIn: parent; visible: !pic.visible; text: ls.who.charAt(0).toUpperCase(); font.pixelSize: 30 * ls.u; font.weight: Font.DemiBold }
            Rounded { id: pic; anchors.fill: parent; radius: width / 2; visible: ready && ls.who === config.owner; source: config.face === "yes" ? "user/face.png" : "" }
        }
        Label {
            anchors.horizontalCenter: parent.horizontalCenter; y: 79 * ls.u; font.pixelSize: 15 * ls.u; font.weight: Font.DemiBold
            text: ls.who + (userModel.count > 1 ? "  \u203a" : "")
            TapHandler { enabled: userModel.count > 1 && !ls.busy; onTapped: { ls.user = (ls.user + 1) % userModel.count; input.text = ""; input.forceActiveFocus(); } }
        }

        Glass {
            id: pill
            width: Math.round((input.text || ls.engaged ? 250 : 220) * ls.u); height: Math.round(38 * ls.u); radius: height / 2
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

            TextInput {                  // collects the keys; the dots below are what you see
                id: input
                anchors.fill: parent; opacity: 0; focus: true
                echoMode: TextInput.Password; passwordMaskDelay: 0
                inputMethodHints: Qt.ImhSensitiveData | Qt.ImhNoPredictiveText
                readOnly: ls.busy
                onTextEdited: ls.message = ""
                onAccepted: ls.submit()
                Keys.onEscapePressed: { if (!ls.busy) text = ""; ls.message = ""; }
                Keys.onPressed: e => { ls.poke(); e.accepted = false; }
            }
            Label { x: 16 * ls.u; anchors.verticalCenter: parent.verticalCenter; visible: !input.text; text: "Enter Password"; color: Theme.dim; font.pixelSize: 14 * ls.u }
            Item {
                anchors { left: parent.left; leftMargin: 16 * ls.u; right: go.left; rightMargin: 8 * ls.u; verticalCenter: parent.verticalCenter }
                height: 12 * ls.u; clip: true
                Row {
                    x: Math.min(0, parent.width - width); anchors.verticalCenter: parent.verticalCenter; spacing: 5 * ls.u
                    Repeater { model: input.text.length; Rectangle { width: 7 * ls.u; height: width; radius: width / 2; color: "white" } }
                }
            }
            Btn {
                id: go
                anchors { right: parent.right; rightMargin: 5 * ls.u; verticalCenter: parent.verticalCenter } size: 28 * ls.u
                visible: input.text !== "" || ls.busy; enabled: !ls.busy; icon: "\uf061"; onClicked: ls.submit()
            }
        }
        Label {
            anchors.horizontalCenter: parent.horizontalCenter; y: 154 * ls.u; font.pixelSize: 13 * ls.u; font.weight: Font.Medium
            readonly property bool caps: typeof keyboard !== "undefined" && keyboard !== null && keyboard.capsLock === true
            color: ls.message ? "#ffc7c2" : caps ? Theme.orange : Qt.rgba(1, 1, 1, 0.78)
            text: ls.message || (ls.busy ? "Signing in…" : caps ? "Caps Lock is on" : "Enter your password to log in")
        }
    }

    // ---- session (left) and power (right)
    Btn {
        x: 28 * ls.u; y: ls.height - height - 28 * ls.u; size: 36 * ls.u
        visible: ls.sessionName !== ""; enabled: !ls.busy
        text: ls.sessionName + (sessionModel.rowCount() > 1 ? "  \u203a" : "")
        onClicked: { ls.session = (ls.session + 1) % Math.max(1, sessionModel.rowCount()); input.forceActiveFocus(); }
    }
    Row {
        x: ls.width - width - 28 * ls.u; y: ls.height - height - 28 * ls.u; spacing: 10 * ls.u
        Btn { size: 36 * ls.u; visible: sddm.canSuspend; text: "Sleep"; onClicked: { input.forceActiveFocus(); sddm.suspend(); } }
        Btn { size: 36 * ls.u; visible: sddm.canReboot; text: "Restart"; onClicked: sddm.reboot() }
        Btn { size: 36 * ls.u; visible: sddm.canPowerOff; text: "Shut Down"; onClicked: sddm.powerOff() }
    }

    Rectangle { anchors.fill: parent; color: "black"; opacity: 0; NumberAnimation on opacity { id: fade; running: false; to: 1; duration: 300 } }
}
