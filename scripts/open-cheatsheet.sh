#!/usr/bin/env bash
# open-cheatsheet.sh — read-only command cheatsheet, opened by Mod+slash in a floating kitty.
#
# Two screens: 1) pick a tool   2) search that tool's entries (fzf), then an
# optional detail screen for one entry.
#   Up / Down    move the cursor
#   Right, Enter go forward: open a tool, or open an entry's details
#   Left         go back: from the list to the tool picker, from details to the list
#   Ctrl-B       same as Left in the list
#   Alt-P        show or hide the preview pane
#   Esc          quit from anywhere
# Nothing is copied or run. This script only displays text.
#
# Internal use: "open-cheatsheet.sh --preview <id>" prints one entry for fzf's preview pane.
set -euo pipefail

script_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)
self="$script_dir/open-cheatsheet.sh"
db="${CHEATSHEET_DB:-$script_dir/../cheatsheet/cheatsheet.db}"
colors_env="$script_dir/../theme/colors.env"

# Read-only SQL on stdin. Fixed SQL text only; user-chosen values go through
# .parameter set, never into the SQL string itself.
run_sql() { sqlite3 -readonly -batch -separator $'\t' "$db"; }

# One entry's column, by id. $1 is a column name from this file, not user input.
field() {
    local col="$1" id="$2"
    printf ".parameter set @id %s\nSELECT COALESCE(%s, '') FROM entries WHERE id = @id;\n" \
        "$id" "$col" | run_sql
}

# Preview for one entry. The id arrives from fzf's {1} placeholder, so check it is a plain integer first.
show_entry() {
    local id="${1:-}"
    if ! [[ "$id" =~ ^[0-9]+$ ]]; then
        echo "no entry selected"
        return 0
    fi
    local cols="${FZF_PREVIEW_COLUMNS:-60}"
    [[ "$cols" =~ ^[0-9]+$ ]] || cols=60   # checked before arithmetic, so the env value is never evaluated
    local width=$(( cols - 4 ))
    local pair label col val
    for pair in "COMMAND:command" "SUMMARY:summary" "WHEN TO USE:when_to_use" \
                "FLAGS:flags" "GOTCHA:gotcha" "SOURCE:source"; do
        label=${pair%%:*}
        col=${pair#*:}
        val=$(field "$col" "$id")
        [ -n "$val" ] || continue
        printf '%s\n' "$label"
        printf '%s\n' "$val" | fold -s -w "$width" | sed 's/^/  /'
        echo
    done
}

# Colors come from the active palette (theme/colors.env, Ashfall), not hardcoded.
# A value that is not a 6-digit hex falls back to a default, so a bad palette cannot break fzf.
fzf_colors() {
    local key val
    # Fallbacks are the Ashfall values from theme/colors.env, used only if the palette is missing or bad.
    local -A c=([BG]=0d0e11 [FG]=c8ccd2 [ACCENT]=8fa0b3 [BG_HL]=1a1d24 [MUTED]=737b87 [BORDER]=4a515c)
    for key in "${!c[@]}"; do
        val=$(sed -n "s/^$key=//p" "$colors_env" 2>/dev/null | tr -d '"' | head -n1 || true)
        [[ "$val" =~ ^[0-9a-fA-F]{6}$ ]] && c[$key]=$val
    done
    printf '%s' "--color=bg:#${c[BG]},fg:#${c[FG]},hl:#${c[ACCENT]},bg+:#${c[BG_HL]},fg+:#${c[FG]},hl+:#${c[ACCENT]},prompt:#${c[ACCENT]},pointer:#${c[ACCENT]},marker:#${c[ACCENT]},header:#${c[MUTED]},info:#${c[MUTED]},border:#${c[BORDER]}"
}

# Tool picker. Prints the key pressed (left, right or enter) on line 1 and the
# chosen row on line 2. Esc exits fzf with status 130, which the caller checks.
pick_tool() {
    printf "SELECT tool, tool || '   (' || COUNT(*) || ' entries)' FROM entries GROUP BY tool ORDER BY tool;\n" \
        | run_sql \
        | fzf --layout=reverse --height=100% --border=rounded --info=inline-right \
              --delimiter=$'\t' --with-nth=2 "$(fzf_colors)" \
              --prompt='tool> ' --header='Right or Enter: open  ·  Esc: quit' \
              --expect=left,right,enter
}

# Detail screen for one entry. Left arrow goes back to the list; Esc quits.
# Arrow keys arrive as escape sequences, so read the rest of the sequence after the ESC byte.
read_key() {
    local k rest=""
    IFS= read -rsn1 k || return 1
    if [[ "$k" == $'\e' ]]; then
        IFS= read -rsn2 -t 0.05 rest || true
        k="$k$rest"
    fi
    printf '%s' "$k"
}

show_detail() {
    local id="$1" k
    while true; do
        clear
        FZF_PREVIEW_COLUMNS="$(tput cols 2>/dev/null || echo 80)" show_entry "$id"
        echo "  Left arrow: back to the list   ·   Esc: quit"
        k=$(read_key) || exit 0
        case "$k" in
            $'\e[D'|$'\eOD') return 0 ;;   # left arrow (normal and application cursor modes)
            $'\e')           exit 0 ;;     # bare Esc
        esac
    done
}

