#!/usr/bin/env python3
"""Unit tests for the Settings app backend. No display required.

Focus is the settings.conf writer, because that file is included by the sway
config: a bug here doesn't just misbehave, it can stop the session loading.
Every test that produces settings lines also feeds them through the real sway
parser when sway is available.
"""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rice_settings import backend as b  # noqa: E402


def sway_accepts(lines: list[str]) -> tuple[bool, str]:
    """Validate directives against the real sway parser, if present."""
    if not b.has("sway"):
        return True, "sway not available; skipped"
    with tempfile.NamedTemporaryFile("w", suffix=".conf", delete=False) as f:
        f.write("set $mod Mod4\n")
        f.write("\n".join(lines) + "\n")
        path = f.name
    env = {"XDG_RUNTIME_DIR": "/tmp", "WLR_BACKENDS": "headless",
           "WLR_RENDERER": "pixman", "PATH": "/usr/bin:/bin", "HOME": str(b.HOME)}
    p = subprocess.run(["sway", "--validate", "--config", path],
                       capture_output=True, text=True, env=env)
    Path(path).unlink(missing_ok=True)
    bad = [l for l in (p.stdout + p.stderr).splitlines() if "sway/config.c" in l]
    return (p.returncode == 0 and not bad), "\n".join(bad)


