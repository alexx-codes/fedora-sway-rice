#!/usr/bin/env bash
# idle-battery.sh dim|undim|off|sleep — extra idle steps that only happen on battery.
# Called by swayidle (see swayidle-run.sh). Plugged in, dim/off/sleep do nothing.
# "Stay awake" and playing video stop swayidle itself, so they stop these too.
set -u
saved="${XDG_RUNTIME_DIR:-/tmp}/rice-dimmed"
on_battery() {
    local s found=1
    for s in "${BATTERY_SYSFS:-/sys/class/power_supply}"/*; do
        [ "$(cat "$s/type" 2>/dev/null)" = Mains ] || continue
        [ "$(cat "$s/online" 2>/dev/null)" = 1 ] && return 1
        found=0
    done
    return $found          # no charger information: assume plugged in
}
case "${1:-}" in
    undim)  [ -s "$saved" ] || exit 0
            brightnessctl -q -c backlight set "$(cat "$saved")"; rm -f "$saved" ;;
    dim)    on_battery && [ ! -s "$saved" ] || exit 0
            now=$(brightnessctl -c backlight get) && max=$(brightnessctl -c backlight max) || exit 0
            low=$((max / 10)); [ "$now" -gt "$low" ] || exit 0
            echo "$now" >"$saved"; brightnessctl -q -c backlight set "$low" ;;
    off)    on_battery && swaymsg "output * power off" ;;
    sleep)  on_battery || exit 0
            playerctl -a status 2>/dev/null | grep -qx Playing && exit 0      # music keeps going
            systemctl suspend ;;
    *) echo "usage: idle-battery.sh dim|undim|off|sleep" >&2; exit 2 ;;
esac
exit 0
