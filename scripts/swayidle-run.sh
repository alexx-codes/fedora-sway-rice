#!/usr/bin/env bash
# swayidle-run.sh [--print] — start swayidle with timeouts from idle.conf.
#
# swayidle.service runs this instead of a hard-coded command line, so the
# Settings app (Startup page) can change "lock after N minutes" and "screen off
# after N minutes" without editing a systemd unit. Defaults are the original
# values (10 and 15), so with no idle.conf nothing changes.
#
# idle.conf is parsed, NEVER sourced: only lines of the exact form
#   LOCK_MINUTES=<number>
#   SCREEN_OFF_MINUTES=<number>
# are read, so a damaged or malicious file cannot run code. 0 means "never".
# Anything invalid falls back to the defaults and says so on stderr (journal).
#
#   --print   show the swayidle command that would run, then exit (for testing)
set -u

conf="${RICE_IDLE_CONF:-$HOME/.config/rice/idle.conf}"
dir="$(cd "$(dirname "$0")" && pwd)"
lock_min=10
off_min=15

read_value() {   # read_value NAME -> prints the number, or nothing if absent/invalid
    [ -r "$conf" ] || return 0
    sed -n -E "s/^${1}=([0-9]{1,3})[[:space:]]*\$/\\1/p" "$conf" | tail -n 1
}

# 10# forces decimal: "08" is an invalid octal in $(( )) (it aborts the timeout) and "010" would mean 8
v=$(read_value LOCK_MINUTES);        [ -n "$v" ] && lock_min=$((10#$v))
v=$(read_value SCREEN_OFF_MINUTES);  [ -n "$v" ] && off_min=$((10#$v))

# sanity: 0..240, and the screen may only turn off AFTER the lock has engaged
if [ "$lock_min" -gt 240 ] || [ "$off_min" -gt 240 ] ||
   { [ "$lock_min" -gt 0 ] && [ "$off_min" -gt 0 ] && [ "$off_min" -le "$lock_min" ]; }; then
    echo "swayidle-run: invalid idle.conf values (lock=$lock_min off=$off_min); using 10/15" >&2
    lock_min=10
    off_min=15
fi

args=(-w)
[ "$lock_min" -gt 0 ] && args+=(timeout $((lock_min * 60)) "$dir/lock.sh")
if [ "$off_min" -gt 0 ]; then
    args+=(timeout $((off_min * 60)) 'swaymsg "output * power off"'
           resume 'swaymsg "output * power on"')
fi
# always lock before suspend, whatever the idle settings say
# On battery only: dim after 2 minutes, screen off after 6, sleep after 15.
args+=(timeout 120 "$dir/idle-battery.sh dim" resume "$dir/idle-battery.sh undim"
       timeout 360 "$dir/idle-battery.sh off" resume 'swaymsg "output * power on"'
       timeout 900 "$dir/idle-battery.sh sleep")
args+=(before-sleep "$dir/lock.sh --pre-sleep")

if [ "${1:-}" = "--print" ]; then
    printf 'swayidle'; printf ' %q' "${args[@]}"; printf '\n'
    exit 0
fi

command -v swayidle >/dev/null 2>&1 || { echo "swayidle-run: swayidle is not installed" >&2; exit 0; }
exec swayidle "${args[@]}"
