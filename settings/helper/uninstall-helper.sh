#!/usr/bin/env bash
# uninstall-helper.sh — remove the Settings app's root helper. Run with sudo.
# Removes the helper and polkit policy. Leaves /etc/tlp.d/90-rice-battery.conf alone
# (your charge limit stays) unless you pass --remove-limit.
set -eu
[ "$(id -u)" -eq 0 ] || { echo "Run with sudo:  sudo bash $0" >&2; exit 1; }
rm -fv /usr/local/libexec/rice-settings-helper /usr/share/polkit-1/actions/dev.rice.settings.helper.policy
if [ "${1:-}" = "--remove-limit" ]; then rm -fv /etc/tlp.d/90-rice-battery.conf; echo "Limit removed from config; run 'sudo tlp start' or reboot for full charging."; fi
echo "Helper removed."
