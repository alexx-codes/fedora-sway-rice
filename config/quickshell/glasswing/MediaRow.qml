import QtQuick
import Quickshell.Services.Mpris
Item {
    id: m
    readonly property var players: Mpris.players.values
    readonly property var p: players.find(x => x.isPlaying) || players[0] || null
    Rectangle {
        id: art
        width: height; height: parent.height; radius: 18; color: Theme.faint; clip: true
        Text { anchors.centerIn: parent; text: "\uf001"; font.family: Theme.icons; font.pixelSize: parent.height * 0.36; color: Theme.dim }
        Image { anchors.fill: parent; anchors.margins: 4; source: m.p ? m.p.trackArtUrl : ""; fillMode: Image.PreserveAspectCrop; sourceSize.width: 200; asynchronous: true; visible: status === Image.Ready }
    }
    Column {
        anchors { left: art.right; leftMargin: 14; right: parent.right; verticalCenter: parent.verticalCenter }
        spacing: 3
        Label { width: parent.width; text: m.p ? (m.p.trackTitle || m.p.identity) : "Nothing playing"; font.weight: Font.DemiBold; font.pixelSize: 14 }
        Label { width: parent.width; text: m.p ? (m.p.trackArtist || m.p.identity) : "Start something and it shows up here"; color: Theme.dim; font.pixelSize: 12 }
        Item { width: 1; height: 5 }
        Row {
            spacing: 8
            Btn { size: 30; icon: "\uf048"; enabled: m.p !== null && m.p.canGoPrevious; onClicked: m.p.previous() }
            Btn { size: 30; icon: m.p && m.p.isPlaying ? "\uf04c" : "\uf04b"; on: m.p !== null && m.p.isPlaying; enabled: m.p !== null && m.p.canTogglePlaying; onClicked: m.p.togglePlaying() }
            Btn { size: 30; icon: "\uf051"; enabled: m.p !== null && m.p.canGoNext; onClicked: m.p.next() }
        }
    }
}
