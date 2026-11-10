"""Startup services and idle/lock timers for the Settings app. GUI-free.

Two jobs:
  * list the rice's own user services (state, starts-at-login, restarts) and let
    you restart/start/stop/enable/disable them. WHITELIST ONLY: a unit name that is
    not on STARTUP_UNITS is refused, so this can never touch sshd, NetworkManager
    or anything else. Stopping or disabling a PROTECTED unit (the one that shows
    password prompts, the one that locks the screen) needs an explicit confirmation.
  * read and write ~/.config/rice/idle.conf, which scripts/swayidle-run.sh turns into
    swayidle's timeouts. The validation here mirrors the wrapper's exactly (tested).
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

from .backend_health import RICE_UNITS

STARTUP_UNITS = RICE_UNITS + ("battery-watch.timer",)
ACTIONS = ("restart", "start", "stop", "enable", "disable")

# unit -> what breaks if you stop or disable it (shown in the confirmation dialog)
PROTECTED = {
    "polkit-agent.service":
        "It shows the password dialog for administrator actions. Without it, anything "
        "that asks for a password (installing software, changing the charge limit) "
        "silently fails.",
    "swayidle.service":
        "It locks the screen when you are idle and before the laptop sleeps. Without "
        "it your screen stays unlocked when you walk away.",
}

IDLE_CONF = Path(os.path.expanduser("~/.config/rice/idle.conf"))
DEFAULT_IDLE = {"lock": 10, "off": 15}
_MAX_MINUTES = 240


def _run(cmd: list[str], timeout: int = 20) -> tuple[int, str]:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout + p.stderr)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, str(exc)


# ------------------------------------------------------------------- services
def parse_show(text: str) -> list[dict]:
    """Blocks of KEY=VALUE lines separated by blank lines (one block per unit)."""
    blocks, cur = [], {}
    for line in text.splitlines():
        if not line.strip():
            if cur:
                blocks.append(cur)
                cur = {}
            continue
        key, _sep, value = line.partition("=")
        cur[key] = value
    if cur:
        blocks.append(cur)
    return blocks


def describe(block: dict) -> dict:
    """One display row from a `systemctl show` block."""
    unit = block.get("Id", "")
    state, sub = block.get("ActiveState", "unknown"), block.get("SubState", "")
    try:
        restarts = int(block.get("NRestarts", "0") or 0)
    except ValueError:
        restarts = 0
    return {
        "unit": unit,
        "name": unit.rsplit(".", 1)[0],
        "description": block.get("Description", ""),
        "state": state,
        "sub": sub,
        "running": state == "active",
        "failed": state == "failed",
        "enabled": block.get("UnitFileState", "") in ("enabled", "enabled-runtime"),
        "restarts": restarts,
        "since": block.get("ActiveEnterTimestamp", ""),
        "is_timer": unit.endswith(".timer"),
        "protected": unit in PROTECTED,
    }


def unit_states(units: tuple[str, ...] = STARTUP_UNITS) -> list[dict]:
    """State of every startup unit in one systemctl call (about 30 ms)."""
    _rc, out = _run(["systemctl", "--user", "show", "-p",
                     "Id,Description,ActiveState,SubState,UnitFileState,NRestarts,ActiveEnterTimestamp",
                     *units], timeout=10)
    return [describe(b) for b in parse_show(out) if b.get("Id") in units]


def needs_confirmation(unit: str, action: str) -> str | None:
    """The warning to show before a risky action, or None when it is safe to just do."""
    if unit in PROTECTED and action in ("stop", "disable"):
        return PROTECTED[unit]
    return None


def unit_action(unit: str, action: str) -> tuple[bool, str]:
    """restart/start/stop/enable/disable one of the rice's own user services."""
    if unit not in STARTUP_UNITS:
        return False, f"{unit} is not one of the rice's startup services"
    if action not in ACTIONS:
        return False, f"unknown action {action!r}"
    rc, out = _run(["systemctl", "--user", action, unit], timeout=30)
    return rc == 0, out.strip()


def logs_command(unit: str, terminal: str | None = None) -> list[str] | None:
    """Terminal command that follows this unit's log, or None (unknown unit/no terminal)."""
    term = terminal or shutil.which("kitty")
    if unit not in STARTUP_UNITS or not term:
        return None
    return [term, "--title", f"Log: {unit}", "journalctl", "--user", "-u", unit, "-e", "-f"]


def open_logs_terminal(unit: str) -> bool:
    cmd = logs_command(unit)
    if cmd is None:
        return False
    try:
        subprocess.Popen(cmd, start_new_session=True, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
        return True
    except OSError:
        return False


# ----------------------------------------------------------------- idle timers
_LINE = {"lock": re.compile(r"^LOCK_MINUTES=(\d{1,3})\s*$"),
         "off": re.compile(r"^SCREEN_OFF_MINUTES=(\d{1,3})\s*$")}


def validate_idle(lock: int, off: int) -> tuple[bool, str]:
    """Same rules as scripts/swayidle-run.sh: 0..240 minutes (0 = never), and the
    screen may only turn off AFTER the lock has engaged."""
    for name, v in (("lock", lock), ("screen-off", off)):
        if not isinstance(v, int) or isinstance(v, bool) or not 0 <= v <= _MAX_MINUTES:
            return False, f"The {name} time must be between 0 and {_MAX_MINUTES} minutes"
    if lock > 0 and off > 0 and off <= lock:
        return False, "The screen must turn off later than the lock (after the lock engages)"
    return True, ""


def read_idle(path: Path = IDLE_CONF) -> dict:
    """Current values; anything missing or invalid falls back to the defaults, exactly
    like the wrapper does (the last valid line of each kind wins)."""
    values = dict(DEFAULT_IDLE)
    try:
        for line in Path(path).read_text().splitlines():
            for key, rx in _LINE.items():
                m = rx.match(line)
                if m:
                    values[key] = int(m.group(1))
    except OSError:
        pass
    if not validate_idle(values["lock"], values["off"])[0]:
        return dict(DEFAULT_IDLE)
    return values


def write_idle(lock: int, off: int, path: Path = IDLE_CONF) -> tuple[bool, str]:
    """Validate, then write atomically. Never writes a value the wrapper would reject."""
    ok, msg = validate_idle(lock, off)
    if not ok:
        return False, msg
    from .backend import atomic_write_text
    atomic_write_text(Path(path),
                      "# Written by the Settings app (Startup page). Minutes of inactivity; 0 = never.\n"
                      "# Read by scripts/swayidle-run.sh; only these two exact lines are used.\n"
                      f"LOCK_MINUTES={lock}\nSCREEN_OFF_MINUTES={off}\n")
    return True, ""


def apply_idle(lock: int, off: int, path: Path = IDLE_CONF, restart=unit_action) -> tuple[bool, str]:
    """Save the timers, then restart ONLY swayidle so they take effect."""
    ok, msg = write_idle(lock, off, path)
    if not ok:
        return False, msg
    ok, out = restart("swayidle.service", "restart")
    return ok, "" if ok else f"saved, but swayidle did not restart: {out}"
