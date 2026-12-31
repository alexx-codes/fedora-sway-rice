// node tests/glasswing/search.test.js
const fs = require("fs"), path = require("path"), assert = require("assert");
const src = fs.readFileSync(path.join(__dirname, "../../config/quickshell/glasswing/search.js"), "utf8").replace(".pragma library", "");
const S = new Function(src + ";return {score,rank}")();
const apps = [["librewolf", "LibreWolf", "Web Browser"], ["code", "Visual Studio Code", "Text Editor"], ["signal", "Signal", "Messenger"],
    ["virt", "Virtual Machine Manager", ""], ["cafe", "Café Timer", ""], ["files", "Thunar File Manager", "File Manager"]].map(a => ({ id: a[0], name: a[1], generic: a[2], keywords: "" }));
const top = (q, uses) => (S.rank(apps, q, uses)[0] || {}).id;
assert.equal(top("lib"), "librewolf"); assert.equal(top("code"), "code"); assert.equal(top("vsc"), "code"); assert.equal(top("browser"), "librewolf");
assert.equal(top("lbwf"), "librewolf"); assert.equal(top("cafe"), "cafe"); assert.equal(top("  SIGNAL "), "signal"); assert.equal(top("zzz"), undefined);
assert.equal(top("vi", { virt: 5 }), "virt"); assert.equal(top("vi", { code: 5 }), "code");
assert.equal(S.rank(apps, "", {}).length, apps.length); assert.equal(top("", { signal: 2 }), "signal");
assert.equal(top("manager file"), "files"); assert.equal(top("(["), undefined);
assert.deepEqual(S.rank(apps, "man", {}).map(a => a.id).sort(), ["files", "virt"]);
console.log("ok  search");
