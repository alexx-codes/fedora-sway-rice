#!/usr/bin/env bash
# lock.sh [--pre-sleep] — the one place that knows how to lock the screen.
#
# Every lock trigger goes through here: $mod+Shift+x and XF86ScreenSaver
# (keybinds.tsv), swayidle's idle timeout and before-sleep hook
# (systemd/swayidle.service), the lid handler (lid.sh) and the power menu
# (powermenu.sh). Change the locker in one place, not six.
#
# Preferred locker: hyprlock (Catppuccin Mocha, config/hypr/hyprlock.conf) —
# blurred wallpaper + clock/date the reference design needs. It is only in the
# dtutila/hyprland COPR, which can lag a new Fedora, so swaylock stays installed
# as the fallback: still locks, just without the blur/clock. Both speak
# ext-session-lock-v1 and work under Sway.
#
#   (no args)     lock now, foreground until unlocked. Right for a keybind and
#                 for swayidle's idle `timeout`.
#   --pre-sleep   start the locker, wait for it to grab the screen, then return
#                 so systemd can keep suspending. Used by swayidle's
#                 `before-sleep`: hyprlock has no daemonize, so a foreground
#                 call there would block the suspend until you unlocked.
#
# Guard rails, because a lock that silently does nothing is how you walk away
# from an unlocked laptop:
#   * no locker at all -> visible notification + exit non-zero, so before-sleep
#                         does NOT suspend on top of an unlocked session.
#   * already locked    -> no-op success (timeout and before-sleep can fire
#                          back to back).
set -u
. "$(dirname "$0")/lib-notify.sh"

# Already up? (either locker)
if pidof hyprlock >/dev/null 2>&1 || pidof swaylock >/dev/null 2>&1; then
    exit 0
fi

locker=""
if command -v hyprlock >/dev/null 2>&1; then
    locker=hyprlock
elif command -v swaylock >/dev/null 2>&1; then
    locker=swaylock
else
    notify_fail "Screen lock failed: no locker installed" \
        "Install hyprlock: sudo dnf copr enable dtutila/hyprland && sudo dnf install hyprlock (or: sudo dnf install swaylock)"
    exit 127
fi

if [ "${1:-}" = "--pre-sleep" ]; then
    case "$locker" in
        swaylock)
            # -f daemonizes only after the lock surface is up.
            exec swaylock -f
            ;;
        hyprlock)
            hyprlock &
            for _ in $(seq 1 20); do
                pidof hyprlock >/dev/null 2>&1 && break
                sleep 0.1
            done
            sleep 0.3
            ;;
    esac
    exit 0
fi

case "$locker" in
    swaylock) exec swaylock -f ;;
    hyprlock) exec hyprlock ;;
esac
