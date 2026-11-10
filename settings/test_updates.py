#!/usr/bin/env python3
"""Tests for rice_settings.backend_updates (parsers use real output from this machine;
nothing is installed and no network command is run).
Run: python3 -I settings/test_updates.py
"""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rice_settings import backend_updates as u  # noqa: E402

CHECK = """Upgrades
ImageMagick.x86_64                                1:7.1.2.35-1.fc44                      updates
ImageMagick-libs.x86_64                           1:7.1.2.35-1.fc44                      updates
ca-certificates.noarch                            2026.2.92_v9.0.319-2.fc44              updates

Obsoleting packages
not-a-package-line
"""

SEC = """FEDORA-2026-055ec4753d security Moderate                                 zvbi-0.2.46-1.fc44.x86_64 2026-11-03 01:37:18
FEDORA-2026-0609e13c0d security Critical          ca-certificates-2026.2.92_v9.0.319-2.fc44.noarch 2026-10-23 01:21:39
FEDORA-2026-0609e13c0d security Critical          ca-certificates-2026.2.92_v9.0.319-2.fc44.noarch 2026-10-23 01:21:39
FEDORA-2026-aaaaaaaaaa security Important         openssl-3.5.0-1.fc44.x86_64 2026-11-01 10:00:00
FEDORA-2026-bbbbbbbbbb bugfix  None               something-1.0-1.fc44.noarch 2026-11-01 10:00:00
"""

FLATPAK = "Steam\tcom.valvesoftware.Steam\t1.0.0.85\tstable\tx86_64\n\nbroken line\n"


class TestParsers(unittest.TestCase):
    def test_check_update_ignores_headers_and_junk(self):
        pk = u.parse_check_update(CHECK)
        self.assertEqual([p["name"] for p in pk], ["ImageMagick", "ImageMagick-libs", "ca-certificates"])
        self.assertEqual(pk[0]["arch"], "x86_64")
        self.assertEqual(pk[2]["arch"], "noarch")
        self.assertEqual(pk[0]["version"], "1:7.1.2.35-1.fc44")
        self.assertEqual(pk[0]["repo"], "updates")

    def test_security_dedupes_and_orders_by_severity(self):
        adv = u.parse_security(SEC)
        self.assertEqual([a["severity"] for a in adv], ["Critical", "Important", "Moderate"])
        self.assertEqual(len(adv), 3, "duplicate advisory line must collapse; bugfix is not security")
        self.assertTrue(adv[0]["package"].startswith("ca-certificates"))

    def test_summarise(self):
        self.assertEqual(u.summarise_security(u.parse_security(SEC)),
                         {"Critical": 1, "Important": 1, "Moderate": 1})

    def test_flatpak(self):
        self.assertEqual(u.parse_flatpak(FLATPAK),
                         [{"name": "Steam", "app_id": "com.valvesoftware.Steam"}])

    def test_empty_inputs(self):
        self.assertEqual(u.parse_check_update(""), [])
        self.assertEqual(u.parse_security(""), [])
        self.assertEqual(u.parse_flatpak(""), [])


class TestCacheAndAge(unittest.TestCase):
    def test_cache_roundtrip_and_bad_files(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "sub" / "updates.json"
            self.assertIsNone(u.load_cache(p))
            data = {"checked": 123.0, "dnf": [], "security": [], "flatpak": None}
            u.save_cache(data, p)
            self.assertEqual(u.load_cache(p), data)
            p.write_text("not json")
            self.assertIsNone(u.load_cache(p))
            p.write_text('{"no_timestamp": 1}')
            self.assertIsNone(u.load_cache(p))

    def test_describe_age(self):
        now = 1_000_000.0
        self.assertEqual(u.describe_age(now - 5, now), "just now")
        self.assertEqual(u.describe_age(now - 300, now), "5 min ago")
        self.assertEqual(u.describe_age(now - 7200, now), "2 h ago")
        self.assertEqual(u.describe_age(now - 3 * 86400, now), "3 days ago")
        self.assertEqual(u.describe_age(now + 50, now), "just now", "clock skew must not go negative")


class TestUpgradeCommand(unittest.TestCase):
    def test_command_runs_sudo_in_a_terminal_and_is_not_silent(self):
        cmd = u.upgrade_command("/usr/bin/kitty")
        self.assertEqual(cmd[0], "/usr/bin/kitty")
        shell = cmd[-1]
        self.assertIn("sudo dnf upgrade", shell)
        self.assertNotIn("-y", shell.split(), "must never auto-confirm the upgrade")
        self.assertNotIn("--assumeyes", shell)

    def test_no_terminal_means_no_command(self):
        import shutil
        real = shutil.which
        shutil.which = lambda name: None
        try:
            self.assertIsNone(u.upgrade_command())
        finally:
            shutil.which = real


if __name__ == "__main__":
    unittest.main(verbosity=1)
