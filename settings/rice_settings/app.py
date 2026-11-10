"""GTK4 + libadwaita Settings app for fedora-sway-rice.

Toolkit chosen deliberately over Quickshell: Quickshell is COPR-only, lags
Fedora Qt updates, and has never been verified to run. libadwaita is in
Fedora proper, follows the GTK dark/light setting the theme toggle already
drives (so it themes itself), and is HiDPI-correct without extra work.

All state and side effects live in backend.py, which is unit-tested without a
display. This module is presentation only.
"""
from __future__ import annotations

import os
import re
import threading
import time
from pathlib import Path

# Renderer choice, with the evidence (settings/PROFILE.md, tools/scroll-bench.py):
#   cairo  (software): fastest start (508 ms) but SCROLLING IS CHOPPY, about 30 fps
#                      with 50 ms p95 frame time and 150% of a CPU core.
#   vulkan (GPU):      591 ms start, 123 MiB, a locked 60 fps at about 15% CPU.
#   ngl    (GPU):      625 ms start, 140 MiB, 60 fps but one 75 ms hitch.
# Smoothness wins once the window is open, so vulkan is the default. setdefault()
# lets you override it: GSK_RENDERER=cairo rice-settings
# Must be set before GTK initialises, i.e. before the gi imports below.
os.environ.setdefault("GSK_RENDERER", "vulkan")

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Adw, Gdk, GdkPixbuf, GLib, GObject, Gtk  # noqa: E402

from . import backend as b  # noqa: E402
from . import backend_battery as bbat  # noqa: E402
from . import backend_defaults as bdef  # noqa: E402
from . import backend_fingerprint as bfp  # noqa: E402
from . import backend_backup as bbk  # noqa: E402
from . import backend_health as bh  # noqa: E402
from . import backend_shortcuts as bsc  # noqa: E402
from . import backend_nightlight as bnl  # noqa: E402
from . import backend_privacy as bpriv  # noqa: E402
from . import backend_keyboard as kb  # noqa: E402
from . import backend_security as bs  # noqa: E402
from . import backend_startup as bst  # noqa: E402
from . import backend_updates as bu  # noqa: E402
from . import profiling  # noqa: E402
from . import theme  # noqa: E402
from .sidebar import Entry, Sidebar, preload  # noqa: E402
from .widgets import RowSync, header_card, set_card_status  # noqa: E402

APP_ID = "dev.rice.Settings"

preload()   # decode the sidebar glyphs on a background thread while GTK starts


def toast(page: Adw.PreferencesPage, text: str) -> None:
    win = page.get_root()
    if isinstance(win, Adw.ApplicationWindow) and hasattr(win, "toaster"):
        win.toaster.add_toast(Adw.Toast(title=text, timeout=4))


class GroupHost:
    """Mixin for a PreferencesPage that swaps its whole body of groups.

    Every dynamic page here rebuilds itself from scratch after an action
    instead of mutating individual rows; this centralises the add/tear-down so
    that lives in one place rather than four.
    """

    def _init_groups(self):
        self._groups: list[Adw.PreferencesGroup] = []

    def _add_group(self, group):
        self.add(group)
        self._groups.append(group)

    def _clear_groups(self):
        for g in self._groups:
            self.remove(g)
        self._groups = []

    def _placeholder(self, title, text="Loading…"):
        self._clear_groups()
        g = Adw.PreferencesGroup(title=title)
        g.add(Adw.ActionRow(title=text))
        self._add_group(g)


class BusyPage(GroupHost, Adw.PreferencesPage):
    """A page whose slow work runs on a worker thread.

    Backend calls here shell out to nmcli / bluetoothctl / wpctl / the theme
    pipeline, any of which can block for seconds — a Wi-Fi connect, a Bluetooth
    scan, an unresponsive D-Bus service. On the GTK thread that freezes the
    window, so run_bg() hands the call to a daemon thread and reports back via
    GLib.idle_add. One job runs at a time; a request made while busy is held as
    a single pending job (newest wins) and starts when the current one ends.
    """

    _bg_busy = False
    _pending: tuple | None = None

    @staticmethod
    def _alive(w) -> bool:
        # A widget detached by an intervening rebuild is no longer rooted;
        # set_sensitive()/set_label() on it would touch an orphan.
        return w is not None and w.get_root() is not None

    def run_bg(self, widget, busy_label, work, message, then=None):
        if self._bg_busy:
            self._pending = (widget, busy_label, work, message, then)
            return
        self._bg_busy = True

        restore = None
        if self._alive(widget):
            widget.set_sensitive(False)
            # Only swap the label of a button that actually has one — an
            # icon-only button would keep the busy text and lose its icon.
            if (busy_label is not None and hasattr(widget, "get_label")
                    and widget.get_label()):
                restore = widget.get_label()
                widget.set_label(busy_label)

        def finish(result, error):
            self._bg_busy = False
            try:
                if self._alive(widget):
                    widget.set_sensitive(True)
                    if restore is not None:
                        widget.set_label(restore)
                if error is not None:
                    toast(self, error)
                    return False
                text = message(*result) if message is not None else None
                if text:
                    toast(self, text)
                if then is not None:
                    then(result)
            finally:
                # Always hand off a job queued while this one ran, even if a
                # callback above raised.
                if self._pending is not None and not self._bg_busy:
                    nxt, self._pending = self._pending, None
                    self.run_bg(*nxt)
            return False

        def worker():
            try:
                result, error = work(), None
            except Exception as exc:  # never lose the UI to a worker crash
                result, error = None, str(exc)
            GLib.idle_add(finish, result, error)

        threading.Thread(target=worker, daemon=True).start()


# ---------------------------------------------------------------- Wallpaper
class WallpaperPage(BusyPage):
    def __init__(self):
        super().__init__(title="Wallpaper", icon_name="image-x-generic-symbolic")
        self.add(header_card("wallpaper", "Wallpaper",
                             "Pick a picture. The desktop colours follow it."))

        # Current wallpaper preview (macOS shows the active picture large at the top).
        self._pending_thumbs = []
        try:
            self._current = Path(os.path.realpath(b.RICE / "wallpapers" / "current"))
        except OSError:
            self._current = None
        cur = self._current
        if cur is not None and cur.is_file():
            hero = Gtk.Picture()
            hero.set_size_request(-1, 180)
            hero.set_content_fit(Gtk.ContentFit.COVER)
            hero.add_css_class("wall-hero")
            self._pending_thumbs.append((hero, cur))   # filled by the thumbnail worker
            info = "Current wallpaper"
            try:
                _fmt, w, h = GdkPixbuf.Pixbuf.get_file_info(str(cur))[:3]
                info = f"{w} \u00d7 {h}"
            except (GLib.Error, TypeError, ValueError):
                pass
            caption = Gtk.Box(spacing=8, margin_top=8, margin_start=4, margin_end=4)
            name = Gtk.Label(label=cur.stem, xalign=0, hexpand=True, ellipsize=3)
            name.add_css_class("heading")
            dims = Gtk.Label(label=info, xalign=1)
            dims.add_css_class("dim-label")
            caption.append(name)
            caption.append(dims)
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            card.append(hero)
            card.append(caption)
            hero_group = Adw.PreferencesGroup(title="Current wallpaper")
            hero_group.add(card)
            self.add(hero_group)

        # Added before the wallpaper grid on purpose: the "no wallpapers found"
        # branch below returns early, and a group added after it would never
        # appear on exactly the machine that most needs a manual regen.
        g0 = Adw.PreferencesGroup()
        row = Adw.ActionRow(
            title="Regenerate theme from wallpaper",
            subtitle="Re-derives surfaces, text and accents from the current "
                     "wallpaper, then reloads sway")
        btn = Gtk.Button(label="Regenerate", valign=Gtk.Align.CENTER)
        btn.connect("clicked", self._regen)
        row.add_suffix(btn)
        row.set_activatable_widget(btn)
        g0.add(row)
        self.add(g0)

        d = b.wallpaper_dir()
        g = Adw.PreferencesGroup(title="Wallpapers", description=f"From {d}")
        self.add(g)

        papers = b.list_wallpapers()
        if not papers:
            g.add(Adw.ActionRow(
                title="No wallpapers found",
                subtitle=f"Put images in {d} (jpg, png, webp)"))
            threading.Thread(target=self._load_thumbs,
                             args=(self._pending_thumbs,), daemon=True).start()
            return

        # min_children_per_line=3 is what makes this a real grid: each thumbnail's
        # natural width is its pixel width (380), which alone would fit only one
        # per row; the minimum forces three columns and the pictures shrink.
        flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE,
                           min_children_per_line=3, max_children_per_line=4,
                           row_spacing=14, column_spacing=14,
                           margin_top=10, margin_bottom=10, homogeneous=True)
        for p in papers:
            flow.append(self._tile(p))
        wrap = Adw.PreferencesGroup()
        wrap.add(flow)
        self.add(wrap)
        threading.Thread(target=self._load_thumbs,
                         args=(self._pending_thumbs,), daemon=True).start()

    @staticmethod
    def _thumb_file(path):
        st = path.stat()
        cache = Path(GLib.get_user_cache_dir()) / "rice-settings" / "thumbs"
        cache.mkdir(parents=True, exist_ok=True)
        return cache / f"{path.stem}-{st.st_size}-{int(st.st_mtime)}.png"

    def _load_thumbs(self, items):
        """Worker thread: build/reuse a 380x220 thumbnail per wallpaper, then
        hand each texture to the GTK thread. Cached, so only the first open
        pays the decode cost."""
        for pic, path in items:
            try:
                tf = self._thumb_file(path)
                if tf.is_file():
                    pb = GdkPixbuf.Pixbuf.new_from_file(str(tf))
                else:
                    pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(
                        str(path), 380, 220, True)
                    pb.savev(str(tf), "png", [], [])
                GLib.idle_add(pic.set_paintable, Gdk.Texture.new_for_pixbuf(pb))
            except Exception:
                continue

    def _tile(self, path):
        btn = Gtk.Button(has_frame=False, tooltip_text=path.name)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        # Empty placeholder now; the cached thumbnail is filled in by
        # _load_thumbs() on a worker thread. Decoding the full-size originals
        # here (some are 6000x4000 / 40 MB) froze startup for seconds.
        pic = Gtk.Picture()
        pic.set_size_request(150, 94)
        pic.set_content_fit(Gtk.ContentFit.COVER)
        pic.add_css_class("wall-thumb")
        box.append(pic)
        self._pending_thumbs.append((pic, path))
        lbl = Gtk.Label(label=path.stem, ellipsize=3, max_width_chars=18)
        lbl.add_css_class("caption")
        box.append(lbl)
        btn.set_child(box)
        btn.add_css_class("wall-tile")
        if self._current is not None and path.resolve() == self._current:
            btn.add_css_class("wall-current")   # accent ring on the active wallpaper
        btn.connect("clicked", self._apply, path)
        return btn

    # regen_theme_from_wallpaper() / set_wallpaper() shell out to
    # theme-from-wallpaper.sh (matugen + theme-gen + `swaymsg reload`) with a
    # 60 s timeout — run through BusyPage.run_bg so the window stays alive.
    def _regen(self, btn):
        self.run_bg(
            btn, "Regenerating…", b.regen_theme_from_wallpaper,
            lambda okd, out: "Theme regenerated from wallpaper" if okd
            else f"Could not regenerate theme: {out}")

    def _apply(self, btn, path):
        def message(okd, out):
            if not okd:
                return f"Could not set wallpaper: {out}"
            if out.startswith("note:"):
                return f"Wallpaper set to {path.name} ({out[5:].strip()})"
            return f"Wallpaper set to {path.name}"
        self.run_bg(btn, None, lambda: b.set_wallpaper(path), message)


