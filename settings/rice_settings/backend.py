"""Backend logic for the Settings app — deliberately GUI-free.

Everything that reads state, writes settings, or shells out lives here and
imports nothing from GTK. That is what makes it unit-testable without a
display, which matters because a container has no display and an untested
settings app is exactly how you end up with a settings app that corrupts
your config.

Design rules:
  * Never reimplement what a script already does. The contrast gate lives in
    theme-gen.py; nothing here duplicates it.
  * All persistence goes to ~/.config/rice/settings.conf, which sway includes
    last and install.sh never overwrites.
  * sway rejects trailing "#" comments on a command line, so written lines
    never carry one. (Learned the hard way — plain `sway --validate` does not
    catch it inside an included file.)
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

HOME = Path(os.path.expanduser("~"))
RICE = HOME / ".config" / "rice"
SETTINGS = RICE / "settings.conf"
SCRIPTS = RICE / "scripts"

HEADER = """\
# Runtime overrides, written by the Settings app ($mod+Shift+S).
# Included last by ~/.config/sway/config, so anything here wins over the
# generated defaults. install.sh never touches this file.
#
# Syntax note: sway does NOT accept a trailing "#" comment on a command line.
# Put comments on their own line. Validate edits with:
#   ~/.config/rice/scripts/validate-config.sh
"""

# Marker delimiting the region this app owns, so hand-written lines outside
# it survive untouched.
BEGIN = "# >>> rice-settings managed >>>"
END = "# <<< rice-settings managed <<<"


def run(cmd: list[str], timeout: int = 10) -> tuple[int, str]:
    """Run a command, returning (returncode, combined output). Never raises."""
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout + p.stderr).strip()
    except FileNotFoundError:
        return 127, f"{cmd[0]}: not installed"
    except subprocess.TimeoutExpired:
        return 124, f"{cmd[0]}: timed out"
    except OSError as e:
        return 1, str(e)


def has(binary: str) -> bool:
    return shutil.which(binary) is not None


# ---------------------------------------------------------------- settings io
def read_managed(path: Path = SETTINGS) -> dict[str, str]:
    """Parse the managed block into {key: full sway line}."""
    if not path.is_file():
        return {}
    text = path.read_text()
    if BEGIN not in text or END not in text:
        return {}
    block = text.split(BEGIN, 1)[1].split(END, 1)[0]
    out: dict[str, str] = {}
    for line in block.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        out[_key_for(line)] = line
    return out


def _key_for(line: str) -> str:
    """Identity of a setting, so rewriting one doesn't duplicate it.

    'output eDP-1 scale 2' and 'output eDP-1 scale 1.5' must collide;
    'output eDP-1 scale 2' and 'output eDP-1 transform 90' must not;
    'output eDP-1 enable' and 'output eDP-1 disable' are the same knob and
    must collide, not both linger in the block.
    """
    parts = line.split()
    if parts and parts[0] in ("output", "input"):
        if (parts[0] == "output" and len(parts) > 2
                and parts[2] in ("enable", "disable")):
            return f"output {parts[1]} enable"
        # <cmd> <device> <property>
        return " ".join(parts[:3])
    if parts and parts[0] == "seat":
        return " ".join(parts[:3])
    return parts[0] if parts else line


def write_managed(entries: dict[str, str], path: Path = SETTINGS) -> None:
    """Rewrite only the managed block, preserving anything outside it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    existing = path.read_text() if path.is_file() else ""

    if BEGIN in existing and END in existing:
        before = existing.split(BEGIN, 1)[0]
        after = existing.split(END, 1)[1]
    else:
        before = existing if existing.strip() else HEADER
        if not before.endswith("\n"):
            before += "\n"
        after = ""

    body = "\n".join(entries[k] for k in sorted(entries)) if entries else ""
    block = f"{BEGIN}\n{body}\n{END}" if body else f"{BEGIN}\n{END}"
    atomic_write_text(path, f"{before}{block}{after}")


