"""Battery facts for the Power page, read straight from sysfs. GUI-free, no root.

The kernel exposes the battery under /sys/class/power_supply/BAT*. Capacity is
reported either in energy (uWh, most laptops) or charge (uAh); this module
normalises both. All functions take a `root` so tests can point them at a fake tree.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

SYSFS = Path("/sys/class/power_supply")


def _read(path: Path) -> str:
    try:
        return path.read_text().strip()
    except OSError:
        return ""


def _int(path: Path) -> int | None:
    try:
        return int(_read(path))
    except ValueError:
        return None


def find_battery(root: Path = SYSFS) -> Path | None:
    for p in sorted(Path(root).glob("BAT*")):
        return p
    return None


def health_label(pct: float) -> str:
    return ("Excellent" if pct >= 90 else "Good" if pct >= 80
            else "Fair" if pct >= 70 else "Worn")


def format_hours(hours: float | None) -> str:
    """3.33 -> '3 h 20 min'; None or absurd values -> ''."""
    if hours is None or hours <= 0 or hours > 48:
        return ""
    total = round(hours * 60)
    h, m = divmod(total, 60)
    return f"{h} h {m:02d} min" if h else f"{m} min"


def read_battery(root: Path = SYSFS) -> dict | None:
    """Everything the page shows, or None when the machine has no battery."""
    bat = find_battery(root)
    if bat is None:
        return None
    unit = "energy" if (bat / "energy_full").exists() else "charge"
    full, design, now = (_int(bat / f"{unit}_{k}") for k in ("full", "full_design", "now"))

    # power draw in watts: power_now (uW) or current_now (uA) x voltage_now (uV)
    power_uw = _int(bat / "power_now")
    if power_uw is None:
        cur, volt = _int(bat / "current_now"), _int(bat / "voltage_now")
        power_uw = (abs(cur) * volt // 1_000_000) if cur is not None and volt else None
    power_w = abs(power_uw) / 1e6 if power_uw else None

    status = _read(bat / "status") or "Unknown"
    # energy_now/full are in uWh; for charge-based batteries they are uAh and a
    # time estimate would need the voltage, so only offer it for energy-based.
    hours = None
    if unit == "energy" and power_w and power_w >= 0.5 and now is not None and full:
        if status == "Discharging":
            hours = (now / 1e6) / power_w
        elif status == "Charging":
            hours = ((full - now) / 1e6) / power_w

    health = round(100 * full / design, 1) if full and design else None
    start = _int(bat / "charge_control_start_threshold")
    end = _int(bat / "charge_control_end_threshold")
    if end is None:  # some drivers use the older names
        start, end = _int(bat / "charge_start_threshold"), _int(bat / "charge_stop_threshold")
    scale = 1e6 if unit == "energy" else None
    return {
        "name": bat.name,
        "status": status,
        "capacity": _int(bat / "capacity"),
        "cycles": _int(bat / "cycle_count"),
        "full_wh": full / scale if scale and full else None,
        "design_wh": design / scale if scale and design else None,
        "health_pct": health,
        "health_label": health_label(health) if health is not None else "",
        "power_w": power_w,
        "hours": hours,
        "start_threshold": start,
        "end_threshold": end,
        "thresholds_supported": end is not None,
        "manufacturer": _read(bat / "manufacturer"),
        "model": _read(bat / "model_name"),
    }


def describe_charge_limit(start: int | None, end: int | None) -> str:
    """Plain words for the current threshold settings."""
    if end is None:
        return "Not supported by this battery"
    if end >= 100:
        return "No limit: charges to 100%"
    low = f", resumes below {start}%" if start is not None and start < end else ""
    return f"Stops charging at {end}%{low}"


def on_ac(root: Path = SYSFS) -> bool | None:
    """True on mains power, False on battery, None if unknown."""
    for p in sorted(Path(root).glob("A*")):
        v = _int(p / "online")
        if v is not None:
            return bool(v)
    return None


def tlp_active() -> bool:
    try:
        r = subprocess.run(["systemctl", "is-active", "tlp"], capture_output=True,
                           text=True, timeout=5)
        return r.stdout.strip() == "active"
    except (OSError, subprocess.TimeoutExpired):
        return False


# ------------------------------------------------------- charge limit (root helper)
HELPER = "/usr/local/libexec/rice-settings-helper"
POLICY = "/usr/share/polkit-1/actions/dev.rice.settings.helper.policy"
# (label, start, stop); the first is what we recommend for a laptop that is mostly plugged in
LIMIT_PRESETS = (("80% (recommended at a desk)", 75, 80), ("90%", 85, 90), ("70%", 65, 70),
                 ("60%", 55, 60), ("No limit (charge to 100%)", 96, 100))
INSTALL_HELPER_COMMAND = "sudo bash ~/fedora-sway-rice/settings/helper/install-helper.sh"


def helper_installed(helper: str = HELPER, policy: str = POLICY) -> bool:
    """True when BOTH the helper and its polkit policy are installed. File checks only:
    this never runs the helper and never triggers a password prompt."""
    return Path(helper).is_file() and Path(policy).is_file()


def preset_index(start: int | None, end: int | None) -> int | None:
    """Which preset matches the current thresholds, or None for a custom setting."""
    for i, (_label, s, e) in enumerate(LIMIT_PRESETS):
        if e == end and (start is None or s == start or e >= 100):
            return i
    return None


def set_charge_limit(start: int, end: int, helper: str = HELPER, run=subprocess.run,
                     policy: str = POLICY) -> tuple[bool, str]:
    """Ask the root helper (through pkexec) to set the limit. A password prompt appears,
    so call this ONLY from an explicit button press and on a worker thread. Integers are
    re-checked here as well as in the helper."""
    for v in (start, end):
        if not isinstance(v, int) or isinstance(v, bool):
            return False, "Limits must be whole numbers"
    if not (0 <= start <= 99 and 50 <= end <= 100 and start < end):
        return False, "Start must be below stop, and stop between 50 and 100"
    if not helper_installed(helper, policy):
        return False, f"The helper is not installed. Run: {INSTALL_HELPER_COMMAND}"
    try:
        p = run(["pkexec", helper, "set-charge-limit", str(start), str(end)],
                capture_output=True, text=True, timeout=180)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, str(exc)
    if p.returncode == 0:
        return True, ""
    if p.returncode in (126, 127):       # pkexec: dialog dismissed / not authorised
        return False, "Cancelled: no password was given"
    return False, (p.stderr or p.stdout).strip() or f"helper exited with {p.returncode}"
