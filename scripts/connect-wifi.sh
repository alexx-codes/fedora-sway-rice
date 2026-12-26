#!/usr/bin/env bash
# connect-wifi.sh — waybar network-module click. A rofi Wi-Fi picker:
# scan, pick an SSID, connect (prompting for a password only when the network
# is secured and not already saved). Adapted from ericmurphyxyz/rofi-wifi-menu,
# reworked to the house style — nmcli like toggle-wifi.sh, rofi + lib-notify
# like display-menu.sh, theme inherited from ~/.config/rofi/config.rasi like
# clipboard-pick.sh (so it tracks the palette and wallpaper re-theming).
#
# The radio on/off rows are kept from upstream so the module click is a
# complete "deal with Wi-Fi" entry point; the F8 key (toggle-wifi.sh) still
# works independently.
#
# After any successful state change it pokes waybar with SIGRTMIN+8 so the
# network module repaints at once instead of waiting out its 15s poll. That
# signal number must match "signal": 8 on the network module in
# config/waybar/config.jsonc — nothing else in the rice uses a realtime signal.
set -u
. "$(dirname "$0")/lib-notify.sh"

require_cmd nmcli NetworkManager
require_cmd rofi rofi-wayland

WAYBAR_SIGNAL=8
refresh_bar() { pkill "-RTMIN+${WAYBAR_SIGNAL}" waybar 2>/dev/null || true; }

menu() { rofi -dmenu -i "$@" -theme-str 'listview { lines: 8; }'; }

# nmcli's terse output (-t / --get-values) escapes ':' and '\' with a backslash. Undo that, or a
# network called "a:b" is looked up and connected to as "a\:b".
unescape() { sed 's/\\\(.\)/\1/g'; }

# --- radio state row ------------------------------------------------------
state=$(nmcli -t radio wifi 2>/dev/null) || {
    notify_fail "Wi-Fi menu failed" "NetworkManager is not responding."
    exit 1
}
if [ "$state" = "enabled" ]; then
    toggle="󰖪  Disable Wi-Fi"
else
    toggle="󰖩  Enable Wi-Fi"
    # Radio is off — the only useful action is to turn it back on.
    chosen=$(printf '%s\n' "$toggle" | menu -p "Wi-Fi") || exit 0
    [ "$chosen" = "$toggle" ] || exit 0
    run_or_report "Wi-Fi on" nmcli radio wifi on || exit 1
    notify-send -a network -h string:x-canonical-private-synchronous:wifi \
        -t 1500 "󰤨  Wi-Fi on" 2>/dev/null || true
    refresh_bar
    exit 0
fi

# --- scan + network list -------------------------------------------------
# Rescan in the background: a cold `nmcli device wifi rescan` blocks for
# several seconds, which reads as "the click did nothing". NetworkManager
# serves the last scan's cache to the list query below straight away, and the
# rescan refreshes it for the next open.
nmcli device wifi rescan 2>/dev/null &

mapfile -t ssids < <(
    nmcli --get-values SSID device wifi list 2>/dev/null \
        | grep -v '^$' | unescape | awk '!seen[$0]++'
)

chosen=$(printf '%s\n' "$toggle" "${ssids[@]}" | menu -selected-row 1 -p "Wi-Fi") || exit 0
[ -n "$chosen" ] || exit 0

if [ "$chosen" = "$toggle" ]; then
    run_or_report "Wi-Fi off" nmcli radio wifi off || exit 1
    notify-send -a network -h string:x-canonical-private-synchronous:wifi \
        -t 1500 "󰤮  Wi-Fi off" 2>/dev/null || true
    refresh_bar
    exit 0
fi

# --- connect -----------------------------------------------------------
ssid=$chosen

if nmcli --get-values NAME connection show 2>/dev/null | unescape | grep -qxF "$ssid"; then
    # Known connection — bring it up, no password needed.
    run_or_report "connect to $ssid" nmcli connection up id "$ssid" || exit 1
else
    # SECURITY is the last field and never holds a ':', so split on the last colon, then unescape the SSID
    security=$(nmcli -t -f SSID,SECURITY device wifi list 2>/dev/null \
        | sed -E 's/^(.*):([^:]*)$/\1\t\2/' \
        | while IFS=$'\t' read -r id sec; do
            if [ "$(printf '%s' "$id" | unescape)" = "$ssid" ]; then printf '%s\n' "$sec"; break; fi
        done)
    if [ -z "$security" ] || [ "$security" = "--" ]; then
        run_or_report "connect to $ssid" nmcli device wifi connect "$ssid" || exit 1
    else
        password=$(printf '' | menu -password -l 0 -p "Password for $ssid") || exit 0
        [ -n "$password" ] || exit 0
        # Not run_or_report: its failure message quotes the whole command line, password included, and
        # that goes to the notification daemon's history and the journal.
        if ! err=$(nmcli device wifi connect "$ssid" password "$password" 2>&1); then
            err=${err//"$password"/***}
            notify_fail "connect to $ssid failed" "${err:-nmcli failed}"
            exit 1
        fi
    fi
fi

notify-send -a network -h string:x-canonical-private-synchronous:wifi \
    -t 2000 "󰖩  Connected" "$ssid" 2>/dev/null || true
refresh_bar
