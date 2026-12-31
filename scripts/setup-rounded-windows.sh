#!/usr/bin/env bash
# setup-rounded-windows.sh — put SwayFX (Sway with rounded windows) in ~/.local/opt/swayfx.
# No root, and the packaged Sway is not touched. Packages come from the SwayFX project's
# COPR and from Fedora; signatures are checked before anything is unpacked.
# Run it again to update. The last line it prints adds the login screen entry.
set -euo pipefail
out="$HOME/.local/opt/swayfx"; rel=$(rpm -E %fedora); arch=$(uname -m)
base=https://download.copr.fedorainfracloud.org/results/swayfx/swayfx
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT; mkdir "$tmp/fx" "$tmp/fedora" "$tmp/db" "$tmp/root"
curl -sfm 30 "$base/pubkey.gpg" -o "$tmp/key.gpg"; rpm --dbpath "$tmp/db" --import "$tmp/key.gpg"
(cd "$tmp/fx" && dnf -q download --repofrompath="fx,$base/fedora-$rel-$arch/" --repo=fx --setopt=fx.gpgcheck=0 --arch "$arch" swayfx scenefx)
(cd "$tmp/fedora" && dnf -q download --arch "$arch" wlroots)
rpm --dbpath "$tmp/db" -K "$tmp"/fx/*.rpm; rpm -K "$tmp"/fedora/*.rpm          # non-zero = stop
for f in "$tmp"/fx/*.rpm "$tmp"/fedora/*.rpm; do (cd "$tmp/root" && rpm2cpio "$f" | cpio -idm --quiet); done
mkdir -p "$out.new/lib"; cp "$tmp/root/usr/bin/sway" "$out.new/swayfx"
cp -P "$tmp"/root/usr/lib64/lib{scenefx,wlroots}-*.so* "$out.new/lib/"
cat >"$out.new/start" <<'S'
#!/bin/sh
# Start SwayFX; if it cannot run or rejects the config, start the normal Sway instead.
d=$(dirname "$(readlink -f "$0")"); conf=${SWAYFX_CONF:-$HOME/.config/sway/rounded.conf}
if LD_LIBRARY_PATH="$d/lib" "$d/swayfx" -C -c "$conf" >"$d/check.log" 2>&1; then
    LD_LIBRARY_PATH="$d/lib"; export LD_LIBRARY_PATH
    exec "$d/swayfx" -c "$conf"
fi
exec sway
S
chmod 755 "$out.new/start"
printf '[Desktop Entry]\nName=Sway Rounded\nComment=Sway with rounded windows (SwayFX)\nExec=%s/start\nType=Application\nDesktopNames=sway;wlroots\n' "$out" >"$out.new/sway-rounded.desktop"
LD_LIBRARY_PATH="$out.new/lib" "$out.new/swayfx" --version
rm -rf "$out.old"; [ -d "$out" ] && mv "$out" "$out.old"; mv "$out.new" "$out"; rm -rf "$out.old"
echo "Now add it to the login screen: sudo install -m644 $out/sway-rounded.desktop /usr/share/wayland-sessions/"
