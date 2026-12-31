#!/usr/bin/env python3
"""Tests for backend_startup, including a parity test against the REAL wrapper script
(scripts/swayidle-run.sh --print) so the app and the script can never disagree.
Nothing here restarts a service or touches your idle.conf (temp paths and fakes only).
Run: python3 -I settings/test_startup.py
"""
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rice_settings import backend_startup as s  # noqa: E402

WRAPPER = Path(__file__).resolve().parent.parent / "scripts" / "swayidle-run.sh"

SHOW = """Id=waybar.service
Description=Waybar status bar
ActiveState=active
SubState=running
UnitFileState=enabled
ActiveEnterTimestamp=Sat 2026-11-07 14:46:25 PST
NRestarts=0

Id=battery-watch.timer
Description=Low-battery notification timer
ActiveState=active
SubState=waiting
UnitFileState=enabled

Id=swayidle.service
Description=swayidle idle/lock/suspend manager
ActiveState=failed
SubState=failed
UnitFileState=disabled
NRestarts=3
"""


class TestServices(unittest.TestCase):
    def setUp(self):
        self.rows = {r["unit"]: r for r in map(s.describe, s.parse_show(SHOW))}

    def test_parse_three_blocks(self):
        self.assertEqual(len(s.parse_show(SHOW)), 3)

    def test_running_enabled_service(self):
        r = self.rows["waybar.service"]
        self.assertTrue(r["running"] and r["enabled"])
        self.assertEqual((r["name"], r["restarts"], r["is_timer"]), ("waybar", 0, False))

    def test_timer_has_no_restart_count(self):
        r = self.rows["battery-watch.timer"]
        self.assertTrue(r["is_timer"])
        self.assertEqual(r["restarts"], 0)

    def test_failed_and_disabled_unit_that_is_protected(self):
        r = self.rows["swayidle.service"]
        self.assertTrue(r["failed"])
        self.assertFalse(r["enabled"])
        self.assertTrue(r["protected"])
        self.assertEqual(r["restarts"], 3)

    def test_every_startup_unit_is_a_rice_unit(self):
        for u in s.STARTUP_UNITS:
            self.assertTrue(u.endswith((".service", ".timer")))
        self.assertNotIn("sshd.service", s.STARTUP_UNITS)


class TestActionsAreWhitelisted(unittest.TestCase):
    def test_refuses_units_outside_the_list(self):
        for unit in ("sshd.service", "NetworkManager.service", "../x", "waybar", ""):
            okd, msg = s.unit_action(unit, "restart")
            self.assertFalse(okd, unit)
            self.assertIn("not one of the rice", msg)

    def test_refuses_unknown_actions(self):
        for action in ("mask", "kill", "daemon-reload", "isolate", "restart; reboot"):
            okd, msg = s.unit_action("waybar.service", action)
            self.assertFalse(okd, action)
            self.assertIn("unknown action", msg)

    def test_protected_units_need_confirmation_only_when_risky(self):
        self.assertIn("password dialog", s.needs_confirmation("polkit-agent.service", "disable"))
        self.assertIn("locks the screen", s.needs_confirmation("swayidle.service", "stop"))
        self.assertIsNone(s.needs_confirmation("swayidle.service", "restart"))
        self.assertIsNone(s.needs_confirmation("waybar.service", "stop"))

    def test_logs_command(self):
        cmd = s.logs_command("waybar.service", "/usr/bin/kitty")
        self.assertEqual(cmd[-5:], ["--user", "-u", "waybar.service", "-e", "-f"])
        self.assertEqual(cmd[0], "/usr/bin/kitty")
        self.assertIsNone(s.logs_command("sshd.service", "/usr/bin/kitty"),
                          "only the rice's own units may be followed")


class TestIdleValidation(unittest.TestCase):
    def test_valid(self):
        for lock, off in ((10, 15), (5, 8), (0, 0), (0, 5), (5, 0), (240, 0)):
            self.assertTrue(s.validate_idle(lock, off)[0], (lock, off))

    def test_invalid(self):
        for lock, off in ((20, 10), (10, 10), (-1, 5), (5, 999), (241, 0), (True, 5), (5.5, 9)):
            self.assertFalse(s.validate_idle(lock, off)[0], (lock, off))


