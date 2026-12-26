#!/usr/bin/env python3
"""Tests for the manual theme switcher: themes/*.env and scripts/theme-switch.sh.

Everything runs in a throwaway RICE_DIR / XDG_CONFIG_HOME with --no-reload, so
no running app, gsettings value or real ~/.config file is ever touched.
Run: python3 -I settings/test_themes.py
"""
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
THEMES = sorted((REPO / "themes").glob("*.env"))
KEY = re.compile(r"^([A-Z][A-Z0-9_]*)=", re.M)


def keys(path: Path) -> set:
    return set(KEY.findall(path.read_text()))


class TestPalettes(unittest.TestCase):
    def test_there_are_themes_and_ashfall_ships(self):
        self.assertTrue(THEMES)
        self.assertIn("ashfall", [p.stem for p in THEMES])

    def test_ashfall_matches_the_live_palette(self):
        # themes/ashfall.env is the shipped default; theme/colors.env must not
        # drift from it or "switch back to Ashfall" would change colors.
        self.assertEqual((REPO / "themes/ashfall.env").read_text(),
                         (REPO / "theme/colors.env").read_text())

    def test_every_palette_has_the_full_key_set(self):
        want = keys(REPO / "themes/ashfall.env")
        for p in THEMES:
            with self.subTest(theme=p.stem):
                self.assertEqual(want - keys(p), set(), "missing keys")
                self.assertEqual(keys(p) - want, set(), "unknown keys")

    def test_every_palette_clears_the_contrast_gate(self):
        for p in THEMES:
            with self.subTest(theme=p.stem), tempfile.TemporaryDirectory() as d:
                r = subprocess.run(
                    ["python3", "-I", str(REPO / "scripts/theme-gen.py"),
                     "--palette", str(p), "--out", d],
                    capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


class SwitcherBase(unittest.TestCase):
    """A throwaway RICE_DIR + config dir, and run_sw() to call the script."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.rice = self.tmp / "rice"
        self.cfg = self.tmp / "cfg"
        for d in ("scripts", "themes", "theme"):
            shutil.copytree(REPO / d, self.rice / d)
        # copied files are all "just modified": make every logo old, so what is in the repo (a logo
        # added today by the image browser, say) cannot change the menu order. Tests that want a
        # new logo touch it themselves.
        for p in (self.rice / "themes/logos").rglob("*.*"):
            os.utime(p, (1_600_000_000, 1_600_000_000))
        for d in ("waybar", "swaync", "swaylock", "rofi", "qt6ct", "kitty"):
            (self.cfg / d).mkdir(parents=True)
        (self.cfg / "kitty/current-theme.conf").write_text("## my original theme\n")
        (self.cfg / "fastfetch/images").mkdir(parents=True)
        self.ff = self.cfg / "fastfetch/config.jsonc"
        self.ff.write_text('{"logo": {\n  "source": "~/.config/fastfetch/images/img4.png",\n  "type": "kitty-direct"\n}}\n')
        self.env = dict(os.environ, RICE_DIR=str(self.rice),
                        XDG_CONFIG_HOME=str(self.cfg), PATH=os.environ["PATH"],
                        RICE_CACHE_DIR=str(self.tmp / "cache"), RICE_WALLPAPER_DIR=str(self.tmp / "walls"),   # menu thumbnails: never the real ~/.cache
                        # rejected-theme cases call notify-send; a dead bus keeps
                        # the test run from popping real notifications on your desktop
                        DBUS_SESSION_BUS_ADDRESS="unix:path=/nonexistent",
                        # the deliberate bad inputs below must not land in the real user journal
                        RICE_NO_JOURNAL="1")

    def run_sw(self, *args):
        return subprocess.run([str(self.rice / "scripts/theme-switch.sh"), *args],
                              env=self.env, capture_output=True, text=True)

    def colors(self) -> str:
        return (self.rice / "theme/colors.env").read_text()


class TestSwitcher(SwitcherBase):
    def test_fresh_default_is_ashfall(self):
        self.assertEqual(self.run_sw("--current").stdout.strip(), "ashfall")

    def test_list_marks_the_current_theme(self):
        rows = [l.split("\t") for l in self.run_sw("--list").stdout.splitlines()]
        self.assertEqual([r[0] for r in rows], [p.stem for p in THEMES])
        self.assertEqual([r[0] for r in rows if r[2] == "*"], ["ashfall"])

    def test_apply_changes_palette_remembers_and_distributes(self):
        r = self.run_sw("--no-reload", "monochrome")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('NAME="Monochrome"', self.colors())
        self.assertEqual(self.run_sw("--current").stdout.strip(), "monochrome")
        self.assertEqual((self.rice / "active-theme").read_text().strip(), "monochrome")
        self.assertIn("#0a0a0a", (self.rice / "theme/colors.css").read_text())
        self.assertEqual((self.cfg / "waybar/theme.css").read_text(),
                         (self.rice / "theme/colors.css").read_text())

    def test_kitty_current_theme_is_updated_and_original_kept_once(self):
        ct = self.cfg / "kitty/current-theme.conf"
        self.run_sw("--no-reload", "tokyo-night")
        self.assertIn("background #1a1b26", ct.read_text())
        self.run_sw("--no-reload", "nord")
        self.assertIn("background #2e3440", ct.read_text())
        # the user's own file was saved on the first switch and never re-saved
        self.assertEqual((self.cfg / "kitty/current-theme.conf.pre-switcher").read_text(),
                         "## my original theme\n")

    def test_every_theme_has_a_logo_credit(self):
        credits = (REPO / "themes/logos/CREDITS.md").read_text()
        for p in THEMES:
            with self.subTest(theme=p.stem):
                logo = next((f for f in (REPO / "themes/logos").glob(f"{p.stem}.*") if f.suffix in (".png", ".jpg")), None)
                self.assertIsNotNone(logo, "no logo file")
                self.assertIn(f"`{logo.name}`", credits)

    @unittest.skipUnless(shutil.which("magick") or shutil.which("convert"), "ImageMagick needed")
    def test_logo_follows_the_theme_as_png_and_config_is_backed_up_once(self):
        # fastfetch's kitty-direct declares the file as PNG, so a raw jpg shows
        # blank: the switcher must hand it a real PNG.
        self.run_sw("--no-reload", "nord")
        logo = self.cfg / "fastfetch/images/theme-logo.png"
        self.assertTrue(logo.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertIn(str(logo), self.ff.read_text())
        self.assertNotIn("theme-logo.jpg", self.ff.read_text())
        first = logo.read_bytes()
        self.run_sw("--no-reload", "gruvbox")
        self.assertNotEqual(logo.read_bytes(), first)
        self.assertIn("img4.png", (self.cfg / "fastfetch/config.jsonc.pre-switcher").read_text())
        self.assertFalse(list((self.cfg / "fastfetch/images").glob("*.tmp.*")))

    def test_logos_lists_theme_defaults_and_extras(self):
        ids = [l.split("\t")[0] for l in self.run_sw("--logos").stdout.splitlines()]
        extras = sorted([*(REPO / "themes/logos/more").glob("*.png"), *(REPO / "themes/logos/more").glob("*.jpg")])
        self.assertGreaterEqual(len(extras), 10)
        self.assertEqual(sorted(i for i in ids if i.startswith("more/")),
                         sorted(f"more/{p.stem}" for p in extras))
        for p in THEMES:
            self.assertIn(p.stem, ids)

    @unittest.skipUnless(shutil.which("magick") or shutil.which("convert"), "ImageMagick needed")
    def test_logo_picker_sets_an_extra_and_theme_switch_restores_default(self):
        logo = self.cfg / "fastfetch/images/theme-logo.png"
        extra = sorted((REPO / "themes/logos/more").glob("*.png"))[0]
        self.assertEqual(self.run_sw("--logo", f"more/{extra.stem}").returncode, 0)
        picked = logo.read_bytes()
        self.assertTrue(picked.startswith(b"\x89PNG"))
        self.run_sw("--no-reload", "nord")
        self.assertNotEqual(logo.read_bytes(), picked)

    def test_logo_picker_refuses_bad_ids(self):
        for bad in ("../scripts/theme-gen", "more/../../x", "/etc/passwd", "nope", "more/nope", "a/b"):
            with self.subTest(id=bad):
                self.assertNotEqual(self.run_sw("--logo", bad).returncode, 0)
        self.assertFalse((self.cfg / "fastfetch/images/theme-logo.png").exists())

    @unittest.skipUnless(shutil.which("magick"), "ImageMagick 7 needed")
    def test_cutout_transparency_survives_into_the_terminal_logo(self):
        self.run_sw("--no-reload", "nord")
        out = self.cfg / "fastfetch/images/theme-logo.png"
        has_alpha = subprocess.run(["magick", "identify", "-format", "%[opaque]", str(out)],
                                   capture_output=True, text=True).stdout
        self.assertEqual(has_alpha, "False", "cut-out logo came out fully opaque")

    @unittest.skipUnless(shutil.which("magick") or shutil.which("convert"), "ImageMagick needed")
    def test_a_plain_jpg_you_add_yourself_still_works(self):
        extra = self.rice / "themes/logos/more/mine-1.jpg"
        subprocess.run([shutil.which("magick") or "convert", "-size", "20x30", "xc:#336699", str(extra)], check=True)
        ids = [l.split("\t")[0] for l in self.run_sw("--logos").stdout.splitlines()]
        self.assertIn("more/mine-1", ids)
        self.assertEqual(self.run_sw("--logo", "more/mine-1").returncode, 0)
        self.assertTrue((self.cfg / "fastfetch/images/theme-logo.png").read_bytes().startswith(b"\x89PNG"))

    def test_stale_swaylock_conf_is_not_copied_when_the_generator_no_longer_makes_one(self):
        gen = self.rice / "scripts/theme-gen.py"
        gen.write_text("\n".join(l for l in gen.read_text().splitlines()
                                 if '"swaylock.conf": gen_swaylock' not in l) + "\n")
        (self.rice / "theme").mkdir(exist_ok=True)
        (self.rice / "theme/swaylock.conf").write_text("# stale, from an earlier deploy\n")
        mine = self.cfg / "swaylock/config"
        mine.write_text("# my own lock screen config\n")
        self.assertEqual(self.run_sw("--no-reload", "nord").returncode, 0)
        self.assertEqual(mine.read_text(), "# my own lock screen config\n")

    @unittest.skipUnless('"swaylock.conf": gen_swaylock' in (REPO / "scripts/theme-gen.py").read_text(),
                         "this theme-gen.py no longer generates swaylock.conf")
    def test_swaylock_conf_is_still_distributed_when_the_generator_makes_one(self):
        mine = self.cfg / "swaylock/config"
        mine.write_text("# old\n")
        self.run_sw("--no-reload", "nord")
        self.assertIn("GENERATED", mine.read_text())

    def test_logo_menu_label_uses_the_full_name_you_searched(self):
        more = self.rice / "themes/logos/more"
        shutil.copy(next(more.glob("*.png")), more / "zero-two-123.png")
        label = dict(l.split("\t") for l in self.run_sw("--logos").stdout.splitlines())
        self.assertEqual(label["more/zero-two-123"], "zero two · 123")
        self.assertEqual(label["more/aizen-4713931"], "Bleach · Aizen · 4713931")

    def test_original_theme_restores_your_kitty_file_and_logo_exactly(self):
        original = (REPO / "themes/kitty/original.conf").read_text()
        kitty = self.cfg / "kitty/current-theme.conf"
        self.run_sw("--no-reload", "nord")
        self.assertNotEqual(kitty.read_text(), original, "nord should get a generated kitty theme")
        self.assertEqual(self.run_sw("--no-reload", "original").returncode, 0)
        self.assertEqual(kitty.read_text(), original)          # verbatim, not regenerated
        self.assertEqual(self.run_sw("--current").stdout.strip(), "original")
        if shutil.which("magick"):
            dims = lambda p: subprocess.run(["magick", "identify", "-format", "%wx%h", str(p)],
                                            capture_output=True, text=True).stdout
            self.assertEqual(dims(self.cfg / "fastfetch/images/theme-logo.png"),
                             dims(REPO / "themes/logos/original.png"))

    def test_original_is_listed_with_its_name(self):
        rows = [l.split("\t") for l in self.run_sw("--list").stdout.splitlines()]
        self.assertIn(["original", "Original", " "], rows)

    def test_theme_without_a_logo_leaves_fastfetch_alone(self):
        (self.rice / "themes/logos/nord.png").unlink()
        before = self.ff.read_text()
        self.run_sw("--no-reload", "nord")
        self.assertEqual(self.ff.read_text(), before)
        self.assertFalse((self.cfg / "fastfetch/images/theme-logo.png").exists())

    def test_switch_and_back_restores_ashfall_exactly(self):
        before = self.colors()
        self.run_sw("--no-reload", "nord")
        self.run_sw("--no-reload", "ashfall")
        self.assertEqual(self.colors(), before)

    def test_low_contrast_palette_is_rejected_and_nothing_changes(self):
        bad = (REPO / "themes/ashfall.env").read_text()
        bad = re.sub(r"^FG=.*$", "FG=1a1a1a", bad, flags=re.M)
        (self.rice / "themes/lowcontrast.env").write_text(bad)
        before = self.colors()
        r = self.run_sw("--no-reload", "lowcontrast")
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(self.colors(), before)
        self.assertEqual(self.run_sw("--current").stdout.strip(), "ashfall")

    def test_incomplete_palette_is_rejected_and_nothing_changes(self):
        (self.rice / "themes/partial.env").write_text('NAME="Partial"\n')
        before = self.colors()
        self.assertNotEqual(self.run_sw("--no-reload", "partial").returncode, 0)
        self.assertEqual(self.colors(), before)

    def commented_palette(self, **overrides):
        text = (self.rice / "themes/ashfall.env").read_text()
        out = []
        for line in text.splitlines():
            key = line.split("=", 1)[0]
            out.append(f"{key}={overrides[key]}" if key in overrides else line)
        return "\n".join(out) + "\n"

    def test_trailing_comments_in_a_palette_never_reach_the_generated_files(self):
        # "ACCENT=8fa0b3  # note" used to pass the contrast gate (it reads six characters) and then be
        # written verbatim, comment and all, into the css / json / sway files
        (self.rice / "themes/commented.env").write_text(
            self.commented_palette(NAME='"Commented"  # my theme', ACCENT="8fa0b3   # accent"))
        r = self.run_sw("--no-reload", "commented")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        css = (self.rice / "theme/colors.css").read_text()
        self.assertIn("@define-color accent #8fa0b3;", css)
        for f in (self.rice / "theme").glob("*"):
            if f.is_file() and f.name != "colors.env":
                self.assertNotIn("# accent", f.read_text(), f.name)
                self.assertNotIn("# my theme", f.read_text(), f.name)
        self.assertIn("Commented", r.stdout)
        self.assertNotIn("my theme", r.stdout)

    def test_a_colour_that_is_not_six_hex_digits_is_rejected_and_nothing_changes(self):
        before = self.colors()
        for bad in ("#8fa0b3", "8fa0b", "8fa0b3ff", "red"):
            with self.subTest(bad=bad):
                (self.rice / "themes/badhex.env").write_text(self.commented_palette(ACCENT=bad))
                self.assertNotEqual(self.run_sw("--no-reload", "badhex").returncode, 0)
                self.assertEqual(self.colors(), before)

    def test_unknown_and_path_like_names_are_refused(self):
        before = self.colors()
        for name in ("nope", "../scripts/theme-gen", "a/b", ".."):
            with self.subTest(name=name):
                self.assertNotEqual(self.run_sw("--no-reload", name).returncode, 0)
        self.assertEqual(self.colors(), before)


FAKE_ROFI = """#!/usr/bin/env bash
# Stands in for rofi -dmenu: records its args and the menu rows, then "picks"
# FAKE_ROFI_PICK (a row index). FAKE_ROFI_PICK unset = the user pressed Esc.
printf '%s\\n' "$@" > "$FAKE_ROFI_LOG.args"
cat > "$FAKE_ROFI_LOG.rows"
[ -n "${FAKE_ROFI_PICK:-}" ] || exit 1
echo "$FAKE_ROFI_PICK"
"""


class MenuBase(SwitcherBase):
    """Helpers for driving the rofi menus with a fake rofi (no tests of its own)."""

    def setUp(self):
        super().setUp()
        bindir = self.tmp / "bin"
        bindir.mkdir()
        (bindir / "rofi").write_text(FAKE_ROFI)
        (bindir / "rofi").chmod(0o755)
        self.log = self.tmp / "rofi"
        self.env.update(PATH=f"{bindir}:{os.environ['PATH']}", FAKE_ROFI_LOG=str(self.log))

    def menu(self, *args, pick=None):
        env = dict(self.env)
        env.pop("FAKE_ROFI_PICK", None)
        if pick is not None:
            env["FAKE_ROFI_PICK"] = str(pick)
        return subprocess.run([str(self.rice / "scripts/theme-switch.sh"), *args],
                              env=env, capture_output=True, text=True)

    def raw_rows(self):
        return Path(str(self.log) + ".rows").read_text().splitlines()

    def rows(self):
        """Visible labels only: rofi rows are 'label\\0icon\\x1f<path>\\x1fmeta\\x1f<words>'."""
        return [r.split("\0")[0] for r in self.raw_rows()]



class TestMenus(MenuBase):
    """The keybinds open rofi menus."""

    def test_theme_menu_lists_every_theme_and_marks_the_current(self):
        self.menu("--no-reload")
        rows = self.rows()
        self.assertEqual(len(rows), len(THEMES) + 1)                 # + the wallpaper switch row
        self.assertIn("Wallpaper follows the theme: off", rows[-1])
        self.assertEqual([r for r in rows if r.startswith("●")], ["●  Ashfall"])
        self.assertTrue(rows[0].startswith("●"))                      # the active theme is on top...
        rest = [r.strip().lower() for r in rows[1:-1]]
        self.assertEqual(rest, sorted(rest))                          # ...then A-Z
        args = Path(str(self.log) + ".args").read_text()
        self.assertIn("-selected-row\n0", args)
        self.assertIn("-matching\nfuzzy", args); self.assertIn("-show-icons", args)

    def test_the_active_theme_is_pinned_on_top_even_when_it_is_not_first_alphabetically(self):
        self.assertEqual(self.run_sw("--no-reload", "tokyo-night").returncode, 0)
        self.menu("--no-reload")
        rows = self.rows()
        self.assertEqual(rows[0], "●  Tokyo Night")
        rest = [r.strip().lower() for r in rows[1:-1]]
        self.assertEqual(rest, sorted(rest))
        self.assertEqual(len([r for r in rows if r.startswith("●")]), 1)

    def test_theme_menu_pick_applies_that_theme(self):
        self.menu("--no-reload")                                       # learn the menu order
        names = [r.strip(" ●").lower() for r in self.rows()]
        idx = names.index("nord")
        r = self.menu("--no-reload", pick=idx)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.run_sw("--current").stdout.strip(), "nord")
        self.assertIn("NAME=", self.colors())

    def test_theme_menu_escape_changes_nothing(self):
        before = self.colors()
        r = self.menu("--no-reload")
        self.assertEqual(r.returncode, 0)
        self.assertEqual(self.colors(), before)
        self.assertEqual(self.run_sw("--current").stdout.strip(), "ashfall")

    def test_no_reload_applies_to_the_menu_path_too(self):
        # --no-reload must stop the menu from touching running apps. A fake
        # pkill/gsettings/swaymsg on PATH would be called if it did not.
        bindir = self.tmp / "bin"
        for tool in ("pkill", "gsettings", "swaymsg", "swaync-client", "qs", "notify-send"):
            (bindir / tool).write_text(f'#!/bin/sh\necho {tool} >> "{self.tmp}/called"\n')
            (bindir / tool).chmod(0o755)
        self.menu("--no-reload", pick=3)
        called = (self.tmp / "called")
        self.assertFalse(called.exists() and called.read_text().strip(),
                         "reload tools were called with --no-reload: " +
                         (called.read_text() if called.exists() else ""))

    def test_logo_menu_lists_all_logos_and_pick_sets_one(self):
        ids = [l.split("\t")[0] for l in self.run_sw("--logos").stdout.splitlines()]   # same order as the menu
        r = self.menu("--logo", pick=ids.index("rose-pine"))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(self.rows()), len(ids))
        if shutil.which("magick") or shutil.which("convert"):
            png = (self.cfg / "fastfetch/images/theme-logo.png").read_bytes()
            self.assertTrue(png.startswith(b"\x89PNG"))

    def touch_age(self, name, days):
        import time
        f = next((self.rice / "themes/logos/more").glob(name + ".*"))
        t = time.time() - days * 86400
        os.utime(f, (t, t))

    def logo_ids(self):
        return [l.split("\t")[0] for l in self.run_sw("--logos").stdout.splitlines()]

    def test_logo_menu_puts_new_logos_first_newest_on_top_then_a_to_z(self):
        more = self.rice / "themes/logos/more"
        src = next(more.glob("*.png"))
        for n in ("zeta-1", "alpha-2", "mid-3"):
            shutil.copy(src, more / f"{n}.png")
        for n, d in (("zeta-1", 1), ("alpha-2", 3), ("mid-3", 2)):    # alpha oldest, zeta newest
            self.touch_age(n, d)
        for p in more.glob("*.png"):                                   # everything else is old
            if p.stem not in ("zeta-1", "alpha-2", "mid-3"):
                os.utime(p, (1_600_000_000, 1_600_000_000))
        ids = self.logo_ids()
        self.assertEqual(ids[:3], ["more/zeta-1", "more/mid-3", "more/alpha-2"])      # newest first
        labels = [l.split("\t")[1].lower() for l in self.run_sw("--logos").stdout.splitlines()][3:]
        self.assertEqual(labels, sorted(labels))                                         # the rest A-Z
        self.assertEqual(len(ids), len(set(ids)))

    def test_favorites_come_first_marked_with_a_star_then_new_then_a_to_z(self):
        more = self.rice / "themes/logos/more"
        src = next(more.glob("*.png"))
        for n in ("zeta-1", "alpha-2", "fresh-3", "fav-b-4", "fav-a-5"):
            shutil.copy(src, more / f"{n}.png")
        for p in more.glob("*.png"):
            os.utime(p, (1_600_000_000, 1_600_000_000))
        self.touch_age("fresh-3", 1)                                   # the only new one
        (self.rice / "themes/logos/favorites.txt").write_text("# my picks\nmore/fav-b-4\n\nmore/fav-a-5\nrose-pine\nmore/missing-9\n")
        lines = self.run_sw("--logos").stdout.splitlines()
        ids = [l.split("\t")[0] for l in lines]
        labels = [l.split("\t")[1] for l in lines]
        self.assertEqual(ids[:3], ["more/fav-a-5", "more/fav-b-4", "rose-pine"])          # favorites, A-Z by label
        self.assertTrue(all(l.startswith("★ ") for l in labels[:3]))
        self.assertEqual(ids[3], "more/fresh-3")                                          # then new
        self.assertFalse(any(l.startswith("★") for l in labels[3:]))
        rest = [l.lower() for l in labels[4:]]
        self.assertEqual(rest, sorted(rest))                                              # then A-Z
        self.assertNotIn("more/missing-9", ids)                                           # stale entries are harmless
        self.assertEqual(len(ids), len(set(ids)))

    def test_a_logo_can_be_picked_by_its_id_even_when_starred(self):
        more = self.rice / "themes/logos/more"
        name = next(more.glob("*.png")).stem
        (self.rice / "themes/logos/favorites.txt").write_text(f"more/{name}\n")
        ids = [l.split("\t")[0] for l in self.run_sw("--logos").stdout.splitlines()]
        self.assertEqual(ids[0], f"more/{name}")
        self.assertEqual(self.menu("--logo", pick=0).returncode, 0)

    def test_logo_menu_is_plain_a_to_z_when_nothing_is_new(self):
        for p in (self.rice / "themes/logos").rglob("*.*"):
            os.utime(p, (1_600_000_000, 1_600_000_000))
        labels = [l.split("\t")[1].lower() for l in self.run_sw("--logos").stdout.splitlines()]
        self.assertEqual(labels, sorted(labels))

    def test_new_window_is_configurable(self):
        self.touch_age(next((self.rice / "themes/logos/more").glob("*.png")).stem, 10)
        first = next((self.rice / "themes/logos/more").glob("*.png")).stem
        r = subprocess.run([str(self.rice / "scripts/theme-switch.sh"), "--logos"], env=dict(self.env, RICE_NEW_DAYS="30"),
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0)
        self.assertIn(f"more/{first}", r.stdout)

    def test_logo_rows_carry_an_icon_and_search_words(self):
        self.menu("--logo")
        raw = self.raw_rows()
        self.assertEqual(len(raw), len(self.logo_ids()))
        for r in raw:
            label, _, rest = r.partition("\0icon\x1f")
            icon, _, meta = rest.partition("\x1fmeta\x1f")
            self.assertTrue(label and icon.endswith(".png") and os.path.isfile(icon), r)
        aizen = next(r for r in raw if "Aizen" in r and "more" not in r.split("\0")[0])
        self.assertIn("aizen", aizen.lower().split("meta")[1])             # typing "aizen" finds it
        self.assertIn("bleach", aizen.lower().split("meta")[1])

    @unittest.skipUnless(shutil.which("magick") or shutil.which("convert"), "ImageMagick needed")
    def test_thumbnails_are_small_cached_and_leave_the_originals_alone(self):
        self.menu("--logo")
        thumbs = list((self.tmp / "cache/thumbs").glob("*.png"))
        self.assertTrue(thumbs)
        im = shutil.which("magick") or shutil.which("convert")
        h = int(subprocess.run([im, str(thumbs[0]), "-format", "%h", "info:"], capture_output=True, text=True).stdout)
        self.assertLessEqual(h, 96)
        before = {p: p.stat().st_mtime for p in thumbs}
        self.menu("--logo")                                               # second run reuses them
        self.assertEqual(before, {p: p.stat().st_mtime for p in before})

    def test_logo_menu_escape_changes_nothing(self):
        self.menu("--logo")
        self.assertFalse((self.cfg / "fastfetch/images/theme-logo.png").exists())
        self.assertEqual(self.ff.read_text().count("img4.png"), 1)


class TestWallpaperFollowsTheme(MenuBase):
    """Opt-in: a theme switch also sets that theme's own wallpaper. Off by default."""

    def setUp(self):
        super().setUp()
        self.walls = self.tmp / "walls"
        self.walls.mkdir()
        for n in ("nord.jpg", "gruvbox.png", "other.png"):
            (self.walls / n).write_bytes(b"img-" + n.encode())
        # EVERY tool a reload touches is a logging stub, so no test here can reach the live desktop
        # (an unstubbed gsettings/pkill/swaymsg/swaync-client would act on, or hang on, the real session)
        bindir = self.tmp / "bin"
        for tool in ("systemctl", "swww", "pkill", "gsettings", "swaymsg", "swaync-client", "qs", "notify-send"):
            (bindir / tool).write_text(f'#!/bin/sh\necho {tool} "$@" >> "{self.tmp}/called"\n'); (bindir / tool).chmod(0o755)
        (self.rice / "wallpapers").mkdir(exist_ok=True)
        os.symlink(self.walls / "other.png", self.rice / "wallpapers/current")
        os.symlink(self.walls / "other.png", self.rice / "wallpapers/current-lock")

    def current_wall(self):
        return os.path.realpath(self.rice / "wallpapers/current")

    def test_off_by_default_never_touches_the_wallpaper(self):
        self.assertEqual(self.run_sw("--wallpaper", "status").stdout.strip(), "off")
        self.assertEqual(self.run_sw("--no-reload", "nord").returncode, 0)
        self.assertEqual(self.current_wall(), str(self.walls / "other.png"))

    def test_on_moves_both_links_to_the_themes_wallpaper_and_off_stops_it(self):
        self.assertEqual(self.run_sw("--wallpaper", "on").returncode, 0)
        self.assertEqual(self.run_sw("--wallpaper", "status").stdout.strip(), "on")
        self.assertEqual(self.run_sw("--no-reload", "nord").returncode, 0)
        self.assertEqual(self.current_wall(), str(self.walls / "nord.jpg"))
        self.assertEqual(os.path.realpath(self.rice / "wallpapers/current-lock"), str(self.walls / "nord.jpg"))
        self.run_sw("--no-reload", "gruvbox")
        self.assertEqual(self.current_wall(), str(self.walls / "gruvbox.png"))
        self.run_sw("--wallpaper", "off"); self.run_sw("--no-reload", "nord")
        self.assertEqual(self.current_wall(), str(self.walls / "gruvbox.png"))

    def test_a_theme_without_a_wallpaper_still_applies_and_leaves_the_wallpaper_alone(self):
        self.run_sw("--wallpaper", "on")
        r = self.run_sw("--no-reload", "monochrome")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.run_sw("--current").stdout.strip(), "monochrome")
        self.assertEqual(self.current_wall(), str(self.walls / "other.png"))
        self.assertIn("wallpaper left alone", r.stdout)

    def test_falls_back_to_the_repo_theme_wallpaper_when_the_folder_has_none(self):
        (self.rice / "themes/wallpapers").mkdir(exist_ok=True)
        (self.rice / "themes/wallpapers/monochrome.jpg").write_bytes(b"repo-mono")
        self.run_sw("--wallpaper", "on"); self.run_sw("--no-reload", "monochrome")
        self.assertEqual(self.current_wall(), str(self.rice / "themes/wallpapers/monochrome.jpg"))

    def test_no_reload_never_restarts_the_wallpaper_daemon(self):
        self.run_sw("--wallpaper", "on"); self.run_sw("--no-reload", "nord")
        self.assertFalse((self.tmp / "called").exists())

    def test_with_reload_it_restarts_the_wallpaper_daemon_like_the_settings_app(self):
        (self.tmp / "bin/swww").unlink()                 # no swww: the swaybg setup you have
        self.run_sw("--wallpaper", "on"); self.run_sw("nord")
        called = (self.tmp / "called").read_text()
        self.assertIn("systemctl --user restart wallpaper-daemon.service", called)

    def test_the_restart_clears_the_start_limit_first(self):
        # a manual restart counts toward the unit's 5-starts-in-10s limit; a few quick switches
        # used to trip it ("start-limit-hit") and leave the background unit failed
        (self.tmp / "bin/swww").unlink()
        self.run_sw("--wallpaper", "on"); self.run_sw("nord")
        lines = (self.tmp / "called").read_text().splitlines()
        reset = "systemctl --user reset-failed wallpaper-daemon.service"
        restart = "systemctl --user restart wallpaper-daemon.service"
        self.assertIn(reset, lines)
        self.assertLess(lines.index(reset), lines.index(restart))

    def test_with_swww_running_it_uses_swww_instead_of_restarting_anything(self):
        self.run_sw("--wallpaper", "on"); self.run_sw("nord")
        called = (self.tmp / "called").read_text()
        self.assertIn(f"swww img {self.walls}/nord.jpg --resize crop", called)
        self.assertNotIn("wallpaper-daemon", called)

    def test_a_failing_refresh_cannot_fail_the_theme_switch(self):
        bindir = self.tmp / "bin"
        (bindir / "systemctl").write_text("#!/bin/sh\nexit 1\n"); (bindir / "systemctl").chmod(0o755)
        self.run_sw("--wallpaper", "on")
        self.assertEqual(self.run_sw("nord").returncode, 0)

    def test_bad_arguments_are_refused(self):
        self.assertEqual(self.run_sw("--wallpaper", "maybe").returncode, 2)
        self.assertFalse((self.rice / "theme-wallpaper").exists())

    def test_the_menu_row_toggles_it_and_shows_the_state(self):
        self.menu("--no-reload")
        n = len(THEMES)
        self.assertIn("off", self.rows()[-1])
        self.assertEqual(self.menu("--no-reload", pick=n).returncode, 0)             # pick the last row
        self.assertEqual(self.run_sw("--wallpaper", "status").stdout.strip(), "on")
        self.assertEqual(self.run_sw("--current").stdout.strip(), "ashfall")          # no theme change
        self.menu("--no-reload")
        self.assertIn("ON", self.rows()[-1])
        self.menu("--no-reload", pick=n)
        self.assertEqual(self.run_sw("--wallpaper", "status").stdout.strip(), "off")


