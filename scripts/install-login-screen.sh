#!/usr/bin/env bash
# install-login-screen.sh — make Glasswing the SDDM login screen.
#   sudo install-login-screen.sh          install, or update
#   sudo install-login-screen.sh --undo   go back to the theme you had before
#   install-login-screen.sh --build DIR   only assemble the theme in DIR (no root)
#
# Never restarts SDDM: that would end your session. It shows at the next boot.
# The old theme stays installed; one file in /etc/sddm.conf.d switches over.
set -eu
conf=/etc/sddm.conf.d/zz-glasswing.conf
owner="${SUDO_USER:-$(id -un)}"
home=$(getent passwd "$owner" | cut -d: -f6)
qs="${GLASSWING_DIR:-$home/.config/quickshell/glasswing}"
src="${GLASSWING_LOGIN:-$home/.config/rice/sddm/glasswing}"

build() {
    mkdir -p "$1/fonts" "$1/user" "$1/macshell"
    cp "$src"/{Main,Theme}.qml "$src"/{metadata.desktop,theme.conf,qmldir} "$1/"
    cp "$qs"/{Glass,Label,Btn,Rounded}.qml "$1/"
    cp "$qs"/macshell/{LICENSE,README.md,CornerBorder.qml,MorphText.qml,liquidglass.frag.qsb,glasstext.frag.qsb} "$1/macshell/"
    ln -sfn user/theme.conf "$1/theme.conf.user"
    # Your own copies of San Francisco, if you have them. Without them it uses the system font.
    local f=$home/.local/share/fonts/sf-pro icons p
    for p in text-medium:Text-Medium text-semibold:Text-Semibold text-bold:Text-Bold display-bold:Display-Bold; do
        [ ! -f "$f/SF-Pro-${p#*:}.otf" ] || cp "$f/SF-Pro-${p#*:}.otf" "$1/fonts/${p%%:*}.otf"
    done
    icons=$(HOME=$home fc-match -f '%{file}' 'JetBrainsMono Nerd Font:style=Regular')
    [ ! -f "$icons" ] || cp "$icons" "$1/fonts/icons.ttf"
}

case "${1:-}" in
    --build) build "${2:?folder}"; exit ;;
    --undo)
        [ "$(id -u)" = 0 ] || { echo "Run this with sudo."; exit 1; }
        rm -f /etc/sddm.conf.d/zz-glasswing.conf
        echo "Done. Your previous login screen is back from the next boot."
        exit ;;
    "") ;;
    *) sed -n '2,5p' "$0"; exit 2 ;;
esac

[ "$(id -u)" = 0 ] || { echo "Run this with sudo."; exit 1; }
[ "$owner" != root ] || { echo "Run this with sudo from your own account."; exit 1; }
new=/usr/share/sddm/themes/.glasswing-new          # built here, then swapped in
rm -rf /usr/share/sddm/themes/.glasswing-new /usr/share/sddm/themes/.glasswing-old
mkdir "$new"
build "$new"
chown -R root:root "$new"; chmod -R u=rwX,go=rX "$new"
chown "$owner" "$new/user"                    # only the picture, colour and wallpaper copies
runuser -u "$owner" -- env HOME="$home" "$home/.config/rice/scripts/sync-login-screen.sh" "$new/user"
for f in Main.qml Theme.qml Glass.qml macshell/glasstext.frag.qsb user/wallpaper.jpg; do
    [ -s "$new/$f" ] || { echo "Missing $f. Nothing was changed."; exit 1; }
done
[ ! -d /usr/share/sddm/themes/glasswing ] || mv /usr/share/sddm/themes/glasswing /usr/share/sddm/themes/.glasswing-old
mv "$new" /usr/share/sddm/themes/glasswing
rm -rf /usr/share/sddm/themes/.glasswing-old
# The on-screen keyboard would pop up over this theme, so it is off here.
printf '# Written by install-login-screen.sh. Delete this file to go back.\n[General]\nInputMethod=\n\n[Theme]\nCurrent=glasswing\n' >"$conf"
chmod 644 "$conf"
if command -v restorecon >/dev/null; then restorecon -RF /usr/share/sddm/themes/glasswing "$conf"; fi
echo "Installed. You will see it the next time you restart."
echo "To go back: sudo $0 --undo"
