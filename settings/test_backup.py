#!/usr/bin/env python3
"""Tests for backend_backup using fake mount tables, command output and tool lists.
Nothing here needs root or looks at your real disks.
Run: python3 -I settings/test_backup.py
"""
import inspect
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rice_settings import backend_backup as b  # noqa: E402

MOUNTINFO = """\
24 1 0:27 /root / rw,relatime shared:1 - btrfs /dev/mapper/luks-x rw,seclabel,compress=zstd:1,ssd,discard=async,space_cache=v2,subvolid=256,subvol=/root
25 24 0:27 /home /home rw,relatime shared:2 - btrfs /dev/mapper/luks-x rw,seclabel,subvolid=257,subvol=/home
26 24 259:2 / /boot rw,relatime shared:3 - ext4 /dev/nvme0n1p2 rw,seclabel
27 24 0:5 / /dev rw - devtmpfs devtmpfs rw
garbage line without separator
"""

BTRFS_DF = """Data, single: total=166.01GiB, used=156.80GiB
System, DUP: total=8.00MiB, used=48.00KiB
Metadata, DUP: total=2.00GiB, used=1.62GiB
GlobalReserve, single: total=220.48MiB, used=0.00B
"""

LSBLK = json.dumps({"blockdevices": [
    {"name": "nvme0n1", "type": "disk", "tran": "nvme", "rm": False, "fstype": None, "children": [
        {"name": "nvme0n1p3", "type": "part", "fstype": "crypto_LUKS", "rm": False}]},
    {"name": "sda", "type": "disk", "tran": "usb", "rm": True, "fstype": None, "children": [
        {"name": "sda1", "type": "part", "size": "931.5G", "fstype": "exfat", "label": "BACKUP",
         "mountpoint": "/run/media/alex/BACKUP"},
        {"name": "sda2", "type": "part", "size": "1G", "fstype": "swap"}]},
    {"name": "sdb", "type": "disk", "tran": "usb", "rm": True, "size": "14G", "fstype": "vfat"},
]})


def facts(snap=(), backup=(), timers=(), dirs=()):
    return {"tools": {"snapshot": list(snap), "backup": list(backup)}, "timers": list(timers),
            "snapshot_dirs": list(dirs),
            "mounts": b.parse_mountinfo(MOUNTINFO)}


