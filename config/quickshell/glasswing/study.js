.pragma library
// Study planner logic. No Qt in here, so tests/glasswing/study.test.js can run it in node.
// Dates are "YYYY-MM-DD" strings; weekdays are 1 (Mon) .. 7 (Sun).

var DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

function pad(n) { return (n < 10 ? "0" : "") + n; }
function iso(d) { return d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate()); }
function num(s) { var p = s.split("-"); return Math.round(Date.UTC(+p[0], +p[1] - 1, +p[2]) / 86400000); }
function str(n) { return new Date(n * 86400000).toISOString().slice(0, 10); }
function add(s, n) { return str(num(s) + n); }
function dow(s) { return ((num(s) + 3) % 7 + 7) % 7 + 1; }           // 1970-01-01 was a Thursday
function monday(s) { return add(s, 1 - dow(s)); }
function isDate(s) { return typeof s === "string" && /^\d{4}-\d\d-\d\d$/.test(s) && !isNaN(num(s)) && str(num(s)) === s; }
function copy(o) { return JSON.parse(JSON.stringify(o)); }

function seed() {
    return {
        version: 1, start: "2027-01-04", goal: 390,
        tracks: {
            aws: { name: "AWS Architect", link: "https://skillbuilder.aws/" },
            red: { name: "Hack The Box", link: "https://academy.hackthebox.com/app/dashboard" },
            blue: { name: "TryHackMe", link: "https://tryhackme.com/paths" },
            build: { name: "Project", link: "~/Python/Aws-scanner" }
        },
        week: [
            { id: "s1", day: 1, track: "aws", title: "New topic", minutes: 60, steps: ["Study this week's topic", "Write five facts from memory", "Note what is still unclear"] },
            { id: "s2", day: 2, track: "red", title: "Red team lab", minutes: 60, steps: ["Enumerate before exploiting", "Work the machine", "Save commands and findings"] },
            { id: "s3", day: 3, track: "aws", title: "Hands-on", minutes: 60, steps: ["Build it in the console or CLI", "Break one thing and fix it", "Delete the resources"] },
            { id: "s4", day: 4, track: "blue", title: "Blue team lab", minutes: 60, steps: ["Finish one room", "Write down one detection idea"] },
            { id: "s5", day: 6, track: "build", title: "Build", minutes: 90, steps: ["Pick one small goal", "Build and test it", "Commit and note the next step"] },
            { id: "s6", day: 7, track: "aws", title: "Practice questions", minutes: 60, steps: ["Answer 25 questions", "Review every miss", "Choose what to revisit"] }
        ],
        topics: {
            aws: ["Secure: IAM and Organizations", "Secure: VPC and network controls", "Secure: KMS, secrets and S3 security", "Secure: WAF, Cognito and the edge",
                  "Resilient: load balancing and Auto Scaling", "Resilient: queues, events and serverless", "Resilient: backup, DR and Route 53",
                  "High-performing: storage and databases", "High-performing: compute, caching and CloudFront", "Cost: pricing, storage tiers and right-sizing",
                  "Weak areas from your practice questions", "Timed practice exam 1, then review", "Timed practice exam 2, then the real exam"],
            red: ["Easy Linux machine: enumeration", "Easy Linux machine: privilege escalation and write-up", "Easy Linux machine: web foothold", "Easy Linux machine: privilege escalation and write-up",
                  "Easy Linux machine: work without hints", "Easy Linux machine: finish and write up", "Easy Windows machine: enumeration", "Easy Windows machine: privilege escalation and write-up",
                  "Easy Windows machine: services and credentials", "Easy Windows machine: finish and write up", "Active Directory: enumeration", "Active Directory: Kerberos basics", "Active Directory: review and write-up"],
            blue: ["Cyber Defence Frameworks", "Cyber Defence Frameworks", "Cyber Defence Frameworks", "Phishing Analysis", "Phishing Analysis", "Phishing Analysis",
                   "Network Traffic Analysis", "Network Traffic Analysis", "Network Traffic Analysis", "Network Traffic Analysis", "Network Security Monitoring", "Network Security Monitoring", "Network Security Monitoring"],
            build: ["AWS scanner: list what is unfinished", "AWS scanner: core checks", "AWS scanner: core checks", "AWS scanner: tests", "AWS scanner: report output", "AWS scanner: README and release",
                    "Juice Shop lab: get logs flowing", "Juice Shop lab: attack and capture logs", "Juice Shop lab: first detection", "Juice Shop lab: second detection", "Juice Shop lab: tune false positives", "Juice Shop lab: dashboard", "Juice Shop lab: write-up"]
        },
        log: {}, rolled: ""
    };
}

function text(v, max) { return typeof v === "string" ? v.slice(0, max) : ""; }
function minutes(v) { v = Math.round(Number(v)); return isFinite(v) ? Math.max(5, Math.min(600, v)) : 60; }

