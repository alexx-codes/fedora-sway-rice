#!/usr/bin/env bash
# bar-contrast.sh [--print] [WALLPAPER] — keep the top bar readable on any wallpaper.
# Measures the strip of wallpaper behind the bar, picks white or near-black text
# (whichever needs less help), and shades the strip just enough for 4.5:1.
# Writes ~/.config/waybar/contrast.css only when it changed. The bar
# watches the file itself (reload_style_on_change): Waybar 0.15 can crash on SIGUSR2.
set -u
print=0; [ "${1:-}" = "--print" ] && { print=1; shift; }
wall=${1:-$(readlink -f "$HOME/.config/rice/wallpapers/current")}
out="$HOME/.config/waybar/contrast.css"
im=$(command -v magick || command -v convert) || exit 0
[ -r "$wall" ] || exit 0
size=$(swaymsg -r -t get_outputs 2>/dev/null | jq -r '[.[] | select(.active)][0].rect | "\(.width)x\(.height)"' 2>/dev/null)
[[ $size =~ ^[1-9][0-9]*x[1-9][0-9]*$ ]] || size=1920x1200
# Laid out as `swaybg -m fill` does, then the top 34 px as sRGB greys, 0-255.
css=$("$im" "${wall}[0]" -resize "$size^" -gravity center -extent "$size" +repage -gravity north -crop "x34+0+0" +repage \
        -resize '96x4!' -colorspace Gray -depth 8 gray:- 2>/dev/null | od -An -v -tu1 -w1 | sort -n | awk '
    { x = $1 / 255; v[NR] = x <= 0.04045 ? x / 12.92 : ((x + 0.055) / 1.055) ^ 2.4 }
    function s(l) { return l <= 0.0031308 ? l * 12.92 : 1.055 * l ^ (1 / 2.4) - 0.055 }
    function max(a, b) { return a > b ? a : b }
    END {
        if (NR < 100) exit 1
        lo = v[int(NR * 0.05) + 1]; hi = v[int(NR * 0.95)]
        # shade needed so the hardest part of the strip reaches 4.5:1 (sRGB blending)
        w = hi > 0.183 ? 1 - s(0.183) / s(hi) : 0
        d = lo < 0.20  ? (s(0.20) - s(lo)) / (1 - s(lo)) : 0
        dark = w > 0.30 && d < w          # white unless it would need a heavy shade
        a = dark ? d : w; c = dark ? "255, 255, 255" : "0, 0, 0"
        base = dark ? 0 : 1
        if (dark) print "@define-color bar #0b0c10;\n@define-color bar_mix #000000;"
        else      print "@define-color bar #ffffff;\n@define-color bar_mix #ffffff;"
        printf "@define-color bar_soft alpha(@bar, %s);\n", dark ? "0.80" : "0.70"
        printf "@define-color bar_hover alpha(@bar, 0.14);\n@define-color bar_on alpha(@bar, 0.20);\n"
        n = split("red orange yellow green", k, " ")
        for (i = 1; i <= n; i++) printf "@define-color bar_%s mix(@%s, @bar_mix, %s);\n", k[i], k[i], dark ? "0.62" : "0"
        printf "window#waybar {\n    background: linear-gradient(to bottom, rgba(%s, %.2f), rgba(%s, %.2f) 40%%, rgba(%s, %.2f) 75%%, rgba(%s, 0));\n", c, max(a, 0.30 * base), c, max(a, 0.18 * base), c, max(a, 0.06 * base), c
        if (dark) print "    text-shadow: none;\n}"
        else      print "    text-shadow: 0 0 2px rgba(0, 0, 0, 0.75), 0 1px 4px rgba(0, 0, 0, 0.7), 0 0 9px rgba(0, 0, 0, 0.5);\n}"
    }') || exit 0
css="/* Written by bar-contrast.sh for the current wallpaper. */
$css"
[ $print = 1 ] && { printf '%s\n' "$css"; exit 0; }
[ -d "${out%/*}" ] && [ "$css" != "$(cat "$out" 2>/dev/null)" ] || exit 0
printf '%s\n' "$css" >"$out.new" && mv "$out.new" "$out"
exit 0
