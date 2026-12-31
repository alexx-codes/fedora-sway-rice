#!/usr/bin/env bash
# lock.sh [--pre-sleep] — the one place that knows how to lock the screen.
#
# Every lock trigger goes through here: $mod+Shift+x and XF86ScreenSaver
# (keybinds.tsv), swayidle's idle timeout and before-sleep hook
# (systemd/swayidle.service), the lid handler (lid.sh) and the power menu
# (powermenu.sh). Change the locker in one place, not six.
#
# Lockers, in order: the Glasswing lock screen (Quickshell,
# config/quickshell/glasswing/lock.qml), then hyprlock, then swaylock. All speak
# ext-session-lock-v1. If one never covers the screen, or dies without a
# successful unlock, the next one takes over. The compositor keeps the session
# locked in between, so a crash never exposes the desktop.
#
# Stuck on a broken lock screen? Ctrl+Alt+F3, log in, `pkill -f glasswing/lock.qml`:
# hyprlock takes its place.
#
#   (no args)     lock now, foreground until unlocked. Right for a keybind and
#                 for swayidle's idle `timeout`.
#   --pre-sleep   start the locker, wait for it to grab the screen, then return
#                 so systemd can keep suspending. Used by swayidle's
#                 `before-sleep`: a foreground call there would block the
#                 suspend until you unlocked.
#
# Guard rails, because a lock that silently does nothing is how you walk away
# from an unlocked laptop:
#   * no locker at all -> visible notification + exit non-zero, so before-sleep
#                         does NOT suspend on top of an unlocked session.
#   * already locked    -> no-op success (timeout and before-sleep can fire
#                          back to back).
set -u
. "$(dirname "$0")/lib-notify.sh"

glass="${GLASSWING_DIR:-$HOME/.config/quickshell/glasswing}/lock.qml"
run="${XDG_RUNTIME_DIR:?}/glasswing-lock-${WAYLAND_DISPLAY:-none}"
state="$run.state"          # "locked" once the compositor confirms, "unlocked" after a good login

is() { [ "$(cat "$state" 2>/dev/null)" = "$1" ]; }

# Wait up to $1 tenths of a second for the screen to be covered; $2 is the locker's pid.
covered() {
    local i
    for ((i = 0; i < $1; i++)); do
        is locked && return 0
        [ -z "${2:-}" ] || kill -0 "$2" 2>/dev/null || return 1
        sleep 0.1
    done
    return 1
}

# Runs lockers one after another until one of them ends in a real unlock.
supervise() {
    exec 9>"$run.lock"
    flock -n 9 || return 0                    # somebody is already on it
    # Lockers are started without fd 9: a helper they leave behind must never
    # hold this lock, or every later lock would silently do nothing.
    rm -f "$state"
    if command -v qs >/dev/null 2>&1 && [ -f "$glass" ]; then
        qs -p "$glass" >/dev/null 2>&1 9>&- &
        local pid=$!
        covered 25 "$pid" || is unlocked || kill -9 "$pid" 2>/dev/null
        wait "$pid" 2>/dev/null
        # Its fingerprint helper (same command line) can outlive it and keep the
        # reader busy for the next locker, or for sudo.
        pkill -KILL -U "$UID" -xf "qs -p $glass" 2>/dev/null
        is unlocked && return 0
    fi
    local l
    for l in hyprlock swaylock; do
        command -v "$l" >/dev/null 2>&1 || continue
        "$l" >/dev/null 2>&1 9>&- &
        local pid=$!
        sleep 0.4
        kill -0 "$pid" 2>/dev/null && echo locked >"$state"
        wait "$pid" && { echo unlocked >"$state"; return 0; }
    done
    rm -f "$state"
    notify_fail "Screen lock failed" "No screen locker could start. Your screen is NOT locked."
    return 127
}

if [ "${1:-}" = "--supervise" ]; then
    supervise
    exit
fi

# Already up, started by hand?
if [ "${1:-}" != "--pre-sleep" ] || ! is locked; then
    if pidof hyprlock >/dev/null 2>&1 || pidof swaylock >/dev/null 2>&1; then
        exit 0
    fi
fi

# Its own scope: restarting swayidle or the desktop must not kill the locker.
cmd=("$(readlink -f "$0")" --supervise)
if systemd-run --user --scope --collect --quiet true 2>/dev/null; then
    cmd=(systemd-run --user --scope --collect --quiet -- "${cmd[@]}")
fi

if [ "${1:-}" = "--pre-sleep" ]; then
    # Free lock file means nobody is locking right now, so an old state is stale.
    (exec 9>"$run.lock"; flock -n 9 && rm -f "$state")
    setsid "${cmd[@]}" >/dev/null 2>&1 9>&- &
    covered 45 && exit 0                      # logind gives us 5 seconds
    notify_fail "Screen lock failed" "The screen could not be locked before sleep."
    exit 1
fi
exec "${cmd[@]}"