def atomic_write_text(path: Path, text: str) -> None:
    """Replace `path` with `text` so a reader never sees a half-written file.

    Analogy: don't erase the whiteboard and rewrite it while someone is
    reading it. Write the new version on a fresh sheet next to it, then swap the
    sheets in one step. On POSIX, os.replace() of two files in the same directory
    is atomic: sway (or a crash, or a power cut) sees the old file or the new
    one, never a mixture.

    Steps: temp file in the SAME directory (rename across filesystems is not
    atomic) -> write -> fsync (data is on disk before the swap) -> keep the old
    file's permissions -> os.replace -> fsync the directory (the swap itself is
    durable). The temp file is removed if anything fails.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = path.stat().st_mode & 0o7777 if path.exists() else 0o644
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp",
                               dir=path.parent)
    try:
        with os.fdopen(fd, "w") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    try:  # best effort: make the rename itself durable
        dfd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
    except OSError:
        pass


def validate_directives(lines: list[str]) -> tuple[bool, str]:
    """Ask the real sway parser whether these directives are acceptable.

    `sway --validate` does NOT report errors inside included files (see the
    note in HEADER), so we validate the lines on their own in a throwaway
    config. Returns (True, "") when sway is not installed: absence of the
    checker must not block saving, and the live `swaymsg` apply has already
    been accepted by the running sway in that case.
    """
    if not has("sway"):
        return True, ""
    with tempfile.NamedTemporaryFile("w", suffix=".conf", delete=False) as f:
        f.write("set $mod Mod4\n" + "\n".join(lines) + "\n")
        probe = f.name
    env = {"XDG_RUNTIME_DIR": "/tmp", "WLR_BACKENDS": "headless",
           "WLR_RENDERER": "pixman", "PATH": "/usr/bin:/bin", "HOME": str(HOME)}
    try:
        p = subprocess.run(["sway", "--validate", "--config", probe],
                           capture_output=True, text=True, env=env, timeout=10)
    except (OSError, subprocess.TimeoutExpired) as e:
        return True, f"validator unavailable: {e}"
    finally:
        Path(probe).unlink(missing_ok=True)
    bad = [ln for ln in (p.stdout + p.stderr).splitlines()
           if "sway/config.c" in ln]
    return (p.returncode == 0 and not bad), "\n".join(bad)


def set_setting(line: str, path: Path = SETTINGS) -> None:
    """Add or replace one sway directive in the managed block.

    Validated against the real sway parser BEFORE anything is written, so a bad
    line can never reach the file that sway includes at startup.
    """
    if "#" in line:
        raise ValueError(
            "sway rejects a trailing '#' comment on a command line; "
            "settings lines must not contain '#'"
        )
    entries = read_managed(path)
    entries[_key_for(line)] = line.strip()
    ok, err = validate_directives(list(entries.values()))
    if not ok:
        raise ValueError(f"sway rejected this setting, nothing was saved:\n{err}")
    write_managed(entries, path)


def clear_setting(key_line: str, path: Path = SETTINGS) -> None:
    entries = read_managed(path)
    entries.pop(_key_for(key_line), None)
    write_managed(entries, path)


def apply_live(line: str) -> tuple[bool, str]:
    """Apply a directive to the running sway immediately."""
    rc, out = run(["swaymsg", line])
    return rc == 0, out


def apply_and_save(line: str) -> tuple[bool, str]:
    """Apply a directive live, then persist it. Never raises.

    A directive the running sway accepts but that fails validation or the write
    is reported as (False, reason) so the UI can show a toast instead of
    crashing inside a GTK callback.
    """
    okd, out = apply_live(line)
    if not okd:
        return False, out
    try:
        set_setting(line)
    except (ValueError, OSError) as e:
        return False, f"applied for this session but not saved: {e}"
    return True, out


# ---------------------------------------------------------------- theme
def theme_palette() -> dict[str, str]:
    """Colors of the one palette, from its generated quickshell.json."""
    f = RICE / "theme" / "quickshell.json"
    try:
        return json.loads(f.read_text()).get("colors", {})
    except (OSError, json.JSONDecodeError):
        return {}


def theme_name() -> str:
    f = RICE / "theme" / "colors.env"
    try:
        for line in f.read_text().splitlines():
            if line.startswith("NAME="):
                return line.split("=", 1)[1].strip().strip('"')
    except OSError:
        pass
    return "theme"


# ---------------------------------------------------------------- wallpaper
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp"}


def wallpaper_dir() -> Path:
    env = os.environ.get("RICE_WALLPAPER_DIR")
    if env:
        return Path(env).expanduser()
    # Wallpaper library lives in the rice folder now. The older locations
    # stay as fallbacks so a moved or missing folder degrades, not empties.
    for d in (HOME / "sway_rice" / "wallpapers",
              HOME / "Pictures" / "wallpapers"):
        if d.is_dir():
            return d
    return RICE / "wallpapers"


def list_wallpapers() -> list[Path]:
    d = wallpaper_dir()
    if not d.is_dir():
        return []
    return sorted(
        p for p in d.iterdir()
        if p.is_file() and p.suffix.lower() in IMAGE_EXT and not p.is_symlink()
    )


def set_wallpaper(path: Path) -> tuple[bool, str]:
    """Apply a wallpaper, then re-derive the wallpaper-tracked palette roles.

    The surface/text/accent roles follow the image via theme-from-wallpaper.sh;
    the semantic colors and the ANSI block stay pinned in theme/colors.env. That
    step is a plain synchronous script call on a discrete event — not a watcher
    or a systemd unit, which is the class of thing that broke this rice once.
    Without matugen installed it is a no-op and the static palette stands.
    """
    path = Path(path)
    if not path.is_file():
        return False, f"no such image: {path}"
    for link in ("current", "current-lock"):
        target = RICE / "wallpapers" / link
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.is_symlink() or target.exists():
                target.unlink()
            target.symlink_to(path)
        except OSError as e:
            return False, f"could not update {link}: {e}"

    if has("swww") and run(["swww", "query"])[0] == 0:
        rc, out = run(["swww", "img", str(path), "--resize", "crop"], timeout=20)
    else:
        rc, out = run(["systemctl", "--user", "restart", "wallpaper-daemon.service"])
    if rc != 0:
        return False, out

    script = SCRIPTS / "theme-from-wallpaper.sh"
    if has("matugen") and script.is_file():
        prc, pout = run(["bash", str(script), str(path)], timeout=60)
        if prc != 0:
            return True, f"note: palette not re-derived from wallpaper — {pout}"
    return True, ""


def regen_theme_from_wallpaper() -> tuple[bool, str]:
    """Re-derive the palette from the wallpaper that is already applied.

    The same script set_wallpaper() calls after applying an image, exposed on
    its own for when the image has not changed but the palette needs rebuilding
    — notably after ./install.sh --configs-only, which reverts to static Ashfall.
    No path argument: the script defaults to ~/.config/rice/wallpapers/current,
    which is exactly the wallpaper in force.
    """
    script = SCRIPTS / "theme-from-wallpaper.sh"
    if not has("matugen"):
        return False, "matugen is not installed (cargo install matugen)"
    if not script.is_file():
        return False, f"missing {script}"
    rc, out = run(["bash", str(script)], timeout=60)
    return rc == 0, out


# ---------------------------------------------------------------- display
def outputs() -> list[dict]:
    rc, out = run(["swaymsg", "-t", "get_outputs", "-r"])
    if rc != 0:
        return []
    try:
        return json.loads(out)
    except json.JSONDecodeError:
        return []


def set_output_scale(name: str, scale: float) -> tuple[bool, str]:
    line = f"output {name} scale {scale:g}"
    return apply_and_save(line)


def set_output_transform(name: str, transform: str) -> tuple[bool, str]:
    line = f"output {name} transform {transform}"
    return apply_and_save(line)


def set_output_mode(name: str, width: int, height: int,
                    refresh_hz: float) -> tuple[bool, str]:
    line = f"output {name} mode {width}x{height}@{refresh_hz:g}Hz"
    return apply_and_save(line)


def set_output_enabled(name: str, on: bool) -> tuple[bool, str]:
    line = f"output {name} {'enable' if on else 'disable'}"
    return apply_and_save(line)


def set_output_position(name: str, x: int, y: int) -> tuple[bool, str]:
    line = f"output {name} position {x} {y}"
    return apply_and_save(line)


# ---------------------------------------------------------------- input
def inputs() -> list[dict]:
    rc, out = run(["swaymsg", "-t", "get_inputs", "-r"])
    if rc != 0:
        return []
    try:
        return json.loads(out)
    except json.JSONDecodeError:
        return []


def set_input_option(identifier: str, prop: str, value: str) -> tuple[bool, str]:
    line = f'input {identifier} {prop} {value}'
    return apply_and_save(line)


# ---------------------------------------------------------------- network
# nmcli, matching scripts/toggle-wifi.sh and scripts/connect-wifi.sh. Nothing
# is persisted here — NetworkManager owns its own connection store.
def _nmcli_split(record: str) -> list[str]:
    """Split one `nmcli -t` line on unescaped ':' and unescape each field.

    Terse output escapes ':' and '\\' inside a field as '\\:' and '\\\\', so an
    SSID containing a colon does not blow the column count.
    """
    fields: list[str] = []
    cur: list[str] = []
    it = iter(record)
    for ch in it:
        if ch == "\\":
            cur.append(next(it, ""))
        elif ch == ":":
            fields.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    fields.append("".join(cur))
    return fields


def wifi_radio() -> bool:
    rc, out = run(["nmcli", "-t", "radio", "wifi"])
    return rc == 0 and out.strip() == "enabled"


def set_wifi_radio(on: bool) -> tuple[bool, str]:
    rc, out = run(["nmcli", "radio", "wifi", "on" if on else "off"])
    return rc == 0, out


def wifi_rescan() -> tuple[bool, str]:
    """Trigger a scan and wait for it. Blocks for seconds and errors when one
    is already running, so callers run it off the UI thread; wifi_networks()
    then reads the refreshed cache."""
    rc, out = run(["nmcli", "device", "wifi", "rescan"], timeout=20)
    return rc == 0, out


def wifi_networks() -> list[dict]:
    """Visible SSIDs, one entry per name (strongest reading wins), active flagged.

    `--rescan no` reads NetworkManager's last scan and returns at once — an
    implicit rescan here would block whatever thread called it. Freshness is a
    separate, backgrounded wifi_rescan().
    """
    rc, out = run(["nmcli", "-t", "-f", "IN-USE,SSID,SIGNAL,SECURITY",
                   "device", "wifi", "list", "--rescan", "no"])
    if rc != 0:
        return []
    seen: dict[str, dict] = {}
    for line in out.splitlines():
        if not line:
            continue
        f = _nmcli_split(line)
        if len(f) < 4:
            continue
        in_use, ssid, signal, security = f[0].strip(), f[1], f[2], f[3].strip()
        if not ssid:
            continue  # hidden network — nothing to offer
        try:
            sig = int(signal)
        except ValueError:
            sig = 0
        active = in_use == "*"
        prev = seen.get(ssid)
        if prev is None:
            seen[ssid] = {"ssid": ssid, "signal": sig, "security": security,
                          "secured": security not in ("", "--"),
                          "active": active}
        else:
            if sig > prev["signal"]:
                prev["signal"] = sig
                prev["security"] = security
                prev["secured"] = security not in ("", "--")
            prev["active"] = prev["active"] or active
    return sorted(seen.values(),
                  key=lambda n: (not n["active"], -n["signal"], n["ssid"].lower()))


def wifi_known() -> set[str]:
    """Names of saved Wi-Fi (802-11-wireless) connection profiles.

    Filtered by type on purpose: a VPN or ethernet profile that happens to
    share a name with a visible SSID must not make that SSID look 'saved' and
    send `connection up` at the wrong profile.
    """
    rc, out = run(["nmcli", "-t", "-f", "NAME,TYPE", "connection", "show"])
    if rc != 0:
        return set()
    names: set[str] = set()
    for line in out.splitlines():
        f = _nmcli_split(line)
        if len(f) >= 2 and f[1] == "802-11-wireless":
            names.add(f[0])
    return names


def wifi_state() -> dict:
    """Every read the Network page needs, gathered in one call so the page can
    run it off the GTK thread."""
    if not has("nmcli"):
        return {"ok": False}
    radio = wifi_radio()
    return {
        "ok": True,
        "radio": radio,
        "known": wifi_known(),
        "active": wifi_active(),
        "networks": wifi_networks() if radio else [],
    }


def wifi_active() -> dict:
    """The active Wi-Fi connection as {name, device}, or {} if none."""
    rc, out = run(["nmcli", "-t", "-f", "NAME,TYPE,DEVICE",
                   "connection", "show", "--active"])
    if rc != 0:
        return {}
    for line in out.splitlines():
        f = _nmcli_split(line)
        if len(f) >= 3 and f[1] == "802-11-wireless":
            return {"name": f[0], "device": f[2]}
    return {}


def wifi_connect(ssid: str, known: bool,
                 password: str | None = None) -> tuple[bool, str]:
    """Bring up a Wi-Fi network. `known` is whether a saved profile named
    `ssid` exists — the caller already has that list, so it isn't re-queried.

    Enterprise/802.1X networks that aren't already saved need more than an SSID
    and password and are not handled here; connect those once with nm-connection
    -editor and this will bring the saved profile up.
    """
    if known and not password:
        cmd = ["nmcli", "connection", "up", "id", ssid]
    else:
        cmd = ["nmcli", "device", "wifi", "connect", ssid]
        if password:
            cmd += ["password", password]
    rc, out = run(cmd, timeout=45)
    return rc == 0, out


def wifi_disconnect(name: str) -> tuple[bool, str]:
    rc, out = run(["nmcli", "connection", "down", "id", name], timeout=20)
    return rc == 0, out


def refresh_waybar_network() -> None:
    """Poke waybar's network module so it repaints now instead of on its poll.
    Mirrors scripts/connect-wifi.sh — RTMIN+8 must match `"signal": 8` on the
    waybar network module."""
    run(["pkill", "-RTMIN+8", "waybar"])


# ---------------------------------------------------------------- bluetooth
# bluetoothctl, matching scripts/toggle-bluetooth.sh (keeps bluez in the loop,
# no direct D-Bus). Every call is timeout-bounded: when bluetooth.service is
# stopped, bluetoothctl blocks on D-Bus activation indefinitely. The waybar
# bluetooth module tracks BlueZ over D-Bus on its own, so nothing pokes it.
_BT_DEV = re.compile(r"^Device ([0-9A-F:]{17})(?: (.*))?$")


def _bt_device_lines(args: list[str], timeout: int = 5) -> dict[str, str]:
    rc, out = run(["bluetoothctl", *args], timeout=timeout)
    devs: dict[str, str] = {}
    if rc != 0:
        return devs
    for line in out.splitlines():
        m = _BT_DEV.match(line.strip())
        if m:
            devs[m.group(1)] = (m.group(2) or "").strip() or m.group(1)
    return devs


def bt_state() -> dict:
    """Everything the Bluetooth page needs, in one timeout-bounded call.

    Returns {"ok": False, "reason": str} when no controller answers, else
    {"ok": True, "powered": bool, "devices": [{mac,name,paired,connected}]}.
    """
    if not has("bluetoothctl"):
        return {"ok": False, "reason": "bluetoothctl is not installed (bluez)"}
    rc, out = run(["bluetoothctl", "show"], timeout=5)
    if rc != 0 or "Controller" not in out:
        return {"ok": False,
                "reason": "No Bluetooth controller is responding — the "
                          "bluetooth service may be stopped "
                          "(sudo systemctl enable --now bluetooth)"}
    powered = "Powered: yes" in out
    devices: list[dict] = []
    if powered:
        seen = _bt_device_lines(["devices"])
        paired = _bt_device_lines(["devices", "Paired"])
        connected = _bt_device_lines(["devices", "Connected"])
        for mac in {*seen, *paired, *connected}:
            devices.append({
                "mac": mac,
                "name": seen.get(mac) or paired.get(mac)
                or connected.get(mac) or mac,
                "paired": mac in paired,
                "connected": mac in connected,
            })
        devices.sort(key=lambda d: (not d["connected"], not d["paired"],
                                    d["name"].lower()))
    return {"ok": True, "powered": powered, "devices": devices}


def bt_set_power(on: bool) -> tuple[bool, str]:
    rc, out = run(["bluetoothctl", "power", "on" if on else "off"], timeout=6)
    return rc == 0, out


def bt_scan(seconds: int = 10) -> tuple[bool, str]:
    rc, out = run(["bluetoothctl", "--timeout", str(seconds), "scan", "on"],
                  timeout=seconds + 5)
    return rc == 0, out


def bt_connect(mac: str) -> tuple[bool, str]:
    rc, out = run(["bluetoothctl", "connect", mac], timeout=20)
    return rc == 0, out


def bt_disconnect(mac: str) -> tuple[bool, str]:
    rc, out = run(["bluetoothctl", "disconnect", mac], timeout=12)
    return rc == 0, out


def bt_pair(mac: str) -> tuple[bool, str]:
    """Pair, then trust and connect. Only "just works" pairing is handled —
    a device that needs a PIN or passkey confirmation wants an interactive
    agent this app doesn't run; pair those once with `bluetoothctl` by hand."""
    rc, out = run(["bluetoothctl", "pair", mac], timeout=30)
    if rc != 0:
        return False, out
    run(["bluetoothctl", "trust", mac], timeout=6)
    rc, out = run(["bluetoothctl", "connect", mac], timeout=20)
    return rc == 0, out