class TestKeybinds(unittest.TestCase):
    def test_both_binds_exist_in_sway_config_and_tsv(self):
        conf = (REPO / "config/sway/keybinds.conf").read_text()
        tsv = (REPO / "keybinds.tsv").read_text()
        for key, cmd in (("$mod+Shift+t", "theme-switch.sh"), ("$mod+Ctrl+t", "theme-switch.sh --logo")):
            with self.subTest(key=key):
                self.assertRegex(conf, rf"(?m)^bindsym {re.escape(key)} exec \S*{re.escape(cmd)}$")
                self.assertIn(key + "\t", tsv)

    def test_no_key_is_bound_twice(self):
        seen = {}
        for f in sorted((REPO / "config/sway").glob("*.conf")) + [REPO / "config/sway/config"]:
            for line in f.read_text().splitlines():
                m = re.match(r"\s*bindsym\s+(?:--\S+\s+)*(\S+)\s", line)
                if m:
                    seen.setdefault(m.group(1).lower(), []).append(f.name)
        dupes = {k: v for k, v in seen.items() if len(v) > 1}
        self.assertEqual(dupes, {})

    def test_keybinds_conf_is_in_sync_with_the_tsv(self):
        # Regenerate in a scratch copy (the generator writes files) and compare
        # with what is committed, so a hand-edited conf or a forgotten re-run fails.
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "scripts").mkdir()
            shutil.copy(REPO / "scripts/keybinds-gen.py", d / "scripts")
            shutil.copy(REPO / "keybinds.tsv", d)
            shutil.copytree(REPO / "config/sway", d / "config/sway")
            r = subprocess.run(["python3", "-I", str(d / "scripts/keybinds-gen.py")],
                               capture_output=True, text=True, cwd=d)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            for rel in ("config/sway/keybinds.conf", "config/sway/KEYBINDS.md"):
                self.assertEqual((d / rel).read_text(), (REPO / rel).read_text(),
                                 f"{rel} is stale: run ./scripts/keybinds-gen.py")

    def test_scripts_are_executable_and_parse(self):
        for rel in ("scripts/theme-switch.sh", "install.sh"):
            with self.subTest(script=rel):
                self.assertTrue(os.access(REPO / rel, os.X_OK))
                self.assertEqual(subprocess.run(["bash", "-n", str(REPO / rel)]).returncode, 0)


if __name__ == "__main__":
    unittest.main()
