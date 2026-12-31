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
    function put(k, x, y) { const c = Object.assign({}, map); c[k] = [x, y]; map = c; setText(JSON.stringify(c) + "\n"); }
    function reset() { map = ({}); setText("{}\n"); }
}
