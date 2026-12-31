// Remembers where widgets were dragged to. One file per process.
import QtQuick
import Quickshell.Io
FileView {
    id: f
    property string name
    property var map: ({})
    path: Theme.dataDir + "/" + name
    printErrors: false
    onLoaded: { try { const p = JSON.parse(text()); if (p && typeof p === "object") map = p; } catch (e) {} }
    function put(k, x, y) { const c = Object.assign({}, map); c[k] = [x, y]; save(c); }
    // Removed widgets stay removed when the rest go back in place.
    readonly property var hidden: Array.isArray(map.hidden) ? map.hidden : []
    function save(c) { map = c; setText(JSON.stringify(c) + "\n"); }
    function show(k, on) { save(Object.assign({}, map, { hidden: hidden.filter(h => h !== k).concat(on ? [] : [k]) })); }
    function reset() { save(hidden.length ? { hidden: hidden } : {}); }
}
