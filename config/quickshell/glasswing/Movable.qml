// A desktop widget you can drag. Its place is kept on a 12px grid, which the
// default layout also sits on, so widgets line up again easily.
import QtQuick
Item {
    id: m
    required property string key
    required property var places          // { key: [x, y] }, owned by the window
    required property size scr
    property real homeX: Theme.colX
    property real homeY: Theme.colY
    property Item grip: m                // the part that drags it
    readonly property bool shown: !(Array.isArray(places.hidden) && places.hidden.includes(key))
    visible: shown
    signal menuAsked(real x, real y)          // right-click, in window coordinates
    signal moved(string key, real x, real y)
    readonly property bool dragging: all.active
    property point from
    property point live
    readonly property var saved: Array.isArray(places[key]) && places[key].length === 2 && places[key].every(n => typeof n === "number" && isFinite(n)) ? places[key] : [homeX, homeY]
    function snap(v, o) { return o + Math.round((v - o) / 12) * 12; }
    x: Math.max(4, Math.min(scr.width - width - 4, dragging ? live.x : saved[0]))
    y: Math.max(40, Math.min(scr.height - height - 4, dragging ? live.y : saved[1]))
    z: dragging ? 10 : 0
    Behavior on x { enabled: !m.dragging; NumberAnimation { duration: 160; easing.type: Easing.OutCubic } }
    Behavior on y { enabled: !m.dragging; NumberAnimation { duration: 160; easing.type: Easing.OutCubic } }
    TapHandler { acceptedButtons: Qt.RightButton; gesturePolicy: TapHandler.ReleaseWithinBounds; onTapped: p => m.menuAsked(m.x + p.position.x, m.y + p.position.y) }
    property DragHandler drag: DragHandler {
        id: all
        parent: m.grip
        target: null
        dragThreshold: 8
        grabPermissions: PointerHandler.CanTakeOverFromAnything
        onGrabChanged: (t, p) => { if (t === PointerDevice.GrabExclusive) { m.from = Qt.point(m.x, m.y); m.live = m.from; } }
        onActiveTranslationChanged: if (active) m.live = Qt.point(m.from.x + activeTranslation.x, m.from.y + activeTranslation.y)
        onActiveChanged: if (!active) m.moved(m.key, m.snap(m.live.x, Theme.colX), m.snap(m.live.y, Theme.colY))
    }
}
