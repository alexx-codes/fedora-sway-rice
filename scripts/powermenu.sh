#!/usr/bin/env bash
# powermenu.sh — toggle the Quickshell power menu; if quickshell is not
# running, fall back to an equivalent rofi menu so power actions always work.
set -u

if command -v qs >/dev/null 2>&1 && qs -c rice ipc call powermenu toggle >/dev/null 2>&1; then
    exit 0
fi

choice=$(printf '%s\n' \
    "  Lock" \
    "󰍃  Logout" \
    "󰤄  Suspend" \
    "󰜉  Reboot" \
    "󰐥  Shutdown" \
    | rofi -dmenu -i -p "power" -l 5) || exit 0

case "$choice" in
    *Lock)     ~/.config/rice/scripts/lock.sh ;;
    *Logout)   swaymsg exit ;;
    # lock first, here: relying on swayidle's before-sleep hook alone suspends unlocked if swayidle is down
    *Suspend)  ~/.config/rice/scripts/lock.sh --pre-sleep && systemctl suspend ;;
    *Reboot)   systemctl reboot ;;
    *Shutdown) systemctl poweroff ;;
esac
