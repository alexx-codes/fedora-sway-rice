#!/usr/bin/env bash
# notify-unit-failure.sh — desktop notification when a systemd --user unit fails.
#
# Wired in via `OnFailure=notify-failure@%n.service` on the rice-managed units
# (see systemd/notify-failure@.service). This replaces waybar's old
# `systemd-failed-units` pill: a dead service now interrupts you once, with the
# reason attached, instead of sitting as a glyph you learn to ignore.
#
# Arg 1 is the failed unit name (the template passes %I). Safe to run by hand
# for testing:  ./notify-unit-failure.sh waybar.service
set -u

unit="${1:-}"
[ -n "$unit" ] || { echo "usage: $0 <unit.service>" >&2; exit 2; }

# Don't recurse: if the notifier itself is the thing that failed, stay quiet.
case "$unit" in
    notify-failure@*) exit 0 ;;
esac

# A one-line "why": the unit's Result plus the last journal line it emitted.
result=$(systemctl --user show -p Result --value "$unit" 2>/dev/null)
lastline=$(journalctl --user -u "$unit" -n 1 -o cat --no-pager 2>/dev/null)

body="result: ${result:-unknown}"
[ -n "$lastline" ] && body="$body
$lastline"
body="$body

journalctl --user -u $unit -e"

notify-send -u critical -a "systemd" \
    -h "string:x-canonical-private-synchronous:unit-failure-$unit" \
    "Service failed: $unit" "$body" 2>/dev/null || true

# Journal trail so there's a record even if notifications are down, mirroring
# scripts/lib-notify.sh's approach.
if command -v systemd-cat >/dev/null 2>&1; then
    printf '%s failed (%s): %s\n' "$unit" "${result:-unknown}" "${lastline:-}" \
        | systemd-cat -t rice-unit-failure -p err
fi
