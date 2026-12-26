#!/usr/bin/env bash
# lid.sh close|open — VM-aware lid handling.
#
# logind's default HandleLidSwitch=suspend fires unconditionally — including
# with KVM guests running, which freezes them mid-write. install.sh (with
# your consent) sets HandleLidSwitch=ignore via a logind drop-in, and sway's
# bindswitch routes the lid here instead:
#   * no VMs running  -> lock, then suspend (same behavior as before)
#   * VMs running     -> lock + screen off, NO suspend, and a notification
#                        so the choice is visible when you reopen the lid
#   * external display active (docked, clamshell) -> lock, switch the laptop
#                        panel off (DPMS), NO suspend: you keep working on
#                        the external. `open` turns the panel back on.
# Requires the drop-in to be active; without it logind suspends first and
# this script never gets a say.
set -u

running_vms() {
    virsh --connect qemu:///system list --state-running --name 2>/dev/null | sed '/^$/d'
}

# True if any non-internal output is active. No jq -> false, which keeps the
# old behavior (suspend) rather than guessing.
external_active() {
    command -v jq >/dev/null 2>&1 || return 1
    swaymsg -t get_outputs 2>/dev/null \
        | jq -e '[.[] | select(.name | test("^eDP") | not) | select(.active)] | length > 0' \
            >/dev/null 2>&1
}

case "${1:-}" in
    close)
        vms=$(running_vms)
        if [ -n "$vms" ]; then
            notify-send -u critical -a lid "Lid closed — NOT suspending" \
                "Running VMs: $(echo "$vms" | tr '\n' ' ')" 2>/dev/null || true
            "$HOME/.config/rice/scripts/lock.sh" --pre-sleep || notify-send -u critical -a lid \
                "Screen lock FAILED" "The session is not locked." 2>/dev/null || true
            swaymsg "output * power off" >/dev/null 2>&1 || true
        elif external_active; then
            notify-send -a lid "Lid closed — staying on external display" \
                "Laptop panel off until you reopen the lid." 2>/dev/null || true
            "$HOME/.config/rice/scripts/lock.sh" --pre-sleep || notify-send -u critical -a lid \
                "Screen lock FAILED" "The session is not locked." 2>/dev/null || true
            swaymsg "output eDP-1 power off" >/dev/null 2>&1 || true
        else
            # Lock here rather than trusting swayidle's before-sleep hook alone: swayidle can be stopped,
            # failed or missing, and suspending an unlocked laptop is the one thing this must never do.
            # lock.sh is a no-op when the screen is already locked, so the hook finding it locked is fine.
            if "$HOME/.config/rice/scripts/lock.sh" --pre-sleep; then
                systemctl suspend
            else
                notify-send -u critical -a lid "Lid closed — NOT suspending" \
                    "The screen could not be locked, so the laptop stays awake." 2>/dev/null || true
            fi
        fi
        ;;
    open)
        swaymsg "output * power on" >/dev/null 2>&1 || true
        ;;
    *) echo "usage: lid.sh close|open" >&2; exit 2 ;;
esac
