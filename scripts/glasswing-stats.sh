#!/usr/bin/env bash
# glasswing-stats.sh — one JSON line every 2s: CPU temperature, disk use, download
# speed. Runs only while the quick controls panel is open.
set -u
zone=""
for z in /sys/class/thermal/thermal_zone*; do
    [ "$(cat "$z/type" 2>/dev/null)" = x86_pkg_temp ] && zone="$z/temp" && break
done
received() { awk -F'[: ]+' 'NR>2 && $2 !~ /^(lo|tun|wg|virbr|vnet|docker|br-|veth)/ {s+=$3} END {printf "%d", s}' <(sed 's/^ */ /' /proc/net/dev); }
last=$(received)
while :; do
    sleep "${gap:-0.5}"
    now=$(received)
    printf '{"temp":%d,"disk":%d,"down":%d}\n' "$(( $(cat "$zone" 2>/dev/null || echo 0) / 1000 ))" \
        "$(df --output=pcent / | tail -n1 | tr -dc 0-9)" "$(awk -v a="$last" -v b="$now" -v g="${gap:-0.5}" 'BEGIN {printf "%d", (b-a)/g}')" || exit 0
    last=$now; gap=2
done
