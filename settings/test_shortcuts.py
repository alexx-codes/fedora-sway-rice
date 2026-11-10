#!/usr/bin/env python3
"""Tests for backend_shortcuts. Everything uses temp files and fake sway hooks: your live
keybinds.tsv / keybinds.conf are never read or written, and sway is never reloaded.
A parity test runs the REAL scripts/keybinds-gen.py and compares its output.
Run: python3 -I settings/test_shortcuts.py
"""
import importlib.util
import inspect
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rice_settings import backend_shortcuts as s  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
GEN = REPO / "scripts" / "keybinds-gen.py"

TSV = (
    "# comment line\n"
    "# another\n"
    "Launching apps\t$mod+Return\t-\texec ~/.config/rice/scripts/launch.sh kitty\tOpen a terminal\n"
    "Launching apps\t$mod+a\t-\texec rofi -show drun\tApp launcher\n"
    "Window management\t$mod+q\t-\tkill\tClose the focused window\n"
    "Window management\t$mod+h / j / k / l\tdoc\t-\tMove focus (arrows too)\n"
    "Window management\t$mod+h\thide\tfocus left\t-\n"
    "Media & brightness\tXF86AudioMute\tlocked,hide\texec wpctl set-mute @DEFAULT_SINK@ toggle\t-\n"
    "Media & brightness\tXF86MonBrightnessUp\tlocked\texec brightness.sh up\tScreen brightness up\n"
    "Session & power\t$mod+Shift+x\t-\texec ~/.config/rice/scripts/lock.sh\tLock the screen\n"
    "Session & power\t$mod+Shift+r\t-\treload\tReload the sway config\n"
)


def line_of(text, keys):
    return next(r["line"] for r in s.parse_rows(text) if r["keys"] == keys)


class TestParsingAndEditable(unittest.TestCase):
    def test_rows_and_flags(self):
        rows = s.parse_rows(TSV)
        self.assertEqual(len(rows), 9)
        self.assertEqual(rows[0]["keys"], "$mod+Return")
        self.assertEqual(rows[0]["line"], 2, "line numbers count comment lines")
        self.assertEqual(rows[6]["flags"], {"locked"})

    def test_only_real_visible_bindings_are_editable(self):
        ed = {r["keys"] for r in s.parse_rows(TSV) if s.is_editable(r)}
        self.assertEqual(ed, {"$mod+Return", "$mod+a", "$mod+q", "XF86MonBrightnessUp",
                              "$mod+Shift+x", "$mod+Shift+r"})
        self.assertNotIn("$mod+h", ed)                   # hide
        self.assertNotIn("$mod+h / j / k / l", ed)       # doc


class TestKeySyntax(unittest.TestCase):
    def test_accepts(self):
        for k in ("$mod+Shift+a", "$mod+Ctrl+Alt+F5", "Ctrl+Alt+Delete", "XF86Calculator", "F9",
                  "Print", "$mod+bracketleft", "Mod4+slash", "$mod+1"):
            self.assertEqual(s.check_syntax(k), "", k)

    def test_rejects(self):
        for k in ("", " $mod+a", "$mod+a ", "$mod+", "+a", "a", "Return", "space", "$mod+Shift", "$mod+Shift+Shift_L",
                  "$mod+$mod+a", "Hyper+a", "$mod+a b", "$mod+a;exec reboot", "$mod+a\nexec x", "$mod+é", None, 5):
            self.assertNotEqual(s.check_syntax(k), "", repr(k))

    def test_normalise_collides_aliases_case_and_order(self):
        self.assertEqual(s.normalise("$mod+Shift+A"), s.normalise("Shift+Mod4+a"))
        self.assertEqual(s.normalise("Control+Alt+x"), s.normalise("alt+ctrl+X"))
        self.assertNotEqual(s.normalise("$mod+a"), s.normalise("$mod+Shift+a"))


class TestCheckKeys(unittest.TestCase):
    def setUp(self):
        self.rows = s.parse_rows(TSV)
        self.q = line_of(TSV, "$mod+q")

    def test_free_combo_ok_and_same_key_ok(self):
        self.assertEqual(s.check_keys(self.rows, self.q, "$mod+Shift+w"), "")
        self.assertEqual(s.check_keys(self.rows, self.q, "$mod+q"), "")

    def test_collisions_are_rejected_even_with_hidden_rows_and_case_changes(self):
        self.assertIn("terminal", s.check_keys(self.rows, self.q, "$mod+Return"))
        self.assertIn("Already used", s.check_keys(self.rows, self.q, "Mod4+RETURN"))
        self.assertIn("Already used", s.check_keys(self.rows, self.q, "$mod+h"))       # hidden binding
        self.assertIn("Already used", s.check_keys(self.rows, self.q, "XF86AudioMute"))
        self.assertIn("Already used", s.check_keys(self.rows, self.q, "Shift+$mod+x"))  # lock, order swapped

    def test_cannot_edit_doc_hidden_or_missing_rows(self):
        for keys in ("$mod+h / j / k / l", "$mod+h"):
            self.assertIn("cannot be changed", s.check_keys(self.rows, line_of(TSV, keys), "$mod+z"))
        self.assertIn("no longer exists", s.check_keys(self.rows, 999, "$mod+z"))