def bt_forget(mac: str) -> tuple[bool, str]:
    rc, out = run(["bluetoothctl", "remove", mac], timeout=8)
    return rc == 0, out


# ---------------------------------------------------------------- audio
# wpctl, matching scripts/volume.sh. `wpctl status` is parsed text, not a
# stable API, but it is the interface WirePlumber ships and the one volume.sh
# already commits to — no pw-dump / new dependency. WirePlumber persists the
# default-device and per-device volume choices, so nothing is written to
# settings.conf.
_WPCTL_SECTION = re.compile(r"^(Audio|Video|Settings)\s*$")
_WPCTL_SUB = re.compile(r"^\s*[├└]─\s*(Sinks|Sources|Devices|Filters|Streams):")
_WPCTL_NODE = re.compile(r"^\s*│?\s*(\*)?\s*(\d+)\.\s+(.*?)\s*$")
_WPCTL_VOL = re.compile(r"\s*\[vol: ([\d.]+)( MUTED)?\]\s*$")


def audio_nodes() -> dict:
    """{"sinks": [...], "sources": [...]}, each item
    {id:int, name:str, default:bool, volume:float|None, muted:bool}."""
    result: dict[str, list[dict]] = {"sinks": [], "sources": []}
    rc, out = run(["wpctl", "status"], timeout=6)
    if rc != 0:
        return result
    section = sub = None
    for line in out.splitlines():
        ms = _WPCTL_SECTION.match(line)
        if ms:
            section, sub = ms.group(1), None
            continue
        msub = _WPCTL_SUB.match(line)
        if msub:
            sub = msub.group(1).lower()
            continue
        if section != "Audio" or sub not in ("sinks", "sources"):
            continue
        mn = _WPCTL_NODE.match(line)
        if not mn:
            continue
        default, nid, rest = bool(mn.group(1)), int(mn.group(2)), mn.group(3)
        mv = _WPCTL_VOL.search(rest)
        volume = float(mv.group(1)) if mv else None
        muted = bool(mv and mv.group(2))
        name = _WPCTL_VOL.sub("", rest).strip()
        result[sub].append({"id": nid, "name": name, "default": default,
                            "volume": volume, "muted": muted})
    return result


