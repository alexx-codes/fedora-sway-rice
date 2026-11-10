"""Security facts for the Settings app: what is listening, firewall state, and a
checklist of basic protections. GUI-free, read-only, no root.

Honest limits (the UI repeats them): without root, `ss` only names the programs
that belong to YOU. A listener with no name is owned by another user (often root),
so we show it as "unknown program", never guess.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

_PROC = re.compile(r'\("([^"]+)",pid=(\d+)')


def _run(cmd: list[str], timeout: int = 10) -> tuple[int, str]:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout
    except (OSError, subprocess.TimeoutExpired):
        return 1, ""


# ------------------------------------------------------------- listening ports
def split_address(local: str) -> tuple[str, int | None]:
    """'192.168.1.5:3702' / '[::1]:631' / '127.0.0.53%lo:53' / '*:1716' -> (addr, port)."""
    addr, _sep, port = local.rpartition(":")
    addr = addr.strip("[]").split("%", 1)[0]
    try:
        return addr, int(port)
    except ValueError:
        return addr, None


def exposure(addr: str) -> str:
    """'loopback' (this machine only), 'all' (every network interface) or
    'interface' (one specific network address, usually the LAN)."""
    if addr.startswith("127.") or addr == "::1":
        return "loopback"
    if addr in ("0.0.0.0", "::", "*", ""):
        return "all"
    return "interface"


def parse_ss(text: str) -> list[dict]:
    """Parse `ss -H -tulnp`. IPv4 and IPv6 listeners of the same program/port are merged."""
    merged: dict[tuple, dict] = {}
    for line in text.splitlines():
        cols = line.split(None, 6)
        if len(cols) < 5 or cols[0] not in ("tcp", "udp"):
            continue
        proto, local = cols[0], cols[4]
        addr, port = split_address(local)
        if port is None:
            continue
        m = _PROC.search(cols[6]) if len(cols) > 6 else None
        program, pid = (m.group(1), int(m.group(2))) if m else (None, None)
        key = (proto, port, program, exposure(addr))
        entry = merged.get(key)
        if entry is None:
            merged[key] = {"proto": proto, "port": port, "address": addr,
                           "exposure": exposure(addr), "program": program, "pid": pid}
        elif exposure(addr) == "interface":      # prefer showing a concrete address
            entry["address"] = addr
    return sorted(merged.values(),
                  key=lambda e: ({"all": 0, "interface": 1, "loopback": 2}[e["exposure"]],
                                 e["port"], e["proto"]))


def listening_ports() -> list[dict]:
    _rc, out = _run(["ss", "-H", "-tulnp"])
    return parse_ss(out)


# --------------------------------------------------------------------- firewall
# This app makes NO calls to firewalld at all (no firewall-cmd, no D-Bus).
# Measured on the real machine: firewalld's own polkit rules demand an
# administrator password even for some read-only queries, and it asks through the
# desktop's authentication agent no matter how politely the caller asks. A
# settings page that opens password prompts on its own is unacceptable, so:
#   * "is it running" comes from systemd (no authorisation needed);
#   * zone and service details are shown in a terminal on request, where YOU run
#     sudo and know why you are typing your password.
FIREWALL_SHELL = ('sudo firewall-cmd --list-all; echo; '
                  'echo "Press Enter to close."; read _')


def firewall_status() -> dict:
    """{'available', 'running'} from systemd only."""
    rc, out = _run(["systemctl", "show", "firewalld", "-p", "LoadState", "-p", "ActiveState"])
    props = dict(line.split("=", 1) for line in out.splitlines() if "=" in line)
    return {"available": props.get("LoadState") == "loaded",
            "running": props.get("ActiveState") == "active"}


def firewall_terminal_command(terminal: str | None = None) -> list[str] | None:
    """Command that shows the firewall rules in a terminal (sudo is typed there)."""
    term = terminal or shutil.which("kitty")
    if not term:
        return None
    return [term, "--title", "Firewall rules", "sh", "-c", FIREWALL_SHELL]


def open_firewall_terminal() -> bool:
    cmd = firewall_terminal_command()
    if cmd is None:
        return False
    try:
        subprocess.Popen(cmd, start_new_session=True, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
        return True
    except OSError:
        return False


# --------------------------------------------------------------- basic protections
def has_luks() -> bool:
    return "crypt" in _run(["lsblk", "-rno", "TYPE"])[1].split()


def secure_boot() -> bool | None:
    """True/False from `mokutil --sb-state`, None if it cannot be determined."""
    if shutil.which("mokutil") is None:
        return None
    out = _run(["mokutil", "--sb-state"])[1].lower()
    if "enabled" in out:
        return True
    if "disabled" in out:
        return False
    return None


def selinux_mode(root: Path = Path("/sys/fs/selinux")) -> str | None:
    try:
        return "enforcing" if (root / "enforce").read_text().strip() == "1" else "permissive"
    except OSError:
        return "disabled" if not root.exists() else None


def fingerprint_count(user: str | None = None) -> int | None:
    """Enrolled fingerprints via fprintd, None when fprintd/the reader is unavailable."""
    if shutil.which("fprintd-list") is None:
        return None
    rc, out = _run(["fprintd-list", user or os.environ.get("USER", "")])
    if rc != 0 or "found 0 devices" in out or "No devices" in out:
        return None
    return sum(1 for line in out.splitlines() if re.match(r"\s*- #\d+:", line))


def stale_processes(proc_root: Path = Path("/proc"), uid: int | None = None) -> list[dict]:
    """Your programs still running from a file that has since been deleted or replaced
    (a removed package, or one updated since the program started). They keep running
    the OLD code, and for network programs that can matter."""
    uid = os.getuid() if uid is None else uid
    out = []
    for d in Path(proc_root).iterdir():
        if not d.name.isdigit():
            continue
        try:
            if d.stat().st_uid != uid:
                continue
            exe = os.readlink(d / "exe")
            if not exe.endswith(" (deleted)"):
                continue
            comm = (d / "comm").read_text().strip()
        except OSError:
            continue
        out.append({"pid": int(d.name), "comm": comm, "exe": exe[:-len(" (deleted)")]})
    return sorted(out, key=lambda p: p["comm"])


def stop_stale(pid: int, proc_root: Path = Path("/proc"), kill=os.kill) -> bool:
    """SIGTERM one of YOUR programs that is running from a deleted file.

    Re-verifies everything itself instead of trusting the caller: the process must
    be owned by this user, must not be this program, and its executable must really
    be marked '(deleted)' right now. Returns whether a signal was sent."""
    import signal
    if pid <= 1 or pid == os.getpid():
        return False
    d = Path(proc_root) / str(pid)
    try:
        if d.stat().st_uid != os.getuid():
            return False
        if not os.readlink(d / "exe").endswith(" (deleted)"):
            return False
    except OSError:
        return False
    kill(pid, signal.SIGTERM)
    return True


# ----------------------------------------------------------------- the checklist
def build_checks(facts: dict) -> list[dict]:
    """Turn raw facts into checklist rows. Pure: easy to test.

    Row: {"key", "title", "status": "ok" | "warn" | "info", "detail", "go"}
    where `go` is the sidebar page that helps, or ''."""
    rows = []

    def add(key, title, status, detail, go=""):
        rows.append({"key": key, "title": title, "status": status,
                     "detail": detail, "go": go})

    luks = facts.get("luks")
    add("disk", "Disk encryption", "ok" if luks else "warn",
        "Your disk is encrypted (LUKS)." if luks else
        "No encrypted disk found: anyone with the laptop can read your files.")

    sb = facts.get("secure_boot")
    add("secureboot", "Secure Boot",
        "ok" if sb else "info" if sb is None else "warn",
        "Enabled." if sb else "Could not be determined." if sb is None else
        "Disabled: the firmware will start any bootloader. Turn it on in the firmware "
        "setup (Fedora supports it).")

    se = facts.get("selinux")
    add("selinux", "SELinux", "ok" if se == "enforcing" else "warn" if se else "info",
        {"enforcing": "Enforcing: programs are confined by policy.",
         "permissive": "Permissive: violations are logged but not blocked.",
         "disabled": "Disabled."}.get(se, "Could not be determined."))

    fw = facts.get("firewall") or {}
    if not fw.get("available"):
        add("firewall", "Firewall", "warn", "firewalld is not installed.", "Firewall")
    elif not fw.get("running"):
        add("firewall", "Firewall", "warn", "firewalld is installed but not running.", "Firewall")
    else:
        add("firewall", "Firewall", "ok", "firewalld is running.", "Firewall")

    lock = facts.get("screen_lock")
    add("lock", "Automatic screen lock", "ok" if lock else "warn",
        "swayidle locks the screen after you are idle." if lock else
        "Nothing locks the screen when you walk away.", "Health")

    fingers = facts.get("fingerprints")
    add("fingerprint", "Fingerprint reader", "info" if fingers is None else "ok" if fingers else "info",
        "No fingerprint reader detected." if fingers is None else
        f"{fingers} finger{'s' if fingers != 1 else ''} enrolled." if fingers else
        "Reader present, no fingers enrolled.")

    sec = facts.get("security_updates")
    if sec is None:
        add("updates", "Security updates", "info", "Not checked yet.", "Updates")
    else:
        urgent = sec.get("Critical", 0) + sec.get("Important", 0)
        add("updates", "Security updates", "warn" if urgent else "ok",
            f"{urgent} critical or important update{'s' if urgent != 1 else ''} waiting."
            if urgent else "No critical or important updates waiting.", "Updates")

    exposed = [p for p in facts.get("ports", []) if p["exposure"] != "loopback"]
    add("ports", "Network-facing programs", "warn" if exposed else "ok",
        f"{len(exposed)} listener{'s' if len(exposed) != 1 else ''} reachable from the network."
        if exposed else "Nothing is listening beyond this computer.", "Firewall")

    stale = facts.get("stale", [])
    add("stale", "Old programs still running", "warn" if stale else "ok",
        "Running from a file that no longer exists: " + ", ".join(s["comm"] for s in stale[:5])
        + ("…" if len(stale) > 5 else ".") if stale else
        "Everything running matches what is installed.", "Health")

    backup = facts.get("backup")
    if backup is not None:
        from . import backend_backup
        v = backend_backup.assess(backup)
        add("backup", "Backups", {"backup": "ok", "snapshots": "info", "none": "warn"}[v["level"]],
            v["headline"] + ". " + v["detail"], "Backups")

    return rows


def collect() -> dict:
    """Gather the facts and the checklist (worker thread: a few subprocess calls)."""
    from . import backend_health, backend_updates
    cache = backend_updates.load_cache()
    sec = backend_updates.summarise_security(cache["security"]) if cache and cache.get("security") else None
    ports = listening_ports()
    facts = {
        "luks": has_luks(), "secure_boot": secure_boot(), "selinux": selinux_mode(),
        "firewall": firewall_status(),
        "screen_lock": any(p["comm"] == "swayidle" for p in backend_health.scan_processes()),
        "fingerprints": fingerprint_count(), "security_updates": sec,
        "ports": ports, "stale": stale_processes(),
    }
    try:
        from . import backend_backup
        facts["backup"] = backend_backup.quick_facts()
    except Exception:          # a failed look must never break the whole checklist
        pass
    return {"facts": facts, "checks": build_checks(facts)}
