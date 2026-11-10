"""Backups and snapshots: what protects your data today? Read-only, no root. GUI-free.

Two ideas people mix up:
  * A SNAPSHOT is an instant, space-saving copy of a folder tree kept ON THE SAME DISK
    (btrfs does this natively). Great for "undo my last change" or a bad update. It
    does NOT survive the disk dying, the laptop being lost or stolen, or ransomware
    that reaches the disk.
  * A BACKUP is a copy on a DIFFERENT device (external drive, another computer, cloud).
    Only a backup answers "my laptop is gone".

This module only LOOKS: mounts, free space, which tools are installed, whether a
schedule exists, whether an external drive is attached. It never runs sudo, pkexec or
any tool that writes. It cannot prove a backup actually succeeded; it says so.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

SNAPSHOT_TOOLS = ("snapper", "timeshift", "btrbk")
BACKUP_TOOLS = ("restic", "borg", "kopia", "duplicity", "rsnapshot")
TIMER_WORDS = ("snapper", "timeshift", "btrbk", "restic", "borg", "kopia", "duplicity",
               "rsnapshot", "backup")
SNAPSHOT_DIRS = ("/.snapshots", "/home/.snapshots")


def _run(cmd: list[str], timeout: int = 8) -> str:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.stdout if p.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


# ------------------------------------------------------------------ filesystems
def parse_mountinfo(text: str, targets=("/", "/home")) -> dict[str, dict]:
    """{target: {'fstype', 'subvol', 'source'}} from /proc/self/mountinfo text.
    Field layout: ... mountpoint(5) opts(6) [optional fields] '-' fstype source super-opts."""
    out: dict[str, dict] = {}
    for line in text.splitlines():
        left, sep, right = line.partition(" - ")
        if not sep:
            continue
        lf, rf = left.split(), right.split()
        if len(lf) < 5 or len(rf) < 3 or lf[4] not in targets:
            continue
        m = re.search(r"(?:^|,)subvol=([^,]+)", rf[2])
        out[lf[4]] = {"fstype": rf[0], "source": rf[1], "subvol": m.group(1) if m else ""}
    return out


def parse_btrfs_df(text: str) -> dict[str, dict]:
    """'Data, single: total=166.01GiB, used=156.80GiB' -> {'Data': {'total': 'x', 'used': 'y'}}."""
    out = {}
    for m in re.finditer(r"^(\w+), \w+: total=(\S+), used=(\S+)\s*$", text, re.M):
        out[m.group(1)] = {"total": m.group(2), "used": m.group(3)}
    return out


def disk_space(path: str = "/") -> dict:
    u = shutil.disk_usage(path)
    return {"total": u.total, "used": u.used, "free": u.free,
            "used_pct": round(100 * u.used / u.total) if u.total else 0}


def human_bytes(n: float) -> str:
    """1536 -> '1.5 KiB'; 336639266816 -> '314 GiB' (one decimal below 100)."""
    for unit in ("B", "KiB", "MiB", "GiB"):
        if n < 1024:
            return f"{n:.0f} {unit}" if unit == "B" or n >= 100 else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.0f} TiB" if n >= 100 else f"{n:.1f} TiB"


# ------------------------------------------------------------------ tools / schedules
def detect_tools(which=shutil.which) -> dict[str, list[str]]:
    return {"snapshot": [t for t in SNAPSHOT_TOOLS if which(t)],
            "backup": [t for t in BACKUP_TOOLS if which(t)]}


def parse_timers(text: str) -> list[str]:
    """Names of backup/snapshot-looking timers from `systemctl list-timers --all` output."""
    names = []
    for token in re.findall(r"\b([\w@:.\\-]+\.timer)\b", text):
        if any(w in token.lower() for w in TIMER_WORDS) and token not in names:
            names.append(token)
    return names


def find_timers() -> list[str]:
    names = parse_timers(_run(["systemctl", "list-timers", "--all", "--no-legend", "--plain"]))
    for n in parse_timers(_run(["systemctl", "--user", "list-timers", "--all", "--no-legend", "--plain"])):
        if n not in names:
            names.append(n)
    return names


def snapshot_dirs(paths=SNAPSHOT_DIRS) -> list[dict]:
    """Snapshot folders that exist; 'count' is None when we are not allowed to list them
    (snapper's folders are root-only, which is normal)."""
    found = []
    for p in paths:
        path = Path(p)
        if path.is_dir():
            try:
                count = sum(1 for _ in path.iterdir())
            except OSError:
                count = None
            found.append({"path": p, "count": count})
    return found


# ------------------------------------------------------------------ external drives
def parse_external_drives(lsblk_json: str) -> list[dict]:
    """Partitions that look like removable/USB storage, from `lsblk -J` output.
    {'name','size','label','fstype','mounted'}. Never includes the system disk."""
    try:
        data = json.loads(lsblk_json)
    except (ValueError, TypeError):
        return []
    found = []

    def walk(dev, inherited_ext):
        ext = inherited_ext or str(dev.get("tran") or "") == "usb" or bool(dev.get("rm"))
        if ext and dev.get("type") in ("part", "disk") and dev.get("fstype") not in (None, "", "swap"):
            found.append({"name": dev.get("name", ""), "size": dev.get("size", ""),
                          "label": dev.get("label") or "", "fstype": dev.get("fstype") or "",
                          "mounted": dev.get("mountpoint") or ""})
        for child in dev.get("children") or []:
            walk(child, ext)

    for d in data.get("blockdevices", []):
        walk(d, False)
    return found


def external_drives() -> list[dict]:
    return parse_external_drives(_run(["lsblk", "-J", "-o", "NAME,SIZE,TYPE,FSTYPE,LABEL,MOUNTPOINT,RM,TRAN"]))


# ------------------------------------------------------------------ the verdict
def assess(facts: dict) -> dict:
    """Plain-language verdict from raw facts. Pure.

    level: 'none'      nothing protects the data
           'snapshots' snapshots exist (or are scheduled) but nothing off-disk
           'backup'    a backup tool exists AND is scheduled (we cannot verify it ran)"""
    tools, timers, dirs = facts["tools"], facts["timers"], facts["snapshot_dirs"]
    scheduled_snapshots = any(t in tools["snapshot"] for t in ("snapper", "timeshift")) and bool(timers)
    has_snapshots = bool(dirs) or scheduled_snapshots
    has_backup = bool(tools["backup"]) and bool(timers)
    if has_backup:
        level, headline = "backup", "A backup tool is scheduled"
        detail = ("Settings cannot check that it actually succeeds. Look at its last log, and "
                  "once in a while try to restore one file.")
    elif has_snapshots:
        level, headline = "snapshots", "Snapshots only: not a backup yet"
        detail = ("Snapshots live on the same disk. They protect against mistakes, not against "
                  "a dead, lost or stolen laptop.")
    else:
        level, headline = "none", "Nothing protects your files yet"
        detail = "If this disk fails or the laptop is lost, your files and work are gone."
    return {"level": level, "headline": headline, "detail": detail}


def advice(facts: dict) -> list[dict]:
    """Copyable next steps: [{'title','why','command'}]. These are SHOWN, never run."""
    steps = []
    mounts, tools = facts["mounts"], facts["tools"]
    btrfs_targets = [(t, m) for t, m in mounts.items() if m["fstype"] == "btrfs"]
    if btrfs_targets and "snapper" not in tools["snapshot"] and "timeshift" not in tools["snapshot"]:
        steps.append({"title": "Add automatic snapshots (undo button)",
                      "why": "Your disk is btrfs, so snapshots are nearly free. Snapper takes "
                             "them on a schedule and cleans old ones.",
                      "command": "sudo dnf install snapper"})
    if "snapper" in tools["snapshot"] and not facts["snapshot_dirs"]:
        for target, m in btrfs_targets:
            name = "root" if target == "/" else target.strip("/").replace("/", "_")
            steps.append({"title": f"Create a snapshot configuration for {target}",
                          "why": "Snapper does nothing until each folder tree has a configuration.",
                          "command": f"sudo snapper -c {name} create-config {target}"})
    if not tools["backup"]:
        steps.append({"title": "Add a real backup to an external drive",
                      "why": "restic makes encrypted, deduplicated backups, so a lost laptop "
                             "does not mean lost files. Choose a drive and a passphrase you will keep.",
                      "command": "sudo dnf install restic"})
    return steps


def quick_facts() -> dict:
    """The cheap facts (files and two short commands): safe for the Security checklist."""
    try:
        mounts = parse_mountinfo(Path("/proc/self/mountinfo").read_text())
    except OSError:
        mounts = {}
    return {"mounts": mounts, "tools": detect_tools(), "timers": find_timers(),
            "snapshot_dirs": snapshot_dirs()}


def collect() -> dict:
    """Everything the page needs (worker thread, about 100 ms)."""
    facts = quick_facts()
    facts["space"] = disk_space("/")
    facts["btrfs"] = parse_btrfs_df(_run(["btrfs", "filesystem", "df", "/"], timeout=5))
    facts["drives"] = external_drives()
    facts["verdict"] = assess(facts)
    facts["advice"] = advice(facts)
    return facts
