# Glasswing

A glass-style desktop layer for Sway: dock, widgets, quick controls and a study
planner. Original design and code; app icons come from the installed icon theme.

- `shell.qml` (glasswing-shell.service): dock, clock, date, calendar, note, quick controls
- `study.qml` (glasswing-study.service): study planner. Logic in `study.js`, tests in `tests/glasswing/`
- `shaders/glass.frag`: the glass. After editing it, rebuild:
  `qsb-qt6 --glsl "300 es,330" --hlsl 50 --msl 12 -o shaders/glass.frag.qsb shaders/glass.frag`

Sway cannot give a panel the pixels behind it, so the glass shows the wallpaper
and never the windows underneath.

Personal data stays out of git, in `~/.local/share/glasswing/`: `study.json`
(plus `.bak`), `dock.json`, `clock.json`, `note.txt`,
`widgets.json` and `study-place.json` (where widgets were dragged to).
