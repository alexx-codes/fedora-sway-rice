#!/usr/bin/env bash
# vpn.sh — Mullvad indicator for the waybar custom/vpn module.
#
#   vpn.sh watch   one JSON line per state change, for waybar's return-type json
#   vpn.sh menu    rofi panel: connection details, a working check, open the app
#
# Only Mullvad is watched. Proton VPN, OpenVPN or school tunnels do not turn
# the indicator green; they show as "not connected" here.
#
# watch is event-driven like follow-media.sh: `mullvad status listen` only
# triggers a re-read, and the state itself always comes from
# `mullvad status --json`. Nothing polls.
#
# The working check (menu only, never the bar) asks am.i.mullvad.net whether
# the request exits through a Mullvad relay. An unanswered request is reported
# as "could not verify", never as working or broken.
set -u
. "$(dirname "$0")/lib-notify.sh"

MULLVAD_APP="/opt/Mullvad VPN/mullvad-vpn"

# emit_state — print one waybar JSON line describing the current tunnel state.
emit_state() {
    local json state city host text tip cls
    json=$(mullvad status --json 2>/dev/null) || json='{"state":"error"}'
    state=$(jq -r '.state // "error"' <<<"$json" 2>/dev/null) || state=error

    case $state in
        connected)
            city=$(jq -r '.details.location.city // ""' <<<"$json")
            host=$(jq -r '.details.location.hostname // ""' <<<"$json")
            text="󰒃 Mullvad"
            tip="Mullvad: connected"$'\n'"${city:-unknown city}  ${host}"
            cls=connected ;;
        connecting|disconnecting)
            text="󰔟 Mullvad"
            tip="Mullvad: ${state}…"
            cls=connecting ;;
        *)
            text="󰦞"
            tip="Mullvad: not connected (${state})"
            cls=disconnected ;;
    esac

    jq -cn --arg text "$text" --arg tip "$tip" --arg cls "$cls" \
        '{text: $text, tooltip: $tip, class: $cls}'
}

watch_state() {
    emit_state
    while :; do
        # Each line from listen is only a trigger; emit_state re-reads the truth.
        mullvad status listen 2>/dev/null | while read -r _; do emit_state; done
        # The daemon went away or the listener exited: back off, then retry.
        sleep 5
        emit_state
    done
}

# check_exit — print the working-check verdict as one menu row.
check_exit() {
    local resp verdict
    resp=$(curl -s --max-time 5 https://am.i.mullvad.net/json 2>/dev/null)
    verdict=$(jq -r '.mullvad_exit_ip // empty' <<<"$resp" 2>/dev/null)
    case $verdict in
        true)  echo "[ok] Working: traffic exits through Mullvad" ;;
        false) echo "[!!] NOT working: traffic is bypassing the VPN" ;;
        *)     echo "[?]  Could not verify: no response from the check" ;;
    esac
}

menu() {
    local json state rows=() chosen ip proto iface city country host
    require_cmd mullvad mullvad
    require_cmd rofi rofi-wayland
    require_cmd jq jq

    json=$(mullvad status --json 2>/dev/null) || {
        notify_fail "Mullvad menu failed" "mullvad status did not respond — is the daemon running?"
        exit 1
    }
    state=$(jq -r '.state // "error"' <<<"$json")

    if [ "$state" = connected ]; then
        city=$(jq -r '.details.location.city // "unknown city"' <<<"$json")
        country=$(jq -r '.details.location.country // ""' <<<"$json")
        host=$(jq -r '.details.location.hostname // "unknown"' <<<"$json")
        ip=$(jq -r '.details.location.ipv4 // "unknown"' <<<"$json")
        proto=$(jq -r '.details.endpoint.protocol // ""' <<<"$json")
        iface=$(jq -r '.details.endpoint.tunnel_interface // ""' <<<"$json")

        rows+=("󰒃  Connected: Mullvad")
        rows+=("   Location: $city, $country")
        rows+=("   Relay: $host")
        rows+=("   Exit IP: $ip  ($proto via $iface)")
        rows+=("$(check_exit)")
    else
        rows+=("󰦞  Not connected to Mullvad ($state)")
    fi
    rows+=("   Open Mullvad app")

    chosen=$(printf '%s\n' "${rows[@]}" | rofi -dmenu -i -p "VPN" \
        -theme-str 'listview { lines: 8; }') || exit 0

    case $chosen in
        *"Open Mullvad app"*)
            [ -x "$MULLVAD_APP" ] || {
                notify_fail "Mullvad app not found" "Expected: $MULLVAD_APP"
                exit 1
            }
            setsid -f "$MULLVAD_APP" >/dev/null 2>&1 ;;
    esac
}

case ${1:-} in
    watch) watch_state ;;
    menu)  menu ;;
    *) echo "usage: $(basename "$0") watch|menu" >&2; exit 2 ;;
esac
