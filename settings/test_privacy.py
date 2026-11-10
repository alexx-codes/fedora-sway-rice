#!/usr/bin/env python3
"""Tests for backend_privacy. NetworkManager is replaced by fakes, so nothing here reads
or changes your real Wi-Fi profiles, and no password prompt can appear.
Run: python3 -I settings/test_privacy.py
"""
import inspect
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gi.repository import GLib  # noqa: E402

from rice_settings import backend_privacy as p  # noqa: E402


class FakeBytes:
    def __init__(self, text):
        self._t = text.encode()

    def get_data(self):
        return self._t


class FakeWifi:
    def __init__(self, ssid, cloned):
        self._ssid, self.cloned = ssid, cloned

    def get_ssid(self):
        return FakeBytes(self._ssid)

    def get_cloned_mac_address(self):
        return self.cloned

    def set_property(self, name, value):
        assert name == "cloned-mac-address"
        self.cloned = value


class FakeConn:
    def __init__(self, uuid, name, ctype="802-11-wireless", cloned=None, fail=None):
        self.uuid, self.name, self.ctype, self.fail = uuid, name, ctype, fail
        self.wifi = FakeWifi(name, cloned) if ctype == "802-11-wireless" else None
        self.commits = []

    def get_uuid(self): return self.uuid
    def get_id(self): return self.name
    def get_connection_type(self): return self.ctype
    def get_setting_wireless(self): return self.wifi

    def commit_changes(self, save, cancellable):
        if self.fail:
            raise GLib.Error.new_literal(GLib.quark_from_string("fake"), self.fail, 1)
        self.commits.append(save)


class FakeActive:
    def __init__(self, uuid, name="x", ctype="802-11-wireless"):
        self.uuid, self.name, self.ctype = uuid, name, ctype

    def get_uuid(self): return self.uuid
    def get_id(self): return self.name
    def get_connection_type(self): return self.ctype


class FakeClient:
    def __init__(self, conns, active=()):
        self._c, self._a = conns, list(active)

    def get_connections(self): return self._c
    def get_active_connections(self): return self._a


def client():
    return FakeClient(
        [FakeConn("u1", "Home"), FakeConn("u2", "Cafe", cloned="random"),
         FakeConn("u3", "Lab", cloned="permanent"), FakeConn("u4", "Hotel", cloned="stable-ssid"),
         FakeConn("u5", "lo", ctype="loopback"), FakeConn("u6", "proton", ctype="wireguard")],
        active=[FakeActive("u1"), FakeActive("u6", "proton", "wireguard")])


class TestModes(unittest.TestCase):
    def test_mapping_both_ways(self):
        self.assertEqual([p.mode_key(v) for v in (None, "", "random", "permanent")],
                         ["default", "default", "random", "permanent"])
        for key in ("stable-ssid", "stable", "preserve", "aa:bb:cc:dd:ee:ff"):
            self.assertEqual(p.mode_key(key), "custom", key)

    def test_labels_match_modes(self):
        self.assertEqual(len(p.mode_labels()), len(p.MODES))


class TestProfiles(unittest.TestCase):
    def test_only_wifi_profiles_active_first(self):
        profs = p.read_profiles(client())
        self.assertEqual([x["name"] for x in profs], ["Home", "Cafe", "Hotel", "Lab"])
        self.assertTrue(profs[0]["active"])
        modes = {x["name"]: x["mode"] for x in profs}
        self.assertEqual(modes, {"Home": "default", "Cafe": "random", "Hotel": "custom", "Lab": "permanent"})

    def test_vpn_status(self):
        v = p.vpn_status(client())
        self.assertEqual(v["active"], ["proton"])
        self.assertEqual(v["saved"], [{"name": "proton", "type": "wireguard"}])


class TestSetMode(unittest.TestCase):
    def test_set_random_then_back_to_default(self):
        c = client()
        self.assertEqual(p.set_mode("u1", "random", c), (True, ""))
        conn = next(x for x in c.get_connections() if x.uuid == "u1")
        self.assertEqual(conn.wifi.cloned, "random")
        self.assertEqual(conn.commits, [True], "must be saved to disk")
        self.assertTrue(p.set_mode("u1", "default", c)[0])
        self.assertIsNone(conn.wifi.cloned, "default means unset, not an empty string")

    def test_refuses_bad_input_without_writing(self):
        c = client()
        self.assertFalse(p.set_mode("u1", "evil", c)[0])
        self.assertFalse(p.set_mode("nope", "random", c)[0])
        self.assertFalse(p.set_mode("u5", "random", c)[0], "a loopback profile must not be edited")
        self.assertFalse(p.set_mode("u6", "random", c)[0], "a VPN profile must not be edited")
        self.assertEqual([x.commits for x in c.get_connections()], [[]] * 6)

    def test_authorisation_failure_is_reported_not_raised(self):
        c = FakeClient([FakeConn("u9", "Locked", fail="Insufficient privileges")])
        okd, msg = p.set_mode("u9", "random", c)
        self.assertFalse(okd)
        self.assertIn("Insufficient privileges", msg)


class TestGlobalDefault(unittest.TestCase):
    def test_reads_fedora_style_drop_in_and_etc_overrides(self):
        with tempfile.TemporaryDirectory() as d:
            lib, etc = Path(d) / "lib", Path(d) / "etc"
            lib.mkdir()
            etc.mkdir()
            (lib / "22-wifi-mac-addr.conf").write_text(
                "[connection.22-wifi-mac-addr]\nwifi.cloned-mac-address=stable-ssid\n")
            self.assertEqual(p.global_default((lib, etc), Path(d) / "none.conf"), "stable-ssid")
            (etc / "22-wifi-mac-addr.conf").write_text(          # same name in /etc wins
                "[connection.22-wifi-mac-addr]\nwifi.cloned-mac-address=random\n")
            self.assertEqual(p.global_default((lib, etc), Path(d) / "none.conf"), "random")

    def test_nothing_set_means_preserve_and_junk_is_ignored(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "x.conf").write_text("this is not ini at all \x00")
            self.assertEqual(p.global_default((Path(d),), Path(d) / "none.conf"), "preserve")

    def test_explanations(self):
        self.assertIn("each network", p.explain_default("stable-ssid"))
        self.assertIn("'weird'", p.explain_default("weird"))


class TestSafetyModel(unittest.TestCase):
    def test_read_functions_never_write(self):
        for fn in (p.read_profiles, p.vpn_status, p.global_default, p.collect):
            src = inspect.getsource(fn)
            for forbidden in ("commit_changes", "set_property", "add_connection", "delete"):
                self.assertNotIn(forbidden, src, f"{fn.__name__} must stay read-only")

    def test_never_reconnects_or_changes_ethernet(self):
        src = inspect.getsource(p)
        self.assertNotIn("activate_connection", src)
        self.assertNotIn("deactivate", src)


if __name__ == "__main__":
    unittest.main(verbosity=1)
