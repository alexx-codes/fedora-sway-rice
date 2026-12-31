.pragma library
// Launcher search. Pure functions, tested by tests/glasswing/search.test.js.
function fold(s) { return String(s || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase(); }

// 0 = no match, higher is better.
function score(app, query) {
    const q = fold(query).trim(), name = fold(app.name);
    if (!q) return 1;
    if (name === q) return 100;
    if (name.startsWith(q)) return 90;
    const words = name.split(/[^a-z0-9]+/).filter(Boolean);
    if (words.some(w => w.startsWith(q))) return 75;
    if (words.length > 1 && words.map(w => w[0]).join("").startsWith(q)) return 70;
    if (name.includes(q)) return 60;
    const extra = fold([app.generic, app.keywords, app.id].join(" "));
    if (extra.split(/[^a-z0-9]+/).some(w => w.startsWith(q))) return 40;
    if (q.includes(" ") && q.split(/\s+/).every(p => name.includes(p) || extra.includes(p))) return 30;
    let i = 0;                                   // letters in order: "lbwf" finds LibreWolf
    for (const c of name) if (c === q[i]) i++;
    return q.length > 2 && i === q.length ? 10 : 0;
}

// Best match first; between equals, the app you open most, then by name.
function rank(apps, query, uses) {
    const n = a => (uses && uses[a.id]) || 0;
    const all = apps.map(a => ({ a: a, s: score(a, query) })), loose = !all.some(x => x.s > 10);
    return all.filter(x => x.s > (loose ? 0 : 10))      // scattered letters only count when nothing else fits
        .sort((x, y) => y.s - x.s || n(y.a) - n(x.a) || fold(x.a.name).localeCompare(fold(y.a.name))).map(x => x.a);
}
