#!/usr/bin/env python3
"""Tests for widgets.RowSync: rows must be updated IN PLACE, not rebuilt.

This is the logic behind the flicker fix on the Network and Bluetooth pages:
an existing item must keep the very same row object across updates, vanished
items must lose their row, and rows must stay in sort order.

Needs GTK and a display (a Wayland/X session); skipped otherwise.
Run: python3 -I settings/test_rowsync.py
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

try:
    import gi
    gi.require_version("Gtk", "4.0")
    from gi.repository import Gtk
    HAVE_DISPLAY = Gtk.init_check()
except (ImportError, ValueError):
    HAVE_DISPLAY = False

if HAVE_DISPLAY:
    from rice_settings.widgets import RowSync

    class FakeRow(Gtk.ListBoxRow):
        """Records how often it was updated; sorts by (-signal, name)."""
        def __init__(self, item):
            super().__init__()
            self.data = None
            self.updates = 0

        @property
        def sort_key(self):
            return (-self.data["signal"], self.data["name"])

        def update(self, item):
            self.data = item
            self.updates += 1


def order(sync):
    """Names in the order GTK actually displays them."""
    out, child = [], sync.listbox.get_first_child()
    while child is not None:
        if isinstance(child, FakeRow):
            out.append(child.data["name"])
        child = child.get_next_sibling()
    return out


@unittest.skipUnless(HAVE_DISPLAY, "needs a GTK display")
class TestRowSync(unittest.TestCase):
    def setUp(self):
        self.sync = RowSync(FakeRow)
        self.key = lambda i: i["name"]

    def test_new_items_get_rows(self):
        n = self.sync.sync([{"name": "a", "signal": 50}, {"name": "b", "signal": 80}], self.key)
        self.assertEqual(n, 2)
        self.assertEqual(set(self.sync.rows), {"a", "b"})

    def test_existing_item_keeps_the_same_row_object(self):
        self.sync.sync([{"name": "a", "signal": 50}], self.key)
        before = self.sync.rows["a"]
        self.sync.sync([{"name": "a", "signal": 70}], self.key)
        self.assertIs(self.sync.rows["a"], before, "row must not be rebuilt")
        self.assertEqual(before.data["signal"], 70, "but its data must be refreshed")
        self.assertEqual(before.updates, 2)

    def test_vanished_items_lose_their_row(self):
        self.sync.sync([{"name": "a", "signal": 1}, {"name": "b", "signal": 2}], self.key)
        gone = self.sync.rows["a"]
        self.sync.sync([{"name": "b", "signal": 2}], self.key)
        self.assertEqual(set(self.sync.rows), {"b"})
        self.assertIsNone(gone.get_parent(), "removed row must leave the list")

    def test_rows_are_displayed_in_sort_order_after_changes(self):
        self.sync.sync([{"name": "a", "signal": 10}, {"name": "b", "signal": 90}], self.key)
        self.assertEqual(order(self.sync), ["b", "a"])
        # a overtakes b, and a new strongest item appears
        self.sync.sync([{"name": "a", "signal": 95}, {"name": "b", "signal": 90},
                        {"name": "c", "signal": 99}], self.key)
        self.assertEqual(order(self.sync), ["c", "a", "b"])

    def test_empty_update_clears_everything(self):
        self.sync.sync([{"name": "a", "signal": 1}], self.key)
        self.assertEqual(self.sync.sync([], self.key), 0)
        self.assertEqual(self.sync.rows, {})
        self.assertEqual(order(self.sync), [])

    def test_row_is_filled_before_it_is_sorted(self):
        # regression: sorting a freshly added, still-empty row used to crash
        sync = RowSync(FakeRow)
        sync.sync([{"name": "x", "signal": 5}], self.key)   # must not raise
        self.assertEqual(sync.rows["x"].data["signal"], 5)


if __name__ == "__main__":
    unittest.main(verbosity=1)
