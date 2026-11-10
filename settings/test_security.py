#!/usr/bin/env python3
"""Tests for rice_settings.backend_security. Sample data is real output from this
machine; /proc is faked with a temp tree. Run: python3 -I settings/test_security.py
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rice_settings import backend_security as s  # noqa: E402

SS = """udp UNCONN 0      0       192.168.68.163:3702  0.0.0.0:* users:(("wsdd",pid=36747,fd=10))
udp UNCONN 0      0              0.0.0.0:5353  0.0.0.0:*
udp UNCONN 0      0                 [::]:5353     [::]:*
udp UNCONN 0      0        127.0.0.53%lo:53    0.0.0.0:*
tcp LISTEN 0      4096         127.0.0.1:631   0.0.0.0:*
tcp LISTEN 0      4096           [::1]:631        [::]:*
tcp LISTEN 0      4096         0.0.0.0:27500   0.0.0.0:*
tcp LISTEN 0      50                 *:1716          *:* users:(("kdeconnectd",pid=5482,fd=18))
garbage line
"""


class TestAddresses(unittest.TestCase):
    def test_split_address_forms(self):
        self.assertEqual(s.split_address("192.168.68.163:3702"), ("192.168.68.163", 3702))
        self.assertEqual(s.split_address("[::1]:631"), ("::1", 631))
        self.assertEqual(s.split_address("127.0.0.53%lo:53"), ("127.0.0.53", 53))
        self.assertEqual(s.split_address("*:1716"), ("*", 1716))
        self.assertEqual(s.split_address("nonsense"), ("", None))

    def test_exposure(self):
        self.assertEqual(s.exposure("127.0.0.1"), "loopback")
        self.assertEqual(s.exposure("::1"), "loopback")
        self.assertEqual(s.exposure("0.0.0.0"), "all")
        self.assertEqual(s.exposure("::"), "all")
        self.assertEqual(s.exposure("*"), "all")
        self.assertEqual(s.exposure("192.168.1.5"), "interface")


class TestParseSs(unittest.TestCase):
    def setUp(self):
        self.ports = s.parse_ss(SS)

    def test_ipv4_and_ipv6_of_same_listener_merge(self):
        mdns = [p for p in self.ports if p["port"] == 5353]
        self.assertEqual(len(mdns), 1)
        cups = [p for p in self.ports if p["port"] == 631]
        self.assertEqual(len(cups), 1)

    def test_program_names_and_unknowns(self):
        by_port = {p["port"]: p for p in self.ports}
        self.assertEqual(by_port[1716]["program"], "kdeconnectd")
        self.assertEqual(by_port[1716]["pid"], 5482)
        self.assertIsNone(by_port[27500]["program"], "no name means not ours: never guess")

    def test_sorted_most_exposed_first(self):
        order = [p["exposure"] for p in self.ports]
        self.assertEqual(order, sorted(order, key=["all", "interface", "loopback"].index))
        self.assertEqual(self.ports[-1]["exposure"], "loopback")

    def test_garbage_ignored(self):
        self.assertEqual(s.parse_ss("garbage\n\n"), [])


class TestFirewall(unittest.TestCase):
    def test_app_never_talks_to_firewalld(self):
        """firewalld triggers admin-password prompts even for reads (seen on this
        machine), so the module must not call it: no busctl, no D-Bus, and
        firewall-cmd only inside the user-run terminal command."""
        import inspect
        src = inspect.getsource(s)
        self.assertNotIn("busctl", src)
        self.assertNotIn("FirewallD1", src)
        for fn in (s.firewall_status, s.collect, s.build_checks):
            self.assertNotIn("firewall-cmd", inspect.getsource(fn))

    def test_status_comes_from_systemd(self):
        real = s._run
        s._run = lambda cmd, timeout=10: (0, "LoadState=loaded\nActiveState=active\n")
        try:
            self.assertEqual(s.firewall_status(), {"available": True, "running": True})
        finally:
            s._run = real

    def test_terminal_command_runs_sudo_visibly(self):
        cmd = s.firewall_terminal_command("/usr/bin/kitty")
        self.assertEqual(cmd[0], "/usr/bin/kitty")
        self.assertIn("sudo firewall-cmd --list-all", cmd[-1])


class TestStale(unittest.TestCase):
    def test_finds_only_own_deleted_executables(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            def proc(pid, exe, comm):
                p = root / str(pid)
                p.mkdir()
                os.symlink(exe, p / "exe")
                (p / "comm").write_text(comm + "\n")
            proc(10, "/usr/bin/kdeconnectd (deleted)", "kdeconnectd")
            proc(11, "/usr/bin/waybar", "waybar")
            (root / "self").mkdir()      # non-numeric entries are skipped
            got = s.stale_processes(root, uid=os.getuid())
            self.assertEqual([(g["pid"], g["comm"], g["exe"]) for g in got],
                             [(10, "kdeconnectd", "/usr/bin/kdeconnectd")])
            self.assertEqual(s.stale_processes(root, uid=os.getuid() + 1), [],
                             "another user's processes are never listed")


class TestStopStale(unittest.TestCase):
    def _proc(self, root, pid, exe):
        d = root / str(pid)
        d.mkdir()
        os.symlink(exe, d / "exe")

    def test_stops_only_a_verified_stale_process_of_this_user(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self._proc(root, 5482, "/usr/bin/kdeconnectd (deleted)")
            self._proc(root, 7, "/usr/bin/waybar")
            sent = []
            self.assertTrue(s.stop_stale(5482, root, kill=lambda p, sig: sent.append(p)))
            self.assertEqual(sent, [5482])
            self.assertFalse(s.stop_stale(7, root, kill=lambda p, sig: sent.append(p)),
                             "a healthy program must never be stopped")
            self.assertFalse(s.stop_stale(999, root, kill=lambda p, sig: sent.append(p)),
                             "a pid that does not exist is a no-op")
            self.assertEqual(sent, [5482])

    def test_refuses_pid_1_and_itself(self):
        sent = []
        self.assertFalse(s.stop_stale(1, kill=lambda p, sig: sent.append(p)))
        self.assertFalse(s.stop_stale(os.getpid(), kill=lambda p, sig: sent.append(p)))
        self.assertEqual(sent, [])


GOOD = {"luks": True, "secure_boot": True, "selinux": "enforcing",
        "firewall": {"available": True, "running": True},
        "screen_lock": True, "fingerprints": 1, "security_updates": {}, "ports": [],
        "stale": [], "ssh_running": False}


def statuses(facts):
    return {r["key"]: r["status"] for r in s.build_checks(facts)}


class TestChecklist(unittest.TestCase):
    def test_all_good(self):
        st = statuses(GOOD)
        self.assertNotIn("warn", st.values())

    def test_maxs_real_machine(self):
        facts = dict(GOOD, secure_boot=False,
                     security_updates={"Critical": 3, "Important": 16},
                     ports=s.parse_ss(SS),
                     stale=[{"pid": 5482, "comm": "kdeconnectd", "exe": "/usr/bin/kdeconnectd"}])
        rows = {r["key"]: r for r in s.build_checks(facts)}
        self.assertEqual(rows["secureboot"]["status"], "warn")
        self.assertEqual(rows["updates"]["status"], "warn")
        self.assertIn("19", rows["updates"]["detail"])
        self.assertEqual(rows["ports"]["status"], "warn")
        self.assertEqual(rows["stale"]["status"], "warn")
        self.assertIn("kdeconnectd", rows["stale"]["detail"])
        self.assertEqual(rows["disk"]["status"], "ok")

    def test_unknowns_are_info_not_alarms(self):
        st = statuses(dict(GOOD, secure_boot=None, selinux=None, fingerprints=None,
                           security_updates=None))
        self.assertEqual(st["secureboot"], "info")
        self.assertEqual(st["selinux"], "info")
        self.assertEqual(st["fingerprint"], "info")
        self.assertEqual(st["updates"], "info")

    def test_firewall_states(self):
        self.assertEqual(statuses(dict(GOOD, firewall={"available": False}))["firewall"], "warn")
        self.assertEqual(statuses(dict(GOOD, firewall={"available": True, "running": False}))["firewall"], "warn")

    def test_loopback_only_listeners_are_not_exposed(self):
        loop = [p for p in s.parse_ss(SS) if p["exposure"] == "loopback"]
        self.assertEqual(statuses(dict(GOOD, ports=loop))["ports"], "ok")


class TestBackupRow(unittest.TestCase):
    def row(self, backup):
        f = dict(GOOD)
        if backup is not None:
            f["backup"] = backup
        return {r["key"]: r for r in s.build_checks(f)}.get("backup")

    def test_absent_facts_add_no_row(self):
        self.assertIsNone(self.row(None))

    def test_levels_map_to_statuses(self):
        none = {"tools": {"snapshot": [], "backup": []}, "timers": [], "snapshot_dirs": []}
        snaps = {"tools": {"snapshot": ["snapper"], "backup": []}, "timers": ["snapper-timeline.timer"],
                 "snapshot_dirs": []}
        full = {"tools": {"snapshot": [], "backup": ["restic"]}, "timers": ["restic-backup.timer"],
                "snapshot_dirs": []}
        self.assertEqual(self.row(none)["status"], "warn")
        self.assertEqual(self.row(snaps)["status"], "info")
        self.assertEqual(self.row(full)["status"], "ok")
        self.assertEqual(self.row(none)["go"], "Backups")


if __name__ == "__main__":
    unittest.main(verbosity=1)
