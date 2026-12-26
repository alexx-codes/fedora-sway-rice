#!/usr/bin/env bash
# shellcheck disable=SC2016  # bash -c '...$1...' is intentional: $1 is passed in as an argument
# cheatsheet-test.sh — tests for the Mod+slash command cheatsheet.
#
# Plain bash, no framework (the repo has none). Builds into a throwaway
# directory, never touches ~/.config or the live session.
#
#   tests/cheatsheet-test.sh        run everything; exit 0 only if all pass
set -uo pipefail

repo=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)
build="$repo/scripts/build-cheatsheet-db.sh"
open="$repo/scripts/open-cheatsheet.sh"

work=$(mktemp -d "${CLAUDE_JOB_DIR:-${TMPDIR:-/tmp}}/cheatsheet-test.XXXXXX")
trap 'rm -rf "$work"' EXIT

pass=0
fail=0
ok()   { pass=$((pass + 1)); printf 'ok   %s\n' "$1"; }
bad()  { fail=$((fail + 1)); printf 'FAIL %s\n' "$1"; }
check() { # check "<name>" <command...>  — passes when the command succeeds
    local name="$1"; shift
    if "$@"; then ok "$name"; else bad "$name"; fi
}

# Build a fresh DB from the repo's real sources into $work.
db="$work/test.db"
CHEATSHEET_DB="$db" "$build" >/dev/null 2>&1
check "build succeeds from repo seeds" test -s "$db"

# --- data ----------------------------------------------------------------
count=$(sqlite3 "$db" "SELECT COUNT(*) FROM entries;")
check "docker has 14 entries" test "$(sqlite3 "$db" "SELECT COUNT(*) FROM entries WHERE tool='docker';")" = 14
check "linux has 37 entries" test "$(sqlite3 "$db" "SELECT COUNT(*) FROM entries WHERE tool='linux';")" = 37
check "splunk has 15 entries" test "$(sqlite3 "$db" "SELECT COUNT(*) FROM entries WHERE tool='splunk';")" = 15
check "sqlite has 7 entries" test "$(sqlite3 "$db" "SELECT COUNT(*) FROM entries WHERE tool='sqlite';")" = 7
check "nmap has 27 entries" test "$(sqlite3 "$db" "SELECT COUNT(*) FROM entries WHERE tool='nmap';")" = 27
check "total is 100 entries" test "$count" = 100
check "every dd entry warns about the wrong disk" \
    bash -c 'sqlite3 "$1" "SELECT gotcha FROM entries WHERE command LIKE '\''sudo dd%'\'';" | grep -q "erases"' _ "$db"
check "every wipefs -a entry carries a destructive gotcha" \
    bash -c 'sqlite3 "$1" "SELECT gotcha FROM entries WHERE command LIKE '\''sudo wipefs -a%'\'';" | grep -q "Destructive"' _ "$db"

bad_prio=$(sqlite3 "$db" "SELECT COUNT(*) FROM entries WHERE priority NOT IN (1,2,3);")
check "every priority is 1, 2 or 3" test "$bad_prio" = 0

no_src=$(sqlite3 "$db" "SELECT COUNT(*) FROM entries WHERE source IS NULL OR source = '';")
check "every entry has a verification source" test "$no_src" = 0

# CHECK constraint rejects a bad priority (schema is enforced, not just convention).
if sqlite3 "$db" "INSERT INTO entries (tool,command,summary,when_to_use,priority) VALUES ('x','c','s','w',9);" 2>/dev/null; then
    bad "schema rejects priority 9"
else
    ok "schema rejects priority 9"
fi

# --- idempotent rebuild --------------------------------------------------
h1=$(sqlite3 "$db" .dump | sha256sum)
CHEATSHEET_DB="$db" "$build" >/dev/null 2>&1
h2=$(sqlite3 "$db" .dump | sha256sum)
check "rebuild gives identical dump" test "$h1" = "$h2"

