#!/usr/bin/env python3
"""Tests for rice_settings.backend_health (no display, no root, no real processes
killed: every kill goes through an injected fake).
Run: python3 -I settings/test_health.py
"""
import signal
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rice_settings import backend_health as h  # noqa: E402

UID = 1000


def P(pid, ppid, comm, uid=UID):
    return {"pid": pid, "ppid": ppid, "comm": comm, "args": comm, "uid": uid, "started": pid}


# the situation found on this machine: swaybg started by systemd AND by sway
PROCS = [P(1, 0, "systemd", 0), P(2354, 1, "systemd"), P(2438, 2354, "sway"),
         P(100, 2354, "swaybg"), P(101, 2438, "swaybg"),
         P(200, 2354, "wl-paste"), P(201, 2354, "wl-paste"),
         P(300, 2354, "waybar")]


class TestParseStat(unittest.TestCase):
    def test_plain(self):
        self.assertEqual(h.parse_stat("1234 (waybar) S 1 1234 1234 0 -1 4194560 100 0 0 0 5 3 0 0 20 0 1 0 777 1 1"),
                         ("waybar", 1, 777))

    def test_comm_with_spaces_and_parentheses(self):
        s = "55 (Isolated Web Co) S 3130 55 55 0 -1 0 0 0 0 0 0 0 0 0 20 0 1 0 999 1 1"
        self.assertEqual(h.parse_stat(s)[0], "Isolated Web Co")
        s2 = "56 (a) b (c)) S 7 56 56 0 -1 0 0 0 0 0 0 0 0 0 20 0 1 0 42 1 1"
        self.assertEqual(h.parse_stat(s2), ("a) b (c)", 7, 42))

    def test_garbage_returns_none(self):
        self.assertIsNone(h.parse_stat("nonsense"))
        self.assertIsNone(h.parse_stat("1 (x) S"))


class TestDuplicates(unittest.TestCase):
    def test_finds_the_sway_started_swaybg(self):
        dups = h.find_duplicates(PROCS, uid=UID)
        self.assertEqual(len(dups), 1)
        self.assertEqual(dups[0]["name"], "swaybg")
        self.assertEqual(dups[0]["pids"], [100, 101])
        self.assertEqual(dups[0]["stray"], [101], "only the sway-started copy is stray")

    def test_wl_paste_pair_is_expected_not_reported(self):
        names = [d["name"] for d in h.find_duplicates(PROCS, uid=UID)]
        self.assertNotIn("wl-paste", names)

    def test_other_users_processes_are_ignored(self):
        procs = PROCS + [P(900, 1, "swaybg", uid=999)]
        self.assertEqual(h.find_duplicates(procs, uid=UID)[0]["pids"], [100, 101])

    def test_two_service_managed_copies_have_no_stray_to_blame(self):
        procs = [P(1, 0, "systemd", 0), P(10, 1, "systemd"),
                 P(11, 10, "waybar"), P(12, 10, "waybar")]
        procs[1]["ppid"] = 1
        dup = h.find_duplicates(procs, uid=UID)[0]
        self.assertEqual(dup["stray"], [])

    def test_no_duplicates_means_empty(self):
        self.assertEqual(h.find_duplicates([P(1, 0, "systemd"), P(5, 1, "waybar")], uid=UID), [])


class TestStopStray(unittest.TestCase):
    def test_signals_only_the_stray(self):
        sent = []
        out = h.stop_stray("swaybg", scan=lambda: [dict(p, uid=h.os.getuid()) for p in PROCS],
                           kill=lambda pid, sig: sent.append((pid, sig)))
        self.assertEqual(out, [101])
        self.assertEqual(sent, [(101, signal.SIGTERM)])

    def test_refuses_names_not_on_the_list(self):
        with self.assertRaises(ValueError):
            h.stop_stray("firefox", scan=lambda: [], kill=lambda *a: None)

    def test_never_stops_every_copy(self):
        # both copies are children of sway: stopping all strays would leave none
        procs = [P(1, 0, "systemd", 0), P(2, 1, "sway"), P(3, 2, "swaybg"), P(4, 2, "swaybg")]
        sent = []
        out = h.stop_stray("swaybg", scan=lambda: [dict(p, uid=h.os.getuid()) for p in procs],
                           kill=lambda pid, sig: sent.append(pid))
        self.assertEqual(out, [])
        self.assertEqual(sent, [])

    def test_does_nothing_when_no_duplicates(self):
        sent = []
        out = h.stop_stray("swaybg", scan=lambda: [], kill=lambda pid, sig: sent.append(pid))
        self.assertEqual((out, sent), ([], []))


