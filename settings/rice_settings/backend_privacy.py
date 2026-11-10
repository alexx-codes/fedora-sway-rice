"""Wi-Fi address privacy and VPN status through NetworkManager (libnm). GUI-free.

Background, in plain words. Every Wi-Fi card has a hardware address (MAC address).
Without protection, any network you join, and anyone who listens, can recognise your
laptop by it everywhere you go. NetworkManager can present a different address:
  * stable-ssid (Fedora's default): a different address per network, the SAME each
    time you return to that network. Hides you across networks, keeps captive
    portals and MAC allow-lists working.
  * random: a NEW address every time you connect. Best against tracking, but a
    network that remembers devices by address (hotel/campus portals) will treat you
    as a new device each time.
  * permanent: your real hardware address. Needed only for networks that allow-list it.

SAFETY: reading profiles needs no authorisation. CHANGING a saved profile needs an
administrator password (NetworkManager's polkit rule is auth_admin_keep), so the
page only does it on an explicit choice and says so first. A change applies the
next time you connect to that network; this module never reconnects for you.
"""
from __future__ import annotations

import configparser
import shutil
import subprocess
from pathlib import Path

import gi

gi.require_version("NM", "1.0")
from gi.repository import GLib, NM  # noqa: E402

# key, label, value stored in NetworkManager (None = unset = use the system default)
MODES = (
    ("default", "Automatic", None),
    ("random", "Random", "random"),
    ("permanent", "Real address", "permanent"),
)
_BY_KEY = {k: (label, value) for k, label, value in MODES}
_KEY_BY_VALUE = {value: k for k, _l, value in MODES}
_KEY_BY_VALUE[""] = "default"

VPN_TYPES = ("vpn", "wireguard")

CONF_DIRS = (Path("/usr/lib/NetworkManager/conf.d"), Path("/etc/NetworkManager/conf.d"))
MAIN_CONF = Path("/etc/NetworkManager/NetworkManager.conf")

DEFAULT_EXPLANATIONS = {
    "stable-ssid": "a different address for each network, the same one every time you "
                   "return to it (Fedora's default)",
    "stable": "a stable address derived from the connection",
    "random": "a new random address every time you connect",
    "permanent": "your real hardware address",
    "preserve": "whatever address the card already has",
}


def mode_key(stored_value: str | None) -> str:
    """The stored NetworkManager value -> one of our keys, or 'custom' for anything else
    (stable, stable-ssid, preserve, an explicit address): shown, never silently overwritten."""
    return _KEY_BY_VALUE.get(stored_value, "custom")


def mode_labels() -> list[str]:
    return [label for _k, label, _v in MODES]


# ----------------------------------------------------------- system default
def global_default(conf_dirs=CONF_DIRS, main_conf: Path = MAIN_CONF) -> str:
    """The system-wide wifi.cloned-mac-address (what 'Automatic' means), read from the
    NetworkManager config files; the last one wins. 'preserve' if nothing sets it."""
    value = "preserve"
    files = {}
    for d in conf_dirs:                       # /etc overrides /usr/lib for the same file name
        if Path(d).is_dir():
            for f in Path(d).glob("*.conf"):
                files[f.name] = f
    ordered = [files[k] for k in sorted(files)] + ([main_conf] if Path(main_conf).is_file() else [])
    for path in ordered:
        cp = configparser.ConfigParser(interpolation=None, strict=False)
        try:
            cp.read(path)
        except (configparser.Error, OSError, UnicodeDecodeError):
            continue
        for section in cp.sections():
            if section.startswith("connection"):
                v = cp.get(section, "wifi.cloned-mac-address", fallback=None)
                if v:
                    value = v.strip()
    return value


def explain_default(value: str) -> str:
    return DEFAULT_EXPLANATIONS.get(value, f"'{value}'")


# ---------------------------------------------------------------- profiles
def _client():
    return NM.Client.new(None)


def _ssid_text(setting) -> str:
    raw = setting.get_ssid() if setting is not None else None
    return raw.get_data().decode("utf-8", "replace") if raw is not None else ""


def read_profiles(client=None) -> list[dict]:
    """Saved Wi-Fi profiles: uuid, name, ssid, mode ('default'|'random'|'permanent'|'custom'),
    stored value, and whether it is connected now. Read-only, no authorisation."""
    client = client or _client()
    active = {ac.get_uuid() for ac in client.get_active_connections()}
    out = []
    for conn in client.get_connections():
        if conn.get_connection_type() != "802-11-wireless":
            continue
        wifi = conn.get_setting_wireless()
        stored = wifi.get_cloned_mac_address() if wifi is not None else None
        out.append({"uuid": conn.get_uuid(), "name": conn.get_id(), "ssid": _ssid_text(wifi),
                    "mode": mode_key(stored), "stored": stored or "",
                    "active": conn.get_uuid() in active})
    return sorted(out, key=lambda p: (not p["active"], p["name"].lower()))


def set_mode(uuid: str, key: str, client=None) -> tuple[bool, str]:
    """Change one saved Wi-Fi profile's address mode. Triggers an administrator password
    prompt (NetworkManager's polkit rule), so call it only after an explicit user choice,
    on a worker thread. Applies the next time you connect to that network."""
    if key not in _BY_KEY:
        return False, f"unknown mode {key!r}"
    client = client or _client()
    conn = next((c for c in client.get_connections()
                 if c.get_uuid() == uuid and c.get_connection_type() == "802-11-wireless"), None)
    if conn is None:
        return False, "That saved Wi-Fi network no longer exists"
    wifi = conn.get_setting_wireless()
    if wifi is None:
        return False, "That profile has no Wi-Fi settings"
    wifi.set_property("cloned-mac-address", _BY_KEY[key][1])
    try:
        conn.commit_changes(True, None)
    except GLib.Error as exc:
        return False, exc.message
    return True, ""


# --------------------------------------------------------------------- VPN
def vpn_status(client=None) -> dict:
    """{'active': [names], 'saved': [{'name','type'}]} for VPN and WireGuard profiles."""
    client = client or _client()
    active = [ac.get_id() for ac in client.get_active_connections()
              if ac.get_connection_type() in VPN_TYPES]
    saved = [{"name": c.get_id(), "type": c.get_connection_type()}
             for c in client.get_connections() if c.get_connection_type() in VPN_TYPES]
    return {"active": sorted(active), "saved": sorted(saved, key=lambda v: v["name"].lower())}


def proton_command() -> list[str] | None:
    exe = shutil.which("protonvpn-app")
    return [exe] if exe else None


def open_proton() -> bool:
    cmd = proton_command()
    if cmd is None:
        return False
    try:
        subprocess.Popen(cmd, start_new_session=True, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
        return True
    except OSError:
        return False


def collect() -> dict:
    """Everything the page needs, in one worker-thread call (about 40 ms)."""
    client = _client()
    return {"profiles": read_profiles(client), "vpn": vpn_status(client),
            "default": global_default(), "proton": proton_command() is not None}
