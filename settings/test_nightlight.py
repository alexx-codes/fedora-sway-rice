#!/usr/bin/env python3
"""Tests for backend_nightlight, including parity with the REAL wrapper script
(scripts/nightlight-run.sh --print). Nothing here starts a service or touches your
nightlight.conf (temp paths and fakes only).
Run: python3 -I settings/test_nightlight.py
"""
import inspect
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rice_settings import backend_nightlight as n  # noqa: E402

WRAPPER = Path(__file__).resolve().parent.parent / "scripts" / "nightlight-run.sh"


class TestValidate(unittest.TestCase):
    def test_valid(self):
        for args in ((3400, "20:00", "07:00"), (1000, "00:00", "23:59"), (6500, "19:30", "06:15")):
            self.assertTrue(n.validate(*args)[0], args)

    def test_invalid(self):
        for args in ((999, "20:00", "07:00"), (6501, "20:00", "07:00"), (True, "20:00", "07:00"),
                     (3400.5, "20:00", "07:00"), (3400, "24:00", "07:00"), (3400, "20:60", "07:00"),
                     (3400, "8pm", "07:00"), (3400, "20:00", "20:00"), (3400, None, "07:00"),
                     (3400, "20:00\n", "07:00")):
            self.assertFalse(n.validate(*args)[0], args)

    def test_descriptions(self):
        self.assertEqual([n.describe_temp(t) for t in (6000, 4000, 3400, 2000)],
                         ["slightly warm", "warm", "very warm", "deep amber"])


class TestConfFile(unittest.TestCase):
    def test_roundtrip_defaults_and_permissions(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "nightlight.conf"
            self.assertEqual(n.read_conf(p), n.DEFAULTS)
            self.assertEqual(n.write_conf(2700, "21:30", "06:15", p), (True, ""))
            self.assertEqual(n.read_conf(p), {"temp": 2700, "sunset": "21:30", "sunrise": "06:15"})
            self.assertEqual(oct(p.stat().st_mode & 0o777), oct(0o644))

    def test_invalid_write_refused_file_untouched(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "nightlight.conf"
            n.write_conf(2700, "21:30", "06:15", p)
            before = p.read_text()
            self.assertFalse(n.write_conf(50, "21:30", "06:15", p)[0])
            self.assertEqual(p.read_text(), before)

    def test_hostile_file_falls_back(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "nightlight.conf"
            p.write_text("NIGHT_TEMP=$(rm -rf ~)4000\nSUNSET=20:00; reboot\nSUNRISE=08:00\n")
            self.assertEqual(n.read_conf(p), {"temp": 3400, "sunset": "20:00", "sunrise": "08:00"})
            p.write_text("SUNSET=08:00\nSUNRISE=08:00\n")
            self.assertEqual(n.read_conf(p), n.DEFAULTS)


class TestUnitControl(unittest.TestCase):
    def test_enable_refused_without_wlsunset(self):
        calls = []
        orig = n.installed
        n.installed = lambda: False
        try:
            ok, msg = n.set_enabled(True, run=lambda *a: calls.append(a) or (0, ""))
        finally:
            n.installed = orig
        self.assertFalse(ok)
        self.assertIn("sudo dnf install wlsunset", msg)
        self.assertEqual(calls, [], "must not enable a unit that cannot run")

    def test_apply_restarts_only_when_active_and_only_this_unit(self):
        calls = []
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "c.conf"
            run = lambda *a: calls.append(a) or (0, "")
            self.assertTrue(n.apply(3000, "21:00", "07:00", p, is_active=lambda: False, run=run)[0])
            self.assertEqual(calls, [])
            self.assertTrue(n.apply(3000, "21:00", "07:00", p, is_active=lambda: True, run=run)[0])
            self.assertEqual(calls, [("restart", "nightlight.service")])
            calls.clear()
            self.assertFalse(n.apply(10, "21:00", "07:00", p, is_active=lambda: True, run=run)[0])
            self.assertEqual(calls, [], "invalid values must never restart anything")

    def test_module_only_touches_its_own_unit(self):
        src = inspect.getsource(n).replace(n.INSTALL_COMMAND, "")   # the hint text is allowed
        for forbidden in ("sudo", "pkexec", "swayidle", "daemon-reload", "waybar"):
            self.assertNotIn(forbidden, src)
        self.assertEqual(n.UNIT, "nightlight.service")


@unittest.skipUnless(WRAPPER.is_file(), "wrapper script not found")
class TestParityWithTheWrapper(unittest.TestCase):
    def wrapper_args(self, conf_text):
        with tempfile.TemporaryDirectory() as d:
            conf = Path(d) / "c.conf"
            if conf_text is not None:
                conf.write_text(conf_text)
            out = subprocess.run(["bash", str(WRAPPER), "--print"], capture_output=True, text=True,
                                 env={"RICE_NIGHTLIGHT_CONF": str(conf), "HOME": d,
                                      "PATH": "/usr/bin:/bin"}).stdout
        w = shlex.split(out)
        return {"temp": int(w[w.index("-t") + 1]), "sunrise": w[w.index("-S") + 1],
                "sunset": w[w.index("-s") + 1]}

    def test_values_the_app_writes_are_what_the_wrapper_uses(self):
        for temp, ss, sr in ((3400, "20:00", "07:00"), (1000, "00:00", "23:59"),
                             (6500, "19:30", "06:15"), (2700, "21:30", "05:00")):
            with tempfile.TemporaryDirectory() as d:
                p = Path(d) / "c.conf"
                n.write_conf(temp, ss, sr, p)
                self.assertEqual(self.wrapper_args(p.read_text()),
                                 {"temp": temp, "sunset": ss, "sunrise": sr})

    def test_defaults_and_invalid_agree(self):
        want = {"temp": 3400, "sunset": "20:00", "sunrise": "07:00"}
        self.assertEqual(self.wrapper_args(None), want)
        self.assertEqual(self.wrapper_args("SUNSET=08:00\nSUNRISE=08:00\n"), want)
        self.assertEqual(self.wrapper_args("NIGHT_TEMP=9999\n"), want)


if __name__ == "__main__":
    unittest.main(verbosity=1)