class TestRebindText(unittest.TestCase):
    def test_only_the_keys_field_of_one_line_changes(self):
        q = line_of(TSV, "$mod+q")
        out = s.rebind_text(TSV, q, "$mod+q", "kill", "$mod+Shift+w")
        a, b = TSV.split("\n"), out.split("\n")
        self.assertEqual([i for i in range(len(a)) if a[i] != b[i]], [q])
        self.assertEqual(b[q], "Window management\t$mod+Shift+w\t-\tkill\tClose the focused window")
        self.assertEqual(out.count("\n"), TSV.count("\n"))

    def test_refuses_when_the_file_changed_underneath(self):
        q = line_of(TSV, "$mod+q")
        with self.assertRaises(ValueError):
            s.rebind_text(TSV, q, "$mod+w", "kill", "$mod+z")
        with self.assertRaises(ValueError):
            s.rebind_text(TSV, q, "$mod+q", "exec rm", "$mod+z")
        with self.assertRaises(ValueError):
            s.rebind_text(TSV, 999, "$mod+q", "kill", "$mod+z")

    def test_refuses_control_characters(self):
        q = line_of(TSV, "$mod+q")
        for bad in ("$mod+z\tx", "$mod+z\nbindsym a exec reboot", "$mod+z\r"):
            with self.assertRaises(ValueError):
                s.rebind_text(TSV, q, "$mod+q", "kill", bad)


@unittest.skipUnless(GEN.is_file(), "generator script not found")
class TestParityWithTheRealGenerator(unittest.TestCase):
    def real_output(self, tsv_text):
        spec = importlib.util.spec_from_file_location("kbgen", GEN)
        g = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(g)
        with tempfile.TemporaryDirectory() as d:
            g.TSV, g.CONF, g.MD = Path(d) / "k.tsv", Path(d) / "k.conf", Path(d) / "k.md"
            g.TSV.write_text(tsv_text)
            g.gen_conf(g.parse())
            return g.CONF.read_text()

    def test_sample(self):
        self.assertEqual(s.generate_conf(s.parse_rows(TSV)), self.real_output(TSV))

    def test_the_real_repo_tsv(self):
        real = REPO / "keybinds.tsv"
        if real.is_file():
            text = real.read_text()
            self.assertEqual(s.generate_conf(s.parse_rows(text)), self.real_output(text))


class TestPending(unittest.TestCase):
    def test_in_sync_is_empty(self):
        conf = s.generate_conf(s.parse_rows(TSV))
        self.assertEqual(s.pending_changes(TSV, conf), [])

    def test_reports_both_directions(self):
        conf = s.generate_conf(s.parse_rows(TSV)).replace("$mod+q kill", "$mod+w kill")
        p = s.pending_changes(TSV, conf)
        self.assertEqual(p, ["+ bindsym $mod+q kill", "- bindsym $mod+w kill"])


class Env:
    """A temp world: tsv, conf, backups, fake validate/reload, recorded calls."""

    def __init__(self, tmp, in_sync=True, validate_ok=True, reload_results=(True,)):
        self.tsv, self.conf, self.backups = Path(tmp) / "k.tsv", Path(tmp) / "k.conf", Path(tmp) / "bk"
        self.tsv.write_text(TSV)
        conf = s.generate_conf(s.parse_rows(TSV))
        self.conf.write_text(conf if in_sync else conf.replace("$mod+q kill", "$mod+w kill"))
        self.calls, self._reloads = [], list(reload_results)
        self.validate_ok = validate_ok

    def validate(self, text):
        self.calls.append("validate")
        return (self.validate_ok, "" if self.validate_ok else "Invalid directive")

    def reload(self):
        self.calls.append("reload")
        ok = self._reloads.pop(0) if self._reloads else True
        return ok, "" if ok else "reload failed"

    def apply(self, keys="$mod+Shift+w", **kw):
        return s.apply_rebind(line_of(TSV, "$mod+q"), "$mod+q", "kill", keys, tsv=self.tsv, conf=self.conf,
                              backups=self.backups, validate=self.validate, reload=self.reload, **kw)


