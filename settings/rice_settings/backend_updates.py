"""Pending software updates for the Settings app: counts and lists, never installs.

Everything here is read-only and needs no root:
  dnf check-update             packages that can be upgraded
  dnf updateinfo list --security   security advisories that apply to this machine
  flatpak remote-ls --updates  Flatpak apps with updates
The three commands take about 2 s, 1.5 s and 5 s, so collect() runs them in
parallel and the page shows the cached result from the last check first.

Installing is deliberately NOT done here: the page opens `sudo dnf upgrade` in a
terminal where you read the list and type your own password.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

CACHE = Path(os.path.expanduser("~/.cache/rice-settings/updates.json"))
SEVERITY_ORDER = {"Critical": 0, "Important": 1, "Moderate": 2, "Low": 3}
_PKG = re.compile(r"^(\S+)\.(x86_64|noarch|i686|aarch64|src|armv7hl|ppc64le|s390x)\s+(\S+)\s+(\S+)\s*$")
_ADVISORY = re.compile(r"^(\S+)\s+security\s+(\S+)\s+(\S+)")


def _run(cmd: list[str], timeout: int = 60) -> tuple[int, str]:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout
    except (OSError, subprocess.TimeoutExpired):
        return 1, ""


# ----------------------------------------------------------------- parsers
def parse_check_update(text: str) -> list[dict]:
    """dnf5 'check-update': one 'name.arch  version  repo' line per package; section
    headers such as 'Upgrades' are ignored."""
    out = []
    for line in text.splitlines():
        m = _PKG.match(line)
        if m:
            out.append({"name": m.group(1), "arch": m.group(2),
                        "version": m.group(3), "repo": m.group(4)})
    return out


def parse_security(text: str) -> list[dict]:
    """'updateinfo list --security': 'FEDORA-... security Critical  pkg-nevra  date'.
    One entry per advisory (an advisory can list several packages)."""
    seen: dict[str, dict] = {}
    for line in text.splitlines():
        m = _ADVISORY.match(line.strip())
        if not m:
            continue
        adv, severity, package = m.groups()
        seen.setdefault(adv, {"id": adv, "severity": severity, "package": package})
    return sorted(seen.values(),
                  key=lambda a: (SEVERITY_ORDER.get(a["severity"], 9), a["package"]))


def parse_flatpak(text: str) -> list[dict]:
    """'flatpak remote-ls --updates --columns=name,application' (tab separated)."""
    out = []
    for line in text.splitlines():
        parts = line.split("\t")
        if len(parts) >= 2 and parts[1].strip():
            out.append({"name": parts[0].strip(), "app_id": parts[1].strip()})
    return out


def summarise_security(advisories: list[dict]) -> dict:
    counts: dict[str, int] = {}
    for a in advisories:
        counts[a["severity"]] = counts.get(a["severity"], 0) + 1
    return counts


# ----------------------------------------------------------------- checks
def collect() -> dict:
    """Run the three checks in parallel. Call from a worker thread."""
    jobs = {
        "dnf": (["dnf", "check-update", "--quiet"], parse_check_update),
        "security": (["dnf", "updateinfo", "list", "--security", "--quiet"], parse_security),
        "flatpak": (["flatpak", "remote-ls", "--updates", "--columns=name,application"],
                    parse_flatpak),
    }

    def work(item):
        key, (cmd, parser) = item
        if shutil.which(cmd[0]) is None:
            return key, None
        _rc, out = _run(cmd)
        return key, parser(out)      # dnf check-update exits 100 when updates exist

    with ThreadPoolExecutor(max_workers=3) as pool:
        results = dict(pool.map(work, jobs.items()))
    result = {"checked": time.time(), "dnf": results["dnf"], "security": results["security"],
              "flatpak": results["flatpak"]}
    return result


def save_cache(result: dict, path: Path = CACHE) -> None:
    from .backend import atomic_write_text
    atomic_write_text(Path(path), json.dumps(result))


def load_cache(path: Path = CACHE) -> dict | None:
    try:
        data = json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and "checked" in data else None


def describe_age(checked: float, now: float | None = None) -> str:
    """'just now', '5 min ago', '3 h ago', '2 days ago'."""
    secs = max(0, (now if now is not None else time.time()) - checked)
    if secs < 60:
        return "just now"
    if secs < 3600:
        return f"{int(secs // 60)} min ago"
    if secs < 86400:
        return f"{int(secs // 3600)} h ago"
    return f"{int(secs // 86400)} days ago"


# ----------------------------------------------------------------- the upgrade
UPGRADE_SHELL = ('sudo dnf upgrade --refresh; echo; '
                 'echo "Finished. Press Enter to close."; read _')


def upgrade_command(terminal: str | None = None) -> list[str] | None:
    """Command that opens the upgrade in a terminal, or None if no terminal is
    installed. The user reads the package list and types their own password."""
    term = terminal or shutil.which("kitty")
    if not term:
        return None
    return [term, "--title", "Software update", "sh", "-c", UPGRADE_SHELL]


def open_upgrade_terminal() -> bool:
    cmd = upgrade_command()
    if cmd is None:
        return False
    try:
        subprocess.Popen(cmd, start_new_session=True, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
        return True
    except OSError:
        return False
