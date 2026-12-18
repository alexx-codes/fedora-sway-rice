#!/usr/bin/env bash
# build-cheatsheet-db.sh — rebuild the cheatsheet database from its seed files.
#
# The SQL text in cheatsheet/ is the source of truth; the .db is just a build
# output. Every run starts from an empty database, so running this twice gives
# the same result. It builds into a temp file and only swaps it in when the
# whole build succeeds, so a broken seed never replaces a working database.
#
# Usage:  build-cheatsheet-db.sh
#         CHEATSHEET_DB=/some/path.db build-cheatsheet-db.sh   (override output)
set -euo pipefail

script_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)
cheat_dir="$script_dir/../cheatsheet"
db="${CHEATSHEET_DB:-$cheat_dir/cheatsheet.db}"

if ! command -v sqlite3 >/dev/null 2>&1; then
    echo "build-cheatsheet-db: sqlite3 is not installed." >&2
    echo "  install it with: sudo dnf install sqlite" >&2
    exit 1
fi
if [ ! -f "$cheat_dir/schema.sql" ]; then
    echo "build-cheatsheet-db: missing $cheat_dir/schema.sql" >&2
    exit 1
fi

mkdir -p "$(dirname "$db")"
tmp=$(mktemp "$db.XXXXXX")
trap 'rm -f "$tmp"' EXIT

# -bail: stop at the first SQL error instead of carrying on with a broken DB.
sqlite3 -bail "$tmp" < "$cheat_dir/schema.sql"
for seed in "$cheat_dir"/seed/*.sql; do
    sqlite3 -bail "$tmp" < "$seed"
done

# Gate before the swap. An empty seed set or a corrupt file must not replace a working DB.
integrity=$(sqlite3 "$tmp" 'PRAGMA integrity_check;')
if [ "$integrity" != "ok" ]; then
    echo "build-cheatsheet-db: integrity check failed: $integrity" >&2
    exit 1
fi
entries=$(sqlite3 "$tmp" 'SELECT COUNT(*) FROM entries;')
if [ "$entries" -lt 1 ]; then
    echo "build-cheatsheet-db: build produced zero entries; keeping the existing DB" >&2
    exit 1
fi

mv -f "$tmp" "$db"   # atomic rename: same directory, so same filesystem
trap - EXIT

echo "built $db: $entries entries"
