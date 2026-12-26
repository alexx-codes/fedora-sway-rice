#!/usr/bin/env bash
# kanshi-run.sh — start kanshi (automatic display profiles) from
# ~/.config/kanshi/config. kanshi.service runs this.
#
# kanshi not installed: say so and exit 0, so a missing package cannot cause
# a restart loop (same guard as nightlight-run.sh).
set -u

command -v kanshi >/dev/null 2>&1 || {
    echo "kanshi-run: kanshi is not installed (sudo dnf install kanshi)" >&2
    exit 0
}
exec kanshi
