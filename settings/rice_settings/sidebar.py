"""macOS-System-Settings-style sidebar: search, profile card, grouped rows.

Each row is a coloured rounded-square tile with a white glyph, then the title.
Rows are separated into groups by a gap (like macOS). The search entry filters
rows by title and keywords. This widget knows nothing about pages: it only calls
`on_select(index)` when the user picks a row.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk  # noqa: E402

ICON_DIR = Path(__file__).resolve().parent / "icons"
_GLYPH_PX = 18          # logical size of the white glyph inside the tile
_TILE_PX = 28           # logical size of the coloured rounded square
_BIG_GLYPH_PX = 28      # same, for the large tile in page header cards
_BIG_TILE_PX = 46
_texture_cache: dict[tuple[str, int], Gdk.Texture | None] = {}
_pixbuf_cache: dict[tuple[str, int], GdkPixbuf.Pixbuf] = {}   # filled by preload()


@dataclass(frozen=True)
class Entry:
    title: str
    icon: str            # file stem in icons/ AND the tile colour class (.tile-<icon>)
    group: int           # rows with the same number sit together; a gap between groups
    keywords: str = ""   # extra words the search matches (e.g. "ssid password")


def preload() -> None:
    """Decode every sidebar glyph on a background thread, starting NOW.

    Loading the cached PNGs costs about 3 ms each on the main thread (17 tiles =
    about 50 ms of startup). The decoding is plain C work with no GTK or display
    needed, so it can overlap with GTK's own initialisation instead of queueing
    behind it. _glyph() uses what is ready and loads the rest itself."""
    import threading

    def work():
        for svg in sorted(ICON_DIR.glob("*.svg")):
            try:
                _pixbuf_cache[(svg.stem, _GLYPH_PX)] = _glyph_pixbuf(svg, _GLYPH_PX)
            except (GLib.Error, OSError):
                continue

    threading.Thread(target=work, daemon=True, name="glyph-preload").start()


def _glyph(name: str, size: int = _GLYPH_PX) -> Gdk.Texture | None:
    """Load icons/<name>.svg at 2x so it stays sharp on HiDPI; cached."""
    key = (name, size)
    if key not in _texture_cache:
        path = ICON_DIR / f"{name}.svg"
        try:
            pb = _pixbuf_cache.pop(key, None) or _glyph_pixbuf(path, size)
            _texture_cache[key] = Gdk.Texture.new_for_pixbuf(pb)
        except (GLib.Error, OSError):
            _texture_cache[key] = None  # missing icon: tile shows without a glyph
    return _texture_cache[key]


def _glyph_pixbuf(svg: Path, size: int = _GLYPH_PX) -> GdkPixbuf.Pixbuf:
    """Rasterised glyph, from a PNG cache when possible.

    Rasterising an SVG costs about 8 ms each on the UI thread (measured: 73 ms
    for nine at startup); loading the cached 36x36 PNG costs about 1 ms. The cache
    key includes the SVG's size and mtime, so editing an icon refreshes it.
    """
    px = size * 2
    st = svg.stat()
    cache = Path(GLib.get_user_cache_dir()) / "rice-settings" / "glyphs"
    png = cache / f"{svg.stem}-{px}-{st.st_size}-{int(st.st_mtime)}.png"
    if png.is_file():
        try:
            return GdkPixbuf.Pixbuf.new_from_file(str(png))
        except GLib.Error:
            pass  # corrupt cache file: fall through and rebuild it
    pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(svg), px, px, True)
    try:
        cache.mkdir(parents=True, exist_ok=True)
        pb.savev(str(png), "png", [], [])
    except (GLib.Error, OSError):
        pass  # cache is an optimisation; never fail because of it
    return pb


def make_tile(name: str, big: bool = False) -> Gtk.Widget:
    """A coloured rounded square holding the white glyph for `name`.
    big=True is the larger version used in page header cards."""
    tile_px = _BIG_TILE_PX if big else _TILE_PX
    glyph_px = _BIG_GLYPH_PX if big else _GLYPH_PX
    box = Gtk.Box(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER,
                  hexpand=False, vexpand=False)
    box.set_size_request(tile_px, tile_px)   # fixed square: never stretches in a row
    box.add_css_class("tile")
    if big:
        box.add_css_class("tile-big")
    box.add_css_class(f"tile-{name}")
    tex = _glyph(name, glyph_px)
    if tex is not None:
        pic = Gtk.Picture.new_for_paintable(tex)
        pic.set_size_request(glyph_px, glyph_px)
        pic.set_can_shrink(True)
        pic.set_content_fit(Gtk.ContentFit.SCALE_DOWN)
        pic.set_halign(Gtk.Align.CENTER)
        pic.set_valign(Gtk.Align.CENTER)
        pic.set_hexpand(True)    # centre inside the fixed tile, not the row:
        pic.set_vexpand(True)    # the tile itself has a fixed size_request
        box.append(pic)
    return box


def _profile_card() -> Gtk.Widget:
    """Name and machine, like the account row at the top of macOS Settings.
    Deliberately shows no e-mail or account identifiers."""
    real = GLib.get_real_name()
    name = real if real and real != "Unknown" else GLib.get_user_name()
    avatar = Gtk.Label(label=(name[:1] or "?").upper(),
                       halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
    avatar.add_css_class("rice-avatar")
    title = Gtk.Label(label=name, xalign=0, ellipsize=3)
    title.add_css_class("rice-profile-name")
    sub = Gtk.Label(label=f"Sway on {GLib.get_host_name()}", xalign=0, ellipsize=3)
    sub.add_css_class("rice-profile-sub")
    text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
    text.append(title)
    text.append(sub)
    row = Gtk.Box(spacing=10)
    row.add_css_class("rice-profile")
    row.append(avatar)
    row.append(text)
    return row


class Sidebar(Gtk.Box):
    def __init__(self, entries: list[Entry], on_select):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self._on_select = on_select
        self._rows: list[Gtk.ListBoxRow] = []

        self.search = Gtk.SearchEntry(placeholder_text="Search")
        self.search.add_css_class("rice-search")
        self.search.connect("search-changed", self._on_search)
        self.search.connect("activate", self._select_first_match)
        self.append(self.search)
        self.append(_profile_card())

        self.list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        self.list.add_css_class("rice-sidebar")
        self.list.set_filter_func(self._match)
        self.list.set_header_func(self._header)
        for i, e in enumerate(entries):
            row = Gtk.ListBoxRow()
            body = Gtk.Box(spacing=10)
            body.append(make_tile(e.icon))
            body.append(Gtk.Label(label=e.title, xalign=0, hexpand=True))
            row.set_child(body)
            row.index, row.group = i, e.group
            row.haystack = f"{e.title} {e.keywords}".lower()
            self._rows.append(row)
            self.list.append(row)
        self.list.connect("row-selected", self._on_row_selected)

        scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER,
                                      vexpand=True, child=self.list)
        self.append(scroller)

    # ---- selection -------------------------------------------------------
    def select(self, index: int) -> None:
        self.list.select_row(self._rows[index])

    def _on_row_selected(self, _lb, row) -> None:
        if row is not None:
            self._on_select(row.index)

    # ---- search ----------------------------------------------------------
    def _query(self) -> str:
        return self.search.get_text().strip().lower()

    def _match(self, row) -> bool:
        q = self._query()
        return not q or q in row.haystack

    def _on_search(self, _entry) -> None:
        self.list.invalidate_filter()
        self.list.invalidate_headers()
        current = self.list.get_selected_row()
        if current is None or not self._match(current):
            self._select_first_match()

    def _select_first_match(self, *_a) -> None:
        for row in self._rows:
            if self._match(row):
                self.list.select_row(row)
                return

    # ---- group gaps ------------------------------------------------------
    def _header(self, row, before) -> None:
        """Insert a gap above the first visible row of each group but the first."""
        if before is not None and before.group != row.group and not self._query():
            gap = Gtk.Box()
            gap.add_css_class("rice-group-gap")
            row.set_header(gap)
        else:
            row.set_header(None)
