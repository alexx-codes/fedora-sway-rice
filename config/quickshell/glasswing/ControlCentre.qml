// Quick controls: a list of switches on the left, levels on the right.
import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import Quickshell.Bluetooth
import Quickshell.Networking
import Quickshell.Services.Pipewire
import Quickshell.Services.UPower

PanelWindow {
    id: win
    property bool shown: false
    property bool awake: false
    signal resetWidgets()
    property var hidden: []              // keys of removed widgets
    signal showWidget(string key, bool on)
    visible: shown
    anchors { top: true; bottom: true; left: true; right: true }
    exclusionMode: ExclusionMode.Ignore
    color: "transparent"
    WlrLayershell.layer: WlrLayer.Overlay
    WlrLayershell.namespace: "glasswing-controls"
    WlrLayershell.keyboardFocus: shown ? WlrKeyboardFocus.Exclusive : WlrKeyboardFocus.None
    onShownChanged: if (shown) { night.running = true; dnd.running = true; light.running = true; }

    readonly property var wifiDev: Networking.devices.values.find(d => d.networks !== undefined) || null
    readonly property var wifiNet: wifiDev ? wifiDev.networks.values.find(n => n.connected) || null : null
    readonly property var bt: Bluetooth.defaultAdapter
    readonly property var btDev: Bluetooth.devices.values.find(d => d.connected) || null
    readonly property var sink: Pipewire.defaultAudioSink
    PwObjectTracker { objects: win.sink ? [win.sink] : [] }

    property bool nightOn: false
    property bool dndOn: false
    property real bright: 0
    property var vpn: ({ class: "disconnected", tooltip: "" })
    Process { id: night; command: ["systemctl", "--user", "is-active", "--quiet", "nightlight.service"]; onExited: c => win.nightOn = c === 0 }
    Process { id: dnd; command: ["swaync-client", "-D", "-sw"]; stdout: StdioCollector { onStreamFinished: win.dndOn = text.trim() === "true" } }
    Process { id: light; command: ["brightnessctl", "-m", "-c", "backlight"]; stdout: StdioCollector { onStreamFinished: { const p = text.trim().split(","); if (p.length > 4) win.bright = Number(p[2]) / Number(p[4]); } } }
    Process { running: win.shown; command: [Theme.scripts + "vpn.sh", "watch"]; stdout: SplitParser { onRead: l => { try { win.vpn = JSON.parse(l); } catch (e) {} } } }
    property var stats: ({ temp: 0, disk: 0, down: 0 })
    Process { running: win.shown; command: [Theme.scripts + "glasswing-stats.sh"]; stdout: SplitParser { onRead: l => { try { win.stats = JSON.parse(l); } catch (e) {} } } }
    function rate(b) { return b < 1000 ? b + " B/s" : b < 1e6 ? Math.round(b / 1000) + " kB/s" : (b / 1e6).toFixed(1) + " MB/s"; }
    // Dragging sends many values; only the latest is worth a process.
    Timer { id: setLight; interval: 40; onTriggered: Quickshell.execDetached(["brightnessctl", "-q", "-c", "backlight", "set", Math.round(win.bright * 100) + "%"]) }
    Timer { id: later; interval: 350; onTriggered: { night.running = true; dnd.running = true; } }
    function away(argv) { shown = false; Theme.launch(argv); }

    MouseArea { anchors.fill: parent; onClicked: win.shown = false }
    Item { focus: true; Keys.onEscapePressed: win.shown = false }

    Glass {
        id: pane
        width: 396; height: body.height + 36; radius: 32
        x: parent.width - width - 14; y: 44
        gx: x; gy: y; strength: 0.5; screenSize: Qt.size(win.width, win.height)
        MouseArea { anchors.fill: parent }

        Column {
            id: body
            x: 18; y: 18; width: parent.width - 36; spacing: 14

            component Row2: Rectangle {
                id: r
                property string icon; property string name; property string info; property bool on
                property color tone: Theme.accent
                property bool more: false
                signal toggled(); signal opened()
                width: (body.width - 10) / 2; height: 54; radius: 18
                color: h.hovered ? Qt.rgba(1, 1, 1, 0.13) : Qt.rgba(1, 1, 1, 0.07)
                HoverHandler { id: h }
                Btn { id: k; x: 9; anchors.verticalCenter: parent.verticalCenter; size: 36; icon: r.icon; on: r.on; onColor: r.tone; onClicked: r.toggled() }
                Column {
                    anchors { left: k.right; leftMargin: 10; right: parent.right; rightMargin: 8; verticalCenter: parent.verticalCenter }
                    Label { width: parent.width; text: r.name; font.weight: Font.DemiBold; font.pixelSize: 12 }
                    Label { width: parent.width; text: r.info; color: Theme.dim; font.pixelSize: 11 }
                }
                MouseArea { anchors.fill: parent; anchors.leftMargin: 48; cursorShape: Qt.PointingHandCursor; onClicked: r.more ? r.opened() : r.toggled() }
            }

            Grid {
                columns: 2; spacing: 10
                Row2 { icon: "\udb82\udd28"; name: "Wi-Fi"; on: Networking.wifiEnabled; info: !on ? "Off" : win.wifiNet ? win.wifiNet.name : "Not connected"; more: true
                       onToggled: Networking.wifiEnabled = !Networking.wifiEnabled; onOpened: win.away([Theme.scripts + "connect-wifi.sh"]) }
                Row2 { icon: "\udb80\udcaf"; name: "Bluetooth"; on: win.bt !== null && win.bt.enabled; info: !win.bt ? "No adapter" : !on ? "Off" : win.btDev ? win.btDev.name : "On"
                       onToggled: if (win.bt) win.bt.enabled = !win.bt.enabled }
                Row2 { icon: "\udb81\udc83"; name: "Mullvad VPN"; on: win.vpn.class === "connected"; tone: Theme.green; more: true
                       info: win.vpn.class === "connected" ? ((win.vpn.tooltip || "").split("\n")[1] || "Connected") : win.vpn.class === "connecting" ? "Connecting…" : "Not connected"
                       onToggled: opened(); onOpened: win.away([Theme.scripts + "vpn.sh", "menu"]) }
                Row2 { icon: win.dndOn ? "\udb80\udc9b" : "\udb80\udc9a"; name: "Quiet mode"; on: win.dndOn; info: on ? "Popups hidden" : "Off"
                       onToggled: { Quickshell.execDetached(["swaync-client", "-d", "-sw"]); win.dndOn = !win.dndOn; later.restart(); } }
                Row2 { icon: "\udb81\udd94"; name: "Night light"; on: win.nightOn; tone: Theme.orange; info: on ? "On schedule" : "Off"
                       onToggled: { Quickshell.execDetached(["systemctl", "--user", win.nightOn ? "stop" : "start", "nightlight.service"]); win.nightOn = !win.nightOn; later.restart(); } }
                Row2 { icon: "\udb80\udd76"; name: "Stay awake"; on: win.awake; info: on ? "No auto-lock" : "Off"; onToggled: win.awake = !win.awake }
            }

            Track { width: parent.width; icon: win.sink && win.sink.audio && win.sink.audio.muted ? "\udb81\udf5f" : "\udb81\udd7e"
                    value: win.sink && win.sink.audio ? win.sink.audio.volume : 0; dimmed: win.sink !== null && win.sink.audio !== null && win.sink.audio.muted
                    onMoved: v => { if (win.sink && win.sink.audio) win.sink.audio.volume = v; }
                    onIconClicked: if (win.sink && win.sink.audio) win.sink.audio.muted = !win.sink.audio.muted }
            Track { width: parent.width; icon: "\udb80\udce0"; value: win.bright; onMoved: v => { win.bright = Math.max(0.03, v); setLight.restart(); } }

            Row {
                spacing: 8
                Repeater {
                    model: [{ t: "Saver", p: PowerProfile.PowerSaver }, { t: "Balanced", p: PowerProfile.Balanced }, { t: "Fast", p: PowerProfile.Performance }]
                    Btn { required property var modelData; width: (body.width - 16) / 3; text: modelData.t; on: PowerProfiles.profile === modelData.p
                          enabled: modelData.p !== PowerProfile.Performance || PowerProfiles.hasPerformanceProfile; onClicked: PowerProfiles.profile = modelData.p }
                }
            }
            Row {
                Repeater {
                    model: [{ k: "Temperature", v: win.stats.temp + "°C" }, { k: "Disk used", v: win.stats.disk + "%" }, { k: "Download", v: win.rate(win.stats.down) }]
                    Column {
                        required property var modelData
                        width: body.width / 3; spacing: 1
                        Label { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: modelData.v; font.pixelSize: 16; font.weight: Font.Bold }
                        Label { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: modelData.k; color: Theme.dim; font.pixelSize: 11 }
                    }
                }
            }
            Rectangle { width: parent.width; height: 1; color: Theme.faint }
            MediaRow { width: parent.width; height: 84 }
            Rectangle { width: parent.width; height: 1; color: Theme.faint }
            Label { text: "Widgets"; color: Theme.dim; font.pixelSize: 12; font.weight: Font.DemiBold }
            Row {
                spacing: 6
                Repeater {
                    model: [["clock", "Clock"], ["date", "Date"], ["calendar", "Calendar"], ["study", "Study"], ["note", "Notes"]]
                    Btn { required property var modelData; width: (body.width - 24) / 5; text: modelData[1]; on: !win.hidden.includes(modelData[0]); onClicked: win.showWidget(modelData[0], !on) }
                }
            }
            Btn { width: body.width; text: "Put widgets back in place"; onClicked: { win.shown = false; win.resetWidgets(); } }
            Row {
                spacing: 8
                Btn { width: (body.width - 24) / 4; text: "Settings"; onClicked: win.away([Theme.home + "/.local/bin/rice-settings"]) }
                Btn { width: (body.width - 24) / 4; text: "Alerts"; onClicked: win.away([Theme.scripts + "notify-panel.sh"]) }
                Btn { width: (body.width - 24) / 4; text: "Lock"; onClicked: win.away([Theme.scripts + "lock.sh"]) }
                Btn { width: (body.width - 24) / 4; text: "Power"; onClicked: win.away([Theme.scripts + "powermenu.sh"]) }
            }
        }
    }
}