def set_default_node(node_id: int) -> tuple[bool, str]:
    rc, out = run(["wpctl", "set-default", str(node_id)])
    return rc == 0, out


def set_node_volume(node_id: int, fraction: float) -> tuple[bool, str]:
    fraction = max(0.0, min(1.0, fraction))
    rc, out = run(["wpctl", "set-volume", "-l", "1.0", str(node_id),
                   f"{fraction:.2f}"])
    return rc == 0, out


def set_node_mute(node_id: int, muted: bool) -> tuple[bool, str]:
    rc, out = run(["wpctl", "set-mute", str(node_id), "1" if muted else "0"])
    return rc == 0, out


# ---------------------------------------------------------------- keybinds
def keybinds() -> list[dict]:
    """Read keybinds.tsv — the same single source of truth as the docs."""
    f = RICE / "keybinds.tsv"
    rows: list[dict] = []
    if not f.is_file():
        return rows
    for line in f.read_text().splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) != 5:
            continue
        cat, keys, flags, _cmd, desc = (p.strip() for p in parts)
        if "hide" in flags:
            continue
        rows.append({"category": cat, "keys": keys, "description": desc})
    return rows


# ---------------------------------------------------------------- power
def power_profiles() -> tuple[list[str], str]:
    if not has("powerprofilesctl"):
        return [], ""
    rc, out = run(["powerprofilesctl", "list"])
    if rc != 0:
        return [], ""
    profs = re.findall(r"^\s*\*?\s*(\w[\w-]*):", out, re.M)
    cur = run(["powerprofilesctl", "get"])[1]
    return profs, cur