class TestSettingsWriter(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "settings.conf"

    def tearDown(self):
        self.tmp.cleanup()

    def test_roundtrip(self):
        b.set_setting("output eDP-1 scale 2", self.path)
        self.assertEqual(b.read_managed(self.path),
                         {"output eDP-1 scale": "output eDP-1 scale 2"})

    def test_replacing_a_setting_does_not_duplicate_it(self):
        b.set_setting("output eDP-1 scale 2", self.path)
        b.set_setting("output eDP-1 scale 1.5", self.path)
        got = b.read_managed(self.path)
        self.assertEqual(len(got), 1, "same property written twice must collapse")
        self.assertIn("1.5", got["output eDP-1 scale"])
        self.assertEqual(self.path.read_text().count("output eDP-1 scale"), 1)

    def test_different_properties_coexist(self):
        b.set_setting("output eDP-1 scale 2", self.path)
        b.set_setting("output eDP-1 transform 90", self.path)
        self.assertEqual(len(b.read_managed(self.path)), 2)

    def test_hand_written_lines_outside_the_block_survive(self):
        self.path.write_text("# mine\nworkspace_layout tabbed\n")
        b.set_setting("output eDP-1 scale 2", self.path)
        text = self.path.read_text()
        self.assertIn("workspace_layout tabbed", text)
        self.assertIn("# mine", text)

    def test_clear_removes_only_that_setting(self):
        b.set_setting("output eDP-1 scale 2", self.path)
        b.set_setting("output eDP-1 transform 90", self.path)
        b.clear_setting("output eDP-1 scale 2", self.path)
        got = b.read_managed(self.path)
        self.assertNotIn("output eDP-1 scale", got)
        self.assertIn("output eDP-1 transform", got)

    def test_trailing_comment_is_rejected(self):
        # sway parse-errors on a trailing '#', and because this file is an
        # INCLUDE, plain `sway --validate` exits 0 and misses it entirely.
        with self.assertRaises(ValueError):
            b.set_setting("output eDP-1 scale 2  # my note", self.path)

    def test_empty_block_is_still_valid_sway(self):
        b.set_setting("output eDP-1 scale 2", self.path)
        b.clear_setting("output eDP-1 scale 2", self.path)
        okd, err = sway_accepts(self.path.read_text().splitlines())
        self.assertTrue(okd, err)

    def test_written_output_lines_parse_in_real_sway(self):
        for line in ["output eDP-1 scale 2",
                     "output eDP-1 scale 1.5",
                     "output eDP-1 transform 90",
                     "output eDP-1 mode 2880x1800@60Hz",
                     "output HDMI-A-1 position 1920 0",
                     "output HDMI-A-1 disable"]:
            b.set_setting(line, self.path)
        okd, err = sway_accepts(self.path.read_text().splitlines())
        self.assertTrue(okd, f"settings.conf must parse in sway: {err}")

    def test_output_enable_then_disable_leaves_one_line(self):
        b.set_setting("output HDMI-A-1 enable", self.path)
        b.set_setting("output HDMI-A-1 disable", self.path)
        got = b.read_managed(self.path)
        self.assertEqual(len(got), 1)
        self.assertIn("output HDMI-A-1 disable", got.values())
        self.assertEqual(self.path.read_text().count("output HDMI-A-1"), 1)

    def test_written_input_lines_parse_in_real_sway(self):
        for line in ['input type:touchpad tap enabled',
                     'input type:touchpad natural_scroll disabled',
                     'input type:pointer scroll_method on_button_down',
                     'input type:keyboard repeat_rate 40']:
            b.set_setting(line, self.path)
        okd, err = sway_accepts(self.path.read_text().splitlines())
        self.assertTrue(okd, f"input settings must parse in sway: {err}")

    def test_repeated_writes_are_stable(self):
        for _ in range(5):
            b.set_setting("output eDP-1 scale 2", self.path)
        first = self.path.read_text()
        b.set_setting("output eDP-1 scale 2", self.path)
        self.assertEqual(first, self.path.read_text(), "writer must be idempotent")


class TestAtomicWriteAndValidation(unittest.TestCase):
    """The settings file is included by sway at startup, so it must never be
    half-written and must never contain a line sway rejects."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = Path(self.dir.name) / "settings.conf"

    def tearDown(self):
        self.dir.cleanup()

    def test_atomic_write_replaces_content_and_leaves_no_temp_files(self):
        b.atomic_write_text(self.path, "one\n")
        b.atomic_write_text(self.path, "two\n")
        self.assertEqual(self.path.read_text(), "two\n")
        self.assertEqual([p.name for p in Path(self.dir.name).iterdir()],
                         ["settings.conf"])

    def test_atomic_write_keeps_existing_permissions(self):
        self.path.write_text("x\n")
        self.path.chmod(0o600)
        b.atomic_write_text(self.path, "y\n")
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)

    def test_failed_swap_keeps_old_file_and_removes_temp(self):
        from unittest import mock
        self.path.write_text("original\n")
        with mock.patch.object(b.os, "replace", side_effect=OSError("boom")):
            with self.assertRaises(OSError):
                b.atomic_write_text(self.path, "new\n")
        self.assertEqual(self.path.read_text(), "original\n")
        self.assertEqual([p.name for p in Path(self.dir.name).iterdir()],
                         ["settings.conf"])

    def test_bad_directive_is_rejected_and_file_untouched(self):
        if not b.has("sway"):
            self.skipTest("sway not available")
        b.set_setting("output eDP-1 scale 1", self.path)
        before = self.path.read_text()
        with self.assertRaises(ValueError):
            b.set_setting("output eDP-1 scale notanumber", self.path)
        self.assertEqual(self.path.read_text(), before)

    def test_hand_written_lines_outside_block_survive_a_write(self):
        self.path.write_text("# my own note\nfocus_follows_mouse yes\n")
        b.set_setting("output eDP-1 scale 1", self.path)
        text = self.path.read_text()
        self.assertIn("# my own note", text)
        self.assertIn("focus_follows_mouse yes", text)
        self.assertIn("output eDP-1 scale 1", text)

    def test_apply_and_save_reports_failure_instead_of_raising(self):
        from unittest import mock
        with mock.patch.object(b, "apply_live", return_value=(True, "")), \
             mock.patch.object(b, "set_setting", side_effect=ValueError("nope")):
            okd, msg = b.apply_and_save("output eDP-1 scale 1")
        self.assertFalse(okd)
        self.assertIn("not saved", msg)


class TestParsingHelpers(unittest.TestCase):
    def test_key_for_groups_by_property(self):
        self.assertEqual(b._key_for("output eDP-1 scale 2"), "output eDP-1 scale")
        self.assertEqual(b._key_for("input type:touchpad tap enabled"),
                         "input type:touchpad tap")
        self.assertEqual(b._key_for("workspace_layout tabbed"), "workspace_layout")

    def test_key_for_treats_output_enable_and_disable_as_one_knob(self):
        self.assertEqual(b._key_for("output eDP-1 enable"),
                         b._key_for("output eDP-1 disable"))
        # but not the same as mode / position on that output
        self.assertNotEqual(b._key_for("output eDP-1 enable"),
                            b._key_for("output eDP-1 position 0 0"))

    def test_keybinds_reads_the_tsv_and_hides_hidden_rows(self):
        tsv = Path(__file__).resolve().parent.parent / "keybinds.tsv"
        if not tsv.is_file():
            self.skipTest("keybinds.tsv not present")
        rows = [l.split("\t") for l in tsv.read_text().splitlines()
                if l.strip() and not l.lstrip().startswith("#")]
        visible = [r for r in rows if len(r) == 5 and "hide" not in r[2]]
        orig, b.RICE = b.RICE, tsv.parent
        try:
            self.assertEqual(len(b.keybinds()), len(visible))
        finally:
            b.RICE = orig

    def test_system_info_never_raises_and_is_all_strings(self):
        info = b.system_info()
        self.assertIsInstance(info, dict)
        for k, v in info.items():
            self.assertIsInstance(v, str, f"{k} must be a string")

    def test_readers_degrade_gracefully_when_sway_is_absent(self):
        # In a container swaymsg is missing; these must return empty, not raise.
        self.assertIsInstance(b.outputs(), list)
        self.assertIsInstance(b.inputs(), list)
        self.assertIsInstance(b.battery_info(), dict)

    def test_run_handles_a_missing_binary(self):
        rc, out = b.run(["definitely-not-a-real-binary-xyz"])
        self.assertEqual(rc, 127)
        self.assertIn("not installed", out)


class TestSetWallpaper(unittest.TestCase):
    """set_wallpaper shells out; pin the branch behaviour without a real
    compositor, wallpaper daemon, or matugen."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.img = root / "pic.png"
        self.img.write_bytes(b"\x89PNG\r\n")
        self._orig = (b.RICE, b.SCRIPTS, b.has, b.run)
        b.RICE = root / ".config" / "rice"
        b.SCRIPTS = b.RICE / "scripts"
        b.SCRIPTS.mkdir(parents=True)
        (b.SCRIPTS / "theme-from-wallpaper.sh").write_text("#!/bin/sh\nexit 0\n")
        self.calls = []
        b.run = lambda cmd, timeout=10: (self.calls.append(cmd) or (0, ""))

    def tearDown(self):
        b.RICE, b.SCRIPTS, b.has, b.run = self._orig
        self.tmp.cleanup()

    def _ran_palette(self):
        return any("theme-from-wallpaper.sh" in " ".join(c) for c in self.calls)

    def test_missing_image_is_rejected_before_any_shell_out(self):
        okd, out = b.set_wallpaper(self.img.parent / "nope.png")
        self.assertFalse(okd)
        self.assertEqual(self.calls, [])

    def test_palette_is_rederived_when_matugen_present(self):
        b.has = lambda binary: binary == "matugen"
        okd, out = b.set_wallpaper(self.img)
        self.assertTrue(okd)
        self.assertTrue(self._ran_palette())

    def test_palette_is_skipped_without_matugen(self):
        b.has = lambda binary: False
        okd, _ = b.set_wallpaper(self.img)
        self.assertTrue(okd)
        self.assertFalse(self._ran_palette())

    def test_wallpaper_failure_short_circuits_palette(self):
        b.has = lambda binary: binary == "matugen"

        def fail_daemon(cmd, timeout=10):
            self.calls.append(cmd)
            return (1, "boom") if "wallpaper-daemon.service" in cmd else (0, "")

        b.run = fail_daemon
        okd, out = b.set_wallpaper(self.img)
        self.assertFalse(okd)
        self.assertFalse(self._ran_palette())


class TestRegenThemeFromWallpaper(unittest.TestCase):
    """The settings-app button runs the same script set_wallpaper() does, but
    with no image argument — the script defaults to the `current` symlink."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self._orig = (b.RICE, b.SCRIPTS, b.has, b.run)
        b.RICE = root / ".config" / "rice"
        b.SCRIPTS = b.RICE / "scripts"
        b.SCRIPTS.mkdir(parents=True)
        self.script = b.SCRIPTS / "theme-from-wallpaper.sh"
        self.script.write_text("#!/bin/sh\nexit 0\n")
        self.calls = []
        b.run = lambda cmd, timeout=10: (self.calls.append(cmd) or (0, ""))

    def tearDown(self):
        b.RICE, b.SCRIPTS, b.has, b.run = self._orig
        self.tmp.cleanup()

    def test_runs_the_script_with_no_wallpaper_argument(self):
        b.has = lambda binary: binary == "matugen"
        okd, _ = b.regen_theme_from_wallpaper()
        self.assertTrue(okd)
        self.assertEqual(self.calls, [["bash", str(self.script)]])

    def test_missing_matugen_fails_before_any_shell_out(self):
        b.has = lambda binary: False
        okd, out = b.regen_theme_from_wallpaper()
        self.assertFalse(okd)
        self.assertIn("matugen", out)
        self.assertEqual(self.calls, [])

    def test_missing_script_fails_before_any_shell_out(self):
        b.has = lambda binary: binary == "matugen"
        self.script.unlink()
        okd, out = b.regen_theme_from_wallpaper()
        self.assertFalse(okd)
        self.assertIn("theme-from-wallpaper.sh", out)
        self.assertEqual(self.calls, [])

    def test_script_failure_is_reported(self):
        b.has = lambda binary: binary == "matugen"
        b.run = lambda cmd, timeout=10: (self.calls.append(cmd) or (1, "boom"))
        okd, out = b.regen_theme_from_wallpaper()
        self.assertFalse(okd)
        self.assertEqual(out, "boom")


class TestNmcli(unittest.TestCase):
    """Wi-Fi backend. nmcli is stubbed; these pin parsing and command choice."""

    def setUp(self):
        self._run = b.run
        self.calls = []

    def tearDown(self):
        b.run = self._run

    def stub(self, table):
        """table: dict mapping a cmd-tuple-suffix marker -> (rc, output)."""
        def fake(cmd, timeout=10):
            self.calls.append(cmd)
            for marker, result in table.items():
                if marker in " ".join(cmd):
                    return result
            return (0, "")
        b.run = fake

    def test_nmcli_split_unescapes_colon_and_backslash(self):
        self.assertEqual(b._nmcli_split(r"a\:b:c:d\\e"), ["a:b", "c", r"d\e"])

    def test_wifi_networks_never_triggers_an_implicit_rescan(self):
        self.stub({"device wifi list": (0, " :Net:50:WPA2")})
        b.wifi_networks()
        listed = next(c for c in self.calls if "list" in c)
        self.assertIn("--rescan", listed)
        self.assertEqual(listed[listed.index("--rescan") + 1], "no")

    def test_wifi_networks_dedupes_keeping_strongest_and_flags_active(self):
        self.stub({"device wifi list": (0, "\n".join([
            " :HomeNet:55:WPA2",
            "*:HomeNet:97:WPA2",
            " :Cafe\\:Free:42:",
            " ::80:WPA2",            # hidden SSID -> dropped
        ]))})
        nets = b.wifi_networks()
        by = {n["ssid"]: n for n in nets}
        self.assertEqual(set(by), {"HomeNet", "Cafe:Free"})
        self.assertEqual(by["HomeNet"]["signal"], 97)
        self.assertTrue(by["HomeNet"]["active"])
        self.assertTrue(by["HomeNet"]["secured"])
        self.assertFalse(by["Cafe:Free"]["secured"])
        self.assertIs(nets[0], by["HomeNet"])  # active sorts first

    def test_wifi_known_keeps_only_wireless_profiles(self):
        self.stub({"connection show": (0, "\n".join([
            "Home WiFi:802-11-wireless",
            "eduroam:802-11-wireless",
            "Home WiFi:vpn",            # same name, different type -> excluded
            "docker0:bridge",
        ]))})
        self.assertEqual(b.wifi_known(), {"Home WiFi", "eduroam"})

    def test_wifi_state_skips_the_scan_list_when_the_radio_is_off(self):
        self.stub({"radio wifi": (0, "disabled")})
        st = b.wifi_state()
        self.assertTrue(st["ok"])
        self.assertFalse(st["radio"])
        self.assertEqual(st["networks"], [])
        self.assertFalse(any("wifi list" in " ".join(c) for c in self.calls))

    def test_wifi_active_picks_the_wireless_row(self):
        self.stub({"connection show --active": (0, "\n".join([
            "lo:loopback:lo",
            "MyNet:802-11-wireless:wlp0s20f3",
        ]))})
        self.assertEqual(b.wifi_active(),
                         {"name": "MyNet", "device": "wlp0s20f3"})

    def test_connect_known_network_brings_the_connection_up(self):
        self.stub({})
        b.wifi_connect("MyNet", known=True)
        self.assertEqual(self.calls,
                         [["nmcli", "connection", "up", "id", "MyNet"]])

    def test_connect_unknown_secured_network_passes_the_password(self):
        self.stub({})
        b.wifi_connect("MyNet", known=False, password="hunter2")
        self.assertEqual(self.calls, [
            ["nmcli", "device", "wifi", "connect", "MyNet", "password", "hunter2"]])

    def test_connect_unknown_open_network_has_no_password_arg(self):
        self.stub({})
        b.wifi_connect("OpenNet", known=False)
        self.assertEqual(self.calls,
                         [["nmcli", "device", "wifi", "connect", "OpenNet"]])

    def test_connect_known_network_with_a_new_password_resets_the_secret(self):
        self.stub({})
        b.wifi_connect("MyNet", known=True, password="newpass")
        self.assertEqual(self.calls, [
            ["nmcli", "device", "wifi", "connect", "MyNet", "password", "newpass"]])


class TestBluetoothctl(unittest.TestCase):
    def setUp(self):
        self._run, self._has = b.run, b.has
        self.calls = []
        b.has = lambda name: name == "bluetoothctl"

    def tearDown(self):
        b.run, b.has = self._run, self._has

    def stub(self, table, default=(0, "")):
        def fake(cmd, timeout=10):
            self.calls.append(cmd)
            key = " ".join(cmd[1:])
            for marker, result in table.items():
                if marker == key or marker in key:
                    return result
            return default
        b.run = fake

    SHOW_ON = "Controller AA:BB:CC:00:11:22 (public)\n\tPowered: yes\n"
    SHOW_OFF = "Controller AA:BB:CC:00:11:22 (public)\n\tPowered: no\n"

    def test_state_unavailable_when_no_controller(self):
        self.stub({"show": (0, "No default controller available")})
        st = b.bt_state()
        self.assertFalse(st["ok"])
        self.assertIn("responding", st["reason"])

    def test_state_unavailable_when_bluetoothctl_times_out(self):
        self.stub({"show": (124, "bluetoothctl: timed out")})
        self.assertFalse(b.bt_state()["ok"])

    def test_state_powered_off_lists_no_devices(self):
        self.stub({"show": (0, self.SHOW_OFF)})
        st = b.bt_state()
        self.assertTrue(st["ok"])
        self.assertFalse(st["powered"])
        self.assertEqual(st["devices"], [])

    def test_state_merges_paired_and_connected_flags(self):
        self.stub({
            "show": (0, self.SHOW_ON),
            "devices Paired": (0, "Device 11:11:11:11:11:11 Keyboard\n"
                                  "Device 22:22:22:22:22:22 Buds"),
            "devices Connected": (0, "Device 22:22:22:22:22:22 Buds"),
            "devices": (0, "Device 11:11:11:11:11:11 Keyboard\n"
                           "Device 22:22:22:22:22:22 Buds\n"
                           "Device 33:33:33:33:33:33 Random TV"),
        })
        by = {d["mac"]: d for d in b.bt_state()["devices"]}
        self.assertTrue(by["11:11:11:11:11:11"]["paired"])
        self.assertFalse(by["11:11:11:11:11:11"]["connected"])
        self.assertTrue(by["22:22:22:22:22:22"]["connected"])
        self.assertFalse(by["33:33:33:33:33:33"]["paired"])
        self.assertEqual(by["22:22:22:22:22:22"]["name"], "Buds")

    def test_pair_trusts_and_connects_in_order(self):
        self.stub({})
        b.bt_pair("11:11:11:11:11:11")
        verbs = [c[1] for c in self.calls]
        self.assertEqual(verbs, ["pair", "trust", "connect"])

    def test_pair_stops_if_pairing_fails(self):
        self.stub({"pair": (1, "Failed to pair: org.bluez.Error.AuthenticationFailed")})
        okd, out = b.bt_pair("11:11:11:11:11:11")
        self.assertFalse(okd)
        self.assertEqual([c[1] for c in self.calls], ["pair"])

    def test_power_and_scan_command_construction(self):
        self.stub({})
        b.bt_set_power(True)
        b.bt_set_power(False)
        b.bt_scan(9)
        self.assertIn(["bluetoothctl", "power", "on"], self.calls)
        self.assertIn(["bluetoothctl", "power", "off"], self.calls)
        self.assertIn(["bluetoothctl", "--timeout", "9", "scan", "on"], self.calls)


class TestWpctl(unittest.TestCase):
    STATUS = """\
PipeWire 'pipewire-0' [1.6.8, alex@fedora, cookie:1]
 └─ Clients:

Audio
 ├─ Devices:
 │      45. Raptor Lake cAVS                  [alsa]
 │
 ├─ Sinks:
 │      52. HDMI / DisplayPort 3 Output       [vol: 1.00]
 │  *   55. Speaker                           [vol: 0.35]
 │      93. Dining Room                        [vol: 0.80 MUTED]
 │
 ├─ Sources:
 │  *   57. Digital Microphone                [vol: 0.42]
 │
 └─ Streams:

Video
 ├─ Sources:
 │  *   88. Integrated RGB Camera (V4L2)
 │
 └─ Streams:

Settings
 └─ Default Configured Devices:
"""

    def setUp(self):
        self._run, self._has = b.run, b.has
        b.has = lambda name: name == "wpctl"

    def tearDown(self):
        b.run, b.has = self._run, self._has

    def test_status_parse_splits_sinks_and_sources_and_ignores_video(self):
        b.run = lambda cmd, timeout=10: (0, self.STATUS)
        data = b.audio_nodes()
        self.assertEqual([n["id"] for n in data["sinks"]], [52, 55, 93])
        self.assertEqual([n["id"] for n in data["sources"]], [57])  # not the camera

    def test_status_parse_reads_default_volume_mute_and_clean_name(self):
        b.run = lambda cmd, timeout=10: (0, self.STATUS)
        sinks = {n["id"]: n for n in b.audio_nodes()["sinks"]}
        self.assertTrue(sinks[55]["default"])
        self.assertFalse(sinks[52]["default"])
        self.assertEqual(sinks[55]["name"], "Speaker")
        self.assertAlmostEqual(sinks[55]["volume"], 0.35)
        self.assertTrue(sinks[93]["muted"])
        self.assertEqual(sinks[93]["name"], "Dining Room")

    def test_audio_nodes_empty_when_wpctl_fails(self):
        b.run = lambda cmd, timeout=10: (127, "wpctl: not installed")
        self.assertEqual(b.audio_nodes(), {"sinks": [], "sources": []})

    def test_set_volume_clamps_and_formats(self):
        calls = []
        b.run = lambda cmd, timeout=10: (calls.append(cmd) or (0, ""))
        b.set_node_volume(55, 1.7)
        b.set_node_volume(55, -0.2)
        self.assertEqual(calls[0],
                         ["wpctl", "set-volume", "-l", "1.0", "55", "1.00"])
        self.assertEqual(calls[1][-1], "0.00")

    def test_mute_and_default_command_construction(self):
        calls = []
        b.run = lambda cmd, timeout=10: (calls.append(cmd) or (0, ""))
        b.set_node_mute(55, True)
        b.set_node_mute(55, False)
        b.set_default_node(57)
        self.assertIn(["wpctl", "set-mute", "55", "1"], calls)
        self.assertIn(["wpctl", "set-mute", "55", "0"], calls)
        self.assertIn(["wpctl", "set-default", "57"], calls)


if __name__ == "__main__":
    unittest.main(verbosity=2)
