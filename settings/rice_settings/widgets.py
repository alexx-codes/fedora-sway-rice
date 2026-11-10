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
    if subtitle:
        s = Gtk.Label(label=subtitle, xalign=0, wrap=True)
        s.add_css_class("rice-card-sub")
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
    return group
