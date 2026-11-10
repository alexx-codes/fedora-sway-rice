"""Opt-in startup profiling for the Settings app (RICE_SETTINGS_PROFILE=1).

Why this exists: "it feels slow" is not a number. This prints three
timestamps (ms since the process was created) to stderr so
settings/tools/profile.py can compare runs:

  window_built  - Window.__init__ finished (all Python work before the toolkit
                  has drawn anything)
  mapped        - the window was shown on screen
  first_frame   - the compositor round-trip finished and a frame was painted
                  (this is what you perceive as "it opened")

It costs nothing when the env var is unset: the hooks are never installed.
"""
from __future__ import annotations

import os
import sys
import time


def _process_start_monotonic() -> float:
    """Monotonic time at which this process was created.

    /proc/self/stat field 22 is the start time in clock ticks since boot, which
    is the same clock as CLOCK_BOOTTIME; CLOCK_MONOTONIC differs from it only
    by time spent suspended, and a fresh launch has none to speak of.
    """
    with open("/proc/self/stat") as f:
        # comm (field 2) may contain spaces; split after its closing paren
        rest = f.read().rsplit(")", 1)[1].split()
    ticks = int(rest[19])  # field 22 overall = index 19 after pid and comm
    return ticks / os.sysconf("SC_CLK_TCK")


def enabled() -> bool:
    return os.environ.get("RICE_SETTINGS_PROFILE") == "1"


def mark(name: str) -> None:
    if not enabled():
        return
    now = time.clock_gettime(time.CLOCK_BOOTTIME)
    ms = (now - _process_start_monotonic()) * 1000
    print(f"PROFILE {name} {ms:.0f}", file=sys.stderr, flush=True)


def watch_window(win) -> None:
    """Install map / first-frame markers on a Gtk.Window. No-op unless enabled."""
    if not enabled():
        return
    mark("window_built")

    def on_map(_w):
        mark("mapped")
        surface = win.get_surface()
        clock = surface.get_frame_clock() if surface else None
        if clock is None:
            return
        state = {"id": None}

        def after_paint(c):
            mark("first_frame")
            c.disconnect(state["id"])

        state["id"] = clock.connect("after-paint", after_paint)

    win.connect("map", on_map)
