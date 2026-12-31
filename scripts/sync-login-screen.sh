#!/usr/bin/env bash
# sync-login-screen.sh [DIR] — copy the wallpaper, accent colour and picture to
# the Glasswing login screen, which cannot read your home folder. Glasswing runs
# it when any of them changes. No root needed: install-login-screen.sh gave you
# DIR. Does nothing if that has not been installed.
set -u
dir="${1:-/usr/share/sddm/themes/glasswing/user}"
[ -d "$dir" ] && [ -w "$dir" ] || exit 0
rice="$HOME/.config/rice"
wall=$(readlink -f "$rice/wallpapers/current")
[ -f "$wall" ] || exit 0
color() { jq -r --arg k "$1" '.colors[$k] // empty' "$rice/theme/quickshell.json" 2>/dev/null | grep -xE '#[0-9a-fA-F]{6}' || echo "$2"; }
exec 9>"$dir/.lock"; flock 9

face=no
if [ -f "$HOME/.face" ] && magick "$HOME/.face[0]" -resize '256x256^' "png:$dir/.face.tmp" 2>/dev/null; then
    mv -f "$dir/.face.tmp" "$dir/face.png"; face=yes
fi
stamp="$wall $(stat -c %Y "$wall")"
if [ "$(cat "$dir/.stamp" 2>/dev/null)" != "$stamp" ] || [ ! -f "$dir/wallpaper.jpg" ]; then
    magick "$wall[0]" -resize '1920x1920^>' -quality 90 "jpg:$dir/.wall.tmp" || exit 1
    mv -f "$dir/.wall.tmp" "$dir/wallpaper.jpg"
    echo "$stamp" >"$dir/.stamp"
fi
printf '[General]\naccent="%s"\nbg="%s"\nface=%s\nowner=%s\n' \
    "$(color accent '#aec6ff')" "$(color bg '#14161c')" "$face" "$(id -un)" >"$dir/.conf.tmp"
mv -f "$dir/.conf.tmp" "$dir/theme.conf"
chmod 644 "$dir"/{theme.conf,wallpaper.jpg} "$dir"/face.png 2>/dev/null
exit 0
