"""Night light: warm the screen colour in the evening (wlsunset), GUI-free.

Why: blue-rich light late in the evening can make it harder to wind down; many
people prefer a warmer screen at night. wlsunset changes the colour of the whole
screen between a sunset and a sunrise time you choose (no location needed, which
is also better for privacy than "follow the real sun").

Moving parts:
  * ~/.config/rice/nightlight.conf  written here (atomic), parsed (never sourced)
    by scripts/nightlight-run.sh, which has the same validation rules (a test pins
    that the two agree);
  * nightlight.service  the user unit that runs the wrapper; NOT enabled until the
    user switches it on; only this one unit is ever touched;
  * wlsunset  must be installed (`sudo dnf install wlsunset`); until it is, the page
    shows the command and changes nothing.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

CONF = Path(os.path.expanduser("~/.config/rice/nightlight.conf"))
UNIT = "nightlight.service"
DEFAULTS = {"temp": 3400, "sunset": "20:00", "sunrise": "07:00"}
TEMP_MIN, TEMP_MAX = 1000, 6500
INSTALL_COMMAND = "sudo dnf install wlsunset"

_HHMM = r"(?:[01][0-9]|2[0-3]):[0-5][0-9]"
_LINES = {"temp": re.compile(r"^NIGHT_TEMP=(\d{4})\s*$"),
          "sunset": re.compile(rf"^SUNSET=({_HHMM})\s*$"),
          "sunrise": re.compile(rf"^SUNRISE=({_HHMM})\s*$")}


def installed() -> bool:
    return shutil.which("wlsunset") is not None


def validate(temp: int, sunset: str, sunrise: str) -> tuple[bool, str]:
    """Same rules as scripts/nightlight-run.sh."""
    if not isinstance(temp, int) or isinstance(temp, bool) or not TEMP_MIN <= temp <= TEMP_MAX:
        return False, f"Colour temperature must be between {TEMP_MIN} and {TEMP_MAX} K"
    for label, v in (("sunset", sunset), ("sunrise", sunrise)):
        if not isinstance(v, str) or not re.fullmatch(_HHMM, v):
            return False, f"The {label} time must look like 20:00"
    if sunset == sunrise:
        return False, "Sunset and sunrise must be different times"
    return True, ""


def read_conf(path: Path = CONF) -> dict:
    """Current values; anything missing/invalid falls back to the defaults, like the wrapper."""
    values = dict(DEFAULTS)
    try:
        for line in Path(path).read_text().splitlines():
            for key, rx in _LINES.items():
                m = rx.match(line)
                if m:
                    values[key] = int(m.group(1)) if key == "temp" else m.group(1)
    except OSError:
        pass
    if not validate(values["temp"], values["sunset"], values["sunrise"])[0]:
        return dict(DEFAULTS)
    return values


def write_conf(temp: int, sunset: str, sunrise: str, path: Path = CONF) -> tuple[bool, str]:
    ok, msg = validate(temp, sunset, sunrise)
    if not ok:
        return False, msg
    from .backend import atomic_write_text
    atomic_write_text(Path(path),
                      "# Written by the Settings app (Night light page).\n"
                      "# Read by scripts/nightlight-run.sh; only these exact lines are used.\n"
                      f"NIGHT_TEMP={temp}\nSUNSET={sunset}\nSUNRISE={sunrise}\n")
    return True, ""


def describe_temp(temp: int) -> str:
    if temp >= 5000:
        return "slightly warm"
    if temp >= 3800:
        return "warm"
    if temp >= 2800:
        return "very warm"
    return "deep amber"


# ---------------------------------------------------------------- the unit
def _systemctl(*args: str, timeout: int = 20) -> tuple[int, str]:
    try:
        p = subprocess.run(["systemctl", "--user", *args], capture_output=True, text=True,
                           timeout=timeout)
        return p.returncode, (p.stdout + p.stderr).strip()
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, str(exc)


def unit_installed() -> bool:
    return (Path.home() / ".config/systemd/user" / UNIT).is_file()


def status() -> dict:
    """{'installed' (wlsunset), 'unit' (unit file present), 'enabled', 'active'}."""
    have_unit = unit_installed()
    enabled = active = False
    if have_unit:
        enabled = _systemctl("is-enabled", UNIT)[1] == "enabled"
        active = _systemctl("is-active", UNIT)[1] == "active"
    return {"installed": installed(), "unit": have_unit, "enabled": enabled, "active": active}


def set_enabled(on: bool, run=_systemctl) -> tuple[bool, str]:
    """Switch night light on/off at login AND now. Refuses when wlsunset or the unit
    is missing, so nothing is ever enabled that cannot run."""
    if on and not installed():
        return False, f"wlsunset is not installed. Run: {INSTALL_COMMAND}"
    if not unit_installed():
        return False, "The night light service file is not installed"
    code, out = run("enable" if on else "disable", "--now", UNIT)
    return code == 0, "" if code == 0 else out


def apply(temp: int, sunset: str, sunrise: str, path: Path = CONF,
          is_active=lambda: status()["active"], run=_systemctl) -> tuple[bool, str]:
    """Save the settings; restart ONLY the night light unit if it is running."""
    ok, msg = write_conf(temp, sunset, sunrise, path)
    if not ok:
        return False, msg
    if is_active():
        code, out = run("restart", UNIT)
        if code != 0:
            return False, f"saved, but the service did not restart: {out}"
    return True, ""
