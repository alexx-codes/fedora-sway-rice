"""System health checks for the Settings app's Health page. GUI-free and testable.

Three questions, answered without root:
  1. Is any service failed?                (systemctl --failed, user and system)
  2. Is anything running twice that should run once?   (reads /proc directly)
  3. What keeps going wrong in the logs?   (journalctl -p err for this boot)

Safety rules for the two actions this module can perform:
  * restart_unit() only touches units on RICE_UNITS (the rice's own services).
  * stop_stray() only stops a duplicate that sway (not systemd) started, only
    after RE-SCANNING /proc itself (it never trusts a pid handed over by the UI),
    and never when that would leave zero copies running.
"""
from __future__ import annotations

import json
import os
import signal
import subprocess
from pathlib import Path

# Programs that must have exactly one instance. (wl-paste is deliberately NOT here:
# two copies are expected, one watching text and one watching images for cliphist.)
SINGLETONS = ("swaybg", "waybar", "swaync", "qs", "swayidle", "autotiling")

# The rice's own user services; the only units this module will ever restart.
RICE_UNITS = (
    "waybar.service", "quickshell.service", "swaync.service", "swayidle.service",
    "wallpaper-daemon.service", "polkit-agent.service", "autotiling.service",
    "cliphist-text.service", "cliphist-image.service",
)

# Log messages that are known to be harmless on this hardware or setup.
KNOWN_BENIGN = (
    "TDX not supported by the host platform",
    "a password is required",
    "btd_adv_monitor_power_down",
    "gkr-pam: unable to locate daemon control file",
    "key not allowed",
    "SMBus is busy, can't use it",          # Intel i801 chipset, common on ThinkPads
    "unrecognized JEDEC id bytes",          # firmware flash chip probe
)

# Plain-language hints for recurring messages: (substring, hint).
HINTS = (
    ("Ignoring duplicate name 'org.freedesktop.Notifications'",
     "Several notification daemons are installed; swaync owns the name, so this is "
     "harmless but noisy. Removing the unused ones silences it."),
    ("is not a problem directory", "abrt found a stale crash-report folder."),
    ("kglobalaccel", "A KDE service started in a Sway session; it is not needed here."),
)


def run(cmd: list[str], timeout: int = 15) -> tuple[int, str]:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout
    except (OSError, subprocess.TimeoutExpired):
        return 1, ""


# ------------------------------------------------------------------ failed units
def parse_failed(output: str, scope: str) -> list[dict]:
    """Parse `systemctl --failed --no-legend --plain` output."""
    units = []
    for line in output.splitlines():
        parts = line.split(None, 4)
        if len(parts) >= 4 and parts[0].endswith((".service", ".socket", ".timer", ".mount")):
            units.append({"unit": parts[0], "scope": scope,
                          "description": parts[4] if len(parts) > 4 else ""})
    return units


def failed_units() -> list[dict]:
    out = []
    for scope, args in (("user", ["--user"]), ("system", [])):
        _rc, text = run(["systemctl", *args, "--failed", "--no-legend", "--plain"])
        out += parse_failed(text, scope)
    return out


# ------------------------------------------------------------------- processes
def parse_stat(text: str) -> tuple[str, int, int] | None:
    """'1234 (waybar) S 1 ...' -> (comm, ppid, starttime). comm may contain spaces
    or parentheses, so split on the LAST ')'."""
    head, sep, tail = text.rpartition(")")
    if not sep or "(" not in head:
        return None
    comm = head.split("(", 1)[1]
    fields = tail.split()
    try:
        return comm, int(fields[1]), int(fields[19])
    except (IndexError, ValueError):
        return None


def scan_processes(proc_root: Path = Path("/proc")) -> list[dict]:
    """Every process: pid, ppid, comm, args, uid, started (clock ticks since boot)."""
    procs = []
    for d in proc_root.iterdir():
        if not d.name.isdigit():
            continue
        try:
            parsed = parse_stat((d / "stat").read_text())
            if parsed is None:
                continue
            comm, ppid, started = parsed
            args = (d / "cmdline").read_bytes().replace(b"\0", b" ").decode(
                "utf-8", "replace").strip()
            procs.append({"pid": int(d.name), "ppid": ppid, "comm": comm,
                          "args": args or comm, "uid": d.stat().st_uid,
                          "started": started})
        except OSError:
            continue  # the process exited while we looked
    return procs


def find_duplicates(procs: list[dict], singletons: tuple[str, ...] = SINGLETONS,
                    uid: int | None = None) -> list[dict]:
    """Singleton programs with more than one copy for this user.

    Each result: {"name", "pids", "stray"}. `stray` lists the copies whose parent is
    NOT systemd (for example one that sway started itself); it is empty when all
    copies are service-managed, because then there is no safe one to blame.
    """
    uid = os.getuid() if uid is None else uid
    comm_of = {p["pid"]: p["comm"] for p in procs}
    result = []
    for name in singletons:
        mine = [p for p in procs if p["comm"] == name and p["uid"] == uid]
        if len(mine) < 2:
            continue
        stray = [p["pid"] for p in mine if comm_of.get(p["ppid"]) != "systemd"]
        result.append({"name": name, "pids": sorted(p["pid"] for p in mine),
                       "stray": sorted(stray)})
    return result