class TestIdleFile(unittest.TestCase):
    def test_roundtrip_and_defaults(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "idle.conf"
            self.assertEqual(s.read_idle(p), s.DEFAULT_IDLE)
            self.assertEqual(s.write_idle(7, 12, p), (True, ""))
            self.assertEqual(s.read_idle(p), {"lock": 7, "off": 12})
            self.assertEqual(oct(p.stat().st_mode & 0o777), oct(0o644))

    def test_invalid_write_is_refused_and_file_untouched(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "idle.conf"
            s.write_idle(7, 12, p)
            before = p.read_text()
            ok, msg = s.write_idle(30, 20, p)
            self.assertFalse(ok)
            self.assertIn("later than the lock", msg)
            self.assertEqual(p.read_text(), before)

    def test_garbage_and_hostile_files_fall_back_to_defaults(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "idle.conf"
            p.write_text("LOCK_MINUTES=$(rm -rf ~)5\nSCREEN_OFF_MINUTES=9; reboot\n")
            self.assertEqual(s.read_idle(p), s.DEFAULT_IDLE)
            p.write_text("LOCK_MINUTES=20\nSCREEN_OFF_MINUTES=10\n")   # off before lock
            self.assertEqual(s.read_idle(p), s.DEFAULT_IDLE)

    def test_last_valid_line_wins(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "idle.conf"
            p.write_text("LOCK_MINUTES=3\nLOCK_MINUTES=7\nSCREEN_OFF_MINUTES=12\n")
            self.assertEqual(s.read_idle(p), {"lock": 7, "off": 12})

    def test_apply_saves_then_restarts_only_swayidle(self):
        calls = []
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "idle.conf"
            ok, msg = s.apply_idle(6, 9, p, restart=lambda u, a: calls.append((u, a)) or (True, ""))
            self.assertTrue(ok)
            self.assertEqual(calls, [("swayidle.service", "restart")])
            self.assertEqual(s.read_idle(p), {"lock": 6, "off": 9})
            calls.clear()
            ok, _ = s.apply_idle(30, 20, p, restart=lambda u, a: calls.append((u, a)) or (True, ""))
            self.assertFalse(ok)
            self.assertEqual(calls, [], "invalid values must never restart anything")


@unittest.skipUnless(WRAPPER.is_file() and subprocess.run(["which", "bash"], capture_output=True).returncode == 0,
                     "wrapper script not found")
class TestParityWithTheWrapper(unittest.TestCase):
    """The app and scripts/swayidle-run.sh must compute the same timeouts."""

    def wrapper_timeouts(self, conf_text):
        with tempfile.TemporaryDirectory() as d:
            conf = Path(d) / "idle.conf"
            if conf_text is not None:
                conf.write_text(conf_text)
            out = subprocess.run(["bash", str(WRAPPER), "--print"], capture_output=True, text=True,
                                 env={"RICE_IDLE_CONF": str(conf), "HOME": d, "PATH": "/usr/bin:/bin"}).stdout
        words = shlex.split(out)
        return [int(words[i + 1]) // 60 for i, w in enumerate(words)
                if w == "timeout" and "idle-battery.sh" not in words[i + 2]]     # fixed battery-only steps

    def test_battery_steps(self):
        out = subprocess.run(["bash", str(WRAPPER), "--print"], capture_output=True, text=True).stdout
        words = shlex.split(out)
        steps = [(int(words[i + 1]), words[i + 2].split()[-1]) for i, w in enumerate(words)
                 if w == "timeout" and "idle-battery.sh" in words[i + 2]]
        self.assertEqual(steps, [(120, "dim"), (360, "off"), (900, "sleep")])

    def test_values_the_app_writes_are_what_the_wrapper_uses(self):
        for lock, off in ((10, 15), (5, 8), (1, 2), (30, 45), (0, 20), (15, 0)):
            with tempfile.TemporaryDirectory() as d:
                p = Path(d) / "idle.conf"
                s.write_idle(lock, off, p)
                expected = [v for v in (lock, off) if v > 0]
                self.assertEqual(self.wrapper_timeouts(p.read_text()), expected, (lock, off))

    def test_defaults_and_invalid_agree(self):
        self.assertEqual(self.wrapper_timeouts(None), [10, 15])
        self.assertEqual(self.wrapper_timeouts("LOCK_MINUTES=20\nSCREEN_OFF_MINUTES=10\n"), [10, 15])
        self.assertEqual(self.wrapper_timeouts("LOCK_MINUTES=999\n"), [10, 15])


if __name__ == "__main__":
    unittest.main(verbosity=1)