# ---------------------------------------------------------------- Display
class DisplayPage(Adw.PreferencesPage):
    """Per-output resolution, refresh, scale, rotation, enable/disable and
    arrangement — all through `swaymsg output …`, persisted to settings.conf
    like the scale/rotation rows already were.

    kanshi is not part of this rice, so there is no cross-session profile layer
    to feed; these are live-and-persisted overrides, same as every other page.
    """

    _reverting = False

    def __init__(self):
        super().__init__(title="Display", icon_name="video-display-symbolic")
        self.add(header_card("display", "Display",
                             "Resolution, scale and rotation of your screens."))
        self._groups: list[Adw.PreferencesGroup] = []
        self._build()

    def _add(self, group):
        self.add(group)
        self._groups.append(group)

    def _reload(self):
        self._build()
        return False

    def _build(self):
        for g in self._groups:
            self.remove(g)
        self._groups = []
        outs = b.outputs()
        if not outs:
            g = Adw.PreferencesGroup(title="No outputs")
            g.add(Adw.ActionRow(title="sway is not running",
                                subtitle="Display settings need a live session"))
            self._add(g)
            return
        active = sum(1 for o in outs if o.get("active"))
        for o in outs:
            self._add(self._group(o, outs, active))

    @staticmethod
    def _mode_str(m: dict) -> str:
        if not m:
            return ""
        return (f"{m['width']}x{m['height']}"
                f"@{round(m.get('refresh', 0) / 1000)}Hz")

    def _modes(self, o: dict) -> list[str]:
        seen: list[str] = []
        for m in o.get("modes", []):
            s = self._mode_str(m)
            if s and s not in seen:
                seen.append(s)

        def key(s: str):
            res, rate = s.split("@")
            w, h = res.split("x")
            return (int(w) * int(h), int(rate.rstrip("Hz")))

        return sorted(seen, key=key, reverse=True)

    def _group(self, o, outs, active_count):
        name = o.get("name", "?")
        desc = " ".join(filter(None, [o.get("make"), o.get("model")])) or "display"
        g = Adw.PreferencesGroup(title=name, description=desc)
        active = bool(o.get("active"))

        sw = Adw.SwitchRow(title="Enabled", active=active)
        sw.connect("notify::active", self._on_enabled, name, active_count)
        g.add(sw)
        if not active:
            return g  # sway reports no modes/scale for a disabled output

        modes = self._modes(o)
        cur = self._mode_str(o.get("current_mode") or {})
        res = Adw.ComboRow(title="Resolution")
        model = modes or ([cur] if cur else ["unknown"])
        res.set_model(Gtk.StringList.new(model))
        res.set_selected(model.index(cur) if cur in model else 0)
        if modes:
            res.connect("notify::selected", self._on_mode, name, modes)
        g.add(res)

        scale = Adw.ComboRow(
            title="Scale",
            subtitle="Integer scaling keeps XWayland apps crisp; fractional "
                     "gives more room but softens them")
        options = ["1", "1.25", "1.5", "1.75", "2", "2.5", "3"]
        scale.set_model(Gtk.StringList.new(options))
        scur = f"{o.get('scale', 1):g}"
        scale.set_selected(options.index(scur) if scur in options else 0)
        scale.connect("notify::selected", self._on_scale, name, options)
        g.add(scale)

        transform = Adw.ComboRow(title="Rotation")
        tvals = ["normal", "90", "180", "270"]
        transform.set_model(Gtk.StringList.new(tvals))
        tcur = str(o.get("transform", "normal"))
        transform.set_selected(tvals.index(tcur) if tcur in tvals else 0)
        transform.connect("notify::selected", self._on_transform, name, tvals)
        g.add(transform)

        others = [x for x in outs
                  if x.get("name") != name and x.get("active")]
        if others:
            labels = ["—"]
            specs: list[tuple | None] = [None]
            for other in others:
                for word, side in (("Right of", "right"), ("Left of", "left"),
                                   ("Above", "above"), ("Below", "below")):
                    labels.append(f"{word} {other['name']}")
                    specs.append((other, side))
            place = Adw.ComboRow(title="Position",
                                 subtitle="Snap this screen against another")
            place.set_model(Gtk.StringList.new(labels))
            place.set_selected(0)
            place.connect("notify::selected", self._on_place, name, specs, o)
            g.add(place)
        return g

    def _on_enabled(self, row, _p, name, active_count):
        if self._reverting:
            return
        want = row.get_active()
        if not want and active_count <= 1:
            toast(self, "Can't disable the only active output")
            self._reverting = True
            row.set_active(True)
            self._reverting = False
            return
        okd, out = b.set_output_enabled(name, want)
        toast(self, f"{name} {'enabled' if want else 'disabled'}"
              if okd else f"Could not change output: {out}")
        GLib.idle_add(self._reload)

    def _on_mode(self, row, _p, name, modes):
        s = modes[row.get_selected()]
        res, rate = s.split("@")
        w, h = res.split("x")
        okd, out = b.set_output_mode(name, int(w), int(h),
                                     int(rate.rstrip("Hz")))
        toast(self, f"{name} → {s}" if okd else f"Could not set mode: {out}")
        if okd:
            GLib.idle_add(self._reload)

    def _on_scale(self, row, _p, name, options):
        val = options[row.get_selected()]
        okd, out = b.set_output_scale(name, float(val))
        toast(self, f"{name} scale {val}"
              if okd else f"Could not set scale: {out}")
        if okd:
            GLib.idle_add(self._reload)

    def _on_transform(self, row, _p, name, tvals):
        okd, out = b.set_output_transform(name, tvals[row.get_selected()])
        toast(self, f"{name} rotated" if okd else f"Could not rotate: {out}")
        if okd:
            GLib.idle_add(self._reload)

    def _on_place(self, row, _p, name, specs, o):
        spec = specs[row.get_selected()]
        if spec is None:
            return
        other, side = spec
        orect, trect = other.get("rect", {}), o.get("rect", {})
        ox, oy = orect.get("x", 0), orect.get("y", 0)
        ow, oh = orect.get("width", 0), orect.get("height", 0)
        tw, th = trect.get("width", 0), trect.get("height", 0)
        x, y = {
            "right": (ox + ow, oy),
            "left": (ox - tw, oy),
            "above": (ox, oy - th),
            "below": (ox, oy + oh),
        }[side]
        okd, out = b.set_output_position(name, x, y)
        toast(self, f"{name} placed {side} of {other['name']}"
              if okd else f"Could not move: {out}")
        if okd:
            GLib.idle_add(self._reload)


# ---------------------------------------------------------------- Input
class InputPage(Adw.PreferencesPage):
    def __init__(self):
        super().__init__(title="Input", icon_name="input-touchpad-symbolic")
        self.add(header_card("input", "Input",
                             "Touchpad, pointer and typing behaviour."))

        tp = Adw.PreferencesGroup(title="Touchpad")
        self.add(tp)
        for title, sub, prop, on, off in [
            ("Tap to click", "", "tap", "enabled", "disabled"),
            ("Natural scrolling", "Content follows your fingers",
             "natural_scroll", "enabled", "disabled"),
            ("Disable while typing", "Palm rejection",
             "dwt", "enabled", "disabled"),
        ]:
            r = Adw.SwitchRow(title=title, subtitle=sub, active=True)
            r.connect("notify::active", self._toggle, "type:touchpad", prop, on, off)
            tp.add(r)

        tpt = Adw.PreferencesGroup(
            title="TrackPoint",
            description="Hold the middle button and nudge the stick to scroll. "
                        "A plain middle click still pastes.")
        self.add(tpt)
        r = Adw.SwitchRow(title="Middle-button scrolling", active=True)
        r.connect("notify::active", self._toggle, "type:pointer",
                  "scroll_method", "on_button_down", "none")
        tpt.add(r)

        kb = Adw.PreferencesGroup(title="Keyboard")
        self.add(kb)
        rate = Adw.SpinRow.new_with_range(10, 100, 5)
        rate.set_title("Repeat rate")
        rate.set_subtitle("Characters per second when a key is held")
        rate.set_value(40)
        rate.connect("notify::value", self._spin, "type:keyboard", "repeat_rate")
        kb.add(rate)
        delay = Adw.SpinRow.new_with_range(100, 1000, 50)
        delay.set_title("Repeat delay")
        delay.set_subtitle("Milliseconds before repeating starts")
        delay.set_value(300)
        delay.connect("notify::value", self._spin, "type:keyboard", "repeat_delay")
        kb.add(delay)

        touch = Adw.PreferencesGroup(
            title="Touchscreen",
            description="Touch is mapped to the internal panel so coordinates "
                        "stay correct when an external monitor is attached. "
                        "Note: no on-screen keyboard can type into the lock "
                        "screen — swaylock takes an exclusive keyboard grab.")
        self.add(touch)
        n = len([i for i in b.inputs() if i.get("type") == "touch"])
        touch.add(Adw.ActionRow(
            title="Touch devices detected",
            subtitle=str(n) if n else "none (is this a touch model?)"))

    def _toggle(self, row, _p, ident, prop, on, off):
        okd, out = b.set_input_option(ident, prop, on if row.get_active() else off)
        if not okd:
            toast(self, f"Could not apply: {out}")

    def _spin(self, row, _p, ident, prop):
        okd, out = b.set_input_option(ident, prop, str(int(row.get_value())))
        if not okd:
            toast(self, f"Could not apply: {out}")


# ---------------------------------------------------------------- Keyboard
class KeyboardPage(Adw.PreferencesPage):
    """Bindings plus the live key tester.

    The tester exists because of a real failure: F-keys that did nothing, with
    no way to tell an unbound key from a broken one. It shows the keysym GTK
    actually received, needs no extra package (wev is COPR-only on Fedora),
    and answers "is this key even reaching the compositor?" in one press.
    """

    def __init__(self):
        super().__init__(title="Keyboard", icon_name="input-keyboard-symbolic")
        self.add(header_card("keyboard", "Keyboard",
                             "Shortcuts, and a live key tester."))

        # Caps Lock / Compose key, saved as sway xkb_options (backend_keyboard)
        caps_i, comp_i = kb.parse_options(kb.current_options())
        opts = Adw.PreferencesGroup(
            title="Keyboard options",
            description="Applied immediately and kept across restarts.")
        self._caps = Adw.ComboRow(title="Caps Lock key acts as")
        self._caps.set_model(Gtk.StringList.new([l for l, _t in kb.CAPS_CHOICES]))
        self._caps.set_selected(caps_i)
        self._compose = Adw.ComboRow(
            title="Compose key", subtitle="Press it, then two keys, to type symbols "
                                          "such as \u00e9 or \u00a9")
        self._compose.set_model(Gtk.StringList.new([l for l, _t in kb.COMPOSE_CHOICES]))
        self._compose.set_selected(comp_i)
        for row in (self._caps, self._compose):
            row.connect("notify::selected", self._on_options)   # connected AFTER set_selected
            opts.add(row)
        self.add(opts)

        t = Adw.PreferencesGroup(
            title="Key tester",
            description="Press any key — including the F-row and Fn combos — "
                        "to see the keysym your system reports. Nothing shown "
                        "means the key never reached the compositor: check "
                        "FnLock with Fn+Esc.")
        self.add(t)
        self.readout = Adw.ActionRow(title="Waiting for a key…",
                                     subtitle="Click here first, then press a key")
        self.readout.set_activatable(True)
        t.add(self.readout)

        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self._on_key)
        self.add_controller(keys)
        self.set_focusable(True)

        # --- editable shortcuts -------------------------------------------------
        self._edit_group = Adw.PreferencesGroup(
            title="Shortcuts",
            description="Press Change to give a shortcut new keys. Every change is checked by "
                        "sway, backed up, and can be undone. Changes are saved in "
                        "~/.config/rice/keybinds.tsv; copy that file into the repo to keep it "
                        "when you re-run install.sh.")
        self._undo_row = Adw.ActionRow(title="Undo the last change", use_markup=False,
                                       subtitle="Put back the shortcuts as they were before your last edit")
        self._undo_btn = Gtk.Button(label="Undo", valign=Gtk.Align.CENTER)
        self._undo_btn.connect("clicked", self._on_undo)
        self._undo_row.add_suffix(self._undo_btn)
        self._edit_group.add(self._undo_row)
        self.add(self._edit_group)
        self._bind_groups: list[Adw.PreferencesGroup] = []
        self._shortcut_rows = []
        self._build_bindings()

    def _build_bindings(self):
        for g in self._bind_groups:
            self.remove(g)
        self._bind_groups = []
        rows = bsc.read_rows()
        self._shortcut_rows = rows
        self._undo_row.set_visible(bsc.latest_backup() is not None)
        by_cat: dict[str, list[dict]] = {}
        for r in rows:
            if "hide" not in r["flags"]:
                by_cat.setdefault(r["cat"], []).append(r)
        for cat, items in by_cat.items():
            g = Adw.PreferencesGroup(title=GLib.markup_escape_text(cat))
            for r in items:
                row = Adw.ActionRow(title=r["keys"], subtitle=r["desc"], use_markup=False)
                if bsc.is_editable(r):
                    btn = Gtk.Button(label="Change\u2026", valign=Gtk.Align.CENTER)
                    btn.add_css_class("flat")
                    btn.connect("clicked", lambda _b, r=r: self._on_change(r))
                    row.add_suffix(btn)
                g.add(row)
            self.add(g)
            self._bind_groups.append(g)

    # ---- changing one shortcut ---------------------------------------------------
    _MODIFIER_KEYS = {"Shift_L", "Shift_R", "Control_L", "Control_R", "Alt_L", "Alt_R", "Super_L",
                      "Super_R", "Meta_L", "Meta_R", "Hyper_L", "Hyper_R", "ISO_Level3_Shift",
                      "Caps_Lock", "Num_Lock"}

    def _base_keyname(self, keyval, keycode):
        """Key name as sway wants it: the unshifted key on the same physical key (so
        Shift+1 is recorded as '1', not 'exclam')."""
        try:
            ok, keys, keyvals = Gdk.Display.get_default().map_keycode(keycode)
            if ok:
                for k, v in zip(keys, keyvals):
                    if k.group == 0 and k.level == 0:
                        return Gdk.keyval_name(v)
        except Exception:
            pass
        return Gdk.keyval_name(Gdk.keyval_to_lower(keyval))

    def _on_change(self, row):
        dlg = Adw.AlertDialog(heading="Change shortcut",
                              body=f"{row['desc']}\n\nType the new keys, for example "
                                   f"$mod+Shift+a, or press Capture and then the keys.")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        line = Gtk.Box(spacing=8)
        entry = Gtk.Entry(text=row["keys"], hexpand=True)
        capture = Gtk.ToggleButton(label="Capture")
        line.append(entry)
        line.append(capture)
        msg = Gtk.Label(label="", xalign=0, wrap=True)
        msg.add_css_class("dim-label")
        box.append(line)
        box.append(msg)
        dlg.set_extra_child(box)
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("apply", "Change")
        dlg.set_response_appearance("apply", Adw.ResponseAppearance.SUGGESTED)
        dlg.set_close_response("cancel")

        def validate(*_a):
            text = entry.get_text()
            bad = bsc.check_keys(self._shortcut_rows, row["line"], text)
            msg.set_label(bad)
            dlg.set_response_enabled("apply", not bad and text != row["keys"])

        entry.connect("changed", validate)
        validate()

        ctl = Gtk.EventControllerKey()
        ctl.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)

        def on_key(_c, keyval, keycode, state):
            if not capture.get_active():
                return False
            name = Gdk.keyval_name(keyval) or ""
            if name in self._MODIFIER_KEYS:
                return True                      # wait for the real key
            capture.set_active(False)
            if name == "Escape":
                return True                      # Esc cancels the capture, it is never recorded
            mods = [m for m, f in (("$mod", Gdk.ModifierType.SUPER_MASK),
                                   ("Ctrl", Gdk.ModifierType.CONTROL_MASK),
                                   ("Alt", Gdk.ModifierType.ALT_MASK),
                                   ("Shift", Gdk.ModifierType.SHIFT_MASK)) if state & f]
            entry.set_text("+".join(mods + [self._base_keyname(keyval, keycode)]))
            return True

        ctl.connect("key-pressed", on_key)
        box.add_controller(ctl)
        capture.connect("toggled", lambda b: (msg.set_label("Press the new shortcut now (Esc cancels)")
                                              if b.get_active() else validate()))

        def on_resp(_d, resp):
            if resp == "apply":
                self._run_rebind(row, entry.get_text().strip(), False)

        dlg.connect("response", on_resp)
        dlg.present(self.get_root())

    def _run_rebind(self, row, new_keys, confirmed):
        import threading

        def work():
            res = bsc.apply_rebind(row["line"], row["keys"], row["cmd"], new_keys,
                                   confirm_pending=confirmed)
            GLib.idle_add(done, res)

        def done(res):
            if res["pending"]:
                self._confirm_pending(row, new_keys, res["pending"])
            else:
                toast(self, res["message"] if res["ok"] else f"Not changed: {res['message']}")
                self._build_bindings()
            return False

        threading.Thread(target=work, daemon=True).start()

    def _confirm_pending(self, row, new_keys, pending):
        shown = "\n".join(pending[:10]) + (f"\n\u2026and {len(pending) - 10} more" if len(pending) > 10 else "")
        dlg = Adw.AlertDialog(
            heading="Other shortcut changes are waiting",
            body="Your keybinds.tsv has changes that are not active in sway yet. Saving will "
                 "switch all of them on, not just yours:\n\n" + shown)
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("go", "Apply all")
        dlg.set_response_appearance("go", Adw.ResponseAppearance.DESTRUCTIVE)
        dlg.set_close_response("cancel")
        dlg.connect("response", lambda _d, r: self._run_rebind(row, new_keys, True) if r == "go" else None)
        dlg.present(self.get_root())

    def _on_undo(self, btn):
        import threading
        btn.set_sensitive(False)

        def work():
            res = bsc.undo_last()
            GLib.idle_add(done, res)

        def done(res):
            btn.set_sensitive(True)
            toast(self, res["message"])
            self._build_bindings()
            return False

        threading.Thread(target=work, daemon=True).start()

    def _on_options(self, *_a):
        okd, out = kb.apply_choices(self._caps.get_selected(), self._compose.get_selected())
        if not okd:
            toast(self, f"Could not change keyboard options: {out}")

    def _on_key(self, _c, keyval, keycode, state):
        name = Gdk.keyval_name(keyval) or f"0x{keyval:x}"
        mods = [m for m, f in (("Super", Gdk.ModifierType.SUPER_MASK),
                               ("Ctrl", Gdk.ModifierType.CONTROL_MASK),
                               ("Alt", Gdk.ModifierType.ALT_MASK),
                               ("Shift", Gdk.ModifierType.SHIFT_MASK))
                if state & f]
        combo = "+".join(mods + [name])
        self.readout.set_title(combo)
        self.readout.set_subtitle(f"keysym {name}   ·   keycode {keycode}")
        return True


