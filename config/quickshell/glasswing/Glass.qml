// A pane of glass. Give it the pane's screen position (gx, gy).
import QtQuick

Item {
    id: root
    property real gx: 0
    property real gy: 0
    property size screenSize: Qt.size(1920, 1200)
    property real radius: 24
    property real strength: 0.20
    property real frost: 26
    property real bend: 30
    readonly property int pad: 20

    Image {
        id: img
        visible: false
        source: Theme.wallpaper ? "file://" + encodeURI(Theme.wallpaper).replace(/#/g, "%23").replace(/\?/g, "%3F") : ""
        sourceSize.width: 960      // it is always frosted; full resolution is wasted memory
        asynchronous: true
        smooth: true
        mipmap: true
    }
    Rectangle {                    // until (or unless) the wallpaper loads
        anchors.fill: parent
        visible: img.status !== Image.Ready
        radius: root.radius
        color: Qt.alpha(Theme.bg, 0.86)
        border.color: Theme.faint
    }
    ShaderEffect {
        visible: img.status === Image.Ready
        anchors.fill: parent
        anchors.margins: -root.pad
        property var wall: img
        property size itemSize: Qt.size(width, height)
        property point origin: Qt.point(root.gx - root.pad, root.gy - root.pad)
        property size screenSize: root.screenSize
        property real imgAspect: img.implicitHeight > 0 ? img.implicitWidth / img.implicitHeight : 1.6
        property real radius: root.radius
        property real pad: root.pad
        property real frost: root.frost
        property real bend: root.bend
        property color tint: Qt.rgba(Theme.bg.r, Theme.bg.g, Theme.bg.b, root.strength)
        fragmentShader: "shaders/glass.frag.qsb"
    }
}
