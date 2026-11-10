#!/usr/bin/env python3
"""Tests for backend_keyboard and backend_defaults.

Keyboard tests use a temporary settings.conf and, when sway is installed, feed the
exact written lines through the real sway parser. The defaults tests only READ
(they never write your mimeapps.list).
Run: python3 -I settings/test_keyboard_defaults.py
"""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rice_settings import backend as b  # noqa: E402
from rice_settings import backend_defaults as d  # noqa: E402
from rice_settings import backend_keyboard as k  # noqa: E402


class TestOptionStrings(unittest.TestCase):
    def test_build(self):
        self.assertEqual(k.build_options(0, 0), "")
        self.assertEqual(k.build_options(1, 0), "ctrl:nocaps")
        self.assertEqual(k.build_options(2, 1), "caps:escape,compose:ralt")

    def test_parse_is_the_inverse_of_build(self):
        for caps in range(len(k.CAPS_CHOICES)):
            for comp in range(len(k.COMPOSE_CHOICES)):
                self.assertEqual(k.parse_options(k.build_options(caps, comp)), (caps, comp))

    def test_parse_ignores_options_it_does_not_manage(self):
        self.assertEqual(k.parse_options("grp:alt_shift_toggle,ctrl:nocaps"), (1, 0))
        self.assertEqual(k.parse_options(""), (0, 0))

    def test_merge_keeps_hand_written_options(self):
        got = k.merge_options("grp:alt_shift_toggle,caps:escape", 1, 2)
        self.assertEqual(got, "grp:alt_shift_toggle,ctrl:nocaps,compose:rctrl")
        self.assertEqual(k.merge_options("grp:alt_shift_toggle,ctrl:nocaps", 0, 0),
                         "grp:alt_shift_toggle")
        self.assertEqual(k.merge_options("ctrl:nocaps", 0, 0), "")


class TestSavedDirective(unittest.TestCase):
    def test_written_line_is_accepted_by_real_sway_and_round_trips(self):
        with tempfile.TemporaryDirectory() as d_:
            path = Path(d_) / "settings.conf"
            line = f"{k.KEY} {k.merge_options('', 2, 1)}"
            b.set_setting(line, path)              # validates with the real parser when present
            self.assertEqual(k.current_options(path), "caps:escape,compose:ralt")
            self.assertEqual(k.parse_options(k.current_options(path)), (2, 1))
            b.clear_setting(k.KEY, path)
            self.assertEqual(k.current_options(path), "")

    def test_key_collides_so_it_replaces_instead_of_duplicating(self):
        with tempfile.TemporaryDirectory() as d_:
            path = Path(d_) / "settings.conf"
            b.set_setting(f"{k.KEY} ctrl:nocaps", path)
            b.set_setting(f"{k.KEY} caps:escape", path)
            self.assertEqual(path.read_text().count("xkb_options"), 1)


class TestDefaults(unittest.TestCase):
    def test_groups_are_well_formed(self):
        labels = [g[0] for g in d.GROUPS]
        self.assertEqual(len(labels), len(set(labels)))
        for _label, mimes in d.GROUPS:
            self.assertTrue(mimes and all("/" in m for m in mimes))

    def test_set_default_refuses_unknown_ids_without_writing(self):
        okd, msg = d.set_default("definitely-not-installed.desktop", ("text/plain",))
        self.assertFalse(okd)
        self.assertIn("not an application", msg)

    def test_the_current_default_is_always_in_the_list(self):
        # regression: a hidden default (e.g. kitty-open.desktop) used to be missing,
        # so the picker displayed the wrong application
        for _label, mimes in d.GROUPS:
            cur = d.current_default(mimes[0])
            if cur is not None:
                self.assertIn(cur, [a.get_id() for a in d.apps_for(mimes[0])], mimes[0])

    def test_reading_defaults_works(self):
        # read-only smoke test: must not raise, whatever is installed
        for _label, mimes in d.GROUPS:
            d.apps_for(mimes[0])
            d.current_default(mimes[0])


if __name__ == "__main__":
    unittest.main(verbosity=1)
