#!/usr/bin/env bash
# One-time setup for the image browser's "Cut out background on add" switch.
# Makes a private Python venv with rembg and downloads the anime model (about 800 MB in all)
# into ~/.local/share/rice/rembg. Nothing else on the system is touched; delete that folder to undo.
# Manual only: nothing here runs on its own.
set -euo pipefail
venv="${RICE_REMBG_VENV:-$HOME/.local/share/rice/rembg}"

if [ -x "$venv/bin/rembg" ]; then
    echo "already set up: $venv"; exit 0
fi
command -v python3 >/dev/null || { echo "python3 is required" >&2; exit 1; }
echo "This downloads rembg, onnxruntime and the isnet-anime model (~800 MB) into $venv"
read -r -p "Continue? [y/N] " ans
[ "${ans:-n}" = y ] || [ "${ans:-n}" = Y ] || { echo "cancelled"; exit 1; }

python3 -m venv "$venv"
"$venv/bin/pip" install --quiet --upgrade pip
"$venv/bin/pip" install --quiet "rembg[cpu,cli]"
# fetch the model now instead of on the first click
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
printf 'P3 1 1 255 255 255 255\n' > "$tmp/in.ppm"
"$venv/bin/rembg" i -m isnet-anime "$tmp/in.ppm" "$tmp/out.png" >/dev/null 2>&1 || true
echo "done. Restart the image browser (Quit, then Super+Ctrl+B); the 'Cut out background on add' pill will be live."
