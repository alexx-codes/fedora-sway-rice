"""Keyboard shortcut editor: re-key the bindings in keybinds.tsv. GUI-free.

How the rice's keys work (so this module knows what it must not break):
  * ~/.config/rice/keybinds.tsv is the single source of truth (5 tab-separated columns:
    category, keys, flags, command, description).
  * ~/.config/sway/keybinds.conf is GENERATED from it (scripts/keybinds-gen.py) and
    included by the sway config.
  * The cheat-sheet popup reads the TSV directly.

What this module does: change only the KEYS column of one binding, regenerate keybinds.conf
with the same rules as the real generator (a test runs the real script and compares),
check the result with the real sway parser, back both files up, write them atomically and
reload sway. If sway refuses the reload, the previous files are put back and sway is
reloaded again. It never deletes or adds bindings, never edits commands, and never needs root.

Safety rules for new keys:
  * at least one modifier, unless the key is an F-key, a media (XF86) key, Print, etc.,
    so a plain letter can never be taken away from typing;
  * not already used by another binding (modifier order and aliases normalised, so
    "$mod+Shift+a" and "Mod4+shift+A" collide);
  * only the keysym alphabet sway accepts.

Live and repo copies: this edits the LIVE files. install.sh copies the repo's keybinds.tsv
over the live one, so copy your edited ~/.config/rice/keybinds.tsv back to the repo to keep it.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import time
from pathlib import Path

HOME = Path(os.path.expanduser("~"))
TSV = HOME / ".config/rice/keybinds.tsv"
CONF = HOME / ".config/sway/keybinds.conf"
BACKUPS = HOME / ".config/rice/shortcut-backups"
KEEP_BACKUPS = 20

KNOWN_FLAGS = {"locked", "to-code", "release", "doc", "hide", "switch", "gesture"}
MODIFIERS = {"$mod", "shift", "ctrl", "control", "alt", "mod1", "mod3", "mod4", "mod5", "super"}
_ALIAS = {"$mod": "mod4", "super": "mod4", "control": "ctrl", "alt": "mod1"}
_KEYSYM = re.compile(r"[A-Za-z0-9_]{1,40}")
_OK_WITHOUT_MODIFIER = re.compile(r"(XF86[A-Za-z0-9_]+|F([1-9]|1[0-9]|2[0-4])|Print|Pause|Scroll_Lock|Menu|Insert)")


# ------------------------------------------------------------------ parsing
def parse_rows(text: str) -> list[dict]:
    """Every data line as {'line' (0-based index in the file), 'cat','keys','flags','cmd','desc'}.
    Lines that do not have exactly 5 fields are skipped (the real generator rejects them)."""
    rows = []
    for i, line in enumerate(text.splitlines()):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) != 5:
            continue
        cat, keys, flags, cmd, desc = (p.strip() for p in parts)
        fl = set() if flags in ("-", "") else set(flags.split(","))
        rows.append({"line": i, "cat": cat, "keys": keys, "flags": fl, "cmd": cmd, "desc": desc})
    return rows


def is_editable(row: dict) -> bool:
    """Real, visible, plain key bindings only: not documentation rows, not hidden helper
    binds (focus h/j/k/l), not switch (lid) or touchpad-gesture bindings."""
    return not (row["flags"] & {"doc", "hide", "switch", "gesture"})


# ------------------------------------------------------------------ key syntax
def normalise(keys: str) -> str:
    """Canonical form used only to compare combos: aliases resolved, modifiers sorted, case folded."""
    parts = keys.split("+")
    mods = sorted({_ALIAS.get(m.lower(), m.lower()) for m in parts[:-1]})
    return "+".join(mods + [parts[-1].lower()])


def check_syntax(keys: str) -> str:
    """'' when acceptable, else a plain-language reason."""
    if not isinstance(keys, str) or keys != keys.strip() or not keys:
        return "Enter a shortcut such as $mod+Shift+a"
    parts = keys.split("+")
    key = parts[-1]
    mods = parts[:-1]
    if not _KEYSYM.fullmatch(key):
        return f"'{key}' is not a key name sway understands"
    for m in mods:
        if m.lower() not in MODIFIERS:
            return f"'{m}' is not a modifier (use $mod, Shift, Ctrl or Alt)"
    if len({m.lower() for m in mods}) != len(mods):
        return "A modifier is listed twice"
    if key.lower() in MODIFIERS or key in ("Shift_L", "Shift_R", "Control_L", "Control_R",
                                           "Alt_L", "Alt_R", "Super_L", "Super_R"):
        return "A shortcut needs a normal key as well as modifiers"
    if not mods and not _OK_WITHOUT_MODIFIER.fullmatch(key):
        return "Use at least one modifier ($mod, Ctrl, Alt), otherwise this key could not be typed any more"
    return ""


def check_keys(rows: list[dict], line: int, new_keys: str) -> str:
    """Full check for giving binding `line` the key `new_keys`: '' when fine, else the reason."""
    target = next((r for r in rows if r["line"] == line), None)
    if target is None:
        return "That shortcut no longer exists"
    if not is_editable(target):
        return "This binding cannot be changed here"
    bad = check_syntax(new_keys)
    if bad:
        return bad
    want = normalise(new_keys)
    for r in rows:
        if r["line"] != line and not (r["flags"] & {"doc"}) and normalise(r["keys"]) == want:
            return f"Already used by: {r['desc'] if r['desc'] not in ('', '-') else r['cmd']}"
    return ""


def rebind_text(text: str, line: int, expected_keys: str, expected_cmd: str, new_keys: str) -> str:
    """Return `text` with ONLY the keys field of file line `line` replaced. Refuses if the
    line is no longer the one the user looked at (the file changed under us)."""
    lines = text.split("\n")
    if not 0 <= line < len(lines):
        raise ValueError("That shortcut no longer exists")
    parts = lines[line].split("\t")
    if len(parts) != 5 or parts[1].strip() != expected_keys or parts[3].strip() != expected_cmd:
        raise ValueError("keybinds.tsv changed since it was loaded; reopen the page")
    if any(c in new_keys for c in "\t\r\n"):
        raise ValueError("Invalid characters in the shortcut")
    parts[1] = new_keys
    lines[line] = "\t".join(parts)
    return "\n".join(lines)


# ------------------------------------------------------------------ generation
def generate_conf(rows: list[dict]) -> str:
    """Same output as scripts/keybinds-gen.py gen_conf (a test compares them byte for byte)."""
    out = ["# GENERATED FILE - do not edit by hand.",
           "# Source of truth: keybinds.tsv (repo root). Regenerate with scripts/keybinds-gen.py", ""]
    cur = None
    for r in rows:
        if "doc" in r["flags"]:
            continue
        if r["cat"] != cur:
            cur = r["cat"]
            out.append(f"# --- {cur} ---")
        prefix = "bindswitch" if "switch" in r["flags"] else "bindgesture" if "gesture" in r["flags"] else "bindsym"
        for fl, opt in (("locked", "--locked"), ("to-code", "--to-code"), ("release", "--release")):
            if fl in r["flags"]:
                prefix += f" {opt}"
        out.append(f"{prefix} {r['keys']} {r['cmd']}")
    out.append("")
    return "\n".join(out)


def pending_changes(tsv_text: str, conf_text: str) -> list[str]:
    """Bindings that the TSV would generate but the live keybinds.conf does not have yet
    (and vice versa). Saving regenerates the whole file, so these would switch on too.
    Returns plain lines like '+ bindsym ...' / '- bindsym ...'; empty means in sync."""
    want = [l for l in generate_conf(parse_rows(tsv_text)).splitlines() if l and not l.startswith("#")]
    have = [l for l in conf_text.splitlines() if l and not l.startswith("#")]
    sw, sh = set(want), set(have)
    return [f"+ {l}" for l in want if l not in sh] + [f"- {l}" for l in have if l not in sw]


# ------------------------------------------------------------------ backups
def make_backup(tsv: Path, conf: Path, backups: Path = BACKUPS, now=time.time) -> Path:
    stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(now()))
    dest = Path(backups) / stamp
    n = 1
    while dest.exists():                         # two saves within one second
        dest = Path(backups) / f"{stamp}-{n}"
        n += 1
    dest.mkdir(parents=True)
    for src, name in ((tsv, "keybinds.tsv"), (conf, "keybinds.conf")):   # fixed names: restore looks for them
        if Path(src).is_file():
            shutil.copy2(src, dest / name)
    old = sorted(p for p in Path(backups).iterdir() if p.is_dir())
    for p in old[:-KEEP_BACKUPS]:
        shutil.rmtree(p, ignore_errors=True)
    return dest


def latest_backup(backups: Path = BACKUPS) -> Path | None:
    if not Path(backups).is_dir():
        return None
    dirs = sorted(p for p in Path(backups).iterdir() if p.is_dir() and (p / "keybinds.tsv").is_file())
    return dirs[-1] if dirs else None


# ------------------------------------------------------------------ sway
def sway_validate(conf_text: str) -> tuple[bool, str]:
    from .backend import validate_directives
    lines = [l for l in conf_text.splitlines() if l.strip() and not l.startswith("#")]
    return validate_directives(lines)


def sway_reload() -> tuple[bool, str]:
    try:
        p = subprocess.run(["swaymsg", "reload"], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, str(exc)
    return p.returncode == 0, (p.stdout + p.stderr).strip()


# ------------------------------------------------------------------ the operations
def _write(path: Path, text: str) -> None:
    from .backend import atomic_write_text
    atomic_write_text(Path(path), text)


def apply_rebind(line: int, expected_keys: str, expected_cmd: str, new_keys: str, *,
                 confirm_pending: bool = False, tsv: Path = TSV, conf: Path = CONF,
                 backups: Path = BACKUPS, validate=sway_validate, reload=sway_reload,
                 now=time.time) -> dict:
    """Re-key one binding. Returns {'ok', 'message', 'pending'}.

    'pending' (non-empty, ok False) means: the live keybinds.conf was behind the TSV, so
    saving would also switch on those other changes; the caller must show them and call
    again with confirm_pending=True. Nothing is written in that case."""
    tsv, conf = Path(tsv), Path(conf)
    try:
        text = tsv.read_text()
    except OSError as exc:
        return {"ok": False, "message": f"Cannot read keybinds.tsv: {exc}", "pending": []}
    rows = parse_rows(text)
    bad = check_keys(rows, line, new_keys)
    if bad:
        return {"ok": False, "message": bad, "pending": []}
    live_conf = conf.read_text() if conf.is_file() else ""
    pending = pending_changes(text, live_conf)
    if pending and not confirm_pending:
        return {"ok": False, "message": "Other pending changes would also take effect", "pending": pending}
    try:
        new_text = rebind_text(text, line, expected_keys, expected_cmd, new_keys)
    except ValueError as exc:
        return {"ok": False, "message": str(exc), "pending": []}
    new_conf = generate_conf(parse_rows(new_text))
    ok, why = validate(new_conf)
    if not ok:
        return {"ok": False, "message": f"sway rejected the result: {why}", "pending": []}
    backup = make_backup(tsv, conf, backups, now)
    _write(tsv, new_text)
    _write(conf, new_conf)
    ok, out = reload()
    if not ok:
        _restore(backup, tsv, conf)
        reload()
        return {"ok": False, "message": f"sway could not reload, your previous shortcuts were restored: {out}",
                "pending": []}
    return {"ok": True, "message": "Shortcut changed", "pending": []}


def _restore(backup: Path, tsv: Path, conf: Path) -> None:
    for name, dest in (("keybinds.tsv", tsv), ("keybinds.conf", conf)):
        src = Path(backup) / name
        if src.is_file():
            _write(dest, src.read_text())


def undo_last(*, tsv: Path = TSV, conf: Path = CONF, backups: Path = BACKUPS,
              reload=sway_reload) -> dict:
    """Put back the most recent backup (taken just before the last change) and reload.
    The backup is consumed, so pressing Undo again goes one step further back."""
    backup = latest_backup(backups)
    if backup is None:
        return {"ok": False, "message": "There is nothing to undo"}
    _restore(backup, Path(tsv), Path(conf))
    ok, out = reload()
    shutil.rmtree(backup, ignore_errors=True)
    return {"ok": ok, "message": "Previous shortcuts restored" if ok else f"Restored the files, but sway did not reload: {out}"}


def read_rows(tsv: Path = TSV) -> list[dict]:
    try:
        return parse_rows(Path(tsv).read_text())
    except OSError:
        return []
