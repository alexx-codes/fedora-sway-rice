#!/usr/bin/env bash
# deploy-settings.sh - deploy ONLY the Settings app from this repo.
#
# Why: install.sh deploys the app to two places (~/.config/rice/rice_settings
# and a copy beside the launcher in ~/.local/bin). Editing either copy by hand
# silently diverges from the repo, and the launcher runs the ~/.local/bin one.
# Edit the repo, then run this. It mirrors install.sh's settings steps exactly
# and touches nothing else (no sway, waybar or systemd changes).
set -euo pipefail

repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cfg="${XDG_CONFIG_HOME:-$HOME/.config}"
bin="$HOME/.local/bin"

[ -f "$repo/settings/rice_settings/app.py" ] || {
    echo "deploy-settings: $repo/settings/rice_settings/app.py not found" >&2; exit 1; }

# Refuse to deploy code that does not even compile.
python3 -I -m py_compile "$repo"/settings/rice_settings/*.py

rm -rf "$repo/settings/rice_settings/__pycache__"
mkdir -p "$cfg/rice" "$bin"
rm -rf "$cfg/rice/rice_settings"
cp -r "$repo/settings/rice_settings" "$cfg/rice/rice_settings"

sed "s|__HOME__|$HOME|g" "$repo/settings/rice-settings" > "$bin/rice-settings"
chmod +x "$bin/rice-settings"

rm -rf "$bin/rice_settings"
cp -r "$cfg/rice/rice_settings" "$bin/rice_settings"
rm -rf "$bin/rice_settings/__pycache__" "$cfg/rice/rice_settings/__pycache__" \
       "$repo/settings/rice_settings/__pycache__"

echo "deployed Settings app from $repo/settings"
