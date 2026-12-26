#!/usr/bin/env bash
# nightlight-run.sh [--print] — start wlsunset (warm screen at night) from nightlight.conf.
#
# nightlight.service runs this. The Settings app (Night light page) writes
# ~/.config/rice/nightlight.conf. The file is parsed, NEVER sourced: only these
# exact line forms are read, so a damaged or malicious file cannot run code:
#   NIGHT_TEMP=<1000..6500>   colour temperature at night, kelvin (lower = warmer)
#   SUNSET=HH:MM              when the screen starts turning warm
#   SUNRISE=HH:MM             when it returns to normal
# Defaults: 3400 K, 20:00 -> 07:00. Invalid values fall back to the defaults
# and say so on stderr (journal). wlsunset not installed: say so and exit 0
# (so a missing package never causes a restart loop).
#   --print   show the wlsunset command that would run, then exit (for testing)
set -u

conf="${RICE_NIGHTLIGHT_CONF:-$HOME/.config/rice/nightlight.conf}"
temp=3400; sunset="20:00"; sunrise="07:00"

read_value() {   # read_value NAME REGEX -> last matching value, or nothing
    [ -r "$conf" ] || return 0
    sed -n -E "s/^${1}=(${2})[[:space:]]*\$/\\1/p" "$conf" | tail -n 1
}
hhmm='([01][0-9]|2[0-3]):[0-5][0-9]'
v=$(read_value NIGHT_TEMP '[0-9]{4}');  [ -n "$v" ] && temp=$v
v=$(read_value SUNSET "$hhmm");         [ -n "$v" ] && sunset=$v
v=$(read_value SUNRISE "$hhmm");        [ -n "$v" ] && sunrise=$v

if [ "$((10#$temp))" -lt 1000 ] || [ "$((10#$temp))" -gt 6500 ] || [ "$sunset" = "$sunrise" ]; then
    echo "nightlight-run: invalid nightlight.conf values; using defaults" >&2
    temp=3400; sunset="20:00"; sunrise="07:00"
fi
temp=$((10#$temp))

# wlsunset needs high temp strictly above low temp, so 6500 night (= no change) uses 6501 by day.
high=6500; [ "$temp" -ge "$high" ] && high=$((temp + 1))
args=(-t "$temp" -T "$high" -S "$sunrise" -s "$sunset")

if [ "${1:-}" = "--print" ]; then
    printf 'wlsunset'; printf ' %q' "${args[@]}"; printf '\n'
    exit 0
fi
command -v wlsunset >/dev/null 2>&1 || { echo "nightlight-run: wlsunset is not installed (sudo dnf install wlsunset)" >&2; exit 0; }
exec wlsunset "${args[@]}"
