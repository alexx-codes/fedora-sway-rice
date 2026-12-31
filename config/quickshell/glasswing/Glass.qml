// A pane of glass. Give it the pane's screen position (gx, gy).
// The shader and its settings are from MacShell (see macshell/README.md). Sway
// cannot give a panel the pixels behind it, so it refracts the wallpaper, laid
// out the way `swaybg -m fill` does it.
import QtQuick
import "macshell"

Item {
    id: root
    property real gx: 0
    property real gy: 0
    property size screenSize: Qt.size(1920, 1200)
    property real radius: 24
    property real strength: 0.20           // how dark the glass is
    property real blur: 7
    property real liquid: 1                // how strongly the rim bends the picture
    property color wash: "transparent"     // colour that glows in from the top left
    readonly property int pad: 12
    readonly property real cover: img.implicitWidth > 0 ? Math.max(screenSize.width / img.implicitWidth, screenSize.height / img.implicitHeight) : 1
    readonly property size pic: Qt.size(img.implicitWidth * cover, img.implicitHeight * cover)

    Image {
        id: img
        visible: false
        source: Theme.wallpaper ? "file://" + encodeURI(Theme.wallpaper).replace(/#/g, "%23").replace(/\?/g, "%3F") : ""
        sourceSize.width: 1280
        asynchronous: true
        smooth: true
        mipmap: true
    }
    Rectangle {                    // until (or unless) the wallpaper loads
        anchors.fill: parent
        visible: img.status !== Image.Ready
        radius: root.radius
        color: Qt.alpha(Theme.bg, 0.86)
    }
    ShaderEffect {
        visible: img.status === Image.Ready
        anchors.fill: parent
        anchors.margins: -root.pad
        fragmentShader: "macshell/liquidglass.frag.qsb"
        property var src: img
        property vector2d itemSize: Qt.vector2d(width, height)
        property vector2d glassSize: Qt.vector2d(root.width, root.height)
        property vector2d srcSize: Qt.vector2d(root.pic.width, root.pic.height)
        property vector2d srcOffset: Qt.vector2d(root.gx - root.pad + (root.pic.width - root.screenSize.width) / 2,
                                                 root.gy - root.pad + (root.pic.height - root.screenSize.height) / 2)
        property real pad: root.pad
        property real radius: root.radius
        property real bezel: Math.min(Math.min(root.width, root.height) * 0.36, 26)
        property real thickness: 30 * root.liquid
        property real dispersion: 0.06 * root.liquid
        property real magnify: 0.08 * root.liquid * Math.min(1, 90 / root.height)
        property real rim: 0.45
        property real grain: 0.0045
        property real blurPx: root.blur
        property real tintMix: 0.12 + root.strength * 0.75
        property real saturation: 1.25
        property real dark: 1
        property real debug: 0
        property real shadowAmt: 0.8
        property real flatInner: 1
        property real rimTint: 1
        property real ringW: 0
    }
    Rectangle {
        anchors.fill: parent; anchors.margins: 1
        visible: root.wash.a > 0
        radius: root.radius - 1
        gradient: Gradient {
            GradientStop { position: 0; color: root.wash }
            GradientStop { position: 0.75; color: Qt.rgba(root.wash.r, root.wash.g, root.wash.b, 0) }
        }
    }
    CornerBorder { anchors.fill: parent; cornerR: root.radius; tint: Theme.accent; lineW: 1 }
}