class TestUnits(unittest.TestCase):
    def test_parse_failed(self):
        text = ("plasma-kactivitymanagerd.service loaded failed failed KActivityManager\n"
                "waybar.service loaded failed failed Waybar status bar\n"
                "not a unit line\n")
        got = h.parse_failed(text, "user")
        self.assertEqual([u["unit"] for u in got],
                         ["plasma-kactivitymanagerd.service", "waybar.service"])
        self.assertEqual(got[1]["description"], "Waybar status bar")

    def test_restart_refuses_units_outside_the_whitelist(self):
        okd, msg = h.restart_unit("sshd.service")
        self.assertFalse(okd)
        self.assertIn("not one of the rice services", msg)
        okd, _ = h.restart_unit("../../etc/passwd")
        self.assertFalse(okd)


class TestErrors(unittest.TestCase):
    ENTRIES = (
        [{"_SYSTEMD_UNIT": "dbus-broker.service",
          "MESSAGE": "Ignoring duplicate name 'org.freedesktop.Notifications' in service file"}] * 5
        + [{"SYSLOG_IDENTIFIER": "kernel", "MESSAGE": "virt/tdx: TDX not supported by the host platform"}] * 9
        + [{"_SYSTEMD_UNIT": "bluetooth.service", "MESSAGE": [104, 105]}])   # bytes-encoded

    def test_grouping_counts_and_orders_real_before_benign(self):
        groups = h.group_errors(self.ENTRIES)
        self.assertEqual([g["source"] for g in groups],
                         ["dbus-broker.service", "bluetooth.service", "kernel"])
        self.assertEqual(groups[0]["count"], 5)
        self.assertTrue(groups[-1]["benign"] and groups[-1]["count"] == 9)

    def test_a_source_is_benign_only_if_every_message_is(self):
        mixed = ([{"SYSLOG_IDENTIFIER": "kernel", "MESSAGE": "SMBus is busy, can't use it!"}] * 3
                 + [{"SYSLOG_IDENTIFIER": "kernel", "MESSAGE": "something actually wrong"}])
        self.assertFalse(h.group_errors(mixed)[0]["benign"])
        allok = [{"SYSLOG_IDENTIFIER": "kernel", "MESSAGE": "SMBus is busy, can't use it!"},
                 {"SYSLOG_IDENTIFIER": "kernel", "MESSAGE": "virt/tdx: TDX not supported by the host platform"}]
        self.assertTrue(h.group_errors(allok)[0]["benign"])

    def test_hint_and_binary_message(self):
        groups = {g["source"]: g for g in h.group_errors(self.ENTRIES)}
        self.assertIn("notification daemons", groups["dbus-broker.service"]["hint"])
        self.assertEqual(groups["bluetooth.service"]["message"], "hi")


class TestReport(unittest.TestCase):
    def test_all_clear(self):
        r = h.build_report([], [], [])
        self.assertTrue(r["ok"])
        self.assertEqual(r["issues"], [])

    def test_issue_rows_and_actions(self):
        failed = [{"unit": "waybar.service", "scope": "user", "description": "bar"},
                  {"unit": "nginx.service", "scope": "system", "description": ""}]
        dups = [{"name": "swaybg", "pids": [100, 101], "stray": [101]}]
        r = h.build_report(failed, dups, [])
        self.assertFalse(r["ok"])
        actions = {i["key"]: i["action"] for i in r["issues"]}
        self.assertEqual(actions["failed:user:waybar.service"], ("restart", "waybar.service"))
        self.assertIsNone(actions["failed:system:nginx.service"], "never offer to restart system units")
        self.assertEqual(actions["dup:swaybg"], ("stop_stray", "swaybg"))


if __name__ == "__main__":
    unittest.main(verbosity=1)
