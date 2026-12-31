pragma Singleton
// Stands in for Glasswing's Theme.qml, so Glass, Label, Btn and Rounded work
// here unchanged. The login screen runs as another user, before anyone's home
// is readable: everything it shows has been copied next to this file.
import QtQuick
QtObject {
    id: t
    property string wallpaper: decodeURIComponent(Qt.resolvedUrl("user/wallpaper.jpg").toString().replace("file://", ""))
    property color bg: "#14161c"
    property color accent: "#aec6ff"
    readonly property color fg: "#f6f7fb"
    readonly property color dim: Qt.rgba(0.98, 0.98, 1, 0.88)
    readonly property color faint: Qt.rgba(1, 1, 1, 0.14)
    readonly property color hover: Qt.rgba(1, 1, 1, 0.22)
    readonly property color orange: "#ff9e64"
    readonly property list<FontLoader> files: [
        FontLoader { source: "fonts/text-medium.otf" }, FontLoader { source: "fonts/text-semibold.otf" }, FontLoader { source: "fonts/text-bold.otf" },
        FontLoader { source: "fonts/display-bold.otf" }, FontLoader { source: "fonts/icons.ttf" }
    ]
    readonly property string font: files[0].status === FontLoader.Ready ? files[0].name : "sans-serif"
    readonly property string display: files[3].status === FontLoader.Ready ? files[3].name : "sans-serif"
    readonly property string icons: files[4].status === FontLoader.Ready ? files[4].name : "monospace"
}
