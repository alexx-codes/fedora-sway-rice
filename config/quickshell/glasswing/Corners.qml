// Rounds the four corners of the screen. Sway cannot round windows.
import QtQuick
import QtQuick.Shapes
import Quickshell
import Quickshell.Wayland

Scope {
    id: root
    required property var modelData
    readonly property int r: 12
    Variants {
        model: [0, 1, 2, 3]          // clockwise from top left
        PanelWindow {
            id: c
            required property int modelData
            readonly property bool l: modelData === 0 || modelData === 3
            readonly property bool t: modelData < 2
            screen: root.modelData
            anchors { left: c.l; right: !c.l; top: c.t; bottom: !c.t }
            implicitWidth: root.r; implicitHeight: root.r
            exclusionMode: ExclusionMode.Ignore
            color: "transparent"
            mask: Region {}
            WlrLayershell.layer: WlrLayer.Top          // full-screen video still covers them
            WlrLayershell.namespace: "glasswing-corner"
            Shape {
                width: root.r; height: root.r
                rotation: c.modelData * 90
                preferredRendererType: Shape.CurveRenderer
                ShapePath {
                    fillColor: "black"; strokeWidth: -1
                    startX: 0; startY: 0
                    PathLine { x: root.r; y: 0 }
                    PathArc { x: 0; y: root.r; radiusX: root.r; radiusY: root.r; direction: PathArc.Counterclockwise }
                    PathLine { x: 0; y: 0 }
                }
            }
        }
    }
}
