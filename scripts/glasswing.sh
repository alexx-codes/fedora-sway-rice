#!/usr/bin/env bash
# glasswing.sh launcher|controls|study|study-edit — open a Glasswing panel, and say so
# when its service is not running instead of silently doing nothing.
set -u
. "$(dirname "$0")/lib-notify.sh"
dir="$HOME/.config/quickshell/glasswing"
case "${1:-}" in
    launcher)   file=shell; call=(launcher toggle) ;;
    controls)   file=shell; call=(controls toggle) ;;
    study)      file=study; call=(study toggle) ;;
    study-edit) file=study; call=(study edit) ;;
    *) echo "usage: glasswing.sh launcher|controls|study|study-edit" >&2; exit 2 ;;
esac
[ "$1" = launcher ] || require_cmd qs quickshell
qs -p "$dir/$file.qml" ipc call "${call[@]}" >/dev/null 2>&1 && exit 0
# The launcher must always open something.
[ "$1" = launcher ] && command -v rofi >/dev/null && exec rofi -show drun
unit=glasswing-$file.service
notify_fail "$unit is not responding" "Restart it with: systemctl --user restart $unit"
exit 1