class TestApply(unittest.TestCase):
    def test_success_writes_both_files_backs_up_and_reloads_once(self):
        with tempfile.TemporaryDirectory() as d:
            e = Env(d)
            r = e.apply()
            self.assertEqual((r["ok"], r["pending"]), (True, []))
            self.assertIn("$mod+Shift+w\t-\tkill", e.tsv.read_text())
            self.assertIn("bindsym $mod+Shift+w kill", e.conf.read_text())
            self.assertNotIn("bindsym $mod+q kill", e.conf.read_text())
            self.assertEqual(e.calls, ["validate", "reload"])
            bk = s.latest_backup(e.backups)
            self.assertEqual((bk / "keybinds.tsv").read_text(), TSV, "backup holds the OLD file")

    def test_conflict_or_bad_keys_change_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            e = Env(d)
            before = (e.tsv.read_text(), e.conf.read_text())
            for keys in ("$mod+Return", "a", "$mod+x;reboot", ""):
                self.assertFalse(e.apply(keys)["ok"], keys)
            self.assertEqual((e.tsv.read_text(), e.conf.read_text()), before)
            self.assertEqual(e.calls, [])
            self.assertFalse(e.backups.exists())

    def test_sway_rejection_writes_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            e = Env(d, validate_ok=False)
            r = e.apply()
            self.assertFalse(r["ok"])
            self.assertIn("sway rejected", r["message"])
            self.assertEqual(e.tsv.read_text(), TSV)
            self.assertEqual(e.calls, ["validate"], "no reload when validation fails")

    def test_reload_failure_restores_the_previous_files_and_reloads_again(self):
        with tempfile.TemporaryDirectory() as d:
            e = Env(d, reload_results=(False, True))
            old_conf = e.conf.read_text()
            r = e.apply()
            self.assertFalse(r["ok"])
            self.assertIn("restored", r["message"])
            self.assertEqual(e.tsv.read_text(), TSV)
            self.assertEqual(e.conf.read_text(), old_conf)
            self.assertEqual(e.calls, ["validate", "reload", "reload"])

    def test_pending_changes_require_confirmation_and_nothing_is_written_before(self):
        with tempfile.TemporaryDirectory() as d:
            e = Env(d, in_sync=False)
            before = e.conf.read_text()
            r = e.apply()
            self.assertFalse(r["ok"])
            self.assertTrue(r["pending"])
            self.assertEqual(e.conf.read_text(), before)
            self.assertEqual(e.calls, [])
            r2 = e.apply(confirm_pending=True)
            self.assertTrue(r2["ok"])

    def test_stale_row_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            e = Env(d)
            r = s.apply_rebind(line_of(TSV, "$mod+q"), "$mod+w", "kill", "$mod+z", tsv=e.tsv, conf=e.conf,
                               backups=e.backups, validate=e.validate, reload=e.reload)
            self.assertFalse(r["ok"])
            self.assertIn("changed since", r["message"])

    def test_missing_tsv(self):
        with tempfile.TemporaryDirectory() as d:
            r = s.apply_rebind(2, "a", "b", "$mod+z", tsv=Path(d) / "none", conf=Path(d) / "c")
            self.assertFalse(r["ok"])


class TestUndoAndBackups(unittest.TestCase):
    def test_undo_restores_then_goes_one_step_further_back(self):
        with tempfile.TemporaryDirectory() as d:
            e = Env(d)
            tick = iter(range(1000, 2000, 5))
            e.apply("$mod+Shift+w", now=lambda: next(tick))
            first = e.tsv.read_text()
            line = line_of(first, "$mod+Shift+w")
            s.apply_rebind(line, "$mod+Shift+w", "kill", "$mod+Shift+e", tsv=e.tsv, conf=e.conf,
                           backups=e.backups, validate=e.validate, reload=e.reload, now=lambda: next(tick))
            self.assertIn("$mod+Shift+e", e.tsv.read_text())
            self.assertTrue(s.undo_last(tsv=e.tsv, conf=e.conf, backups=e.backups, reload=e.reload)["ok"])
            self.assertEqual(e.tsv.read_text(), first)
            self.assertTrue(s.undo_last(tsv=e.tsv, conf=e.conf, backups=e.backups, reload=e.reload)["ok"])
            self.assertEqual(e.tsv.read_text(), TSV)
            self.assertFalse(s.undo_last(tsv=e.tsv, conf=e.conf, backups=e.backups, reload=e.reload)["ok"])

    def test_backups_are_pruned_and_same_second_saves_do_not_collide(self):
        with tempfile.TemporaryDirectory() as d:
            e = Env(d)
            for _ in range(s.KEEP_BACKUPS + 5):
                s.make_backup(e.tsv, e.conf, e.backups, now=lambda: 1000)
            self.assertEqual(len([p for p in e.backups.iterdir()]), s.KEEP_BACKUPS)


class TestSafety(unittest.TestCase):
    def test_no_privilege_escalation_and_only_swaymsg_reload_is_run(self):
        src = inspect.getsource(s)
        for word in ("pkexec", "sudo", "os.system", "shell=True", "eval("):
            self.assertNotIn(word, src, word)
        self.assertEqual(src.count("subprocess.run("), 1)
        self.assertIn('["swaymsg", "reload"]', src)

    def test_never_adds_or_removes_bindings(self):
        with tempfile.TemporaryDirectory() as d:
            e = Env(d)
            before = len(s.parse_rows(TSV))
            e.apply()
            self.assertEqual(len(s.parse_rows(e.tsv.read_text())), before)


if __name__ == "__main__":
    unittest.main(verbosity=1)
