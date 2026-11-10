#!/usr/bin/env python3
"""Measure Settings-app startup and memory, N runs, and print a table.

Usage:  settings/tools/profile.py [runs=5] [idle_seconds=3]

For each run it launches settings/rice-settings with RICE_SETTINGS_PROFILE=1,
collects the PROFILE markers the app prints (see rice_settings/profiling.py),
waits idle_seconds, reads the process's resident memory from /proc, then
closes the window through sway IPC (the app is never killed with a signal, so
the numbers are for a normal exit path).

Needs a running Sway session: the window must really map to be measured.
Nothing here touches your config; it only launches and closes the app.
"""
from __future__ import annotations

import os
import statistics
import subprocess
import sys
import time
from pathlib import Path

LAUNCHER = Path(__file__).resolve().parent.parent / "rice-settings"
APP_ID = "dev.rice.Settings"


def _rss_kib(pid: int) -> int:
    """Resident set size of pid plus children, in KiB (the app is one process)."""
    total = 0
    for line in Path(f"/proc/{pid}/status").read_text().splitlines():
        if line.startswith("VmRSS:"):
            total += int(line.split()[1])
    return total


def _close_window() -> None:
    subprocess.run(["swaymsg", f'[app_id="{APP_ID}"] kill'],
                   capture_output=True)


def _already_running() -> bool:
    """Adw.Application is single-instance: a second launch hands off to the
    first over D-Bus and exits, printing no markers. Detect that up front so a
    run is never silently empty."""
    r = subprocess.run(["swaymsg", "-t", "get_tree"], capture_output=True,
                       text=True)
    return f'"app_id": "{APP_ID}"' in r.stdout


def one_run(idle: float) -> dict[str, float]:
    if _already_running():
        raise SystemExit("Settings is already open - close it first, or the "
                         "launch would just activate that instance.")
    env = dict(os.environ, RICE_SETTINGS_PROFILE="1")
    t0 = time.monotonic()
    p = subprocess.Popen([sys.executable, "-I", str(LAUNCHER)], env=env,
                         stderr=subprocess.PIPE, text=True)
    marks: dict[str, float] = {}
    deadline = t0 + 15
    assert p.stderr is not None
    while time.monotonic() < deadline and "first_frame" not in marks:
        line = p.stderr.readline()
        if not line:
            break
        if line.startswith("PROFILE "):
            _, name, ms = line.split()
            marks[name] = float(ms)
    time.sleep(idle)
    if p.poll() is None:
        marks["rss_mib"] = _rss_kib(p.pid) / 1024
    _close_window()
    try:
        p.wait(timeout=5)
    except subprocess.TimeoutExpired:
        p.terminate()  # fall back only if the window refused to close
    return marks


def main() -> int:
    runs = int(sys.argv[1]) if len(sys.argv) > 1 else 5
    idle = float(sys.argv[2]) if len(sys.argv) > 2 else 3.0
    results = []
    for i in range(runs):
        r = one_run(idle)
        results.append(r)
        print(f"run {i + 1}: " + "  ".join(f"{k}={v:.0f}" for k, v in r.items()))
        time.sleep(1)
    print()
    print(f"{'metric':14s} {'median':>8s} {'min':>8s} {'max':>8s}")
    for key in ("window_built", "mapped", "first_frame", "rss_mib"):
        vals = [r[key] for r in results if key in r]
        if vals:
            unit = "MiB" if key == "rss_mib" else "ms"
            print(f"{key:14s} {statistics.median(vals):8.0f} "
                  f"{min(vals):8.0f} {max(vals):8.0f}  {unit}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
