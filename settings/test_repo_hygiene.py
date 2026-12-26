#!/usr/bin/env python3
"""Repo-wide checks for mistakes that only show up once the rice is deployed or running.

Each one is a bug a live audit found that no other test could see:
  * a script that spells out a placeholder token gets it rewritten by install.sh's sed
  * a typo'd key in a systemd unit is silently ignored by systemd
  * the shared failure logger wrote the test suites' bad inputs into the real journal

Run: python3 -I settings/test_repo_hygiene.py
"""
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def deploy_tokens():
    """The __NAME__ placeholders install.sh's deploy_tree substitutes (read from the script itself)."""
    body = (REPO / "install.sh").read_text().split("deploy_tree() {", 1)[1].split("\n}\n", 1)[0]
    return re.findall(r"s\|(__[A-Z_]+__)\|", body)


class TestPlaceholderChecks(unittest.TestCase):
    def test_install_substitutes_the_tokens_we_think_it_does(self):
        self.assertEqual(sorted(deploy_tokens()), ["__HOME__", "__PANEL_SCALE__", "__THERMAL_ZONE__"])

    def test_scripts_that_look_for_leaked_tokens_survive_the_deploy_sed(self):
        # install.sh runs sed over every deployed script. A script that only *checks* for the tokens
        # must not contain them verbatim, or the deployed copy checks for /home/you, "8" and "1".
        tokens = deploy_tokens()
        for name in ("lib-preflight.sh", "theme-from-wallpaper.sh"):
            text = (REPO / "scripts" / name).read_text()
            for tok in tokens:
                self.assertNotIn(tok, text, f"{name} spells {tok}: install.sh would rewrite it")

    def test_the_preflight_leak_check_still_finds_a_real_leak_and_nothing_else(self):
        # run the real check's grep, copied out of lib-preflight.sh, on a clean and a leaky tree
        src = (REPO / "scripts/lib-preflight.sh").read_text()
        m = re.search(r"local _t='(__)'\n\s*if (grep -rql \"[^\"]+\")", src)
        self.assertIsNotNone(m, "leak check not found in lib-preflight.sh")
        with tempfile.TemporaryDirectory() as d:
            tree = Path(d, "cfg"); tree.mkdir()
            (tree / "clean").write_text("margin: 8; scale 1; /home/someone\n")
            run = lambda: subprocess.run(
                ["bash", "-c", f"_t='{m.group(1)}'; {m.group(2)} {tree}"], capture_output=True).returncode
            self.assertNotEqual(run(), 0, "clean tree must not look like a leak")
            (tree / "leak").write_text("position __" + "HOME" + "__/x\n")
            self.assertEqual(run(), 0, "a leaked token must be found")


@unittest.skipUnless(shutil.which("systemd-analyze"), "systemd-analyze needed")
class TestSystemdUnits(unittest.TestCase):
    def test_no_unit_uses_a_key_systemd_does_not_know(self):
        # systemd logs "Unknown key" and carries on, so a typo (ConditionPathIsExecutable for
        # ConditionFileIsExecutable) quietly disables the guard it was written for
        with tempfile.TemporaryDirectory() as d:
            for f in [*(REPO / "systemd").glob("*.service"), *(REPO / "systemd").glob("*.timer")]:
                shutil.copy(f, d)
            files = sorted(p.name for p in Path(d).iterdir())
            r = subprocess.run(["systemd-analyze", "--user", "verify", *files], cwd=d,
                               capture_output=True, text=True,
                               env=dict(os.environ, DBUS_SESSION_BUS_ADDRESS="unix:path=/nonexistent"))
        bad = [l for l in (r.stdout + r.stderr).splitlines() if re.search(r"Unknown (key|section)", l)]
        self.assertEqual(bad, [])


class TestFailureLogger(unittest.TestCase):
    def run_notify(self, **extra):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d); (d / "bin").mkdir()
            for tool in ("notify-send", "systemd-cat"):
                drain = "cat >/dev/null\n" if tool == "systemd-cat" else ""     # only the logger reads stdin
                (d / "bin" / tool).write_text(f'#!/bin/sh\necho {tool} >> "{d}/calls"\n{drain}')
                (d / "bin" / tool).chmod(0o755)
            env = dict(os.environ, PATH=f"{d}/bin:{os.environ['PATH']}", **extra)
            env.pop("RICE_NO_JOURNAL", None) if "RICE_NO_JOURNAL" not in extra else None
            r = subprocess.run(["bash", "-c", f'. "{REPO}/scripts/lib-notify.sh"; notify_fail "T" "B"'],
                               capture_output=True, text=True, env=env, stdin=subprocess.DEVNULL, timeout=30)
            calls = (d / "calls").read_text().split() if (d / "calls").exists() else []
        return r, calls

    def test_failures_go_to_the_journal_by_default(self):
        r, calls = self.run_notify()
        self.assertIn("systemd-cat", calls)

    def test_no_journal_switch_keeps_them_out_and_on_stderr(self):
        r, calls = self.run_notify(RICE_NO_JOURNAL="1")
        self.assertNotIn("systemd-cat", calls)
        self.assertIn("rice-key: T: B", r.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=1)
