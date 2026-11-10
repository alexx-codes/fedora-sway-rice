#!/usr/bin/env python3
"""Tests for rice_settings.theme (palette parsing, colour maths, stylesheet).

No display needed: theme.py deliberately has no GTK import.
Run: python3 -I settings/test_theme.py
"""
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rice_settings import theme  # noqa: E402

ICON_DIR = Path(__file__).resolve().parent / "rice_settings" / "icons"


class TestPalette(unittest.TestCase):
    def test_load_reads_define_color_lines(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "colors.css"
            p.write_text("@define-color bg #112233;\n@define-color accent #AABBCC;\n"
                         "@define-color pill rgba(1, 2, 3, 0.8);\n")
            pal = theme.load_palette(p)
        self.assertEqual(pal["bg"], "#112233")
        self.assertEqual(pal["accent"], "#aabbcc")          # normalised to lower case
        self.assertNotIn("pill", pal)                        # non-hex values are ignored

    def test_missing_file_falls_back_to_defaults(self):
        pal = theme.load_palette(Path("/nonexistent/colors.css"))
        self.assertEqual(pal, theme.DEFAULT_PALETTE)

    def test_partial_file_keeps_default_for_missing_keys(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "c.css"
            p.write_text("@define-color bg #000000;\n")
            pal = theme.load_palette(p)
        self.assertEqual(pal["bg"], "#000000")
        self.assertEqual(pal["cyan"], theme.DEFAULT_PALETTE["cyan"])


class TestColourMaths(unittest.TestCase):
    def test_rgba(self):
        self.assertEqual(theme.rgba("#12140e", 0.86), "rgba(18, 20, 14, 0.86)")

    def test_rgba_clamps_alpha(self):
        self.assertEqual(theme.rgba("#ffffff", 5), "rgba(255, 255, 255, 1)")
        self.assertEqual(theme.rgba("#ffffff", -1), "rgba(255, 255, 255, 0)")

    def test_bad_colour_raises(self):
        for bad in ("red", "#fff", "#12345g", ""):
            with self.assertRaises(ValueError):
                theme.hex_to_rgb(bad)

    def test_contrast_extremes_and_symmetry(self):
        self.assertAlmostEqual(theme.contrast("#000000", "#ffffff"), 21.0, places=1)
        self.assertAlmostEqual(theme.contrast("#777777", "#777777"), 1.0, places=3)
        self.assertEqual(theme.contrast("#123456", "#abcdef"),
                         theme.contrast("#abcdef", "#123456"))

    def test_readable_on_picks_the_better_text_colour(self):
        self.assertEqual(theme.readable_on("#ffffff", "#eeeeee", "#111111"), "#111111")
        self.assertEqual(theme.readable_on("#101010", "#eeeeee", "#111111"), "#eeeeee")


class TestStylesheet(unittest.TestCase):
    def setUp(self):
        self.css = theme.build_css(theme.DEFAULT_PALETTE)

    def test_window_is_translucent(self):
        self.assertIn("@define-color window_bg_color rgba(18, 20, 14, 0.86);", self.css)

    def test_opacity_is_applied_and_clamped(self):
        low = theme.build_css(theme.DEFAULT_PALETTE, opacity=0.5)
        self.assertIn("window_bg_color rgba(18, 20, 14, 0.5)", low)
        over = theme.build_css(theme.DEFAULT_PALETTE, opacity=2)
        self.assertIn("window_bg_color rgba(18, 20, 14, 1)", over)

    def test_selected_row_text_has_readable_contrast(self):
        # accent pill + its text colour must pass WCAG AA (4.5:1) for every palette
        for pal in (theme.DEFAULT_PALETTE,
                    {**theme.DEFAULT_PALETTE, "accent": "#ffd166"},
                    {**theme.DEFAULT_PALETTE, "accent": "#3a5a9b"}):
            fg = theme.readable_on(pal["accent"], pal["fg"], pal["bg"])
            self.assertGreaterEqual(theme.contrast(pal["accent"], fg), 4.5,
                                    f"accent {pal['accent']} with text {fg}")

    def test_every_tile_has_a_rule_and_an_icon_file(self):
        for name, key in theme.TILE_COLORS.items():
            self.assertIn(f".tile-{name} ", self.css)
            self.assertIn(key, theme.DEFAULT_PALETTE, f"{name} uses unknown colour {key}")
            self.assertTrue((ICON_DIR / f"{name}.svg").is_file(), f"icons/{name}.svg missing")

    def test_icons_are_well_formed_white_svgs(self):
        for svg in ICON_DIR.glob("*.svg"):
            root = ET.parse(svg).getroot()          # raises on malformed XML
            self.assertTrue(root.tag.endswith("svg"), svg.name)
            self.assertEqual(root.get("viewBox"), "0 0 24 24", svg.name)
            self.assertEqual(root.get("stroke"), "#fff", svg.name)

    def test_no_unsubstituted_placeholders(self):
        self.assertNotRegex(self.css, r"\$[a-z_]+")


if __name__ == "__main__":
    unittest.main(verbosity=1)
