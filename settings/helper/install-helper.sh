#!/usr/bin/env bash
# install-helper.sh — install the Settings app's tiny root helper. Run it yourself:
#     sudo bash settings/helper/install-helper.sh
# It does exactly three things and prints each one:
#   1. copies rice-settings-helper to /usr/local/libexec/ (root-owned, mode 755)
#   2. installs the polkit policy dev.rice.settings.helper to /usr/share/polkit-1/actions/
#   3. restores SELinux labels on both files (if restorecon exists)
# It changes nothing else. Undo with uninstall-helper.sh.
set -eu
[ "$(id -u)" -eq 0 ] || { echo "Run with sudo:  sudo bash $0" >&2; exit 1; }
here="$(cd "$(dirname "$0")" && pwd)"
helper=/usr/local/libexec/rice-settings-helper
policy=/usr/share/polkit-1/actions/dev.rice.settings.helper.policy
python3 -I -c "import ast,sys; ast.parse(open(sys.argv[1]).read())" "$here/rice-settings-helper"
xmllint --noout "$here/dev.rice.settings.helper.policy" 2>/dev/null || true
install -d -m 755 -o root -g root /usr/local/libexec
install -m 755 -o root -g root "$here/rice-settings-helper" "$helper";                       echo "installed $helper"
install -m 644 -o root -g root "$here/dev.rice.settings.helper.policy" "$policy";            echo "installed $policy"
command -v restorecon >/dev/null 2>&1 && restorecon -v "$helper" "$policy" || true
"$helper" --version | sed 's/^/helper version: /'
pkaction --action-id dev.rice.settings.helper >/dev/null && echo "polkit action registered: dev.rice.settings.helper"
echo "Done. Settings > Power > Charge limit can now ask for your password."
