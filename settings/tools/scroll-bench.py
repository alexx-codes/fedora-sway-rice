#!/usr/bin/env python3
"""Measure how smooth the Settings app is while scrolling.

"Feels choppy" is a frame-time problem: at 60 Hz a frame has 16.7 ms. If the app
takes longer than that to draw a frame, the compositor shows the old frame again
and motion stutters. This tool scrolls a page automatically and records the
time between consecutive frames (GTK's frame clock), then prints percentiles.

  scroll-bench.py                 run the whole comparison matrix
  scroll-bench.py --child         (internal) one measured run, prints one JSON line

Variants come from environment variables set by the driver:
  GSK_RENDERER   cairo (software), ngl (GPU/OpenGL), vulkan
  BENCH_PAGE     sidebar title to open (Wallpaper, Network, Sound ...)
  BENCH_FLAT=1   also remove per-thumbnail rounded corners and shadows

Needs a running Sway session (a real window opens for about ten seconds per run).
Read the result with the machine's power state in mind: the JSON includes the
battery status and CPU governor, because a CPU-drawn app on a slow, battery-saving
CPU is exactly the situation that stutters.
"""
from __future__ import annotations

import json
import math
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
SETTLE_MS = 3500      # let thumbnails / Wi-Fi scan finish before measuring
DURATION_S = 6.0      # how long to scroll
SPEED_PX_S = 1400     # fast flick, a bit harsher than normal wheel scrolling


def _power_state() -> dict:
    def rd(p):
        try:
            return Path(p).read_text().strip()
        except OSError:
            return "?"
    return {
        "battery": rd("/sys/class/power_supply/BAT0/status"),
        "governor": rd("/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor"),
        "epp": rd("/sys/devices/system/cpu/cpu0/cpufreq/energy_performance_preference"),
    }


# --------------------------------------------------------------------- child
def child() -> int:
    sys.path.insert(0, str(HERE.parent))
    os.environ["RICE_SETTINGS_PAGE"] = os.environ.get("BENCH_PAGE", "Wallpaper")
    import gi
    gi.require_version("Gtk", "4.0")
    from gi.repository import Gdk, GLib, Gtk
    from rice_settings import app

    deltas: list[float] = []
    state = {"t0": None, "last": None, "cpu0": None, "adj": None, "start": 0.0}

    def find_scroller(widget):
        """The scrolled window with the most to scroll (the page, not the sidebar)."""
        best, best_range = None, 0.0
        stack = [widget]
        while stack:
            w = stack.pop()
            if isinstance(w, Gtk.ScrolledWindow):
                adj = w.get_vadjustment()
                rng = adj.get_upper() - adj.get_page_size()
                if rng > best_range:
                    best, best_range = w, rng
            c = w.get_first_child()
            while c is not None:
                stack.append(c)
                c = c.get_next_sibling()
        return best

    def finish(win):
        if len(deltas) < 10:
            print("BENCH " + json.dumps({"error": "too few frames", "frames": len(deltas)}))
        else:
            q = statistics.quantiles(deltas, n=100)
            wall = DURATION_S
            cpu = time.process_time() - state["cpu0"]
            print("BENCH " + json.dumps({
                "frames": len(deltas),
                "fps": round(len(deltas) / wall, 1),
                "p50_ms": round(q[49], 1), "p95_ms": round(q[94], 1),
                "p99_ms": round(q[98], 1), "max_ms": round(max(deltas), 1),
                "over_20ms": sum(d > 20 for d in deltas),
                "over_33ms": sum(d > 33.4 for d in deltas),
                "cpu_pct_of_one_core": round(100 * cpu / wall),
                "scroll_range_px": round(state["adj"].get_upper()
                                         - state["adj"].get_page_size()),
            }))
        sys.stdout.flush()
        app_obj.quit()

    def tick(win, clock):
        now = clock.get_frame_time() / 1000.0        # ms
        if state["last"] is not None:
            deltas.append(now - state["last"])
        state["last"] = now
        if state["t0"] is None:
            state["t0"] = now
        elapsed = (now - state["t0"]) / 1000.0
        if elapsed >= DURATION_S:
            finish(win)
            return GLib.SOURCE_REMOVE
        adj = state["adj"]
        rng = max(1.0, adj.get_upper() - adj.get_page_size())
        # triangle wave: down then up, at SPEED_PX_S, over the whole range
        travelled = elapsed * SPEED_PX_S
        phase = travelled % (2 * rng)
        adj.set_value(phase if phase <= rng else 2 * rng - phase)
        return GLib.SOURCE_CONTINUE

    def begin():
        win = app_obj.props.active_window
        sc = find_scroller(win)
        if sc is None:
            print("BENCH " + json.dumps({"error": "nothing scrollable on this page"}))
            app_obj.quit()
            return GLib.SOURCE_REMOVE
        state["adj"] = sc.get_vadjustment()
        state["cpu0"] = time.process_time()
        win.add_tick_callback(tick)
        return GLib.SOURCE_REMOVE

    def on_activate(_a):
        if os.environ.get("BENCH_FLAT") == "1":
            p = Gtk.CssProvider()
            p.load_from_string(".wall-thumb { box-shadow: none; border-radius: 0; }")
            Gtk.StyleContext.add_provider_for_display(
                Gdk.Display.get_default(), p, Gtk.STYLE_PROVIDER_PRIORITY_USER)
        GLib.timeout_add(SETTLE_MS, begin)

    app_obj = app.App()
    app_obj.connect_after("activate", on_activate)
    app_obj.run(None)
    return 0