def set_power_profile(profile: str) -> tuple[bool, str]:
    rc, out = run(["powerprofilesctl", "set", profile])
    return rc == 0, out


def battery_info() -> dict[str, str]:
    info: dict[str, str] = {}
    base = Path("/sys/class/power_supply")
    if not base.is_dir():
        return info
    for bat in sorted(base.glob("BAT*")):
        def rd(n: str) -> str:
            try:
                return (bat / n).read_text().strip()
            except OSError:
                return ""
        info["name"] = bat.name
        info["capacity"] = rd("capacity")
        info["status"] = rd("status")
        full, design = rd("energy_full"), rd("energy_full_design")
        if not full:
            full, design = rd("charge_full"), rd("charge_full_design")
        if full and design:
            try:
                info["health"] = f"{100 * int(full) / int(design):.0f}%"
            except (ValueError, ZeroDivisionError):
                pass
        break
    return info


# ---------------------------------------------------------------- system info
def _first(path: str, pattern: str) -> str:
    try:
        for line in Path(path).read_text().splitlines():
            m = re.match(pattern, line)
            if m:
                return m.group(1).strip()
    except OSError:
        pass
    return ""


def system_info() -> dict[str, str]:
    info: dict[str, str] = {}
    info["Host"] = run(["hostname"])[1] or "?"
    info["OS"] = _first("/etc/os-release", r'PRETTY_NAME="?([^"]+)"?') or "?"
    info["Kernel"] = run(["uname", "-r"])[1] or "?"
    info["CPU"] = _first("/proc/cpuinfo", r"model name\s*:\s*(.+)") or "?"

    kb = _first("/proc/meminfo", r"MemTotal:\s+(\d+) kB")
    if kb:
        info["Memory"] = f"{int(kb) / 1024 / 1024:.1f} GiB"

    rc, out = run(["df", "-Ph", "/"])
    if rc == 0 and len(out.splitlines()) > 1:
        f = out.splitlines()[1].split()
        if len(f) >= 5:
            info["Disk /"] = f"{f[3]} free of {f[1]} ({f[4]} used)"

    try:
        up = float(Path("/proc/uptime").read_text().split()[0])
        info["Uptime"] = f"{int(up // 3600)}h {int(up % 3600 // 60)}m"
    except (OSError, ValueError, IndexError):
        pass

    info["Session"] = os.environ.get("XDG_SESSION_TYPE", "?")
    info["Compositor"] = (run(["swaymsg", "-t", "get_version", "-r"])[1] or "")[:80] or "not running"

    if has("vainfo"):
        rc, out = run(["vainfo"], timeout=15)
        driver = next((l for l in out.splitlines() if "Driver version" in l), "")
        info["VA-API"] = driver.split(":", 1)[-1].strip() if driver else "not working"
    else:
        info["VA-API"] = "vainfo not installed"

    if has("fwupdmgr"):
        rc, out = run(["fwupdmgr", "--version"], timeout=15)
        info["fwupd"] = out.splitlines()[0][:60] if rc == 0 and out else "?"

    info["Secret Service"] = "available" if (
        has("secret-tool") and run(["secret-tool", "search", "x", "y"])[0] in (0, 1)
    ) else "unavailable (VS Code / git credentials will not persist)"

    return info