// Returns clean data, or throws when the file is not a study file at all.
function clean(raw) {
    if (!raw || typeof raw !== "object" || !Array.isArray(raw.week) || !raw.tracks || typeof raw.tracks !== "object" || !isDate(raw.start))
        throw new Error("not a study file");
    var d = copy(raw), ids = {}, k;
    d.goal = Math.max(0, Math.min(6000, Math.round(Number(d.goal)) || 0));
    for (k in d.tracks) d.tracks[k] = { name: text(d.tracks[k] && d.tracks[k].name, 60) || k, link: text(d.tracks[k] && d.tracks[k].link, 500) };
    d.week = d.week.filter(function (s) {
        if (!s || typeof s.id !== "string" || ids[s.id] || !d.tracks[s.track] || !(s.day >= 1 && s.day <= 7)) return false;
        ids[s.id] = true;
        s.day = Math.floor(s.day); s.title = text(s.title, 120); s.minutes = minutes(s.minutes);
        s.steps = (Array.isArray(s.steps) ? s.steps : []).filter(function (x) { return typeof x === "string"; });
        return true;
    });
    if (!d.topics || typeof d.topics !== "object") d.topics = {};
    for (k in d.tracks) d.topics[k] = (Array.isArray(d.topics[k]) ? d.topics[k] : []).map(function (x) { return text(x, 200); });
    if (!d.log || typeof d.log !== "object" || Array.isArray(d.log)) d.log = {};
    for (k in d.log) if (!isDate(k) || !d.log[k] || typeof d.log[k] !== "object") delete d.log[k];
    if (!isDate(d.rolled)) d.rolled = "";
    return d;
}

function entry(d, date) {
    var e = d.log[date] || (d.log[date] = {});
    if (!e.done) e.done = {}; if (!e.checks) e.checks = {}; if (!e.skipped) e.skipped = {};
    return e;
}
function template(d, date) {
    if (num(date) < num(d.start)) return [];
    var w = dow(date);
    return d.week.filter(function (s) { return s.day === w; });
}
// Past days use what was planned at the time, so editing the plan never rewrites history.
function sessions(d, date, today) {
    var e = d.log[date];
    return num(date) < num(today) && e && e.planned ? e.planned : template(d, date);
}
function roll(d, today) {
    var from = Math.max(num(d.start), d.rolled ? num(d.rolled) + 1 : 0, num(today) - 730);
    for (var n = from; n < num(today); n++) {
        var t = template(d, str(n));
        if (t.length) { var e = entry(d, str(n)); if (!e.planned) e.planned = copy(t); }
    }
    if (from < num(today)) d.rolled = add(today, -1);
    return d;
}
function weekIndex(d, date) { return Math.floor((num(monday(date)) - num(monday(d.start))) / 7); }
function topic(d, track, date) {
    var l = d.topics[track] || [], i = weekIndex(d, date);
    return i < 0 ? "" : l[i] || "Choose the next topic";
}
function isDone(d, date, id) { var e = d.log[date]; return !!(e && e.done && e.done[id]); }
function isSkipped(d, date, id) { var e = d.log[date]; return !!(e && e.skipped && e.skipped[id]); }

function setDone(d, date, s, on) {
    var e = entry(d, date);
    if (on) { e.done[s.id] = s.minutes; delete e.skipped[s.id]; } else delete e.done[s.id];
}
function setSkipped(d, date, id, on) {
    var e = entry(d, date);
    if (on) { e.skipped[id] = true; delete e.done[id]; } else delete e.skipped[id];
}
function toggleCheck(d, date, id, i) {
    var c = entry(d, date).checks, l = c[id] || (c[id] = []);
    while (l.length <= i) l.push(false);
    l[i] = !l[i];
}
function isChecked(d, date, id, i) { var e = d.log[date]; return !!(e && e.checks && e.checks[id] && e.checks[id][i]); }

// Completed planned sessions in a row. Free and skipped days neither add nor break; today only adds.
function streak(d, today) {
    var n = 0;
    for (var k = num(today); k >= num(d.start) && k > num(today) - 731; k--) {
        var date = str(k), l = sessions(d, date, today);
        for (var i = l.length - 1; i >= 0; i--) {
            if (isDone(d, date, l[i].id)) n++;
            else if (!isSkipped(d, date, l[i].id) && date !== today) return n;
        }
    }
    return n;
}
function weekMinutes(d, date) {
    var m = monday(date), t = 0;
    for (var i = 0; i < 7; i++) {
        var e = d.log[add(m, i)];
        if (e && e.done) for (var id in e.done) t += Number(e.done[id]) || 0;
    }
    return t;
}
function hours(min) { return Math.round(min / 6) / 10 + "h"; }

function newId(d) { var n = 1; while (d.week.some(function (s) { return s.id === "s" + n; }) || JSON.stringify(d.log).indexOf('"s' + n + '"') >= 0) n++; return "s" + n; }
function addSession(d, day) { d.week.push({ id: newId(d), day: day, track: Object.keys(d.tracks)[0], title: "New session", minutes: 60, steps: [] }); }

// A link becomes a fixed argv or nothing. No shell ever sees it.
function launchArgs(link, home) {
    link = String(link || "").trim();
    if (/[\x00-\x1f\x7f]/.test(link)) return null;
    if (/^https?:\/\/[^\s\/]+/i.test(link) && !/\s/.test(link)) return ["xdg-open", link];
    if (link === "~" || link.indexOf("~/") === 0) link = home + link.slice(1);
    return link.charAt(0) === "/" ? ["kitty", "--directory", link] : null;
}
