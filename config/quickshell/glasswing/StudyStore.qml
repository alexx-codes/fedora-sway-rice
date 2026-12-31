// Loads and saves the study plan. A file that cannot be read is kept, never overwritten blind.
import QtQuick
import Quickshell
import Quickshell.Io
import "study.js" as S

Item {
    id: st
    property var d: S.seed()
    property string today: S.iso(new Date())
    property string notice: ""
    readonly property string file: Theme.dataDir + "/study.json"
    property string saved: ""

    FileView { id: main; path: st.file; blockLoading: true; blockWrites: true; atomicWrites: true; printErrors: false; onSaveFailed: e => st.notice = "Could not save your changes (" + FileViewError.toString(e) + ")" }
    FileView { id: bak; path: st.file + ".bak"; blockLoading: true; blockWrites: true; atomicWrites: true; printErrors: false }
    FileView { id: hurt; blockWrites: true; printErrors: false }

    function parse(t) { try { return S.clean(JSON.parse(t)); } catch (e) { return null; } }
    function load() {
        const t = main.text(), b = bak.text();
        let got = parse(t);
        if (got) saved = t;
        else {
            got = parse(b);
            if (t) { hurt.path = file + ".damaged-" + Date.now(); hurt.setText(t); }
            if (got) { notice = "Your plan file was " + (t ? "damaged" : "missing") + ". Restored from the backup."; }
            else if (t) notice = "Your plan file was damaged and there was no backup. Started a new plan; the old file was kept.";
        }
        d = S.roll(got || S.seed(), today);
        save();
    }
    function save() {
        const t = JSON.stringify(d, null, 2) + "\n";
        if (t === saved) return;
        if (saved) bak.setText(saved);
        main.setText(t);
        saved = t;
    }
    function edit(f) { const c = S.copy(d); f(c); d = S.clean(c); save(); }
    Component.onCompleted: load()
    SystemClock { precision: SystemClock.Minutes; onDateChanged: { const n = S.iso(new Date()); if (n !== st.today) { st.today = n; st.edit(c => S.roll(c, n)); } } }
}
