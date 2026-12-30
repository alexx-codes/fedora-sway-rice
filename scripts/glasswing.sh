#!/usr/bin/env bash
# glasswing.sh controls|study|study-edit — open a Glasswing panel, and say so
# when its service is not running instead of silently doing nothing.
set -u
. "$(dirname "$0")/lib-notify.sh"
dir="$HOME/.config/quickshell/glasswing"
case "${1:-}" in
    controls)   file=shell; call=(controls toggle) ;;
    study)      file=study; call=(study toggle) ;;
    study-edit) file=study; call=(study edit) ;;
    *) echo "usage: glasswing.sh controls|study|study-edit" >&2; exit 2 ;;
esac
require_cmd qs quickshell
qs -p "$dir/$file.qml" ipc call "${call[@]}" >/dev/null 2>&1 && exit 0
unit=glasswing-$file.service
notify_fail "$unit is not responding" "Restart it with: systemctl --user restart $unit"
exit 1
