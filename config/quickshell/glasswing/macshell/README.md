# From MacShell

Code in this folder, and `../LockScreen.qml`, and the parts of `../Glass.qml` and `../Widgets.qml` marked
"from MacShell", comes from https://github.com/0-ss/MacShell (commit a4144b3),
Copyright (c) 2026 Rickky, MIT License. Keep `LICENSE` with it.

- `liquidglass.frag`: the glass shader. Changed here: more tint over bright spots,
  so white text stays readable. Rebuild after editing:
  `qsb-qt6 --glsl "300 es,330" --hlsl 50 --msl 12 -o liquidglass.frag.qsb liquidglass.frag`
- `CornerBorder.qml`: the border that fades out at two corners. Unchanged.
- `MorphText.qml`, `glasstext.frag`: from MacLock, the glass clock on the lock screen. Unchanged.