list_entries() {
    # Lines look like: <id><TAB>* command   summary. Priority 1 gets a star, sorted first.
    local tool="$1"
    # Allow-list the name before it goes anywhere near SQL. sqlite's .parameter
    # dot-command mis-parses quotes, so a name with a quote in it must never reach it.
    [[ "$tool" =~ ^[a-z0-9][a-z0-9_-]*$ ]] || return 0
    {
        printf ".parameter set @tool '%s'\n" "$tool"
        # Sections in position order. Each section gets a heading row (empty id, so
        # Enter and the preview ignore it), then its entries by priority. Entries in
        # a category with no section row go last, without a heading.
        cat <<'SQL'
SELECT id, display FROM (
    SELECT s.position AS pos, 0 AS sub, 0 AS pri, '' AS id,
           upper(s.title) AS display
    FROM sections s
    WHERE s.tool = @tool
      AND EXISTS (SELECT 1 FROM entries e WHERE e.tool = s.tool AND e.category = s.category)
    UNION ALL
    SELECT COALESCE(s.position, 99), 1, e.priority, e.id,
           printf('%s %-44s %s', CASE WHEN e.priority = 1 THEN '*' ELSE ' ' END, e.command, e.summary)
    FROM entries e
    LEFT JOIN sections s ON s.tool = e.tool AND s.category = e.category
    WHERE e.tool = @tool
)
ORDER BY pos, sub, pri, id;
SQL
    } | run_sql \
      | awk 'BEGIN { FS = OFS = "\t"; ESC = sprintf("%c", 27) }
             # Heading rows (empty id) get bold + underline. The codes are added here, not in SQL,
             # because the sqlite3 CLI prints control characters as ^[ text.
             $1 == "" { $2 = ESC "[1;4m" $2 ESC "[0m" }
             { print }'
}

main() {
    if [ "${1:-}" = "--preview" ]; then
        show_entry "${2:-}"
        exit 0
    fi

    # Check tools first. Without this, a missing fzf or sqlite3 would make the
    # window close silently with no message, the failure launch.sh exists to prevent.
    local missing=()
    command -v fzf >/dev/null 2>&1 || missing+=(fzf)
    command -v sqlite3 >/dev/null 2>&1 || missing+=(sqlite3)
    if [ "${#missing[@]}" -gt 0 ]; then
        echo "Cheatsheet needs: ${missing[*]} (install with: sudo dnf install fzf sqlite)" >&2
        read -r -p "Press Enter to close. " _ || true
        exit 1
    fi

    if [ ! -f "$db" ]; then
        echo "Cheatsheet database not found: $db" >&2
        echo "Build it with:  $script_dir/build-cheatsheet-db.sh" >&2
        read -r -p "Press Enter to close. " _ || true
        exit 1
    fi

    # The fzf stages below use `|| true` (fzf's Esc exits non-zero), which would
    # also hide a broken DB. So check the DB once here, where errors can still show.
    if ! sqlite3 -readonly "$db" 'SELECT COUNT(*) FROM entries;' >/dev/null 2>&1; then
        echo "Cannot read the cheatsheet database: $db" >&2
        echo "Rebuild it with:  $script_dir/build-cheatsheet-db.sh" >&2
        read -r -p "Press Enter to close. " _ || true
        exit 1
    fi

    # Keys: Right/Enter go forward (open a tool, or open an entry's detail),
    # Left goes back, Esc quits from any screen. fzf exits 130 on Esc, so the
    # status is checked before anything else.
    local tool out key sel rc
    while true; do
        rc=0
        out=$(pick_tool) || rc=$?
        [ "$rc" -eq 130 ] && exit 0
        key=$(printf '%s\n' "$out" | head -n1)
        sel=$(printf '%s\n' "$out" | sed -n 2p | cut -f1)
        [ "$key" = "left" ] && continue     # nothing is further back than the picker
        tool="$sel"
        [ -n "$tool" ] || continue

        while true; do
            rc=0
            out=$(list_entries "$tool" | fzf --layout=reverse --height=100% --border=rounded \
                    --info=inline-right --delimiter=$'\t' --with-nth=2.. --ansi --gap --gap-line=' ' "$(fzf_colors)" \
                    --prompt="$tool> " \
                    --header='Left: back  ·  Right/Enter: details  ·  Alt-P: preview  ·  Esc: quit' \
                    --expect=left,right,enter,ctrl-b --bind 'alt-p:toggle-preview' \
                    --bind 'load:down' \
                    --preview "$(printf '%q' "$self") --preview {1}" --preview-window='right:50%:wrap') || rc=$?
            [ "$rc" -eq 130 ] && exit 0
            key=$(printf '%s\n' "$out" | head -n1)
            sel=$(printf '%s\n' "$out" | sed -n 2p | cut -f1)
            case "$key" in
                left|ctrl-b) break ;;                              # back to the tool picker
                *) if [[ "$sel" =~ ^[0-9]+$ ]]; then show_detail "$sel"; fi ;;  # heading rows have no id
            esac
        done
    done
}

main "$@"