# ---------------------------------------------------------------- Power
class PowerPage(Adw.PreferencesPage):
    """Battery facts (live, from sysfs), power management, lid and idle notes.

    The battery rows refresh every 5 s while the page is on screen and never
    touch a subprocess (it is all file reads), so it costs nothing when hidden.
    """

    def __init__(self):
        super().__init__(title="Power", icon_name="battery-symbolic")
        self._header = header_card("power", "Power",
                                   "Battery, charging and idle behaviour.")
        self.add(self._header)

        group = Adw.PreferencesGroup(title="Battery")
        self._rows: dict[str, Adw.ActionRow] = {}
        for key, title in (("charge", "Charge"), ("health", "Battery health"),
                           ("cycles", "Charge cycles"), ("draw", "Power draw"),
                           ("limit", "Charge limit")):
            row = Adw.ActionRow(title=title, use_markup=False)
            row.set_subtitle_lines(3)
            group.add(row)
            self._rows[key] = row
        self.add(group)

        # --- charge limit: changing it needs the root helper (asks for your password) ---
        self._limit_group = Adw.PreferencesGroup(
            title="Charge limit",
            description="Stopping the charge below 100% slows battery wear, which suits a "
                        "laptop that is mostly plugged in. Applying asks for your password.")
        self._limit_combo = Adw.ComboRow(title="Stop charging at")
        self._limit_combo.set_model(Gtk.StringList.new([x[0] for x in bbat.LIMIT_PRESETS]))
        self._limit_group.add(self._limit_combo)
        apply_row = Adw.ActionRow(title="Apply", use_markup=False,
                                  subtitle="Takes effect now and after every restart")
        self._limit_btn = Gtk.Button(label="Apply\u2026", valign=Gtk.Align.CENTER)
        self._limit_btn.add_css_class("suggested-action")
        self._limit_btn.connect("clicked", self._on_apply_limit)
        apply_row.add_suffix(self._limit_btn)
        self._limit_group.add(apply_row)
        self._helper_row = Adw.ActionRow(
            title="One-time setup needed", use_markup=False,
            subtitle="Run this in a terminal to install the small helper that can change the limit")
        cmd = Gtk.Button(label="Copy command", valign=Gtk.Align.CENTER)
        cmd.connect("clicked", lambda _b: (self.get_clipboard().set(bbat.INSTALL_HELPER_COMMAND),
                                           toast(self, "Command copied. Run it in a terminal")))
        self._helper_row.add_suffix(cmd)
        self._limit_group.add(self._helper_row)
        self._limit_synced = False
        self.add(self._limit_group)

        profiles, current = b.power_profiles()
        g = Adw.PreferencesGroup(title="Power management")
        self.add(g)
        if profiles:
            row = Adw.ComboRow(title="Profile")
            row.set_model(Gtk.StringList.new(profiles))
            if current in profiles:
                row.set_selected(profiles.index(current))
            row.connect("notify::selected", self._on_profile, profiles)
            g.add(row)
        elif bbat.tlp_active():
            row = Adw.ActionRow(title="Managed by TLP", use_markup=False)
            ac = bbat.on_ac()
            row.set_subtitle("TLP tunes the CPU, disks and Wi-Fi automatically"
                             + ("" if ac is None else
                                f"; currently using its {'AC' if ac else 'battery'} profile."))
            g.add(row)
        else:
            g.add(Adw.ActionRow(
                title="No power manager detected",
                subtitle="Install power-profiles-daemon or TLP (not both: they conflict)"))

        lid = Adw.PreferencesGroup(
            title="Lid and idle",
            description="Closing the lid suspends — unless a VM is running, in "
                        "which case it locks and blanks instead, so a guest is "
                        "never frozen mid-write. Idle locks at 10 minutes and "
                        "blanks at 15; a visible VM console suppresses both.")
        self.add(lid)

        self._timer = None
        self.connect("map", self._on_map)
        self.connect("unmap", self._on_unmap)
        self._refresh()

    # ---- live battery rows -------------------------------------------------
    def _on_map(self, _w):
        self._refresh()
        if self._timer is None:
            self._timer = GLib.timeout_add_seconds(5, self._refresh)

    def _on_unmap(self, _w):
        if self._timer is not None:
            GLib.source_remove(self._timer)
            self._timer = None

    def _refresh(self):
        bat = bbat.read_battery()
        rows = self._rows
        if bat is None:
            set_card_status(self._header, "No battery detected")
            rows["charge"].set_subtitle("This computer has no battery")
            for k in ("health", "cycles", "draw", "limit"):
                rows[k].set_visible(False)
            return True
        cap = f"{bat['capacity']}%" if bat["capacity"] is not None else "?"
        left = bbat.format_hours(bat["hours"])
        tail = (f"  ·  about {left} left" if bat["status"] == "Discharging" and left
                else f"  ·  about {left} to full" if bat["status"] == "Charging" and left
                else "")
        rows["charge"].set_subtitle(f"{cap}  ·  {bat['status']}{tail}")
        set_card_status(self._header, f"{cap}  ·  {bat['status']}")
        if bat["health_pct"] is not None:
            detail = (f"{bat['full_wh']:.1f} Wh now, {bat['design_wh']:.1f} Wh when new"
                      if bat["full_wh"] and bat["design_wh"] else "")
            rows["health"].set_subtitle(
                f"{bat['health_pct']:.0f}% of original capacity  ·  {bat['health_label']}"
                + (f"\n{detail}" if detail else ""))
        rows["health"].set_visible(bat["health_pct"] is not None)
        rows["cycles"].set_subtitle(str(bat["cycles"]) if bat["cycles"] is not None else "unknown")
        rows["draw"].set_subtitle(f"{bat['power_w']:.1f} W" if bat["power_w"] else "—")
        limit = bbat.describe_charge_limit(bat["start_threshold"], bat["end_threshold"])
        if bat["thresholds_supported"] and (bat["end_threshold"] or 100) >= 100:
            limit += "\nStopping at about 80% slows battery wear; change it in the group below."
        rows["limit"].set_subtitle(limit)
        self._sync_limit_controls(bat)
        return True       # keep the timer running

    def _sync_limit_controls(self, bat) -> None:
        """Show the helper-install hint or the Apply controls; preselect the current preset
        once (so the 5 s refresh never overwrites what you are choosing)."""
        have = bbat.helper_installed()
        supported = bool(bat and bat["thresholds_supported"])
        self._limit_group.set_visible(supported)
        self._helper_row.set_visible(not have)
        self._limit_btn.set_sensitive(have and not getattr(self, "_limit_busy", False))
        if supported and not self._limit_synced:
            idx = bbat.preset_index(bat["start_threshold"], bat["end_threshold"])
            if idx is not None:
                self._limit_combo.set_selected(idx)
            self._limit_synced = True

    def _on_apply_limit(self, btn):
        _label, start, end = bbat.LIMIT_PRESETS[self._limit_combo.get_selected()]
        self._limit_busy = True
        btn.set_sensitive(False)

        def work():
            res = bbat.set_charge_limit(start, end)
            GLib.idle_add(done, *res)

        def done(okd, out):
            self._limit_busy = False
            btn.set_sensitive(True)
            toast(self, f"Charge limit set to {end}%" if okd else f"Could not change it: {out}")
            return False

        import threading
        threading.Thread(target=work, daemon=True).start()

    def _on_profile(self, row, _p, profiles):
        okd, out = b.set_power_profile(profiles[row.get_selected()])
        if not okd:
            toast(self, f"Could not switch profile: {out}")


# ---------------------------------------------------------------- System
class SystemPage(Adw.PreferencesPage):
    def __init__(self):
        super().__init__(title="System", icon_name="computer-symbolic")
        self.add(header_card("system", "System",
                             "About this computer."))
        g = Adw.PreferencesGroup(title="System information")
        self.add(g)
        loading = Adw.ActionRow(title="Loading…")
        g.add(loading)

        # system_info() runs fwupdmgr (~1.3 s) and others: off the GTK thread.
        def fill(info):
            g.remove(loading)
            for k, v in info.items():
                row = Adw.ActionRow(title=k, subtitle=v)
                row.set_subtitle_selectable(True)
                g.add(row)
            return False

        def worker():
            try:
                info = b.system_info()
            except Exception as exc:
                info = {"Error": str(exc)}
            GLib.idle_add(fill, info)

        threading.Thread(target=worker, daemon=True).start()


# ---------------------------------------------------------------- Network
def _wifi_icon(signal: int) -> str:
    tier = ("excellent" if signal >= 80 else "good" if signal >= 55
            else "ok" if signal >= 30 else "weak")
    return f"network-wireless-signal-{tier}-symbolic"