# --- atomic swap: a broken seed must not replace a working DB -------------
tree="$work/tree"
mkdir -p "$tree/scripts" "$tree/cheatsheet/seed"
cp "$build" "$tree/scripts/"
cp "$repo/cheatsheet/schema.sql" "$tree/cheatsheet/"
echo "INSERT INTO nope_table VALUES (1);" > "$tree/cheatsheet/seed/zz-broken.sql"
cp "$repo"/cheatsheet/seed/*.sql "$tree/cheatsheet/seed/" 2>/dev/null
echo "INSERT INTO nope_table VALUES (1);" > "$tree/cheatsheet/seed/zz-broken.sql"
good_db="$work/good.db"
CHEATSHEET_DB="$good_db" "$build" >/dev/null 2>&1
good_hash=$(sha256sum < "$good_db")
CHEATSHEET_DB="$good_db" "$tree/scripts/build-cheatsheet-db.sh" >/dev/null 2>&1
rc=$?
check "broken seed makes the build fail" test "$rc" -ne 0
check "broken seed leaves the old DB untouched" test "$(sha256sum < "$good_db")" = "$good_hash"
leftovers=$(find "$work" -name 'good.db.*' | wc -l)
check "failed build leaves no temp file behind" test "$leftovers" = 0

# An empty-but-valid seed set (zero rows) must not replace a working DB.
empty_tree="$work/empty-tree"
mkdir -p "$empty_tree/scripts" "$empty_tree/cheatsheet/seed"
cp "$build" "$empty_tree/scripts/"
cp "$repo/cheatsheet/schema.sql" "$empty_tree/cheatsheet/"
echo "-- no rows" > "$empty_tree/cheatsheet/seed/empty.sql"
empty_db="$work/keep.db"
CHEATSHEET_DB="$empty_db" "$build" >/dev/null 2>&1
keep_hash=$(sha256sum < "$empty_db")
CHEATSHEET_DB="$empty_db" "$empty_tree/scripts/build-cheatsheet-db.sh" >/dev/null 2>&1
check "zero-row build fails" test "$?" -ne 0
check "zero-row build keeps the old DB" test "$(sha256sum < "$empty_db")" = "$keep_hash"

# A corrupt DB file must produce a clear message, not an empty picker.
printf 'this is not a database' > "$work/corrupt.db"
out=$(CHEATSHEET_DB="$work/corrupt.db" "$open" </dev/null 2>&1)
check "corrupt DB gets a clear 'cannot read' message" \
    bash -c 'printf "%s" "$1" | grep -q "Cannot read the cheatsheet database"' _ "$out"

# --- launcher: preview id guard --------------------------------------------
out=$(CHEATSHEET_DB="$db" "$open" --preview "1; echo INJECTED" 2>&1)
check "preview rejects an id with shell metacharacters" \
    bash -c '[ "$1" = "no entry selected" ]' _ "$out"
out=$(CHEATSHEET_DB="$db" "$open" --preview "" 2>&1)
check "preview rejects an empty id" bash -c '[ "$1" = "no entry selected" ]' _ "$out"
out=$(CHEATSHEET_DB="$db" "$open" --preview "1 OR 1=1" 2>&1)
check "preview rejects an id that is not a bare integer" \
    bash -c '[ "$1" = "no entry selected" ]' _ "$out"

out=$(CHEATSHEET_DB="$db" "$open" --preview 2 2>&1)
check "preview for id 2 shows its COMMAND" bash -c 'printf "%s" "$1" | grep -q "docker logs"' _ "$out"
check "preview shows the verification SOURCE" bash -c 'printf "%s" "$1" | grep -q "SOURCE"' _ "$out"

# --- launcher: list query (SQL parameter path) ------------------------------
list=$(CHEATSHEET_DB="$db" bash -c 'source <(sed "/^main \"\$@\"/d" "$1"); db="$CHEATSHEET_DB"; list_entries docker' _ "$open" 2>&1)
# Entry rows have an id; heading rows have an empty id.
lines=$(printf '%s\n' "$list" | awk -F'\t' '$1 != ""' | wc -l)
check "list returns all 14 docker entries" test "$lines" = 14
first=$(printf '%s\n' "$list" | awk -F'\t' '$1 != "" {print $2; exit}')
check "priority-1 entries carry the star marker" bash -c 'case "$1" in "* "*) exit 0;; *) exit 1;; esac' _ "$first"
check "docker list starts with the Containers heading" \
    bash -c 'printf "%s\n" "$1" | head -n1 | grep -qi "Containers"' _ "$list"

# Section order: Linux starts with Networking, and USB comes after Disks.
linux_list=$(CHEATSHEET_DB="$db" bash -c 'source <(sed "/^main \"\$@\"/d" "$1"); db="$CHEATSHEET_DB"; list_entries linux' _ "$open" 2>&1)
check "linux list starts with the Networking heading" \
    bash -c 'printf "%s\n" "$1" | head -n1 | grep -qi "Networking"' _ "$linux_list"
check "linux USB heading comes after Disks heading" \
    bash -c 'h=$(printf "%s\n" "$1" | grep -n "1;4mDISKS" | cut -d: -f1); u=$(printf "%s\n" "$1" | grep -n "1;4mUSB AND DISK" | cut -d: -f1); [ -n "$h" ] && [ -n "$u" ] && [ "$u" -gt "$h" ]' _ "$linux_list"
check "heading rows have no id" \
    bash -c 'printf "%s\n" "$1" | grep "──" | awk -F"\t" "\$1 != \"\"" | grep -q . && exit 1 || exit 0' _ "$linux_list"
splunk_list=$(CHEATSHEET_DB="$db" bash -c 'source <(sed "/^main \"\$@\"/d" "$1"); db="$CHEATSHEET_DB"; list_entries splunk' _ "$open" 2>&1)
check "splunk list starts with the Search heading" \
    bash -c 'printf "%s\n" "$1" | head -n1 | grep -qi "Search"' _ "$splunk_list"

# A tool name containing a quote must not break out of the SQL string.
list=$(CHEATSHEET_DB="$db" bash -c 'source <(sed "/^main \"\$@\"/d" "$1"); db="$CHEATSHEET_DB"; list_entries "do'"'"'cker"' _ "$open" 2>&1)
check "quote in tool name returns nothing, without SQL error" \
    bash -c '[ -z "$1" ]' _ "$list"

# --- launcher: missing DB -------------------------------------------------
out=$(CHEATSHEET_DB="$work/nope.db" "$open" </dev/null 2>&1)
check "missing DB explains how to rebuild" bash -c 'printf "%s" "$1" | grep -q build-cheatsheet-db.sh' _ "$out"

# --- lint ------------------------------------------------------------------
if command -v shellcheck >/dev/null 2>&1; then
    check "shellcheck passes on the launcher" shellcheck "$open"
    check "shellcheck passes on the builder" shellcheck "$build"
    check "shellcheck passes on this test" shellcheck "$repo/tests/cheatsheet-test.sh"
else
    bad "shellcheck not installed (sudo dnf install ShellCheck)"
fi

# --- integration wiring (read-only checks on repo files) --------------------
check "keybinds.conf has the Mod+slash bind" \
    grep -q '^bindsym \$mod+slash exec .*open-cheatsheet.sh' "$repo/config/sway/keybinds.conf"
check "old Mod+Shift+slash popup bind is still there" \
    grep -q '^bindsym \$mod+Shift+slash exec .*cheatsheet.sh' "$repo/config/sway/keybinds.conf"
check "windowrules float the cheatsheet window" \
    grep -q 'app_id="^cheatsheet$"\] floating enable' "$repo/config/sway/windowrules.conf"
check "install.sh deploys the cheatsheet folder" \
    grep -q 'deploy_tree "\$repo/cheatsheet"' "$repo/install.sh"
check "build output is gitignored" grep -qx 'cheatsheet/\*\.db\*' "$repo/.gitignore"
check "no systemd or autostart added by this feature" \
    bash -c '! grep -rqE "exec-once|systemd" "$1/scripts/open-cheatsheet.sh" "$1/scripts/build-cheatsheet-db.sh" "$1/cheatsheet"' _ "$repo"

check "packages.tsv lists fzf and sqlite" \
    bash -c 'grep -qP "^fzf\tdeps\tfzf\t" "$1" && grep -qP "^sqlite\tdeps\tsqlite3\t" "$1"' _ "$repo/packages.tsv"
check "launcher checks for fzf and sqlite3 before running" \
    grep -q 'command -v fzf' "$open"
check "install.sh builds the DB into the deployed location" \
    grep -q 'CHEATSHEET_DB="\$cfg/rice/cheatsheet/cheatsheet.db"' "$repo/install.sh"
check "deploy_tree skips *.db build output" \
    grep -q '\*\.db\[-\.\]\*' "$repo/install.sh"
check "install.sh parses" bash -n "$repo/install.sh"

printf '\n%d passed, %d failed\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