def stop_stray(name: str, scan=scan_processes, kill=os.kill) -> list[int]:
    """SIGTERM the stray copies of singleton `name`. Returns the pids signalled.

    Re-scans /proc itself and refuses unless: the name is on the singleton list,
    there really are duplicates, and at least one non-stray copy would remain."""
    if name not in SINGLETONS:
        raise ValueError(f"{name!r} is not a managed singleton")
    for dup in find_duplicates(scan()):
        if dup["name"] != name:
            continue
        stray = dup["stray"]
        if not stray or len(stray) >= len(dup["pids"]):
            return []     # nothing safe to stop: no stray, or it would stop them all
        for pid in stray:
            kill(pid, signal.SIGTERM)
        return stray
    return []


# --------------------------------------------------------------------- journal
def _text(value) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list):                       # journald encodes binary as bytes
        try:
            return bytes(value).decode("utf-8", "replace")
        except (TypeError, ValueError):
            return ""
    return "" if value is None else str(value)


def group_errors(entries: list[dict]) -> list[dict]:
    """Collapse raw journal entries into one row per source: count, latest message,
    a hint if we recognise it, and whether it is known to be harmless."""
    groups: dict[str, dict] = {}
    for e in entries:
        who = (e.get("_SYSTEMD_USER_UNIT") or e.get("_SYSTEMD_UNIT")
               or e.get("SYSLOG_IDENTIFIER") or e.get("_COMM") or "unknown")
        msg = _text(e.get("MESSAGE")).strip()
        g = groups.setdefault(who, {"source": who, "count": 0, "message": msg,
                                    "benign": True})
        g["count"] += 1
        g["message"] = msg                              # keep the most recent
        # a source is only "known harmless" if EVERY message from it is
        g["benign"] = g["benign"] and any(b in msg for b in KNOWN_BENIGN)
    out = []
    for g in groups.values():
        g["hint"] = next((h for s, h in HINTS if s in g["message"]), "")
        out.append(g)
    return sorted(out, key=lambda g: (g["benign"], -g["count"], g["source"]))


def journal_errors(limit: int = 400) -> list[dict]:
    """This boot's error-level log entries, grouped (see group_errors)."""
    _rc, text = run(["journalctl", "-b", "-p", "err", "--no-pager", "-o", "json",
                     "-n", str(limit)], timeout=20)
    entries = []
    for line in text.splitlines():
        try:
            entries.append(json.loads(line))
        except ValueError:
            continue
    return group_errors(entries)


# --------------------------------------------------------------------- actions
def restart_unit(unit: str) -> tuple[bool, str]:
    """Restart one of the rice's own user services (whitelist only)."""
    if unit not in RICE_UNITS:
        return False, f"{unit} is not one of the rice services"
    rc, out = run(["systemctl", "--user", "restart", unit], timeout=30)
    return rc == 0, out.strip()


# ------------------------------------------------------------------ whole report
def build_report(failed: list[dict], dups: list[dict], errors: list[dict]) -> dict:
    """Turn raw results into what the page shows.

    {"issues": [row...], "errors": [error groups], "ok": bool}; every issue row is
    {"key", "kind", "title", "subtitle", "action"} with action None or
    ("restart", unit) / ("stop_stray", name)."""
    issues = []
    for f in failed:
        restartable = f["scope"] == "user" and f["unit"] in RICE_UNITS
        issues.append({"key": f"failed:{f['scope']}:{f['unit']}", "kind": "failed",
                       "title": f"{f['unit']} failed",
                       "subtitle": f"{f['scope']} service" + (f" · {f['description']}"
                                                              if f["description"] else ""),
                       "action": ("restart", f["unit"]) if restartable else None})
    for d in dups:
        sub = f"{len(d['pids'])} copies running (pids {', '.join(map(str, d['pids']))})"
        if d["stray"]:
            sub += f"; started by sway, not by a service: {', '.join(map(str, d['stray']))}"
        issues.append({"key": f"dup:{d['name']}", "kind": "duplicate",
                       "title": f"{d['name']} is running twice", "subtitle": sub,
                       "action": ("stop_stray", d["name"]) if d["stray"] else None})
    real = [e for e in errors if not e["benign"]]
    return {"issues": issues, "errors": errors, "ok": not issues,
            "error_groups": len(real)}


def collect() -> dict:
    """Run all three checks (call from a worker thread: journalctl takes a moment)."""
    return build_report(failed_units(), find_duplicates(scan_processes()), journal_errors())
