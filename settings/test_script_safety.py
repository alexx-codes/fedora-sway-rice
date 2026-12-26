#!/usr/bin/env python3
"""Behaviour tests for the keybind scripts that guard the session: Wi-Fi password handling, the lock
screen and the lid. Every external tool is a logging stub on PATH, so nothing here touches the real
network, display, notifications or lock screen.

Run: python3 -I settings/test_script_safety.py
"""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SCRIPTS = REPO / "scripts"


class Sandbox(unittest.TestCase):
    """A scratch dir with copies of the scripts, a stub bin/ first on PATH, and a shared call log."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.bin = self.tmp / "bin"; self.bin.mkdir()
        self.scripts = self.tmp / "home/.config/rice/scripts"; self.scripts.mkdir(parents=True)
        for f in SCRIPTS.glob("*.sh"):
            shutil.copy(f, self.scripts / f.name)
        self.log = self.tmp / "calls.log"; self.log.touch()
        self.env = dict(os.environ, PATH=f"{self.bin}:{os.environ['PATH']}", HOME=str(self.tmp / "home"),
                        LOG=str(self.log), DBUS_SESSION_BUS_ADDRESS="unix:path=/nonexistent")
        self.env.pop("RICE_NO_JOURNAL", None)
        self.env.pop("SWAYSOCK", None)

    def isolate_path(self):
        """PATH = only our stubs plus a few basic tools. A script that calls anything else (the real
        swaylock, systemctl suspend, ...) simply fails to find it, so a test can never lock or suspend
        the machine it runs on."""
        for tool in ("bash", "sh", "env", "dirname", "pidof", "seq", "sleep", "sed", "cat", "tr", "mkdir"):
            real = shutil.which(tool)
            if real and not (self.bin / tool).exists():
                (self.bin / tool).symlink_to(real)
        self.env["PATH"] = str(self.bin)

    def stub(self, name, body="", log=True):
        """A stub tool that records `name args` and then runs `body` (sh)."""
        rec = f'echo "{name} $*" >> "$LOG"\n' if log else ""
        p = self.bin / name
        p.write_text(f"#!/bin/sh\n{rec}{body}\n"); p.chmod(0o755)

    def run_script(self, name, *args, timeout=30):
        return subprocess.run([str(self.scripts / name), *args], capture_output=True, text=True,
                              env=self.env, stdin=subprocess.DEVNULL, timeout=timeout)

    def calls(self):
        return self.log.read_text().splitlines()


class TestConnectWifi(Sandbox):
    PASSWORD = "hunter2-secret"

    def setUp(self):
        super().setUp()
        self.answers = self.tmp / "answers"; self.counter = self.tmp / "n"; self.counter.write_text("0")
        # rofi: answer the Nth prompt with the Nth line of $answers
        self.stub("rofi", f'cat >/dev/null; n=$(($(cat {self.counter}) + 1)); echo $n > {self.counter}; '
                          f'sed -n "${{n}}p" {self.answers}')
        self.stub("nmcli", r'''case "$*" in
  "-t radio wifi") echo enabled ;;
  "--get-values SSID device wifi list") printf 'a\\:b\nhome\noffice\n' ;;
  "-t -f SSID,SECURITY device wifi list") printf 'a\\:b:WPA2\nhome:--\noffice:WPA2\n' ;;
  "device wifi connect"*) if [ -n "${FAIL:-}" ]; then echo "Error: activation failed: $*" >&2; exit 4; fi ;;
esac''')
        self.stub("notify-send", 'echo "BODY: $*" >> "$LOG.notify"')
        self.stub("systemd-cat", 'cat >> "$LOG.journal"', log=False)
        self.stub("pkill", log=False)

    def pick(self, *lines):
        self.answers.write_text("\n".join(lines) + "\n")

    def text(self, suffix):
        p = Path(str(self.log) + suffix)
        return p.read_text() if p.exists() else ""

    def test_a_failed_connect_never_leaks_the_password_to_notifications_or_the_journal(self):
        self.pick("office", self.PASSWORD)      # a plain secured network: the colon bug must not hide the leak
        self.env["FAIL"] = "1"
        r = self.run_script("connect-wifi.sh")
        self.assertEqual(r.returncode, 1)
        self.assertIn(f"nmcli device wifi connect office password {self.PASSWORD}", self.calls())   # it did try the password
        self.assertIn("failed", self.text(".notify"))                       # the user is still told
        for where in (self.text(".notify"), self.text(".journal"), r.stdout, r.stderr):
            self.assertNotIn(self.PASSWORD, where)

    def test_a_network_with_a_colon_in_its_name_is_connected_as_typed_and_asks_for_a_password(self):
        self.pick("a:b", self.PASSWORD)
        r = self.run_script("connect-wifi.sh")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(f"nmcli device wifi connect a:b password {self.PASSWORD}", self.calls())

    def test_an_open_network_connects_without_a_password_prompt(self):
        self.pick("home")
        r = self.run_script("connect-wifi.sh")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("nmcli device wifi connect home", self.calls())
        self.assertEqual(self.counter.read_text().strip(), "1")             # only the network picker ran


def lockers_running():
    return subprocess.run(["pidof", "hyprlock", "swaylock"], capture_output=True).returncode == 0


@unittest.skipIf(lockers_running(), "a real locker is running right now (lock.sh would see it)")
class TestLock(Sandbox):
    def setUp(self):
        super().setUp()
        self.isolate_path()
        self.stub("notify-send", 'echo "BODY: $*" >> "$LOG.notify"')
        self.stub("hyprlock", 'echo $$ > "$LOG.hlpid"\ncase "${HL_MODE:-hold}" in die) exit 1;; ok) exit 0;; *) sleep 3;; esac')
        self.addCleanup(self.reap)

    def reap(self):                                     # only ever our own stub, by pid, never by name
        pid = Path(str(self.log) + ".hlpid")
        if pid.exists():
            subprocess.run(["kill", pid.read_text().strip()], capture_output=True)

    def with_swaylock(self):
        self.stub("swaylock")

    def notified(self):
        p = Path(str(self.log) + ".notify")
        return p.read_text() if p.exists() else ""

    def test_before_sleep_falls_back_to_swaylock_when_hyprlock_dies_at_once(self):
        self.with_swaylock(); self.env["HL_MODE"] = "die"
        r = self.run_script("lock.sh", "--pre-sleep")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("swaylock -f", self.calls())
        self.assertIn("locking with swaylock", self.notified())

    def test_before_sleep_refuses_to_succeed_when_nothing_is_holding_the_screen(self):
        self.env["HL_MODE"] = "die"                        # and no swaylock on PATH
        r = self.run_script("lock.sh", "--pre-sleep")
        self.assertNotEqual(r.returncode, 0)               # so swayidle will not suspend on top of it
        self.assertIn("NOT locked", self.notified())

    def test_before_sleep_is_fine_when_hyprlock_stays_up(self):
        self.with_swaylock(); self.env["HL_MODE"] = "hold"
        r = self.run_script("lock.sh", "--pre-sleep")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("swaylock -f", self.calls())

    def test_foreground_lock_falls_back_when_hyprlock_crashes(self):
        self.with_swaylock(); self.env["HL_MODE"] = "die"
        r = self.run_script("lock.sh")
        self.assertIn("swaylock -f", self.calls())
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_foreground_lock_does_nothing_more_after_a_normal_unlock(self):
        self.with_swaylock(); self.env["HL_MODE"] = "ok"
        r = self.run_script("lock.sh")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("swaylock -f", self.calls())


class TestLidAndPowerMenu(Sandbox):
    def setUp(self):
        super().setUp()
        self.isolate_path()
        for t in ("notify-send", "systemctl", "swaymsg"):
            self.stub(t, 'echo "BODY: $*" >> "$LOG.notify"' if t == "notify-send" else "")
        # lock.sh stub: records the call and exits with $LOCK_RC (default 0)
        lock = self.scripts / "lock.sh"
        lock.write_text('#!/bin/sh\necho "lock.sh $*" >> "$LOG"\nexit "${LOCK_RC:-0}"\n'); lock.chmod(0o755)

    def test_closing_the_lid_locks_first_then_suspends(self):
        r = self.run_script("lid.sh", "close")
        self.assertEqual(r.returncode, 0, r.stderr)
        c = self.calls()
        self.assertIn("lock.sh --pre-sleep", c)
        self.assertLess(c.index("lock.sh --pre-sleep"), c.index("systemctl suspend"))

    def test_closing_the_lid_does_not_suspend_an_unlocked_session(self):
        self.env["LOCK_RC"] = "1"
        self.run_script("lid.sh", "close")
        self.assertNotIn("systemctl suspend", self.calls())
        self.assertIn("NOT suspending", (Path(str(self.log) + ".notify")).read_text())

    def test_the_power_menu_suspend_entry_locks_first_and_refuses_when_it_cannot(self):
        self.stub("rofi", 'cat >/dev/null; printf "\\363\\260\\244\\204  Suspend\\n"', log=False)
        self.run_script("powermenu.sh")
        c = self.calls()
        self.assertLess(c.index("lock.sh --pre-sleep"), c.index("systemctl suspend"))
        self.log.write_text(""); self.env["LOCK_RC"] = "1"
        self.run_script("powermenu.sh")
        self.assertNotIn("systemctl suspend", self.calls())


class TestIdleMinutes(Sandbox):
    def idle(self, conf):
        (self.tmp / "idle.conf").write_text(conf)
        self.env["RICE_IDLE_CONF"] = str(self.tmp / "idle.conf")
        r = self.run_script("swayidle-run.sh", "--print")
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def test_zero_padded_minutes_are_decimal_not_octal(self):
        # "08" is an invalid octal in $(( )): it used to abort and leave the idle lock without a timeout
        out = self.idle("LOCK_MINUTES=08\nSCREEN_OFF_MINUTES=15\n")
        self.assertIn("timeout 480 ", out)
        self.assertIn("lock.sh", out.split("timeout 480 ")[1].split(" timeout")[0])

    def test_010_means_ten_not_eight(self):
        self.assertIn("timeout 600 ", self.idle("LOCK_MINUTES=010\nSCREEN_OFF_MINUTES=15\n"))

    def test_plain_minutes_still_work(self):
        self.assertIn("timeout 300 ", self.idle("LOCK_MINUTES=5\nSCREEN_OFF_MINUTES=15\n"))


if __name__ == "__main__":
    unittest.main(verbosity=1)