class TestParsing(unittest.TestCase):
    def test_mountinfo_finds_btrfs_subvolumes(self):
        m = b.parse_mountinfo(MOUNTINFO)
        self.assertEqual(m["/"], {"fstype": "btrfs", "source": "/dev/mapper/luks-x", "subvol": "/root"})
        self.assertEqual(m["/home"]["subvol"], "/home")
        self.assertNotIn("/boot", m, "only requested targets")
        self.assertEqual(b.parse_mountinfo(""), {})

    def test_btrfs_df(self):
        d = b.parse_btrfs_df(BTRFS_DF)
        self.assertEqual(d["Data"], {"total": "166.01GiB", "used": "156.80GiB"})
        self.assertEqual(sorted(d), ["Data", "GlobalReserve", "Metadata", "System"])
        self.assertEqual(b.parse_btrfs_df("ERROR: permission denied"), {})

    def test_human_bytes(self):
        self.assertEqual([b.human_bytes(n) for n in (500, 1536, 336639266816, 5 * 1024 ** 4)],
                         ["500 B", "1.5 KiB", "314 GiB", "5.0 TiB"])

    def test_timers_only_backup_like_ones(self):
        text = ("Mon 2026-11-09 snapper-timeline.timer snapper-timeline.service\n"
                "n/a  n/a  dnf-makecache.timer dnf-makecache.service\n"
                "Tue  restic-backup.timer restic-backup.service\n"
                "x    snapper-cleanup.timer y\n")
        self.assertEqual(b.parse_timers(text),
                         ["snapper-timeline.timer", "restic-backup.timer", "snapper-cleanup.timer"])
        self.assertEqual(b.parse_timers(""), [])

    def test_external_drives_exclude_system_disk_and_swap(self):
        drives = b.parse_external_drives(LSBLK)
        self.assertEqual([d["name"] for d in drives], ["sda1", "sdb"])
        self.assertEqual(drives[0]["label"], "BACKUP")
        self.assertEqual(drives[0]["mounted"], "/run/media/alex/BACKUP")
        self.assertEqual(b.parse_external_drives("not json"), [])
        self.assertEqual(b.parse_external_drives(""), [])

    def test_detect_tools_uses_the_given_lookup(self):
        have = {"snapper", "restic"}
        self.assertEqual(b.detect_tools(lambda n: "/x" if n in have else None),
                         {"snapshot": ["snapper"], "backup": ["restic"]})

    def test_snapshot_dirs_unreadable_count_is_none(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            ok, missing = Path(d) / "snaps", Path(d) / "nope"
            ok.mkdir()
            (ok / "1").mkdir()
            found = b.snapshot_dirs((str(ok), str(missing)))
            self.assertEqual(found, [{"path": str(ok), "count": 1}])


class TestVerdict(unittest.TestCase):
    def test_nothing(self):
        self.assertEqual(b.assess(facts())["level"], "none")

    def test_a_tool_without_a_schedule_is_not_protection(self):
        self.assertEqual(b.assess(facts(snap=["snapper"]))["level"], "none")
        self.assertEqual(b.assess(facts(backup=["restic"]))["level"], "none")

    def test_snapshots_alone_are_not_a_backup(self):
        v = b.assess(facts(snap=["snapper"], timers=["snapper-timeline.timer"]))
        self.assertEqual(v["level"], "snapshots")
        self.assertIn("same disk", v["detail"])
        self.assertEqual(b.assess(facts(dirs=[{"path": "/.snapshots", "count": 3}]))["level"], "snapshots")

    def test_backup_needs_tool_and_schedule_and_admits_it_cannot_verify(self):
        v = b.assess(facts(backup=["restic"], timers=["restic-backup.timer"]))
        self.assertEqual(v["level"], "backup")
        self.assertIn("cannot check", v["detail"])


class TestAdvice(unittest.TestCase):
    def test_fresh_btrfs_machine_gets_snapper_and_restic(self):
        cmds = [a["command"] for a in b.advice(facts())]
        self.assertEqual(cmds, ["sudo dnf install snapper", "sudo dnf install restic"])

    def test_snapper_installed_without_configs_gets_one_per_btrfs_tree(self):
        cmds = [a["command"] for a in b.advice(facts(snap=["snapper"], backup=["restic"]))]
        self.assertEqual(cmds, ["sudo snapper -c root create-config /",
                                "sudo snapper -c home create-config /home"])

    def test_nothing_to_suggest_when_everything_exists(self):
        f = facts(snap=["snapper"], backup=["restic"], dirs=[{"path": "/.snapshots", "count": 2}])
        self.assertEqual(b.advice(f), [])


class TestSafety(unittest.TestCase):
    def code_without_docstrings(self):
        import ast
        tree = ast.parse(inspect.getsource(b))
        for node in ast.walk(tree):
            if isinstance(node, (ast.Module, ast.FunctionDef, ast.ClassDef)) and node.body and \
                    isinstance(node.body[0], ast.Expr) and isinstance(getattr(node.body[0], "value", None), ast.Constant):
                node.body = node.body[1:] or [ast.Pass()]
        return ast.unparse(tree)

    def test_code_never_escalates_or_writes(self):
        code = self.code_without_docstrings()
        for word in ("pkexec", "shutil.rmtree", "os.remove", "unlink", "write_text",
                     "subvolume", "os.system", "shell=True"):
            self.assertNotIn(word, code, word)

    def test_every_command_the_module_runs_is_read_only(self):
        code = self.code_without_docstrings()
        runs = [l for l in code.splitlines() if "_run([" in l]
        self.assertEqual(len(runs), 4)        # systemctl x2, btrfs filesystem df, lsblk
        for l in runs:
            self.assertRegex(l, r"_run\(\['(systemctl|btrfs|lsblk)'")
            for bad in ("sudo", "create", "delete", "snapshot", "enable", "start"):
                self.assertNotIn(bad, l)


if __name__ == "__main__":
    unittest.main(verbosity=1)