class NetworkRow(Adw.ActionRow):
    """One Wi-Fi network. Created once, then update()d in place by RowSync, so the
    list never flickers when state changes."""

    def __init__(self, on_connect, on_disconnect):
        # use_markup=False: an SSID such as "Cafe & Bar" must be shown literally
        super().__init__(use_markup=False)
        self.data: dict | None = None
        self._icon = Gtk.Image()
        self.add_prefix(self._icon)
        self._lock = Gtk.Image.new_from_icon_name("changes-prevent-symbolic")
        self._lock.add_css_class("dim-label")
        self._check = Gtk.Image.new_from_icon_name("emblem-ok-symbolic")
        self._connect = Gtk.Button(label="Connect", valign=Gtk.Align.CENTER)
        self._connect.connect("clicked", lambda btn: on_connect(btn, self.data))
        self._disconnect = Gtk.Button(label="Disconnect", valign=Gtk.Align.CENTER)
        self._disconnect.add_css_class("flat")
        self._disconnect.connect("clicked", lambda btn: on_disconnect(btn, self.data))
        for w in (self._lock, self._check, self._disconnect, self._connect):
            self.add_suffix(w)

    @property
    def sort_key(self):
        n = self.data
        # signal in 10-point bands so rows do not jump around on every 1% wobble
        return (not n["active"], not n["known"], -(n["signal"] // 10), n["ssid"].lower())

    def update(self, n: dict) -> None:
        self.data = n
        self.set_title(n["ssid"])
        bits = ["Connected" if n["active"] else "Saved" if n["known"] else "",
                f"{n['signal']}%", n["security"] if n["secured"] else "open"]
        self.set_subtitle("  ·  ".join(b_ for b_ in bits if b_))
        self._icon.set_from_icon_name(_wifi_icon(n["signal"]))
        self._lock.set_visible(n["secured"])
        self._check.set_visible(n["active"])
        self._disconnect.set_visible(n["active"])
        self._connect.set_visible(not n["active"])


class NetworkPage(BusyPage):
    """Wi-Fi via nmcli, laid out like macOS: a Wi-Fi switch, then Connected,
    Saved and Other networks.

    Behaviour that matters for smoothness:
    * Rows persist and update in place (RowSync); nothing is torn down and rebuilt.
    * Opening the page shows NetworkManager's cached scan at once and does NOT
      start a radio scan (saves battery and avoids a second redraw). Press Rescan,
      or it scans once automatically if the cache is empty.
    * Every nmcli read runs on a worker thread (backend.wifi_state()).
    scripts/connect-wifi.sh is the rofi equivalent bound to the bar; both poke
    waybar the same way (RTMIN+8) after a state change.
    """

    def __init__(self):
        super().__init__(title="Network", icon_name="network-wireless-symbolic")
        self._header = header_card("wifi", "Network", "Checking Wi-Fi…")
        self.add(self._header)
        self._known: set[str] = set()

        self._top = Adw.PreferencesGroup(title="Wi-Fi")
        self._switch = Adw.SwitchRow(title="Wi-Fi")
        self._switch_id = self._switch.connect("notify::active", self._on_radio)
        self._top.add(self._switch)
        self._rescan = Gtk.Button(label="Rescan", valign=Gtk.Align.CENTER)
        self._rescan.add_css_class("flat")
        self._rescan.connect("clicked", self._on_refresh)
        self._top.set_header_suffix(self._rescan)
        self.add(self._top)

        self._note = Adw.PreferencesGroup()
        self._note_row = Adw.ActionRow(use_markup=False)
        self._note.add(self._note_row)
        self._note.set_visible(False)
        self.add(self._note)

        self._lists: dict[str, tuple[Adw.PreferencesGroup, RowSync]] = {}
        for key, title, empty in (("connected", "Connected", ""),
                                  ("saved", "Saved networks", ""),
                                  ("other", "Other networks", "No networks found")):
            sync = RowSync(lambda _item: NetworkRow(self._on_connect, self._on_disconnect),
                           empty)
            group = Adw.PreferencesGroup(title=title)
            group.add(sync.listbox)
            group.set_visible(False)
            self.add(group)
            self._lists[key] = (group, sync)
        GLib.idle_add(self._first_load)

    # ---- loading ---------------------------------------------------------
    def _first_load(self):
        self.run_bg(None, None, b.wifi_state, None, then=self._first_state)
        return False

    def _first_state(self, state):
        self._update(state)
        # only scan on open when there is nothing cached to show
        if state.get("ok") and state["radio"] and not state["networks"]:
            self.run_bg(None, None, self._scan_state, None, then=self._update)

    @staticmethod
    def _scan_state():
        b.wifi_rescan()  # no-op / quick error when the radio is off
        return b.wifi_state()

    # ---- updating the widgets in place -----------------------------------
    def _set_switch(self, on: bool) -> None:
        """Set the switch without firing our own handler (that would toggle the radio)."""
        self._switch.handler_block(self._switch_id)
        self._switch.set_active(on)
        self._switch.handler_unblock(self._switch_id)

    def _show_note(self, title: str, subtitle: str = "") -> None:
        self._note_row.set_title(title)
        self._note_row.set_subtitle(subtitle)
        self._note.set_visible(True)

    def _update(self, state):
        groups = [g for g, _s in self._lists.values()]
        if not state.get("ok"):
            self._top.set_visible(False)
            for g in groups:
                g.set_visible(False)
            self._show_note("NetworkManager is not available", "Install NetworkManager")
            set_card_status(self._header, "NetworkManager is not available")
            return
        self._top.set_visible(True)
        radio, active = state["radio"], state["active"]
        self._known = state["known"]
        self._set_switch(radio)
        self._rescan.set_visible(radio)
        set_card_status(self._header,
                        f"Connected to {active['name']}" if active
                        else "Wi-Fi is off" if not radio else "Not connected")
        if not radio:
            for g in groups:
                g.set_visible(False)
            self._show_note("Wi-Fi is off", "Turn it on to see nearby networks")
            return
        self._note.set_visible(False)
        nets = [{**n, "known": n["ssid"] in self._known} for n in state["networks"]]
        split = {
            "connected": [n for n in nets if n["active"]],
            "saved": [n for n in nets if not n["active"] and n["known"]],
            "other": [n for n in nets if not n["active"] and not n["known"]],
        }
        for key, items in split.items():
            group, sync = self._lists[key]
            count = sync.sync(items, key=lambda n: n["ssid"])
            group.set_visible(count > 0 or key == "other")

    # ---- actions ---------------------------------------------------------
    # Each action does its nmcli call, pokes waybar, then returns fresh state so
    # the page updates from one worker round-trip.
    def _run_action(self, widget, busy_label, act, ok_msg, err_prefix):
        def work():
            okd, out = act()
            if okd:
                b.refresh_waybar_network()
            return okd, out, b.wifi_state()

        self.run_bg(widget, busy_label, work,
                    lambda okd, out, _st: (ok_msg if okd
                                           else f"{err_prefix}: {out}"),
                    then=lambda r: self._update(r[2]))

    def _on_radio(self, row, _p):
        want = row.get_active()

        def act():
            okd, out = b.set_wifi_radio(want)
            if okd and want:
                b.wifi_rescan()  # fill the list before the update
            return okd, out

        self._run_action(row, None, act, None, "Could not toggle Wi-Fi")

    def _on_refresh(self, btn):
        self.run_bg(btn, "Scanning…", self._scan_state, None, then=self._update)

    def _on_disconnect(self, btn, n):
        self._run_action(btn, None, lambda: b.wifi_disconnect(n["ssid"]),
                         "Disconnected", "Could not disconnect")

    def _on_connect(self, btn, n):
        if n["secured"] and not n["known"]:
            self._ask_password(n)
        else:
            self._connect(btn, n, None)

    def _connect(self, widget, n, password):
        self._run_action(
            widget, "Connecting…",
            lambda: b.wifi_connect(n["ssid"], n["known"], password),
            f"Connected to {n['ssid']}", "Could not connect")

    def _ask_password(self, n):
        dlg = Adw.AlertDialog(heading=f"Connect to {n['ssid']}",
                              body="This network is password-protected.")
        entry = Adw.PasswordEntryRow(title="Password")
        entry.set_show_apply_button(False)
        grp = Adw.PreferencesGroup()
        grp.add(entry)
        dlg.set_extra_child(grp)
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("connect", "Connect")
        dlg.set_response_appearance("connect", Adw.ResponseAppearance.SUGGESTED)
        dlg.set_default_response("connect")
        dlg.set_close_response("cancel")

        def on_resp(_d, resp):
            if resp != "connect":
                return
            if not entry.get_text():
                toast(self, "No password entered")
                return
            toast(self, f"Connecting to {n['ssid']}…")
            self._connect(None, n, entry.get_text())

        dlg.connect("response", on_resp)
        dlg.present(self.get_root())


# ---------------------------------------------------------------- Bluetooth
class DeviceRow(Adw.ActionRow):
    """One Bluetooth device; persists and updates in place (see RowSync)."""

    def __init__(self, on_action):
        super().__init__(use_markup=False)
        self.data: dict | None = None
        self.add_prefix(Gtk.Image.new_from_icon_name("network-bluetooth-symbolic"))
        self._check = Gtk.Image.new_from_icon_name("emblem-ok-symbolic")
        self._forget = Gtk.Button(icon_name="user-trash-symbolic",
                                  valign=Gtk.Align.CENTER, tooltip_text="Forget")
        self._forget.add_css_class("flat")
        self._forget.connect("clicked", lambda btn: on_action(btn, "forget", self.data))
        self._buttons = {}
        for name, label in (("pair", "Pair"), ("connect", "Connect"),
                            ("disconnect", "Disconnect")):
            btn = Gtk.Button(label=label, valign=Gtk.Align.CENTER)
            btn.connect("clicked", lambda w, a=name: on_action(w, a, self.data))
            self._buttons[name] = btn
        for w in (self._check, self._forget, *self._buttons.values()):
            self.add_suffix(w)

    @property
    def sort_key(self):
        return (not self.data["connected"], self.data["name"].lower())

    def update(self, d: dict) -> None:
        self.data = d
        self.set_title(d["name"])
        state = "Connected" if d["connected"] else "Paired" if d["paired"] else "Not paired"
        self.set_subtitle(f"{state}  ·  {d['mac']}")
        self._check.set_visible(d["connected"])
        self._forget.set_visible(d["paired"])
        self._buttons["pair"].set_visible(not d["paired"])
        self._buttons["connect"].set_visible(d["paired"] and not d["connected"])
        self._buttons["disconnect"].set_visible(d["connected"])


class BluetoothPage(BusyPage):
    """Bluetooth via bluetoothctl, laid out like macOS: a switch, My Devices,
    Nearby Devices. Rows update in place.

    The first state read runs on a worker thread: when bluetooth.service is
    stopped, bluetoothctl blocks on D-Bus activation and must not freeze the
    window. No automatic scan on open (battery); press Scan for nearby devices.
    """

    _ACTIONS = {"pair": (b.bt_pair, "paired"), "connect": (b.bt_connect, "connected"),
                "disconnect": (b.bt_disconnect, "disconnected"),
                "forget": (b.bt_forget, "forgotten")}

    def __init__(self):
        super().__init__(title="Bluetooth", icon_name="network-bluetooth-symbolic")
        self._header = header_card("bluetooth", "Bluetooth", "Checking Bluetooth…")
        self.add(self._header)

        self._top = Adw.PreferencesGroup(title="Bluetooth")
        self._switch = Adw.SwitchRow(title="Bluetooth")
        self._switch_id = self._switch.connect("notify::active", self._on_power)
        self._top.add(self._switch)
        self._scan = Gtk.Button(label="Scan", valign=Gtk.Align.CENTER)
        self._scan.add_css_class("flat")
        self._scan.connect("clicked", self._on_scan)
        self._top.set_header_suffix(self._scan)
        self.add(self._top)

        self._note = Adw.PreferencesGroup()
        self._note_row = Adw.ActionRow(use_markup=False)
        self._note.add(self._note_row)
        self._note.set_visible(False)
        self.add(self._note)

        self._lists: dict[str, tuple[Adw.PreferencesGroup, RowSync]] = {}
        for key, title, empty in (("mine", "My devices", "No paired devices"),
                                  ("nearby", "Nearby devices",
                                   "Press Scan to look for devices")):
            sync = RowSync(lambda _item: DeviceRow(self._on_action), empty)
            group = Adw.PreferencesGroup(title=title)
            group.add(sync.listbox)
            group.set_visible(False)
            self.add(group)
            self._lists[key] = (group, sync)
        GLib.idle_add(self._refresh)

    def _refresh(self, _result=None):
        self.run_bg(None, None, b.bt_state, None, then=self._update)
        return False

    def _set_switch(self, on: bool) -> None:
        self._switch.handler_block(self._switch_id)
        self._switch.set_active(on)
        self._switch.handler_unblock(self._switch_id)

    def _show_note(self, title: str, subtitle: str = "") -> None:
        self._note_row.set_title(title)
        self._note_row.set_subtitle(subtitle)
        self._note.set_visible(True)

    def _update(self, state):
        groups = [g for g, _s in self._lists.values()]
        if not state.get("ok"):
            self._top.set_visible(False)
            for g in groups:
                g.set_visible(False)
            self._show_note("Bluetooth is unavailable", state.get("reason", ""))
            set_card_status(self._header, "Bluetooth is unavailable")
            return
        self._top.set_visible(True)
        powered = state["powered"]
        self._set_switch(powered)
        self._scan.set_visible(powered)
        connected = [d["name"] for d in state["devices"] if d["connected"]]
        set_card_status(self._header,
                        "Bluetooth is off" if not powered
                        else f"Connected to {connected[0]}" if len(connected) == 1
                        else f"{len(connected)} devices connected" if connected
                        else "Not connected")
        if not powered:
            for g in groups:
                g.set_visible(False)
            self._show_note("Bluetooth is off", "Turn it on to connect devices")
            return
        self._note.set_visible(False)
        split = {"mine": [d for d in state["devices"] if d["paired"]],
                 "nearby": [d for d in state["devices"] if not d["paired"]]}
        for key, items in split.items():
            group, sync = self._lists[key]
            sync.sync(items, key=lambda d: d["mac"])
            group.set_visible(True)

    def _on_action(self, widget, action, d):
        fn, past = self._ACTIONS[action]
        self.run_bg(widget, "…", lambda: fn(d["mac"]),
                    lambda okd, out: f"{d['name']}: {past}" if okd
                    else f"{d['name']}: {out}", then=self._refresh)

    def _on_power(self, row, _p):
        want = row.get_active()
        self.run_bg(row, None, lambda: b.bt_set_power(want),
                    lambda okd, out: None if okd
                    else f"Could not switch Bluetooth: {out}", then=self._refresh)

    def _on_scan(self, btn):
        self.run_bg(btn, "Scanning…", lambda: b.bt_scan(12),
                    lambda okd, out: "Scan complete" if okd
                    else f"Scan failed: {out}", then=self._refresh)


# ---------------------------------------------------------------- Audio
class AudioPage(BusyPage):
    """Output/input devices via wpctl — same tool as scripts/volume.sh.

    `wpctl status` is read on a worker thread: PipeWire is always running but
    not always answering (a portal or wireplumber restart can stall it), and a
    frozen Settings window is the failure BusyPage exists to avoid. Volume
    changes are coalesced — a held +/- fires notify::value per step.
    """

    def __init__(self):
        super().__init__(title="Audio", icon_name="audio-speakers-symbolic")
        self.add(header_card("sound", "Sound",
                             "Choose output and input devices."))
        self._init_groups()
        self._radio: dict[str, Gtk.CheckButton] = {}
        self._vol_timer: dict[int, int] = {}
        self._vol_want: dict[int, float] = {}
        self._placeholder("Audio")
        GLib.idle_add(self._refresh)

    def _refresh(self, _result=None):
        self.run_bg(None, None, b.audio_nodes, None, then=self._render)
        return False

    def _render(self, data):
        self._clear_groups()
        self._radio = {}
        if not b.has("wpctl"):
            g = Adw.PreferencesGroup(title="Audio")
            g.add(Adw.ActionRow(title="wpctl is not installed",
                                subtitle="Install wireplumber"))
            self._add_group(g)
            return
        self._add_group(self._section("Output devices", data["sinks"], "sink"))
        self._add_group(self._section("Input devices", data["sources"], "source"))

    def _section(self, title, nodes, kind):
        g = Adw.PreferencesGroup(title=title)
        if not nodes:
            g.add(Adw.ActionRow(title="None found"))
            return g
        for nd in nodes:
            g.add(self._device_row(nd, kind))
        return g

    def _device_row(self, nd, kind):
        exp = Adw.ExpanderRow(title=nd["name"],
                              subtitle="Default" if nd["default"] else None)

        pick = Gtk.CheckButton(active=nd["default"], valign=Gtk.Align.CENTER,
                               tooltip_text="Use as default")
        if kind in self._radio:
            pick.set_group(self._radio[kind])
        else:
            self._radio[kind] = pick
        pick.connect("toggled", self._on_default, nd["id"])
        exp.add_prefix(pick)

        vol = Adw.SpinRow.new_with_range(0, 100, 5)
        vol.set_title("Volume")
        vol.set_value(round((nd["volume"] or 0) * 100))
        vol.connect("notify::value", self._on_volume, nd["id"])
        exp.add_row(vol)

        mute = Adw.SwitchRow(title="Muted", active=nd["muted"])
        mute.connect("notify::active", self._on_mute, nd["id"])
        exp.add_row(mute)
        return exp

    def _on_default(self, check, node_id):
        if not check.get_active():
            return

        def work():
            okd, out = b.set_default_node(node_id)
            return okd, out, b.audio_nodes()

        self.run_bg(check, None, work,
                    lambda okd, out, _d: (None if okd
                                          else f"Could not set default: {out}"),
                    then=lambda r: self._render(r[2]))

    def _on_volume(self, row, _p, node_id):
        # Coalesce the burst from a held +/- into one wpctl call.
        self._vol_want[node_id] = row.get_value() / 100
        if node_id in self._vol_timer:
            return
        self._vol_timer[node_id] = GLib.timeout_add(250, self._flush_volume,
                                                    node_id)

    def _flush_volume(self, node_id):
        self._vol_timer.pop(node_id, None)
        frac = self._vol_want.pop(node_id, None)
        if frac is None:
            return False
        self.run_bg(None, None, lambda: b.set_node_volume(node_id, frac),
                    lambda okd, out: (None if okd
                                      else f"Could not set volume: {out}"))
        return False

    def _on_mute(self, row, _p, node_id):
        want = row.get_active()
        self.run_bg(None, None, lambda: b.set_node_mute(node_id, want),
                    lambda okd, out: (None if okd
                                      else f"Could not change mute: {out}"))


# ---------------------------------------------------------------- Health
class IssueRow(Adw.ActionRow):
    """A problem found by the health checks, with an optional one-click fix."""

    _LABELS = {"restart": "Restart", "stop_stray": "Stop extra copy"}

    def __init__(self, on_action):
        super().__init__(use_markup=False)
        self.data: dict | None = None
        self.add_prefix(Gtk.Image.new_from_icon_name("dialog-warning-symbolic"))
        self._button = Gtk.Button(valign=Gtk.Align.CENTER)
        self._button.connect("clicked", lambda btn: on_action(btn, self.data))
        self.add_suffix(self._button)

    @property
    def sort_key(self):
        return (self.data["kind"], self.data["title"])

    def update(self, item: dict) -> None:
        self.data = item
        self.set_title(item["title"])
        self.set_subtitle(item["subtitle"])
        action = item["action"]
        self._button.set_visible(action is not None)
        if action is not None:
            self._button.set_label(self._LABELS[action[0]])


class ErrorRow(Adw.ActionRow):
    """One source of logged errors this boot: how many, the latest message, a hint."""

    def __init__(self):
        super().__init__(use_markup=False)
        self.data: dict | None = None
        self.set_subtitle_lines(3)

    @property
    def sort_key(self):
        return (self.data["benign"], -self.data["count"], self.data["source"])

    def update(self, e: dict) -> None:
        self.data = e
        self.set_title(f"{e['source']}  ×{e['count']}")
        msg = e["message"] if len(e["message"]) <= 160 else e["message"][:157] + "…"
        self.set_subtitle(f"{msg}\n{e['hint']}" if e["hint"] else msg)
        self.set_opacity(0.6 if e["benign"] else 1.0)


class HealthPage(BusyPage):
    """What is broken or running twice, and what keeps erroring in the logs.

    Answers the question that started this project: "find any processes running
    into errors or running twice". All checks run on a worker thread (journalctl
    takes a moment); the only actions are restarting one of the rice's own
    services and stopping a sway-started duplicate, both whitelisted and
    re-verified in backend_health before anything is touched.
    """

    def __init__(self):
        super().__init__(title="Health", icon_name="emblem-system-symbolic")
        self._header = header_card("health", "Health", "Checking…")
        self.add(self._header)

        status = Adw.PreferencesGroup()
        self._status_row = Adw.ActionRow(title="Last check", use_markup=False)
        self._check = Gtk.Button(label="Check again", valign=Gtk.Align.CENTER)
        self._check.connect("clicked", lambda _b: self._run_checks(self._check))
        self._status_row.add_suffix(self._check)
        status.add(self._status_row)
        self.add(status)

        self._issues_sync = RowSync(lambda _i: IssueRow(self._on_action))
        self._issues = Adw.PreferencesGroup(title="Needs attention")
        self._issues.add(self._issues_sync.listbox)
        self._issues.set_visible(False)
        self.add(self._issues)

        self._clear = Adw.PreferencesGroup(title="Checks")
        for text in ("No failed services", "Nothing running twice"):
            row = Adw.ActionRow(title=text, use_markup=False)
            row.add_prefix(Gtk.Image.new_from_icon_name("emblem-ok-symbolic"))
            self._clear.add(row)
        self._clear.set_visible(False)
        self.add(self._clear)

        self._errors_sync = RowSync(lambda _e: ErrorRow())
        self._errors = Adw.PreferencesGroup(
            title="Errors logged this boot",
            description="Grouped by source. Dimmed rows are known to be harmless here.")
        self._errors.add(self._errors_sync.listbox)
        self._errors.set_visible(False)
        self.add(self._errors)
        GLib.idle_add(self._run_checks, None)

    def _run_checks(self, widget):
        self.run_bg(widget, "Checking…", bh.collect, None, then=self._update)
        return False

    def _update(self, report):
        issues = report["issues"]
        n = len(issues)
        set_card_status(self._header,
                        "Everything looks healthy" if not issues
                        else f"{n} thing{'s' if n != 1 else ''} need attention")
        self._status_row.set_subtitle(time.strftime("%H:%M:%S"))
        self._issues_sync.sync(issues, key=lambda i: i["key"])
        self._issues.set_visible(bool(issues))
        self._clear.set_visible(not issues)
        errors = report["errors"]
        self._errors_sync.sync(errors, key=lambda e: e["source"])
        self._errors.set_visible(bool(errors))

    # ---- actions ---------------------------------------------------------
    def _on_action(self, btn, item):
        kind, arg = item["action"]
        if kind == "restart":
            self.run_bg(btn, "Restarting…", lambda: bh.restart_unit(arg),
                        lambda okd, out: f"Restarted {arg}" if okd else f"Could not restart {arg}: {out}",
                        then=lambda _r: self._run_checks(None))
        elif kind == "stop_stray":
            self._confirm_stop(btn, arg)

    def _confirm_stop(self, btn, name):
        dlg = Adw.AlertDialog(
            heading=f"Stop the extra {name}?",
            body=f"One copy of {name} was started by sway itself, not by a service. "
                 f"The copy managed by systemd keeps running; only the extra one is stopped.")
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("stop", "Stop extra copy")
        dlg.set_response_appearance("stop", Adw.ResponseAppearance.DESTRUCTIVE)
        dlg.set_close_response("cancel")

        def on_resp(_d, resp):
            if resp == "stop":
                self.run_bg(btn, "Stopping…", lambda: bh.stop_stray(name),
                            lambda stopped: (f"Stopped extra {name}" if stopped
                                             else f"Nothing to stop: {name} is already fine"),
                            then=lambda _r: self._run_checks(None))

        dlg.connect("response", on_resp)
        dlg.present(self.get_root())


# ---------------------------------------------------------------- Updates
class AdvisoryRow(Adw.ActionRow):
    """One pending security advisory."""

    _BADGE = {"Critical": "error", "Important": "warning"}

    def __init__(self):
        super().__init__(use_markup=False)
        self.data: dict | None = None
        self._tag = Gtk.Label(valign=Gtk.Align.CENTER)
        self._tag.add_css_class("caption-heading")
        self.add_suffix(self._tag)

    @property
    def sort_key(self):
        return (bu.SEVERITY_ORDER.get(self.data["severity"], 9), self.data["package"])

    def update(self, a: dict) -> None:
        self.data = a
        name = re.sub(r"-\d.*$", "", a["package"]) or a["package"]
        self.set_title(name)
        self.set_subtitle(a["id"])
        sev = "Unrated" if a["severity"] in ("None", "") else a["severity"]
        self._tag.set_label(sev)
        for css in self._BADGE.values():
            self._tag.remove_css_class(css)
        if sev in self._BADGE:
            self._tag.add_css_class(self._BADGE[sev])


class UpdatesPage(BusyPage):
    """Pending updates: packages, security advisories, Flatpaks. Read-only.

    Checks run in parallel on a worker thread (about 3 s) and the result is cached,
    so the page opens with the last known numbers and refreshes underneath.
    Installing is never automatic: the button opens `sudo dnf upgrade` in a terminal
    where you read the list and enter your own password.
    """

    _SHOW = 25

    def __init__(self):
        super().__init__(title="Updates", icon_name="software-update-available-symbolic")
        self._header = header_card("updates", "Software updates", "Checking…")
        self.add(self._header)

        actions = Adw.PreferencesGroup()
        check = Adw.ActionRow(title="Check for updates", use_markup=False)
        self._check = Gtk.Button(label="Check now", valign=Gtk.Align.CENTER)
        self._check.connect("clicked", lambda _b: self._run_check(self._check))
        check.add_suffix(self._check)
        actions.add(check)
        install = Adw.ActionRow(
            title="Install updates", use_markup=False,
            subtitle="Opens a terminal running sudo dnf upgrade. You review the "
                     "list and type your own password there.")
        self._install = Gtk.Button(label="Open in terminal", valign=Gtk.Align.CENTER)
        self._install.add_css_class("suggested-action")
        self._install.set_sensitive(bu.upgrade_command() is not None)
        self._install.connect("clicked", self._on_install)
        install.add_suffix(self._install)
        actions.add(install)
        self.add(actions)

        summary = Adw.PreferencesGroup(title="Summary")
        self._rows: dict[str, Adw.ActionRow] = {}
        for key, title in (("packages", "Packages"), ("security", "Security advisories"),
                           ("flatpak", "Flatpak apps"), ("checked", "Last checked")):
            row = Adw.ActionRow(title=title, use_markup=False)
            summary.add(row)
            self._rows[key] = row
        self.add(summary)

        self._sec_sync = RowSync(lambda _a: AdvisoryRow())
        self._sec = Adw.PreferencesGroup(title="Security updates")
        self._sec.add(self._sec_sync.listbox)
        self._sec.set_visible(False)
        self.add(self._sec)
        self._more = Adw.PreferencesGroup()
        self._more_row = Adw.ActionRow(use_markup=False)
        self._more.add(self._more_row)
        self._more.set_visible(False)
        self.add(self._more)

        cached = bu.load_cache()
        if cached:
            self._show(cached)
        stale = cached is None or time.time() - cached["checked"] > 1800
        if stale:
            GLib.idle_add(self._run_check, None)

    def _run_check(self, widget):
        def work():
            result = bu.collect()
            try:
                bu.save_cache(result)
            except OSError:
                pass
            return result
        self.run_bg(widget, "Checking…", work, None, then=self._show)
        return False

    def _show(self, r):
        pk, sec, fp = r.get("dnf"), r.get("security"), r.get("flatpak")
        counts = bu.summarise_security(sec or [])
        urgent = counts.get("Critical", 0) + counts.get("Important", 0)
        if pk is None:
            status = "dnf is not available"
        elif not pk and not (fp or []):
            status = "Everything is up to date"
        else:
            status = f"{len(pk)} updates available"
            if urgent:
                status += f"  ·  {urgent} important security"
        set_card_status(self._header, status)
        self._rows["packages"].set_subtitle("unknown" if pk is None else str(len(pk)))
        order = ("Critical", "Important", "Moderate", "Low")
        detail = "  ·  ".join(f"{counts[k]} {k.lower()}" for k in order if counts.get(k))
        self._rows["security"].set_subtitle(
            "unknown" if sec is None else (f"{len(sec)}  ({detail})" if sec else "None"))
        self._rows["flatpak"].set_subtitle(
            "Flatpak is not installed" if fp is None else str(len(fp)))
        self._rows["checked"].set_subtitle(bu.describe_age(r["checked"]))
        shown = (sec or [])[:self._SHOW]
        self._sec_sync.sync(shown, key=lambda a: a["id"])
        self._sec.set_visible(bool(shown))
        extra = len(sec or []) - len(shown)
        self._more.set_visible(extra > 0)
        if extra > 0:
            self._more_row.set_title(f"…and {extra} more (see the terminal for the full list)")

    def _on_install(self, _btn):
        if not bu.open_upgrade_terminal():
            toast(self, "No terminal found. Run: sudo dnf upgrade")


# ---------------------------------------------------------------- Security
class CheckRow(Adw.ActionRow):
    """One line of the security checklist: icon by status, detail, optional 'Open'."""

    _ICONS = {"ok": "emblem-ok-symbolic", "warn": "dialog-warning-symbolic",
              "info": "dialog-information-symbolic"}

    def __init__(self, on_open):
        super().__init__(use_markup=False)
        self.data: dict | None = None
        self.set_subtitle_lines(3)
        self._icon = Gtk.Image()
        self.add_prefix(self._icon)
        self._open = Gtk.Button(label="Open", valign=Gtk.Align.CENTER)
        self._open.add_css_class("flat")
        self._open.connect("clicked", lambda _b: on_open(self.data["go"]))
        self.add_suffix(self._open)

    @property
    def sort_key(self):
        return ({"warn": 0, "info": 1, "ok": 2}[self.data["status"]], self.data["title"])

    def update(self, c: dict) -> None:
        self.data = c
        self.set_title(c["title"])
        self.set_subtitle(c["detail"])
        self._icon.set_from_icon_name(self._ICONS[c["status"]])
        self._open.set_visible(bool(c["go"]) and c["status"] != "ok")


class SecurityPage(BusyPage):
    """A plain checklist of basic protections, each marked OK, Needs attention or
    Info, with a link to the page that helps. Facts come from backend_security
    (worker thread, a few seconds); nothing here changes the system."""

    def __init__(self):
        super().__init__(title="Security", icon_name="security-high-symbolic")
        self._header = header_card("security", "Security", "Checking\u2026")
        self.add(self._header)
        top = Adw.PreferencesGroup()
        row = Adw.ActionRow(title="Run the checks again", use_markup=False)
        self._again = Gtk.Button(label="Check again", valign=Gtk.Align.CENTER)
        self._again.connect("clicked", lambda _b: self._run(self._again))
        row.add_suffix(self._again)
        top.add(row)
        self.add(top)
        self._sync = RowSync(lambda _c: CheckRow(self._go))
        group = Adw.PreferencesGroup(title="Checks")
        group.add(self._sync.listbox)
        self.add(group)
        GLib.idle_add(self._run, None)

    def _run(self, widget):
        self.run_bg(widget, "Checking\u2026", bs.collect, None, then=self._update)
        return False

    def _update(self, result):
        checks = result["checks"]
        warns = sum(c["status"] == "warn" for c in checks)
        set_card_status(self._header, "Everything basic looks fine" if not warns
                        else f"{warns} thing{'s' if warns != 1 else ''} to review")
        self._sync.sync(checks, key=lambda c: c["key"])

    def _go(self, title):
        root = self.get_root()
        if root is not None and hasattr(root, "go_to"):
            root.go_to(title)


class PortRow(Adw.ActionRow):
    """One program listening on the network."""

    def __init__(self, on_stop):
        super().__init__(use_markup=False)
        self.data: dict | None = None
        self.set_subtitle_lines(3)
        self._icon = Gtk.Image()
        self.add_prefix(self._icon)
        self._stop = Gtk.Button(label="Stop", valign=Gtk.Align.CENTER)
        self._stop.connect("clicked", lambda btn: on_stop(btn, self.data))
        self.add_suffix(self._stop)

    @property
    def sort_key(self):
        d = self.data
        return ({"all": 0, "interface": 1, "loopback": 2}[d["exposure"]], d["port"], d["proto"])

    def update(self, d: dict) -> None:
        self.data = d
        name = d["program"] or "Unknown program"
        self.set_title(f"{name}  \u00b7  {d['proto'].upper()} {d['port']}")
        where = {"all": "Reachable on every network the computer is on",
                 "interface": f"Reachable on {d['address']}",
                 "loopback": "This computer only"}[d["exposure"]]
        notes = []
        if d["program"] is None:
            notes.append("Belongs to another user, so it cannot be named without root.")
        if d.get("stale"):
            notes.append("Its program was removed, so this is old code still running.")
        self.set_subtitle(where + ("\n" + " ".join(notes) if notes else ""))
        self._icon.set_from_icon_name("emblem-ok-symbolic" if d["exposure"] == "loopback"
                                      else "dialog-warning-symbolic")
        self._stop.set_visible(bool(d.get("stale")))


class FirewallPage(BusyPage):
    """The firewall state and every program listening on the network.

    Read-only except 'Stop' on an old program whose files were deleted (re-checked
    in backend_security before anything is signalled). Names are only available for
    your own programs; others are shown as unknown, never guessed."""

    def __init__(self):
        super().__init__(title="Firewall", icon_name="security-medium-symbolic")
        self._header = header_card("firewall", "Firewall and ports", "Checking\u2026")
        self.add(self._header)
        fw = Adw.PreferencesGroup(title="Firewall")
        self._state_row = Adw.ActionRow(title="Status", use_markup=False)
        fw.add(self._state_row)
        rules = Adw.ActionRow(
            title="Rules and zone", use_markup=False,
            subtitle="Reading them needs administrator access, so this opens a terminal "
                     "where you run sudo yourself.")
        btn = Gtk.Button(label="Show in terminal", valign=Gtk.Align.CENTER)
        btn.connect("clicked", self._on_rules)
        rules.add_suffix(btn)
        fw.add(rules)
        self.add(fw)

        self._local = Adw.SwitchRow(title="Also show local-only listeners",
                                    subtitle="Programs that only talk to this computer")
        self._local.connect("notify::active", lambda *_: self._render())
        self._sync = RowSync(lambda _d: PortRow(self._on_stop), "Nothing is listening")
        group = Adw.PreferencesGroup(
            title="Listening programs",
            description="Programs waiting for connections. Anything not marked "
                        "'this computer only' can be reached from your network.")
        group.add(self._local)
        group.add(self._sync.listbox)
        self.add(group)
        self._result = None
        GLib.idle_add(self._run, None)

    def _run(self, widget):
        self.run_bg(widget, None, bs.collect, None, then=self._got)
        return False

    def _got(self, result):
        self._result = result
        self._render()

    def _render(self):
        if self._result is None:
            return
        facts = self._result["facts"]
        fw = facts["firewall"]
        stale_pids = {s["pid"] for s in facts["stale"]}
        ports = [dict(p, stale=p["pid"] in stale_pids) for p in facts["ports"]]
        shown = ports if self._local.get_active() else [p for p in ports if p["exposure"] != "loopback"]
        exposed = sum(p["exposure"] != "loopback" for p in ports)
        set_card_status(self._header,
                        ("Firewall on" if fw["running"] else "Firewall off")
                        + f"  \u00b7  {exposed} program{'s' if exposed != 1 else ''} listening on the network")
        self._state_row.set_subtitle(
            "Running" if fw["running"] else "Installed but not running" if fw["available"]
            else "Not installed")
        self._sync.sync(shown, key=lambda p: (p["proto"], p["port"], p["program"], p["exposure"]))

    def _on_rules(self, _btn):
        if not bs.open_firewall_terminal():
            toast(self, "No terminal found. Run: sudo firewall-cmd --list-all")

    def _on_stop(self, btn, d):
        dlg = Adw.AlertDialog(
            heading=f"Stop {d['program']}?",
            body=f"{d['program']} was removed from this computer but is still running "
                 f"(process {d['pid']}). Stopping it closes port {d['port']}. It will "
                 f"not come back unless something starts it again.")
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("stop", "Stop it")
        dlg.set_response_appearance("stop", Adw.ResponseAppearance.DESTRUCTIVE)
        dlg.set_close_response("cancel")

        def on_resp(_d, resp):
            if resp == "stop":
                self.run_bg(btn, "Stopping\u2026", lambda: bs.stop_stale(d["pid"]),
                            lambda okd: f"Stopped {d['program']}" if okd
                            else "Could not stop it (it may already have exited)",
                            then=lambda _r: self._run(None))

        dlg.connect("response", on_resp)
        dlg.present(self.get_root())


# ---------------------------------------------------------------- Defaults
class DefaultsPage(Adw.PreferencesPage):
    """Which program opens each kind of file or link. Saved by GIO into
    ~/.config/mimeapps.list, the file every desktop and xdg-open reads."""

    def __init__(self):
        super().__init__(title="Default apps", icon_name="emblem-default-symbolic")
        self.add(header_card("defaults", "Default apps",
                             "Which program opens each kind of file or link."))
        group = Adw.PreferencesGroup(title="Applications")
        for label, mimes in bdef.GROUPS:
            apps = bdef.apps_for(mimes[0])
            if not apps:
                continue
            row = Adw.ComboRow(title=label, use_markup=False)
            row.set_model(Gtk.StringList.new([a.get_display_name() for a in apps]))
            current = bdef.current_default(mimes[0])
            ids = [a.get_id() for a in apps]
            if current in ids:
                row.set_selected(ids.index(current))
            row.connect("notify::selected", self._on_changed, label, ids, mimes)
            group.add(row)
        self.add(group)

    def _on_changed(self, row, _p, label, ids, mimes):
        okd, out = bdef.set_default(ids[row.get_selected()], mimes)
        toast(self, f"{label}: {row.get_selected_item().get_string()}" if okd
              else f"Could not change {label}: {out}")


# ---------------------------------------------------------------- Startup
class ServiceRow(Adw.ActionRow):
    """One of the rice's own services: state, log button, Restart/Start, and a
    'start at login' switch. Created once and updated in place by RowSync."""

    def __init__(self, on_action, on_enable):
        super().__init__(use_markup=False)
        self.data: dict | None = None
        self.set_subtitle_lines(2)
        self._icon = Gtk.Image()
        self.add_prefix(self._icon)
        logs = Gtk.Button(icon_name="utilities-terminal-symbolic", valign=Gtk.Align.CENTER,
                          tooltip_text="Follow this service's log in a terminal")
        logs.add_css_class("flat")
        logs.connect("clicked", lambda _b: bst.open_logs_terminal(self.data["unit"]))
        self._main = Gtk.Button(valign=Gtk.Align.CENTER)
        self._main.connect("clicked", lambda btn: on_action(btn, self.data))
        self._switch = Gtk.Switch(valign=Gtk.Align.CENTER, tooltip_text="Start at login")
        self._switch_id = self._switch.connect(
            "notify::active", lambda sw, _p: on_enable(sw, self.data, sw.get_active()))
        for w in (logs, self._main, self._switch):
            self.add_suffix(w)

    @property
    def sort_key(self):
        return (not self.data["failed"], self.data["name"])

    def update(self, r: dict) -> None:
        self.data = r
        self.set_title(r["name"])
        state = ("Failed" if r["failed"] else "Running" if r["running"] else "Stopped")
        extra = f"  ·  restarted {r['restarts']}×" if r["restarts"] else ""
        self.set_subtitle(f"{state}{extra}\n{r['description']}")
        self._icon.set_from_icon_name("emblem-ok-symbolic" if r["running"]
                                      else "dialog-warning-symbolic")
        self._main.set_label("Restart" if r["running"] else "Start")
        self._switch.handler_block(self._switch_id)
        self._switch.set_active(r["enabled"])
        self._switch.handler_unblock(self._switch_id)


class StartupPage(BusyPage):
    """Idle/lock timers and the rice's startup services.

    Idle timers are saved to ~/.config/rice/idle.conf (atomic) and ONLY swayidle is
    restarted. Services shown are the rice's own (whitelist in backend_startup);
    stopping or disabling the password-prompt agent or the screen locker asks for
    confirmation first. The list refreshes every 5 s while this page is visible and
    never while another action is running."""

    def __init__(self):
        super().__init__(title="Startup", icon_name="system-run-symbolic")
        self._header = header_card("startup", "Startup", "Checking…")
        self.add(self._header)

        idle = bst.read_idle()
        group = Adw.PreferencesGroup(
            title="Idle and lock",
            description="0 means never. The screen still locks when the laptop goes to "
                        "sleep, whatever you choose here.")
        self._lock = Adw.SpinRow.new_with_range(0, 240, 1)
        self._lock.set_title("Lock the screen after (minutes)")
        self._lock.set_value(idle["lock"])
        self._off = Adw.SpinRow.new_with_range(0, 240, 1)
        self._off.set_title("Turn the screen off after (minutes)")
        self._off.set_value(idle["off"])
        self._idle_msg = Adw.ActionRow(use_markup=False)
        self._idle_msg.set_visible(False)
        for row in (self._lock, self._off):
            row.connect("notify::value", self._on_idle_changed)   # AFTER set_value
            group.add(row)
        group.add(self._idle_msg)
        self.add(group)
        self._idle_id = None

        self._sync = RowSync(lambda _r: ServiceRow(self._on_action, self._on_enable))
        services = Adw.PreferencesGroup(
            title="Services",
            description="The programs that start with your desktop. Use the switch to "
                        "choose whether one starts at login.")
        services.add(self._sync.listbox)
        self.add(services)

        self._timer = None
        self.connect("map", self._on_map)
        self.connect("unmap", self._on_unmap)

    # ---- refresh ----------------------------------------------------------
    def _on_map(self, _w):
        self._refresh()
        if self._timer is None:
            self._timer = GLib.timeout_add_seconds(5, self._tick)

    def _on_unmap(self, _w):
        if self._timer is not None:
            GLib.source_remove(self._timer)
            self._timer = None

    def _tick(self):
        if not self._bg_busy:
            self._refresh()
        return True

    def _refresh(self):
        self.run_bg(None, None, bst.unit_states, None, then=self._update)

    def _update(self, rows):
        self._sync.sync(rows, key=lambda r: r["unit"])
        running = sum(r["running"] for r in rows)
        failed = sum(r["failed"] for r in rows)
        set_card_status(self._header,
                        f"{running} of {len(rows)} services running"
                        + (f"  ·  {failed} failed" if failed else ""))

    # ---- service actions --------------------------------------------------
    def _on_action(self, btn, r):
        action = "restart" if r["running"] else "start"
        self.run_bg(btn, "…", lambda: bst.unit_action(r["unit"], action),
                    lambda okd, out: f"{r['name']}: {action}ed" if okd
                    else f"{r['name']}: {out}", then=lambda _r: self._refresh())

    def _on_enable(self, switch, r, want):
        action = "enable" if want else "disable"
        warning = bst.needs_confirmation(r["unit"], action)
        if warning:
            self._confirm(switch, r, action, warning)
        else:
            self._do_enable(switch, r, action)

    def _do_enable(self, switch, r, action):
        self.run_bg(switch, None, lambda: bst.unit_action(r["unit"], action),
                    lambda okd, out: None if okd else f"{r['name']}: {out}",
                    then=lambda _r: self._refresh())

    def _confirm(self, switch, r, action, warning):
        dlg = Adw.AlertDialog(heading=f"{action.capitalize()} {r['name']}?", body=warning)
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("go", f"{action.capitalize()} anyway")
        dlg.set_response_appearance("go", Adw.ResponseAppearance.DESTRUCTIVE)
        dlg.set_close_response("cancel")

        def on_resp(_d, resp):
            if resp == "go":
                self._do_enable(switch, r, action)
            else:
                self._refresh()          # snap the switch back to the real state

        dlg.connect("response", on_resp)
        dlg.present(self.get_root())

    # ---- idle timers ------------------------------------------------------
    def _on_idle_changed(self, *_a):
        lock, off = int(self._lock.get_value()), int(self._off.get_value())
        ok, msg = bst.validate_idle(lock, off)
        self._idle_msg.set_visible(not ok)
        if not ok:
            self._idle_msg.set_title(msg)
            self._idle_msg.add_css_class("error")
            return
        if self._idle_id is not None:
            GLib.source_remove(self._idle_id)
        self._idle_id = GLib.timeout_add(900, self._save_idle, lock, off)   # wait for typing to stop

    def _save_idle(self, lock, off):
        self._idle_id = None
        self.run_bg(None, None, lambda: bst.apply_idle(lock, off),
                    lambda okd, out: f"Idle timers saved: lock {lock or 'never'}, screen off "
                                     f"{off or 'never'}" if okd else f"Not saved: {out}",
                    then=lambda _r: self._refresh())
        return False


# ---------------------------------------------------------------- Fingerprint
class FingerRow(Adw.ActionRow):
    """One enrolled finger with a Delete button."""

    def __init__(self, on_delete):
        super().__init__(use_markup=False)
        self.data: str | None = None
        self.add_prefix(Gtk.Image.new_from_icon_name("emblem-ok-symbolic"))
        self._del = Gtk.Button(label="Delete", valign=Gtk.Align.CENTER)
        self._del.add_css_class("flat")
        self._del.connect("clicked", lambda btn: on_delete(btn, self.data))
        self.add_suffix(self._del)

    @property
    def sort_key(self):
        order = bfp.FINGERS
        return order.index(self.data) if self.data in order else 99

    def update(self, finger: str) -> None:
        self.data = finger
        self.set_title(bfp.finger_label(finger))
        self.set_subtitle("Enrolled")


class FingerprintPage(BusyPage):
    """Manage the fingers stored in the reader (fprintd).

    Opening the page only READS (no password prompt). Enrolling and deleting need
    administrator-style authorisation, so a password prompt appears when you press
    those buttons, and the page says so first. This does NOT change what the lock
    screen or sudo accept; it only manages which fingers the reader knows."""

    def __init__(self):
        super().__init__(title="Fingerprint", icon_name="fingerprint-symbolic")
        self._header = header_card("fingerprint", "Fingerprint", "Checking the reader…")
        self.add(self._header)
        self._stages = 5
        self._session = None
        self._enrolled: list[str] = []

        self._sync = RowSync(lambda _f: FingerRow(self._on_delete), "No fingerprints enrolled")
        self._list_group = Adw.PreferencesGroup(title="Enrolled fingers")
        self._list_group.add(self._sync.listbox)
        self.add(self._list_group)

        self._add_group = Adw.PreferencesGroup(
            title="Add a fingerprint",
            description="A password prompt will appear when you press Enroll. This only "
                        "stores a finger in the reader; it does not change what the lock "
                        "screen or sudo accept.")
        self._combo = Adw.ComboRow(title="Finger")
        self._add_group.add(self._combo)
        enroll = Adw.ActionRow(title="Start enrolling", use_markup=False)
        self._enroll_btn = Gtk.Button(label="Enroll…", valign=Gtk.Align.CENTER)
        self._enroll_btn.add_css_class("suggested-action")
        self._enroll_btn.connect("clicked", self._on_enroll)
        enroll.add_suffix(self._enroll_btn)
        self._add_group.add(enroll)
        self.add(self._add_group)

        self._panel = Adw.PreferencesGroup(title="Enrolling")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin_top=12,
                      margin_bottom=12, margin_start=12, margin_end=12)
        self._msg = Gtk.Label(label="", xalign=0, wrap=True)
        self._bar = Gtk.ProgressBar()
        self._cancel = Gtk.Button(label="Cancel", halign=Gtk.Align.END)
        self._cancel.connect("clicked", lambda _b: self._cancel_session())
        for w in (self._msg, self._bar, self._cancel):
            box.append(w)
        card = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        card.add_css_class("boxed-list")
        card.append(box)
        self._panel.add(card)
        self._panel.set_visible(False)
        self.add(self._panel)

        self.connect("unmap", lambda _w: self._cancel_session())   # always release the reader
        GLib.idle_add(self._load)

    # ---- read-only loading --------------------------------------------------
    def _load(self):
        def work():
            return bfp.device_info(), bfp.list_fingers()
        self.run_bg(None, None, work, None, then=lambda r: self._show(*r))
        return False

    def _show(self, info, fingers):
        self._enrolled = fingers
        if not info["available"]:
            set_card_status(self._header, "No fingerprint reader found")
            self._list_group.set_visible(False)
            self._add_group.set_visible(False)
            return
        self._stages = info["stages"] or 5
        n = len(fingers)
        set_card_status(self._header, f"{info['name']}  ·  "
                        + (f"{n} finger{'s' if n != 1 else ''} enrolled" if n else "no fingers enrolled"))
        self._sync.sync(fingers, key=lambda f: f)
        free = [f for f in bfp.FINGERS if f not in fingers]
        self._free = free
        self._combo.set_model(Gtk.StringList.new([bfp.finger_label(f) for f in free]))
        self._enroll_btn.set_sensitive(bool(free) and self._session is None)

    # ---- enrolling (prompts for a password) ------------------------------------
    def _on_enroll(self, _btn):
        if self._session is not None or not self._free:
            return
        finger = self._free[self._combo.get_selected()]
        try:
            device = bfp.GDBusDevice()
        except GLib.Error as exc:
            toast(self, f"Fingerprint reader unavailable: {exc.message}")
            return
        self._enroll_btn.set_sensitive(False)
        self._combo.set_sensitive(False)
        self._panel.set_visible(True)
        self._bar.set_fraction(0)
        self._msg.set_label("Waiting for permission… enter your password when asked.")
        self._session = bfp.EnrollSession(device, finger, self._stages, self._on_event)
        self._session.start()

    def _on_event(self, ev):
        kind = ev["kind"]
        self._bar.set_fraction(ev["stages_done"] / ev["stages_total"])
        if kind == "progress":
            self._msg.set_label(f"{ev['message']}  ({ev['stages_done']} of {ev['stages_total']})")
        elif kind == "retry":
            self._msg.set_label(ev["message"])
        else:                                    # done | failed | error: the session has ended
            self._session = None
            self._combo.set_sensitive(True)
            self._panel.set_visible(False)
            toast(self, ev["message"])
            self._load()

    def _cancel_session(self):
        if self._session is not None:
            self._session.cancel()
            self._session = None
            self._panel.set_visible(False)
            self._combo.set_sensitive(True)
            self._enroll_btn.set_sensitive(bool(getattr(self, "_free", [])))

    # ---- deleting (prompts for a password) --------------------------------------
    def _on_delete(self, btn, finger):
        dlg = Adw.AlertDialog(
            heading=f"Delete the {bfp.finger_label(finger).lower()}?",
            body="This removes the stored fingerprint from the reader. A password prompt "
                 "will appear.")
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("delete", "Delete")
        dlg.set_response_appearance("delete", Adw.ResponseAppearance.DESTRUCTIVE)
        dlg.set_close_response("cancel")

        def on_resp(_d, resp):
            if resp == "delete":
                self.run_bg(btn, "Deleting…", lambda: bfp.delete_finger(finger),
                            lambda okd, out: "Fingerprint deleted" if okd else f"Could not delete: {out}",
                            then=lambda _r: self._load())

        dlg.connect("response", on_resp)
        dlg.present(self.get_root())


# ---------------------------------------------------------------- Privacy
class ProfileRow(Adw.ComboRow):
    """One saved Wi-Fi network and how it presents its hardware address.

    A ComboRow created once and updated in place. Choosing a different mode calls
    on_change (which asks for confirmation); showing state never fires it."""

    def __init__(self, on_change, default_text):
        super().__init__(use_markup=False)
        self.data: dict | None = None
        self._default_text = default_text
        self._on_change = on_change
        self._busy = False
        self._handler = self.connect("notify::selected", self._on_selected)

    @property
    def sort_key(self):
        return (not self.data["active"], self.data["name"].lower())

    def update(self, prof: dict) -> None:
        self.data = prof
        self.set_title(prof["name"])
        notes = {"default": "",
                 "random": "A new random address on every connection",
                 "permanent": "Your real hardware address",
                 "custom": f"Custom setting: {prof['stored']}"}[prof["mode"]]
        if prof["active"]:
            notes += ("  ·  " if notes else "") + "Connected now; a change applies when you reconnect"
        self.set_subtitle(notes)
        labels = bpriv.mode_labels() + ([f"Custom: {prof['stored']}"] if prof["mode"] == "custom" else [])
        index = (len(bpriv.MODES) if prof["mode"] == "custom"
                 else [k for k, _l, _v in bpriv.MODES].index(prof["mode"]))
        self.handler_block(self._handler)
        self.set_model(Gtk.StringList.new(labels))
        self.set_selected(index)
        self.handler_unblock(self._handler)

    def _on_selected(self, *_a):
        idx = self.get_selected()
        if idx < len(bpriv.MODES) and self.data is not None:
            key = bpriv.MODES[idx][0]
            if key != self.data["mode"]:
                self._on_change(self, self.data, key)


class PrivacyPage(BusyPage):
    """Wi-Fi address privacy per saved network, plus VPN status.

    Reading is free of prompts. CHANGING a saved network needs an administrator
    password (NetworkManager's rule), so each change asks you to confirm first and
    says so. Nothing here reconnects you: a change applies the next time you join."""

    def __init__(self):
        super().__init__(title="Privacy", icon_name="security-low-symbolic")
        self._header = header_card("privacy", "Privacy", "Checking…")
        self.add(self._header)
        self._default_text = ""

        self._sync = RowSync(lambda _p: ProfileRow(self._confirm_change, self._default_text))
        self._group = Adw.PreferencesGroup(
            title="Wi-Fi hardware address",
            description="Networks can recognise your laptop by its hardware (MAC) address. "
                        "Choose how each saved network sees you. Changing one asks for your password.")
        self._group.add(self._sync.listbox)
        self.add(self._group)

        vpn = Adw.PreferencesGroup(title="VPN")
        self._vpn_row = Adw.ActionRow(title="Status", use_markup=False)
        vpn.add(self._vpn_row)
        proton = Adw.ActionRow(title="Proton VPN", use_markup=False,
                               subtitle="Open the Proton VPN app to connect")
        self._proton_btn = Gtk.Button(label="Open", valign=Gtk.Align.CENTER)
        self._proton_btn.connect("clicked", self._on_proton)
        proton.add_suffix(self._proton_btn)
        vpn.add(proton)
        self.add(vpn)

        notes = Adw.PreferencesGroup(title="Good to know")
        for title, sub in (
            ("Automatic is already private",
             "Fedora gives each network its own stable address, so two networks cannot "
             "link you together, and a network you revisit still recognises you."),
            ("Random every time can annoy",
             "Hotel, campus and cafe portals that remember devices by address will ask "
             "you to sign in again at every connection."),
            ("Your real address",
             "Only needed for a network that allow-lists your laptop's hardware address.")):
            row = Adw.ActionRow(title=title, subtitle=sub, use_markup=False)
            row.set_subtitle_lines(3)
            notes.add(row)
        self.add(notes)
        GLib.idle_add(self._load)

    def _load(self):
        self.run_bg(None, None, bpriv.collect, None, then=self._show)
        return False

    def _show(self, r):
        self._default_text = bpriv.explain_default(r["default"])
        self._group.set_description(
            "Networks can recognise your laptop by its hardware (MAC) address. Choose how each "
            f"saved network sees you. Automatic means {self._default_text}. Changing one asks "
            "for your password.")
        for row in self._sync.rows.values():
            row._default_text = self._default_text
        self._sync.sync(r["profiles"], key=lambda p: p["uuid"])
        n = len(r["profiles"])
        manual = sum(p["mode"] != "default" for p in r["profiles"])
        set_card_status(self._header,
                        f"{n} saved network{'s' if n != 1 else ''}"
                        + (f"  ·  {manual} with a custom address setting" if manual
                           else "  ·  all use the automatic address"))
        active = r["vpn"]["active"]
        saved = len(r["vpn"]["saved"])
        self._vpn_row.set_subtitle(
            ("Connected: " + ", ".join(active)) if active
            else "No VPN is connected" + (f" ({saved} saved)" if saved else ""))
        self._proton_btn.set_sensitive(r["proton"])
        if not r["proton"]:
            self._proton_btn.set_label("Not installed")

    def _on_proton(self, _btn):
        if not bpriv.open_proton():
            toast(self, "Could not start the Proton VPN app")

    def _confirm_change(self, row, prof, key):
        label = dict((k, l) for k, l, _v in bpriv.MODES)[key]
        dlg = Adw.AlertDialog(
            heading=f"Change the address for {prof['name']}?",
            body=f"New setting: {label}.\n\nYou will be asked for your password. The change "
                 f"applies the next time you connect to this network; nothing disconnects now.")
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("change", "Change")
        dlg.set_response_appearance("change", Adw.ResponseAppearance.SUGGESTED)
        dlg.set_close_response("cancel")

        def on_resp(_d, resp):
            if resp == "change":
                self.run_bg(row, None, lambda: bpriv.set_mode(prof["uuid"], key),
                            lambda okd, out: (f"{prof['name']}: address setting saved" if okd
                                              else f"Could not change it: {out}"),
                            then=lambda _r: self._load())
            else:
                self._load()                      # snap the picker back to the real value

        dlg.connect("response", on_resp)
        dlg.present(self.get_root())


# ---------------------------------------------------------------- Night light
class NightLightPage(BusyPage):
    """Warm the screen colour between a sunset and a sunrise time (wlsunset).

    Settings are saved to ~/.config/rice/nightlight.conf (atomic). Only the one
    night-light service is ever started, stopped or restarted. If wlsunset is not
    installed the page says so and shows the install command, and changes nothing."""

    def __init__(self):
        super().__init__(title="Night light", icon_name="weather-clear-night-symbolic")
        self._header = header_card("nightlight", "Night light", "Checking…")
        self.add(self._header)
        conf = bnl.read_conf()

        self._missing = Adw.PreferencesGroup(
            title="wlsunset is not installed",
            description="Night light uses the small wlsunset program. Install it once, "
                        "then come back to this page.")
        cmd = Adw.ActionRow(title=bnl.INSTALL_COMMAND, use_markup=False)
        cmd.add_css_class("monospace")
        copy = Gtk.Button(label="Copy", valign=Gtk.Align.CENTER)
        copy.connect("clicked", lambda _b: (self.get_clipboard().set(bnl.INSTALL_COMMAND),
                                            toast(self, "Command copied. Run it in a terminal")))
        cmd.add_suffix(copy)
        self._missing.add(cmd)
        self.add(self._missing)

        self._main = Adw.PreferencesGroup(title="Schedule")
        self._switch = Adw.SwitchRow(title="Night light",
                                     subtitle="Warm the screen between sunset and sunrise")
        self._switch_handler = self._switch.connect("notify::active", self._on_toggle)
        self._main.add(self._switch)
        self._temp = Adw.SpinRow.new_with_range(bnl.TEMP_MIN, bnl.TEMP_MAX, 100)
        self._temp.set_title("Night colour temperature")
        self._temp.set_value(conf["temp"])
        self._temp.connect("notify::value", self._on_temp_label)
        self._main.add(self._temp)
        self._sunset = Adw.EntryRow(title="Warm from (HH:MM)", text=conf["sunset"])
        self._sunrise = Adw.EntryRow(title="Back to normal at (HH:MM)", text=conf["sunrise"])
        for row in (self._sunset, self._sunrise):
            row.set_show_apply_button(True)
            row.connect("apply", self._on_apply)
            self._main.add(row)
        apply_row = Adw.ActionRow(title="Save these settings", use_markup=False,
                                  subtitle="Lower temperature = warmer. 6500 K is normal daylight.")
        self._apply_btn = Gtk.Button(label="Save", valign=Gtk.Align.CENTER)
        self._apply_btn.add_css_class("suggested-action")
        self._apply_btn.connect("clicked", self._on_apply)
        apply_row.add_suffix(self._apply_btn)
        self._main.add(apply_row)
        self.add(self._main)
        self._on_temp_label()
        GLib.idle_add(self._load)

    def _on_temp_label(self, *_a):
        t = int(self._temp.get_value())
        self._temp.set_subtitle(f"{t} K, {bnl.describe_temp(t)}")

    def _load(self):
        self.run_bg(None, None, bnl.status, None, then=self._show)
        return False

    def _show(self, st):
        usable = st["installed"] and st["unit"]
        self._missing.set_visible(not st["installed"])
        self._main.set_sensitive(bool(usable))
        self._switch.handler_block(self._switch_handler)
        self._switch.set_active(st["active"] or st["enabled"])
        self._switch.handler_unblock(self._switch_handler)
        if not st["installed"]:
            set_card_status(self._header, "Not installed yet")
        elif not st["unit"]:
            set_card_status(self._header, "The night light service file is not installed")
        else:
            set_card_status(self._header, "On" if st["active"] else "Off")

    def _on_toggle(self, row, *_a):
        on = row.get_active()
        self.run_bg(None, None, lambda: bnl.set_enabled(on),
                    lambda okd, out: ("Night light on" if on else "Night light off") if okd
                    else f"Could not change it: {out}",
                    then=lambda _r: self._load())

    def _on_apply(self, *_a):
        temp, ss, sr = (int(self._temp.get_value()), self._sunset.get_text().strip(),
                        self._sunrise.get_text().strip())
        ok, msg = bnl.validate(temp, ss, sr)
        if not ok:
            toast(self, msg)
            return
        self.run_bg(self._apply_btn, "Saving…", lambda: bnl.apply(temp, ss, sr),
                    lambda okd, out: "Night light settings saved" if okd else out,
                    then=lambda _r: self._load())


# ---------------------------------------------------------------- Backups
class BackupsPage(BusyPage):
    """What protects your files today: snapshots (same disk) versus backups (another device).

    Read-only: it looks at mounts, free space, installed tools, schedules and attached
    drives, and shows copyable commands for the next step. It never runs sudo, never
    creates or deletes a snapshot, and cannot prove a backup succeeded (it says so)."""

    def __init__(self):
        super().__init__(title="Backups", icon_name="drive-harddisk-symbolic")
        self._header = header_card("backup", "Backups", "Checking…")
        self.add(self._header)
        self._status = Adw.PreferencesGroup(title="Your files today")
        self._rows: dict[str, Adw.ActionRow] = {}
        for key, title in (("snap", "Snapshots on this disk"), ("backup", "Backup to another device"),
                           ("sched", "Schedule"), ("drive", "External drive"), ("space", "Disk space")):
            row = Adw.ActionRow(title=title, use_markup=False)
            row.set_subtitle_lines(3)
            self._status.add(row)
            self._rows[key] = row
        self.add(self._status)

        self._steps = Adw.PreferencesGroup(
            title="Next steps",
            description="Run these yourself in a terminal; Settings never installs or changes anything here.")
        self._step_rows: list[Adw.ActionRow] = []
        self.add(self._steps)

        notes = Adw.PreferencesGroup(title="Snapshots are not backups")
        for title, sub in (
            ("Snapshot", "An instant copy kept on the same disk. Good for undoing a mistake or a "
                         "bad update. Lost if the disk dies, the laptop is lost or stolen, or "
                         "ransomware reaches the disk."),
            ("Backup", "A copy on a different device (external drive, another computer, cloud). "
                       "Only this answers “my laptop is gone”."),
            ("Your disk is encrypted", "A backup of encrypted data should be encrypted too. "
                                       "Tools like restic do this for you; keep the passphrase "
                                       "somewhere other than this laptop."),
            ("Test it", "Once in a while, restore one file from the backup. An untested "
                        "backup is a hope, not a backup.")):
            row = Adw.ActionRow(title=title, subtitle=sub, use_markup=False)
            row.set_subtitle_lines(4)
            notes.add(row)
        self.add(notes)
        GLib.idle_add(self._load)

    def _load(self):
        self.run_bg(None, None, bbk.collect, None, then=self._show)
        return False

    def _show(self, f):
        v = f["verdict"]
        set_card_status(self._header, v["headline"])
        tools, drives = f["tools"], f["drives"]
        dirs = f["snapshot_dirs"]
        self._rows["snap"].set_subtitle(
            ("Found " + ", ".join(d["path"] for d in dirs)) if dirs else
            "None found" + (f"  ·  {', '.join(tools['snapshot'])} installed" if tools["snapshot"] else ""))
        self._rows["backup"].set_subtitle(
            ", ".join(tools["backup"]) + " installed" if tools["backup"] else "No backup program installed")
        self._rows["sched"].set_subtitle(
            ", ".join(f["timers"]) if f["timers"] else "Nothing is scheduled to run")
        self._rows["drive"].set_subtitle(
            "; ".join(f"{d['label'] or d['name']} ({d['size']}, {d['fstype']})"
                      + (" mounted" if d["mounted"] else " not mounted") for d in drives)
            if drives else "No external drive connected")
        sp = f["space"]
        fs = f["mounts"].get("/", {})
        self._rows["space"].set_subtitle(
            f"{bbk.human_bytes(sp['used'])} used of {bbk.human_bytes(sp['total'])} ({sp['used_pct']}%)"
            + (f"  ·  {fs['fstype']} on an encrypted disk" if fs else ""))
        for row in self._step_rows:
            self._steps.remove(row)
        self._step_rows = []
        self._steps.set_visible(bool(f["advice"]))
        for step in f["advice"]:
            row = Adw.ActionRow(title=step["title"], subtitle=step["why"], use_markup=False)
            row.set_subtitle_lines(3)
            cmd = Gtk.Button(label="Copy command", valign=Gtk.Align.CENTER)
            cmd.connect("clicked", lambda _b, c=step["command"]: (
                self.get_clipboard().set(c), toast(self, f"Copied: {c}")))
            row.add_suffix(cmd)
            self._steps.add(row)
            self._step_rows.append(row)


# ---------------------------------------------------------------- Appearance
class AppearancePage(Adw.PreferencesPage):
    """Live dials for the window's glass look.

    Moving a slider re-applies the stylesheet immediately (rate-limited so a drag
    stays smooth) and saves ~/.config/rice/appearance.json shortly after you stop
    (atomic write: the file is never half-written).
    """

    _DIALS = (
        ("opacity", "Window opacity",
         "How solid the main area is. Lower lets more wallpaper show through."),
        ("sidebar_opacity", "Sidebar glass",
         "Lower makes the sidebar more see-through."),
        ("tint", "Palette tint",
         "How much of your wallpaper colours is mixed into the grey surface."),
    )

    def __init__(self):
        super().__init__(title="Appearance", icon_name="applications-graphics-symbolic")
        self._values = theme.load_appearance()
        self._scales: dict[str, Gtk.Scale] = {}
        self._labels: dict[str, Gtk.Label] = {}
        self._apply_id = self._save_id = None

        self.add(header_card("appearance", "Appearance",
                             "How this window looks: glass, opacity and tint."))

        group = Adw.PreferencesGroup(title="Window")
        for key, title, sub in self._DIALS:
            lo, hi = theme._LIMITS[key]
            scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, lo, hi, 0.01)
            scale.set_value(self._values[key])
            scale.set_draw_value(False)
            scale.set_size_request(190, -1)
            scale.set_valign(Gtk.Align.CENTER)
            label = Gtk.Label(label=self._fmt(self._values[key]), width_chars=4, xalign=1)
            label.add_css_class("dim-label")
            scale.connect("value-changed", self._on_changed, key)
            row = Adw.ActionRow(title=title, subtitle=sub)
            row.add_suffix(label)
            row.add_suffix(scale)
            group.add(row)
            self._scales[key], self._labels[key] = scale, label
        reset = Adw.ActionRow(title="Reset to defaults")
        btn = Gtk.Button(label="Reset", valign=Gtk.Align.CENTER)
        btn.connect("clicked", self._on_reset)
        reset.add_suffix(btn)
        group.add(reset)
        self.add(group)

        colours = Adw.PreferencesGroup(
            title="Colours",
            description="Accent and tile colours follow your wallpaper. Change the "
                        "wallpaper, then press Regenerate on the Wallpaper page.")
        swatches = Gtk.Box(spacing=8, valign=Gtk.Align.CENTER)
        for key in theme.SWATCHES:
            dot = Gtk.Box()
            dot.add_css_class("swatch")
            dot.add_css_class(f"swatch-{key}")
            dot.set_tooltip_text(key)
            swatches.append(dot)
        row = Adw.ActionRow(title="Palette")
        row.add_suffix(swatches)
        colours.add(row)
        self.add(colours)

    @staticmethod
    def _fmt(value: float) -> str:
        return f"{round(value * 100)}%"

    def _on_changed(self, scale, key):
        value = scale.get_value()
        self._values[key] = value
        self._labels[key].set_label(self._fmt(value))
        if self._apply_id is None:           # at most one restyle per 60 ms while dragging
            self._apply_id = GLib.timeout_add(60, self._apply_now)
        if self._save_id is not None:
            GLib.source_remove(self._save_id)
        self._save_id = GLib.timeout_add(500, self._save_now)

    def _apply_now(self):
        self._apply_id = None
        reload_style(self._values)
        return False

    def _save_now(self):
        self._save_id = None
        try:
            theme.save_appearance(self._values)
        except OSError as exc:
            toast(self, f"Could not save appearance: {exc}")
        return False

    def _on_reset(self, _btn):
        for key, value in theme.APPEARANCE_DEFAULTS.items():
            self._scales[key].set_value(value)   # fires value-changed: applies + saves


