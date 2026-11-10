#!/usr/bin/env python3
"""Tests for helper/rice-settings-helper using a FAKE sysfs and a temp /etc/tlp.d.
Nothing here needs root, touches your battery, or your real TLP config.
Run: python3 -I settings/test_helper.py
"""
import importlib.machinery
import importlib.util
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path

PATH = Path(__file__).resolve().parent / "helper" / "rice-settings-helper"
sys.dont_write_bytecode = True
loader = importlib.machinery.SourceFileLoader("rice_helper", str(PATH))
spec = importlib.util.spec_from_loader("rice_helper", loader)
h = importlib.util.module_from_spec(spec)
loader.exec_module(h)


def fake_sysfs(root, start="0", end="100"):
    bat = Path(root) / "BAT0"
    bat.mkdir(parents=True)
    (bat / "charge_control_start_threshold").write_text(start + "\n")
    (bat / "charge_control_end_threshold").write_text(end + "\n")
    return bat


class TestParse(unittest.TestCase):
    def test_valid(self):
        for s, e in (("75", "80"), ("0", "50"), ("99", "100"), ("96", "100"), ("040", "090")):
            self.assertEqual(h.parse_limit(s, e), (int(s), int(e)))

    def test_rejects_everything_odd(self):
        bad = [("80", "80"), ("85", "80"), ("0", "49"), ("0", "101"), ("100", "100"),
               ("-5", "80"), ("+5", "80"), ("7 5", "80"), ("75", "80 "), ("", "80"),
               ("75", ""), ("0x4b", "80"), ("75;reboot", "80"), ("75", "80\n"),
               ("$(id)", "80"), ("١٢", "80"), ("1000", "100"), ("7.5", "80"), ("75", "8e1")]
        for s, e in bad:
            with self.assertRaises(h.HelperError, msg=repr((s, e))):
                h.parse_limit(s, e)

    def test_non_strings_rejected(self):
        with self.assertRaises(h.HelperError):
            h.parse_limit(75, "80")


class TestWrites(unittest.TestCase):
    def test_conf_is_atomic_644_and_leaves_no_temp_files(self):
        with tempfile.TemporaryDirectory() as d:
            h.write_conf_atomic(d, 75, 80)
            self.assertEqual(sorted(os.listdir(d)), [h.CONF_NAME])
            p = Path(d) / h.CONF_NAME
            self.assertEqual(stat.S_IMODE(p.stat().st_mode), 0o644)
            self.assertIn("START_CHARGE_THRESH_BAT0=75\nSTOP_CHARGE_THRESH_BAT0=80\n", p.read_text())
            h.write_conf_atomic(d, 40, 60)                      # overwrite is clean
            self.assertIn("STOP_CHARGE_THRESH_BAT0=60", p.read_text())
            self.assertEqual(sorted(os.listdir(d)), [h.CONF_NAME])

    def test_refuses_a_symlink_at_the_target(self):
        with tempfile.TemporaryDirectory() as d:
            victim = Path(d) / "victim"
            victim.write_text("precious")
            tlp = Path(d) / "tlp.d"
            tlp.mkdir()
            os.symlink(victim, tlp / h.CONF_NAME)
            with self.assertRaises(h.HelperError):
                h.write_conf_atomic(str(tlp), 75, 80)
            self.assertEqual(victim.read_text(), "precious")

    def test_threshold_write_order_is_valid_at_every_step(self):
        """The kernel rejects start >= end, so: start->0, end, real start."""
        with tempfile.TemporaryDirectory() as d:
            fake_sysfs(d, start="90", end="95")
            writes, real_open = [], open

            def spy(path, mode="r", *a, **k):
                if "w" in mode:
                    fh = real_open(path, mode, *a, **k)
                    orig_write = fh.write
                    fh.write = lambda s: (writes.append((os.path.basename(path), s.strip())), orig_write(s))[1]
                    return fh
                return real_open(path, mode, *a, **k)

            h.open = spy
            try:
                h.apply_thresholds(d, 60, 70)
            finally:
                del h.open
            self.assertEqual(writes, [("charge_control_start_threshold", "0"),
                                      ("charge_control_end_threshold", "70"),
                                      ("charge_control_start_threshold", "60")])

    def test_unsupported_battery_is_refused_before_any_write(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "BAT0").mkdir()
            with self.assertRaises(h.HelperError):
                h.apply_thresholds(d, 75, 80)


