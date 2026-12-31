// A picture with rounded corners. Shows nothing until it has loaded.
import QtQuick
import QtQuick.Effects
Item {
    id: r
    property alias source: img.source
    property real radius: 12
    readonly property bool ready: img.status === Image.Ready
    Image { id: img; anchors.fill: parent; visible: false; fillMode: Image.PreserveAspectCrop; asynchronous: true; mipmap: true; sourceSize.width: 256 }
    Item { id: mask; anchors.fill: parent; visible: false; layer.enabled: true; Rectangle { anchors.fill: parent; radius: r.radius } }
    MultiEffect { anchors.fill: parent; visible: r.ready; source: img; maskEnabled: true; maskSource: mask; maskThresholdMin: 0.5; maskSpreadAtMin: 1 }
}
