#!/usr/bin/env bash
# follow-media.sh — event-driven "now playing" text for waybar's custom/media.
#
# Why this exists: waybar's built-in `mpris` module segfaults on
# waybar-0.15.0 (Fedora 44) every time a player stops or exits — onPlayerStop()
# touches a GTK widget from the playerctl D-Bus callback, off the main thread.
# Fixed on waybar master (issue #5124), unreleased. Until a fixed package
# ships, the media island gets its text from `playerctl --follow` through this
# script instead.
#
# Output contract: one line of waybar JSON per state change, on stdout.
#   playing / paused -> {"text":"Artist - Title","class":"playing|paused",...}
#   no player        -> {"text":""}   (a custom/* module with empty text
#                                      renders nothing, so the island vanishes)
# It never leaves a stale track on the bar: when the last player exits
# `playerctl --follow` prints an empty line (verified), and that maps to
# {"text":""} here.
#
# Cost: no polling. `playerctl --follow` blocks on D-Bus and wakes only on a
# real change; with no player running it just waits.
set -u

# US (0x1f) between fields — it cannot occur in a track tag, so a title full
# of punctuation still parses. Keep in step with the read below.
readonly FS=$'\x1f'
readonly FMT="{{status}}${FS}{{playerName}}${FS}{{artist}}${FS}{{title}}${FS}{{album}}"

# No playerctl -> a permanently empty module, not a script that exits and
# leaves waybar re-spawning a missing exec.
if ! command -v playerctl >/dev/null 2>&1; then
    printf '{"text":""}\n'
    exec sleep infinity
fi

# JSON string escape for one field: backslash and double-quote only. The
# fields are plain text tags; waybar's own "escape": true handles Pango markup
# in the result. Newlines are folded to \n afterwards, in emit(), so the
# order (escape \ and " first, then build \n separators) stays correct.
esc() { printf '%s' "${1-}" | sed 's/\\/\\\\/g; s/"/\\"/g'; }

emit() { # emit <status> <player> <artist> <title> <album>
    local status="${1-}" player artist title album

    if [ -z "${2-}" ] || { [ -z "${3-}" ] && [ -z "${4-}" ]; }; then
        printf '{"text":""}\n'
        return
    fi
    player=$(esc "${2-}"); artist=$(esc "${3-}")
    title=$(esc "${4-}");  album=$(esc "${5-}")

    local cls text tip
    case "$status" in
        Playing) cls="playing" ;;
        Paused)  cls="paused" ;;
        *)       cls="stopped" ;;
    esac

    if [ -n "$artist" ] && [ -n "$title" ]; then
        text="$artist - $title"
    else
        text="$artist$title"
    fi

    tip="$player — ${status:-Unknown}"
    [ -n "$artist" ] && tip+=$'\n'"$artist"
    [ -n "$title" ]  && tip+=$'\n'"$title"
    [ -n "$album" ]  && tip+=$'\n'"$album"
    tip=${tip//$'\n'/\\n}   # real newline -> the two chars backslash-n for JSON

    printf '{"text":"%s","alt":"%s","class":"%s","tooltip":"%s"}\n' \
        "$text" "$cls" "$cls" "$tip"
}

# Clean initial state before the first event arrives (playerctl prints nothing
# until something changes, and with no player that could be a long wait).
printf '{"text":""}\n'

while :; do
    playerctl metadata --follow --format "$FMT" 2>/dev/null |
        while IFS="$FS" read -r status player artist title album; do
            emit "$status" "$player" "$artist" "$title" "$album"
        done

    # playerctl exited (D-Bus restart, session teardown race). Clear the island
    # so the last line doesn't freeze on the bar, then reconnect.
    printf '{"text":""}\n'
    sleep 2
done
