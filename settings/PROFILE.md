# Settings app: performance baseline

Measured 2026-11-09 on the ThinkPad X1 Carbon (Fedora 44, Python 3.14, GTK 4.22,
libadwaita 1.9), warm file cache, on branch `settings-overhaul` after the lazy-page
changes. Reproduce with `settings/tools/profile.py [runs] [idle_seconds]`.

## Startup and memory (5 runs each, milliseconds since process creation)

| metric | batch A median | batch B median | what it means |
|---|---|---|---|
| window_built | 399 (372-419) | 466 (397-690) | Python finished constructing the window |
| mapped | 553 (509-569) | 718 (555-824) | window shown |
| first_frame | 630 (579-650) | 818 (628-913) | first painted frame: what you perceive as "it opened" |
| RSS after 3 s idle | 124 MiB | 123 MiB | resident memory, one process |

Batch A and B differ by about 30 percent with the same code. Other processes were
running (screenshots, a browser, an editor), so **treat anything under roughly
200 ms as noise** and re-measure on an idle machine before drawing conclusions.
Before the lazy-page work, window mapped took about 2000 ms (measured by polling
`swaymsg get_tree`, so that figure has about 50 ms granularity).

## Where the time goes (cProfile + `python -X importtime`, one run)

| phase | time | owner |
|---|---|---|
| `import rice_settings.app` | about 180-197 ms | toolkit and interpreter |
| of which `gi.repository.Adw` typelib load | about 80 ms | libadwaita |
| of which `import gi` (pulls in `asyncio`, 55 ms) | about 68 ms | PyGObject |
| `Adw.Application.register()` | about 131 ms | GTK/Adw/D-Bus init, display connect |
| `Window()` construction (first page + sidebar) | **29 ms** | **our code** |
| map + first frame (compositor round trip) | about 130-250 ms | GTK and sway |

Conclusion: the Python we wrote is about 29 ms of roughly 630 to 820. The rest is
the toolkit floor plus interpreter and `gi` import overhead. A Rust rewrite would
remove only the interpreter and `gi`/`asyncio` import share (estimate 50-100 ms; not
measured, no like-for-like benchmark exists); libadwaita's 80 ms and GTK init stay.
This supports "Python first, re-measure after the foundation work".

## Subprocess latencies (median of 5, read-only commands)

`nmcli` about 22 ms, `bluetoothctl` 6 ms, `wpctl status` 22 ms,
`swaymsg get_outputs/get_inputs` 1-2 ms, `fwupdmgr --version` 29 ms warm and
1.3 s cold. None of these is the startup bottleneck now that pages are lazy and
`system_info()` runs on a worker thread.

## Not measured yet

Wi-Fi scan/connect latency and Bluetooth connect latency (they change system
state; they will be measured against the libnm/BlueZ rewrites in roadmap steps 3
and 4, with your go-ahead before connecting to anything).

## Experiment: renderer and portal flags (2026-11-09)

Interleaved round-robin (so machine drift hits every variant equally), 6 rounds,
first_frame in ms:

| variant | median | min | max | verdict |
|---|---|---|---|---|
| baseline (default renderer) | 602 | 578 | 847 | |
| `GSK_RENDERER=cairo` | **520** | 478 | 548 | **faster by about 80 ms, outside the noise** |
| `GSK_RENDERER=ngl` | 698 | 592 | 1345 | slower and erratic |
| `GTK_USE_PORTAL=0` | 586 | 558 | 667 | no effect |
| `GDK_DEBUG=no-portals` | 596 | 532 | 767 | no effect |

Applied `GSK_RENDERER=cairo` inside `rice_settings/app.py` (via `setdefault`, so
`GSK_RENDERER=ngl rice-settings` still overrides it). Measured with the setting
built in (8 runs): window_built 374, mapped 438, **first_frame 506 ms** (473-530),
**RSS 95 MiB** (was 123 MiB: software rendering skips GPU context setup).

Tradeoff: cairo renders on the CPU. Fine for this window (forms, lists, a
thumbnail grid); if the translucent restyle later adds heavy effects, re-measure
scrolling smoothness before keeping it.

Remaining fixed cost (see breakdown above): about 190 ms of imports and about
130 ms in `Application.register()`. Going lower needs the resident-process
option, which you chose to postpone until after these numbers.

## After the macOS-dark restyle (2026-11-09)

New sidebar (search, profile card, grouped rows with coloured glyph tiles),
translucent stylesheet, three-column wallpaper grid. First page is now Network.

| step | first_frame median | range | RSS |
|---|---|---|---|
| before restyle (cairo) | 506 ms | 473-530 | 95 MiB |
| restyle, glyphs rasterised from SVG at startup | 562 ms | 535-593 | 89 MiB |
| restyle, glyphs cached as PNG (shipped) | **534 ms** | 512-552 | 88 MiB |

cProfile showed the extra 73 ms was SVG rasterisation of 9 glyphs on the UI thread
(about 8 ms each). A PNG cache in ~/.cache/rice-settings/glyphs brings that to about
1 ms each, so the restyle costs roughly 30 ms in total. `Window()` itself is now
about 30 ms of Python again. Target ("about 0.5 s") holds.

## Choppiness diagnosis: renderer vs smoothness (2026-11-09)

Max reported the restyled window "feels choppy". `tools/scroll-bench.py` scrolls the
Wallpaper page (the only page long enough to scroll) at 1400 px/s for 6 s and records
GTK frame-clock deltas. At 60 Hz a frame budget is 16.7 ms. Machine state: **on
battery, governor `powersave`, EPP `balance_power`** (the slow case, on purpose).
2 runs per row, medians:

| renderer | thumbs | fps | p50 ms | p95 ms | p99 ms | max ms | frames >20 ms | CPU (% of one core) |
|---|---|---|---|---|---|---|---|---|
| **cairo** (software) | rounded+shadow | 29 | 33.5 | 49.8 | 58.1 | 58.5 | 166 | **146** |
| cairo | flat (no round/shadow) | 32 | 32.9 | 46.6 | 49.2 | 50.0 | 166 | 153 |
| **ngl** (GPU) | rounded+shadow | 60 | 16.7 | 16.7 | 16.7 | 75.0 | 2 | 18 |
| ngl | flat | 76* | 16.7 | 16.7 | 16.7 | 16.7 | 0 | 23 |
| **vulkan** (GPU) | rounded+shadow | 60 | 16.7 | 16.7 | 16.7 | 25.0 | 0 | 15 |

*frame counter includes a few extra frames; the 16.7 ms p50/p99 is the real signal.

Findings: the cause was the software renderer I chose on 2026-11-09 for startup
speed (see the earlier cairo experiment), not the CSS: removing rounded corners and
shadows barely helps cairo. On this CPU (low clocks on battery) software rendering
cannot reach 30 fps. Network and Sound pages fit in the window and do not scroll, so
they have no scroll benchmark.

Startup and memory by renderer (interleaved, 6 rounds, first_frame median):

| renderer | first_frame | range | RSS |
|---|---|---|---|
| cairo | 508 ms | 501-516 | 93 MiB |
| ngl | 625 ms | 609-656 | 140 MiB |
| **vulkan (now default)** | **591 ms** | 581-603 | 123 MiB |

Decision: default `GSK_RENDERER=vulkan` (about +80 ms and +30 MiB for a locked 60 fps).
This supersedes the earlier "use cairo" experiment above for the shipped app.