# -------------------------------------------------------------------- driver
def _already_running() -> bool:
    r = subprocess.run(["swaymsg", "-t", "get_tree"], capture_output=True, text=True)
    return '"app_id": "dev.rice.Settings"' in r.stdout


def run_one(renderer: str, page: str, flat: bool) -> dict:
    env = dict(os.environ, GSK_RENDERER=renderer, BENCH_PAGE=page,
               BENCH_FLAT="1" if flat else "0")
    try:
        p = subprocess.run([sys.executable, "-I", str(Path(__file__).resolve()), "--child"],
                           env=env, capture_output=True, text=True, timeout=60)
    except subprocess.TimeoutExpired:
        return {"error": "timeout"}
    for line in p.stdout.splitlines():
        if line.startswith("BENCH "):
            return json.loads(line[6:])
    return {"error": f"no result (exit {p.returncode})", "stderr": p.stderr[-200:]}


def driver(argv: list[str]) -> int:
    if _already_running():
        raise SystemExit("Settings is already open: close it first.")
    reps = int(argv[0]) if argv else 2
    renderers = ["cairo", "ngl", "vulkan"]
    pages = ["Wallpaper", "Network", "Sound"]
    cases = [(r, pg, False) for pg in pages for r in renderers]
    cases += [(r, "Wallpaper", True) for r in ("cairo", "ngl")]   # no rounded/shadow thumbs
    print("power state:", json.dumps(_power_state()))
    print(f"{'renderer':8s} {'page':10s} {'flat':4s} {'fps':>5s} {'p50':>6s} {'p95':>6s} "
          f"{'p99':>6s} {'max':>6s} {'>20ms':>6s} {'>33ms':>6s} {'cpu%':>5s}")
    for renderer, page, flat in cases:
        runs = [run_one(renderer, page, flat) for _ in range(reps)]
        good = [r for r in runs if "error" not in r]
        if not good:
            print(f"{renderer:8s} {page:10s} {'yes' if flat else 'no':4s} "
                  f"FAILED: {runs[0].get('error')} {runs[0].get('stderr', '')[:80]!r}")
            continue
        def med(k):
            return statistics.median(r[k] for r in good)
        print(f"{renderer:8s} {page:10s} {'yes' if flat else 'no':4s} {med('fps'):5.0f} "
              f"{med('p50_ms'):6.1f} {med('p95_ms'):6.1f} {med('p99_ms'):6.1f} "
              f"{med('max_ms'):6.1f} {med('over_20ms'):6.0f} {med('over_33ms'):6.0f} "
              f"{med('cpu_pct_of_one_core'):5.0f}", flush=True)
        time.sleep(1)
    print("power state after:", json.dumps(_power_state()))
    return 0


if __name__ == "__main__":
    sys.exit(child() if "--child" in sys.argv else driver(sys.argv[1:]))