class TestWholeVerb(unittest.TestCase):
    def test_set_charge_limit_end_to_end(self):
        with tempfile.TemporaryDirectory() as d:
            sysfs, tlp = Path(d) / "ps", Path(d) / "tlp.d"
            bat = fake_sysfs(sysfs)
            msg = h.set_charge_limit("75", "80", str(sysfs), str(tlp))
            self.assertIn("stop 80%", msg)
            self.assertEqual((bat / "charge_control_end_threshold").read_text().strip(), "80")
            self.assertEqual((bat / "charge_control_start_threshold").read_text().strip(), "75")
            self.assertIn("STOP_CHARGE_THRESH_BAT0=80", (tlp / h.CONF_NAME).read_text())

    def test_invalid_input_changes_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            sysfs, tlp = Path(d) / "ps", Path(d) / "tlp.d"
            bat = fake_sysfs(sysfs)
            for args in (("80", "75"), ("x", "80"), ("75", "999")):
                with self.assertRaises(h.HelperError):
                    h.set_charge_limit(*args, str(sysfs), str(tlp))
            self.assertFalse(tlp.exists(), "validation must happen before any file is created")
            self.assertEqual((bat / "charge_control_end_threshold").read_text().strip(), "100")

    def test_missing_battery(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(h.HelperError):
                h.set_charge_limit("75", "80", d, str(Path(d) / "t"))
            self.assertFalse((Path(d) / "t").exists())


class TestMain(unittest.TestCase):
    def test_version_needs_no_root(self):
        self.assertEqual(h.main(["x", "--version"]), 0)

    @unittest.skipIf(os.geteuid() == 0, "only meaningful as a normal user")
    def test_refuses_to_run_unless_root(self):
        self.assertEqual(h.main(["x", "set-charge-limit", "75", "80"]), 2)

    def test_whitelist_is_exactly_one_verb_and_arity_checked(self):
        self.assertEqual(list(h.VERBS), ["set-charge-limit"])
        real = os.geteuid
        os.geteuid = lambda: 0
        try:
            for argv in (["x"], ["x", "reboot"], ["x", "set-charge-limit"],
                         ["x", "set-charge-limit", "75", "80", "extra"], ["x", "sh", "-c", "id"]):
                self.assertEqual(h.main(argv), 2, argv)
        finally:
            os.geteuid = real

    def test_source_never_starts_a_shell_or_subprocess(self):
        src = PATH.read_text()
        for forbidden in ("subprocess", "os.system", "os.popen", "shell=True", "eval(", "exec(",
                          "__import__", "pickle", "environ"):
            self.assertNotIn(forbidden, src, forbidden)

    def test_shebang_is_isolated_python(self):
        self.assertEqual(PATH.read_text().splitlines()[0], "#!/usr/bin/python3 -I")


class TestPolicyAndScripts(unittest.TestCase):
    def test_policy_is_bound_to_the_helper_path_and_asks_for_admin(self):
        text = (PATH.parent / "dev.rice.settings.helper.policy").read_text()
        self.assertIn('id="dev.rice.settings.helper"', text)
        self.assertIn("/usr/local/libexec/rice-settings-helper", text)
        self.assertNotIn("<allow_active>yes", text)
        self.assertNotIn("allow_any>yes", text)

    def test_scripts_are_executable_and_syntactically_valid(self):
        import subprocess
        for name in ("install-helper.sh", "uninstall-helper.sh"):
            p = PATH.parent / name
            self.assertTrue(os.access(p, os.X_OK))
            self.assertEqual(subprocess.run(["bash", "-n", str(p)]).returncode, 0)


if __name__ == "__main__":
    unittest.main(verbosity=1)
