#!/usr/bin/env python3
"""Tests for rice_settings.backend_battery using a fake /sys/class/power_supply tree.
Run: python3 -I settings/test_battery.py
"""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rice_settings import backend_battery as bb  # noqa: E402


def make_battery(root: Path, **files) -> Path:
    bat = root / "BAT0"
    bat.mkdir(parents=True)
    for name, value in files.items():
        (bat / name).write_text(f"{value}\n")
    return bat


# the real numbers from Max's ThinkPad
THINKPAD = dict(status="Discharging", capacity=76, cycle_count=163,
                energy_full=49_170_000, energy_full_design=57_000_000,
                energy_now=37_000_000, power_now=8_000_000,
                charge_control_start_threshold=75, charge_control_end_threshold=100,
                manufacturer="SMP", model_name="5B10W51")


class TestReadBattery(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_no_battery_returns_none(self):
        self.assertIsNone(bb.read_battery(self.root))

    def test_thinkpad_numbers(self):
        make_battery(self.root, **THINKPAD)
        b = bb.read_battery(self.root)
        self.assertEqual(b["capacity"], 76)
        self.assertEqual(b["cycles"], 163)
        self.assertAlmostEqual(b["health_pct"], 86.3, places=1)
        self.assertEqual(b["health_label"], "Good")
        self.assertAlmostEqual(b["full_wh"], 49.17, places=2)
        self.assertAlmostEqual(b["design_wh"], 57.0, places=2)
        self.assertAlmostEqual(b["power_w"], 8.0)
        self.assertAlmostEqual(b["hours"], 37.0 / 8.0)            # 4 h 37 min left
        self.assertTrue(b["thresholds_supported"])
        self.assertEqual((b["start_threshold"], b["end_threshold"]), (75, 100))

    def test_charging_estimates_time_to_full(self):
        make_battery(self.root, **{**THINKPAD, "status": "Charging"})
        b = bb.read_battery(self.root)
        self.assertAlmostEqual(b["hours"], (49.17 - 37.0) / 8.0, places=2)

    def test_no_estimate_when_draw_is_tiny_or_full(self):
        make_battery(self.root, **{**THINKPAD, "status": "Full", "power_now": 0})
        self.assertIsNone(bb.read_battery(self.root)["hours"])

    def test_charge_based_battery_is_normalised(self):
        make_battery(self.root, status="Discharging", capacity=50, charge_full=4_000_000,
                     charge_full_design=5_000_000, charge_now=2_000_000,
                     current_now=1_000_000, voltage_now=12_000_000)
        b = bb.read_battery(self.root)
        self.assertAlmostEqual(b["health_pct"], 80.0)
        self.assertAlmostEqual(b["power_w"], 12.0)                # 1 A x 12 V
        self.assertIsNone(b["hours"], "no estimate without energy units")
        self.assertIsNone(b["full_wh"])

    def test_missing_files_do_not_crash(self):
        make_battery(self.root, status="Unknown")
        b = bb.read_battery(self.root)
        self.assertIsNone(b["capacity"])
        self.assertIsNone(b["health_pct"])
        self.assertFalse(b["thresholds_supported"])

    def test_older_threshold_file_names(self):
        make_battery(self.root, **{**THINKPAD})
        bat = self.root / "BAT0"
        (bat / "charge_control_start_threshold").unlink()
        (bat / "charge_control_end_threshold").unlink()
        (bat / "charge_start_threshold").write_text("40\n")
        (bat / "charge_stop_threshold").write_text("80\n")
        b = bb.read_battery(self.root)
        self.assertEqual((b["start_threshold"], b["end_threshold"]), (40, 80))


class TestFormatting(unittest.TestCase):
    def test_health_labels(self):
        self.assertEqual([bb.health_label(x) for x in (95, 85, 72, 50)],
                         ["Excellent", "Good", "Fair", "Worn"])

    def test_format_hours(self):
        self.assertEqual(bb.format_hours(3.3333), "3 h 20 min")
        self.assertEqual(bb.format_hours(0.5), "30 min")
        self.assertEqual(bb.format_hours(None), "")
        self.assertEqual(bb.format_hours(99), "", "absurd estimates are hidden")

    def test_charge_limit_wording(self):
        self.assertEqual(bb.describe_charge_limit(75, 100), "No limit: charges to 100%")
        self.assertEqual(bb.describe_charge_limit(75, 80),
                         "Stops charging at 80%, resumes below 75%")
        self.assertEqual(bb.describe_charge_limit(None, 80), "Stops charging at 80%")
        self.assertIn("Not supported", bb.describe_charge_limit(None, None))

    def test_on_ac(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self.assertIsNone(bb.on_ac(root))
            (root / "AC").mkdir()
            (root / "AC" / "online").write_text("0\n")
            self.assertFalse(bb.on_ac(root))
            (root / "AC" / "online").write_text("1\n")
            self.assertTrue(bb.on_ac(root))


if __name__ == "__main__":
    unittest.main(verbosity=1)
