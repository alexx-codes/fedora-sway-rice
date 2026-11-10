"""Small reusable widgets shared by the Settings pages."""
from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk  # noqa: E402

from .sidebar import make_tile  # noqa: E402


def header_card(icon: str, title: str, subtitle: str = "") -> Adw.PreferencesGroup:
    """The macOS 'General'-style card at the top of a page: big coloured tile,
    bold title, one line of description. `icon` is a tile name (icons/<icon>.svg)."""
    text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER,
                   spacing=2, hexpand=True)
    t = Gtk.Label(label=title, xalign=0)
    t.add_css_class("rice-card-title")
    text.append(t)
    s = Gtk.Label(label=subtitle, xalign=0, wrap=True)
    s.add_css_class("rice-card-sub")
    s.set_visible(bool(subtitle))
    text.append(s)
    row = Gtk.Box(spacing=14, margin_top=14, margin_bottom=14,
                  margin_start=14, margin_end=14)
    row.append(make_tile(icon, big=True))
    row.append(text)
    group = Adw.PreferencesGroup()
    # a plain card (boxed-list look) holding our row
    frame = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
    frame.add_css_class("boxed-list")
    frame.append(row)
    group.add(frame)
    group.subtitle_label = s     # pages update this to show live status
    return group


def set_card_status(group: Adw.PreferencesGroup, text: str) -> None:
    """Change the one-line description of a header_card (e.g. 'Connected to X')."""
    label = group.subtitle_label
    label.set_label(text)
    label.set_visible(bool(text))


class RowSync:
    """A sorted list of rows that is updated IN PLACE.

    The old pages deleted and rebuilt every row after every action, which made
    the window flicker and drop frames. Here each item keeps one row for as long
    as it exists: new items add a row, vanished items remove theirs, and existing
    rows just change their text and buttons. Analogy: editing a spreadsheet cell
    instead of reprinting the whole sheet.

    `make_row(item)` must return a Gtk.ListBoxRow with an `update(item)` method and
    a `sort_key` property (any comparable). Rows are kept in sort_key order.
    """

    def __init__(self, make_row, empty_text: str = ""):
        self._make_row = make_row
        self.rows: dict[object, Gtk.ListBoxRow] = {}
        self.listbox = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self.listbox.add_css_class("boxed-list")
        self.listbox.set_sort_func(self._compare)
        if empty_text:
            placeholder = Gtk.Label(label=empty_text, margin_top=14, margin_bottom=14)
            placeholder.add_css_class("dim-label")
            self.listbox.set_placeholder(placeholder)

    @staticmethod
    def _compare(a, b) -> int:
        ka, kb = a.sort_key, b.sort_key
        return (ka > kb) - (ka < kb)

    def sync(self, items, key) -> int:
        """Bring the rows in line with `items`; returns how many items there are."""
        items = list(items)
        wanted = {key(i) for i in items}
        for k in [k for k in self.rows if k not in wanted]:
            self.listbox.remove(self.rows.pop(k))
        for item in items:
            k = key(item)
            row = self.rows.get(k)
            if row is None:
                row = self._make_row(item)
                self.rows[k] = row
                row.update(item)          # fill it in BEFORE the list sorts it
                self.listbox.append(row)
            else:
                row.update(item)
        self.listbox.invalidate_sort()
        return len(items)