# ---------------------------------------------------------------- window
# Pages in sidebar order. The one place a page is registered — the sidebar
# list and the ViewStack are both built from this tuple.
#
# (page class, sidebar entry). Entry = title, icon/tile name (icons/<name>.svg and
# the .tile-<name> colour), group number (a gap separates groups, like macOS),
# and extra search keywords.
PAGE_META = (
    (NetworkPage, Entry("Network", "wifi", 0, "wi-fi wifi wireless ssid internet")),
    (BluetoothPage, Entry("Bluetooth", "bluetooth", 0, "pair devices headphones")),
    (WallpaperPage, Entry("Wallpaper", "wallpaper", 1, "background picture image theme")),
    (AppearancePage, Entry("Appearance", "appearance", 1, "opacity transparency glass tint colour theme dark")),
    (DisplayPage, Entry("Display", "display", 1, "monitor resolution scale refresh rotation")),
    (NightLightPage, Entry("Night light", "nightlight", 1, "blue light warm evening wlsunset sunset eyes")),
    (AudioPage, Entry("Sound", "sound", 1, "audio volume speakers microphone output input")),
    (KeyboardPage, Entry("Keyboard", "keyboard", 2, "shortcuts keybindings keys caps lock compose layout")),
    (InputPage, Entry("Input", "input", 2, "touchpad mouse tap scroll trackpoint")),
    (PowerPage, Entry("Power", "power", 2, "battery profile lid suspend")),
    (DefaultsPage, Entry("Default apps", "defaults", 2, "browser pdf editor files open with mime")),
    (SecurityPage, Entry("Security", "security", 3, "protection checklist encryption secure boot selinux")),
    (PrivacyPage, Entry("Privacy", "privacy", 3, "wifi mac address random vpn proton tracking hardware")),
    (FingerprintPage, Entry("Fingerprint", "fingerprint", 3, "finger reader biometric enroll unlock")),
    (FirewallPage, Entry("Firewall", "firewall", 3, "ports listening network exposed services open")),
    (UpdatesPage, Entry("Updates", "updates", 4, "software packages upgrade security patches dnf flatpak")),
    (BackupsPage, Entry("Backups", "backup", 4, "snapshot backup restore btrfs snapper restic external drive")),
    (StartupPage, Entry("Startup", "startup", 4, "services login autostart idle lock screen timeout sleep")),
    (HealthPage, Entry("Health", "health", 4, "problems errors failed services duplicate processes logs")),
    (SystemPage, Entry("System", "system", 4, "about info hardware kernel memory")),
)
PAGES = tuple(m[0] for m in PAGE_META)


