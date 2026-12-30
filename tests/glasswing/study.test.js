// node tests/glasswing/study.test.js
const fs = require("fs"), path = require("path"), assert = require("assert");
const src = fs.readFileSync(path.join(__dirname, "../../config/quickshell/glasswing/study.js"), "utf8").replace(".pragma library", "");
const names = [...src.matchAll(/^function (\w+)/gm)].map(m => m[1]);
const S = new Function(src + ";return {" + names.join(",") + "}")();
let n = 0; const t = (name, f) => { f(); n++; console.log("ok  " + name); };
const day = (d, date) => S.sessions(d, date, date);
const finish = (d, date) => S.template(d, date).forEach(s => S.setDone(d, date, s, true));

t("weekdays and New Year", () => {
    assert.equal(S.dow("2027-01-04"), 1); assert.equal(S.dow("2027-01-03"), 7); assert.equal(S.dow("1969-12-29"), 1);
    assert.equal(S.add("2026-12-31", 1), "2027-01-01"); assert.equal(S.monday("2027-01-01"), "2026-12-28");
});
t("dates across a clock change stay one day apart", () => assert.equal(S.add("2027-03-13", 2), "2027-03-15"));
t("seed is valid, 6.5h, 13 weeks", () => {
    const d = S.clean(S.seed()); assert.deepEqual(d, S.seed());
    assert.equal(d.week.reduce((a, s) => a + s.minutes, 0), d.goal);
    for (const k in d.topics) assert.equal(d.topics[k].length, 13);
});
t("nothing planned before the start or on Friday", () => { const d = S.seed(); assert.equal(day(d, "2027-01-03").length, 0); assert.equal(day(d, "2027-01-08").length, 0); assert.equal(day(d, "2027-01-04").length, 1); });
t("topic follows the week, then asks for a new one", () => {
    const d = S.seed(); assert.match(S.topic(d, "aws", "2027-01-10"), /IAM/); assert.match(S.topic(d, "aws", "2027-01-11"), /VPC/);
    assert.match(S.topic(d, "aws", "2027-04-04"), /real exam/); assert.equal(S.topic(d, "aws", "2027-04-05"), "Choose the next topic"); assert.equal(S.topic(d, "aws", "2027-01-01"), "");
});
t("streak: free days keep it, a miss breaks it, today is not a miss", () => {
    const d = S.seed(); for (const x of ["2027-01-04", "2027-01-05", "2027-01-06", "2027-01-07"]) finish(d, x);
    S.roll(d, "2027-01-09"); assert.equal(S.streak(d, "2027-01-09"), 4);
    S.roll(d, "2027-01-10"); assert.equal(S.streak(d, "2027-01-10"), 0);
});
t("streak: a skipped session is neutral", () => { const d = S.seed(); finish(d, "2027-01-04"); S.setSkipped(d, "2027-01-05", "s2", true); finish(d, "2027-01-06"); S.roll(d, "2027-01-07"); assert.equal(S.streak(d, "2027-01-07"), 2); });
t("editing the plan does not rewrite past days", () => {
    const d = S.seed(); finish(d, "2027-01-04"); S.roll(d, "2027-01-05"); d.week = d.week.filter(s => s.id !== "s1"); S.addSession(d, 1);
    assert.equal(S.streak(d, "2027-01-05"), 1); assert.equal(S.sessions(d, "2027-01-04", "2027-01-05")[0].id, "s1"); assert.notEqual(d.week.at(-1).id, "s1");
});
t("weekly minutes run Monday to Sunday", () => { const d = S.seed(); finish(d, "2027-01-04"); finish(d, "2027-01-10"); finish(d, "2027-01-11"); assert.equal(S.weekMinutes(d, "2027-01-07"), 120); assert.equal(S.weekMinutes(d, "2027-01-11"), 60); });
t("checklist ticks toggle", () => { const d = S.seed(); S.toggleCheck(d, "2027-01-04", "s1", 2); assert(S.isChecked(d, "2027-01-04", "s1", 2)); assert(!S.isChecked(d, "2027-01-04", "s1", 0)); S.toggleCheck(d, "2027-01-04", "s1", 2); assert(!S.isChecked(d, "2027-01-04", "s1", 2)); });
t("damaged data is refused, odd entries are dropped", () => {
    for (const bad of [null, [], {}, { week: [] }, { week: [], tracks: {}, start: "2027-02-30" }]) assert.throws(() => S.clean(bad));
    const d = S.seed(); d.week.push({ id: "s1", day: 1, track: "aws" }, { id: "x", day: 9, track: "aws" }, { id: "y", day: 1, track: "nope" }); d.week[0].minutes = "lots"; d.log = { junk: 1 };
    const c = S.clean(d); assert.equal(c.week.length, 6); assert.equal(c.week[0].minutes, 60); assert.deepEqual(c.log, {});
});
t("links cannot run commands", () => {
    const h = "/home/x";
    assert.deepEqual(S.launchArgs("https://a.b/c", h), ["xdg-open", "https://a.b/c"]);
    assert.deepEqual(S.launchArgs("~/p; rm -rf x", h), ["kitty", "--directory", "/home/x/p; rm -rf x"]);
    for (const bad of ["", "rm -rf /", "--help", "file:///etc/passwd", "javascript:alert(1)", "https://a b", "$(id)", "/x\ny", "~root"]) assert.equal(S.launchArgs(bad, h), null, bad);
});
console.log(n + " passed");
