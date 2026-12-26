#!/usr/bin/env bash
# snapper-dnf.sh pre|post — called by libdnf5 actions around each dnf transaction.
# Installed to /usr/local/libexec/snapper-dnf.sh (root). The actions file is
# system/snapper.actions -> /etc/dnf/libdnf5-plugins/actions.d/snapper.actions.
#
# Always exits 0: a snapshot problem must never block a system update.
set -u

state=/run/snapper-dnf-pre-num

case "${1:-}" in
    pre)
        n=$(snapper -c root create -t pre -p -d "dnf transaction" 2>/dev/null) \
            && printf '%s\n' "$n" > "$state" \
            || echo "snapper-dnf: could not create pre snapshot" >&2
        ;;
    post)
        pre=$(cat "$state" 2>/dev/null) || exit 0
        snapper -c root create -t post --pre-number "$pre" -d "dnf transaction" \
            >/dev/null 2>&1 || echo "snapper-dnf: could not create post snapshot" >&2
        rm -f "$state"
        ;;
    *) echo "usage: snapper-dnf.sh pre|post" >&2 ;;
esac
exit 0