class Window(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Settings",
                         default_width=940, default_height=720)
        self.toaster = Adw.ToastOverlay()

        view = Adw.ViewStack()
        view.set_vexpand(True)

        split = Adw.OverlaySplitView(min_sidebar_width=230,
                                     max_sidebar_width=270)

        title = Adw.WindowTitle(title="Settings")
        toggle = Gtk.ToggleButton(icon_name="sidebar-show-symbolic", active=True,
                                  tooltip_text="Toggle sidebar")
        toggle.bind_property("active", split, "show-sidebar",
                             GObject.BindingFlags.BIDIRECTIONAL
                             | GObject.BindingFlags.SYNC_CREATE)
        content_header = Adw.HeaderBar(show_start_title_buttons=False,
                                       title_widget=title)
        content_header.pack_start(toggle)
        content_view = Adw.ToolbarView()
        content_view.add_top_bar(content_header)
        content_view.set_content(view)
        split.set_content(content_view)

        # Pages are built on first visit, not at startup: building all nine
        # up front ran every backend query (nmcli, bluetoothctl, wpctl,
        # fwupdmgr, full-size image decoding) before the window could appear.
        pages: list = [None] * len(PAGE_META)

        def on_select(index: int) -> None:
            cls, entry = PAGE_META[index]
            if pages[index] is None:
                pages[index] = cls()
                view.add_titled(pages[index], entry.title, entry.title)
            view.set_visible_child(pages[index])
            title.set_title(entry.title)
            if split.get_collapsed():
                split.set_show_sidebar(False)

        sidebar = Sidebar([entry for _cls, entry in PAGE_META], on_select)
        self._sidebar = sidebar
        sidebar_header = Adw.HeaderBar(show_end_title_buttons=False,
                                       title_widget=Gtk.Label(label=""))
        sidebar_view = Adw.ToolbarView()
        sidebar_view.add_top_bar(sidebar_header)
        sidebar_view.set_content(sidebar)
        split.set_sidebar(sidebar_view)
        # RICE_SETTINGS_PAGE=<sidebar title> opens that page first (deep link,
        # e.g. from a Wi-Fi popup; also how screenshots of every page are taken).
        wanted = os.environ.get("RICE_SETTINGS_PAGE", "").strip().lower()
        start = next((i for i, (_c, e) in enumerate(PAGE_META)
                      if e.title.lower() == wanted), 0)
        sidebar.select(start)

        bp = Adw.Breakpoint.new(
            Adw.BreakpointCondition.parse("max-width: 720px"))
        bp.add_setter(split, "collapsed", True)
        self.add_breakpoint(bp)

        self.toaster.set_child(split)
        self.set_content(self.toaster)
        profiling.watch_window(self)  # no-op unless RICE_SETTINGS_PROFILE=1

    def go_to(self, title: str) -> None:
        """Switch to the page with this sidebar title (used by 'Open' links)."""
        for i, (_cls, entry) in enumerate(PAGE_META):
            if entry.title == title:
                self._sidebar.select(i)
                return


_STYLE: dict = {"provider": None}


def reload_style(appearance: dict | None = None) -> None:
    """(Re)build the stylesheet from the live palette and the appearance dials and
    apply it to every window at once. Used at startup and by the Appearance page,
    so moving a slider changes the window immediately."""
    css = theme.build_css(theme.load_palette(),
                          theme.load_appearance() if appearance is None else appearance)
    if _STYLE["provider"] is None:
        provider = Gtk.CssProvider()
        provider.connect("parsing-error",
                         lambda _p, sec, err: print(f"style.css: {sec.to_string()}: {err}"))
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        _STYLE["provider"] = provider
    _STYLE["provider"].load_from_string(css)


def install_style() -> None:
    """Load the translucent macOS-dark stylesheet and force the dark scheme.

    FORCE_DARK also silences libadwaita's complaint about the old
    gtk-application-prefer-dark-theme setting. Sway does not provide the
    colour-scheme portal setting, so we choose it ourselves.
    """
    reload_style()
    Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_DARK)


class App(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID)

    def do_startup(self):
        Adw.Application.do_startup(self)
        install_style()

    def do_activate(self):
        (self.props.active_window or Window(self)).present()


def main() -> int:
    return App().run(None)
