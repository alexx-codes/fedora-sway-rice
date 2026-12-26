#!/usr/bin/env bash
# theme-switch.sh — pick a theme from a menu and apply it. Manual only.
#
#     theme-switch.sh              # rofi menu of themes/*.env (the keybind)
#     theme-switch.sh <name>       # apply one directly, e.g. nord
#     theme-switch.sh --list       # slug<TAB>Name, current one marked with *
#     theme-switch.sh --current    # slug of the active theme
#     theme-switch.sh --logo       # rofi menu of terminal anime logos (any theme's)
#     theme-switch.sh --logo <id>  # set one directly: nord, or more/bleach-ml3lq8
#     theme-switch.sh --logos      # id<TAB>label for every logo
#     theme-switch.sh --no-reload  # (with a name) write files only: don't touch
#                                  #  running apps or gsettings. For testing.
#
# Nothing here runs on its own: no daemon, no watcher, no systemd unit, no
# timer, no autostart line. A theme changes when — and only when — you pick one.
# (That is the lesson of the broken-autostart history in CLAUDE.md.)
#
# How it works: a theme is just a palette file in themes/<slug>.env, same keys
# as theme/colors.env. Applying one means
#   1. dry-run it through theme-gen.py's WCAG contrast gate into a scratch dir.
#      A palette that fails is rejected here and NOTHING on screen changes;
#   2. copy it over theme/colors.env and regenerate every app's colors;
#   3. record the slug in ~/.config/rice/active-theme (outside theme/, so a
#      reinstall can put the choice back — see install.sh);
#   4. nudge running apps to re-read their colors.
# Wallpaper is deliberately left alone: this switches colors, not images.
set -u
set -o pipefail
. "$(dirname "$0")/lib-notify.sh"

RICE="${RICE_DIR:-$HOME/.config/rice}"
CFG="${XDG_CONFIG_HOME:-$HOME/.config}"
THEMES="$RICE/themes"
ACTIVE_FILE="$RICE/active-theme"
THUMBS="${RICE_CACHE_DIR:-${XDG_CACHE_HOME:-$HOME/.cache}/rice}/thumbs"
NEW_DAYS="${RICE_NEW_DAYS:-7}"   # logos added within this many days are listed first in the menu

# env_get <file> <KEY> — read KEY=value from a palette without sourcing it.
# env_get <file> <KEY> — the value: a "quoted value" (anything after the closing quote is a comment) or a bare
# value without its trailing "  # comment".
env_get() { sed -n "s/^$2=//p" "$1" | head -n1 | sed -E 's/^"([^"]*)".*$/\1/; t; s/[[:space:]]+#.*$//; s/[[:space:]]+$//'; }

slugs() {
    local f
    for f in "$THEMES"/*.env; do
        [ -f "$f" ] && basename "$f" .env
    done
}

current() {
    local s
    s=$(cat "$ACTIVE_FILE" 2>/dev/null | tr -d '[:space:]')
    # No record yet (fresh install, never switched): the shipped default.
    [ -n "$s" ] && [ -f "$THEMES/$s.env" ] && { echo "$s"; return; }
    echo ashfall
}

list_themes() {
    local cur s name mark
    cur=$(current)
    for s in $(slugs); do
        name=$(env_get "$THEMES/$s.env" NAME)
        mark=" "; [ "$s" = "$cur" ] && mark="*"
        printf '%s\t%s\t%s\n' "$s" "${name:-$s}" "$mark"
    done
}

# set_logo <image.png|jpg> — make this the anime girl fastfetch prints when a
# terminal opens. fastfetch's kitty-direct hands kitty the FILE PATH and
# declares it PNG, so a JPG shows up as blank space: the image in the repo stays
# the source of truth and is converted to a real PNG here (ImageMagick), keeping
# any transparency so cut-out characters sit straight on your terminal color.
# The fastfetch config is pointed at that one fixed path ONCE (original saved as
# config.jsonc.pre-switcher; your old image is never touched). Only terminals
# opened after the switch show the new logo. Returns non-zero if it could not.
set_logo() {
    local logo="$1" ffdir="$CFG/fastfetch" im=""
    command -v magick >/dev/null 2>&1 && im=magick
    [ -z "$im" ] && command -v convert >/dev/null 2>&1 && im=convert
    [ -f "$logo" ] && [ -f "$ffdir/config.jsonc" ] && [ -n "$im" ] || return 1
    mkdir -p "$ffdir/images"
    if "$im" "$logo" -strip "PNG32:$ffdir/images/theme-logo.tmp.$$.png" 2>/dev/null; then
        mv -f "$ffdir/images/theme-logo.tmp.$$.png" "$ffdir/images/theme-logo.png"
        if ! grep -q 'images/theme-logo.png' "$ffdir/config.jsonc"; then
            [ -e "$ffdir/config.jsonc.pre-switcher" ] || cp "$ffdir/config.jsonc" "$ffdir/config.jsonc.pre-switcher" 2>/dev/null || true
            sed -i -E "s|(\"source\"[[:space:]]*:[[:space:]]*\")[^\"]*(\")|\1$ffdir/images/theme-logo.png\2|" "$ffdir/config.jsonc" 2>/dev/null || true
        fi
        return 0
    fi
    rm -f "$ffdir/images/theme-logo.tmp.$$.png"
    return 1
}

# list_logos — "id<TAB>label" for every logo. id is a theme slug (that theme's
# default) or more/<name> (the extras in themes/logos/more/).
logo_series() {
    case "$1" in
        bleach) echo "Bleach" ;; aizen) echo "Bleach · Aizen" ;; grimmjow) echo "Bleach · Grimmjow" ;;
        ulquiorra) echo "Bleach · Ulquiorra" ;; rukia) echo "Bleach · Rukia" ;;
        orihime) echo "Bleach · Orihime" ;;
        bunnygirl) echo "Bunny Girl Senpai" ;; married) echo "More Than a Married Couple" ;;
        *) echo "$1" ;;
    esac
}
# logo_file <id> — path of a logo: <id>.png (cut-out) or <id>.jpg, id being a
# theme slug or more/<name>. Prints nothing if neither exists.
logo_file() {
    local base="$RICE/themes/logos/$1" ext
    for ext in png jpg; do [ -f "$base.$ext" ] && { echo "$base.$ext"; return 0; }; done
    return 1
}

# favorites: ids (more/<name> or a theme slug), one per line, in themes/logos/favorites.txt. The browser's
# My images tab stars them; they sit at the top of the logo menu, marked with a star.
FAV_FILE="$THEMES/logos/favorites.txt"
is_favorite() { [ -f "$FAV_FILE" ] && grep -qxF -- "$1" "$FAV_FILE"; }

# logo_rows — one line per logo: group, sort key, id, label, file, search keywords (tab separated).
# Group 0 = favorites (A-Z), 1 = added in the last $NEW_DAYS days (newest first), 2 = the rest (A-Z).
logo_rows() {
    local f s n name series base mt lbl grp key cutoff id
    cutoff=$(( $(date +%s) - NEW_DAYS * 86400 ))
    for s in $(slugs); do
        f=$(logo_file "$s") || continue
        name=$(env_get "$THEMES/$s.env" NAME)
        lbl="${name:-$s} theme (default)"; grp=2; key="${lbl,,}"
        if is_favorite "$s"; then grp=0; lbl="★ $lbl"; fi
        printf '%s\t%s\t%s\t%s\t%s\t%s\n' "$grp" "$key" "$s" "$lbl" "$f" "$s ${name:-} theme default"
    done
    for f in "$RICE"/themes/logos/more/*.png "$RICE"/themes/logos/more/*.jpg; do
        [ -f "$f" ] || continue
        n=$(basename "$f"); n="${n%.*}"; id="more/$n"
        # names are <what you searched>-<id>: "zero-two-123" -> "zero two · 123"
        base="${n%-*}"; [ "$base" = "$n" ] && base="$n"
        series=$(logo_series "$base"); [ "$series" = "$base" ] && series="${base//-/ }"
        lbl="$series · ${n##*-}"
        mt=$(stat -c %Y "$f" 2>/dev/null || echo 0)
        if is_favorite "$id"; then grp=0; key="${lbl,,}"; lbl="★ $lbl"
        elif [ "$mt" -ge "$cutoff" ]; then grp=1; key=$(printf '%012d' $(( 999999999999 - mt )))
        else grp=2; key="${lbl,,}"; fi
        printf '%s\t%s\t%s\t%s\t%s\t%s\n' "$grp" "$key" "$id" "$lbl" "$f" "${base//-/ } $series ${n##*-}"
    done
}
# list_logos_sorted — logo_rows in menu order: favorites, then new ones (newest on top), then A-Z.
list_logos_sorted() { logo_rows | LC_ALL=C sort -t$'\t' -k1,1n -k2,2 -k3,3; }
# list_logos — "id<TAB>label" in menu order (what --logos prints).
list_logos() { list_logos_sorted | cut -f3,4; }

# thumb_of <image> — a small cached PNG for the menu (rofi would otherwise load a full 849 px picture
# per row), on a dark tile so white or transparent art shows on any rofi theme. Falls back to the image itself if ImageMagick is missing or fails.
thumb_of() {
    local f="$1" im key out
    im=$(command -v magick || command -v convert) || { echo "$f"; return 0; }
    key=$(printf 'v2 %s %s' "$f" "$(stat -c %Y "$f" 2>/dev/null)" | md5sum | cut -d' ' -f1)
    out="$THUMBS/$key.png"
    if [ ! -f "$out" ]; then
        mkdir -p "$THUMBS" 2>/dev/null \
            && "$im" "${f}[0]" -thumbnail 72x96 -background "#262a33" -alpha remove -alpha off \
               -gravity center -extent 72x96 "PNG:$out.tmp.$$" 2>/dev/null \
            && mv "$out.tmp.$$" "$out" || { rm -f "$out.tmp.$$"; echo "$f"; return 0; }
    fi
    echo "$out"
}
# menu_rows — read "label<TAB>image<TAB>keywords" lines and print rofi rows with an icon and hidden
# search words (rofi's \0icon / meta row options), so typing "bleach" or "aizen" finds a row.
menu_rows() {
    local label img kw
    while IFS=$'\t' read -r label img kw; do
        if [ "$img" != "-" ] && [ -n "$img" ]; then printf '%s\0icon\x1f%s\x1fmeta\x1f%s\n' "$label" "$(thumb_of "$img")" "$kw"
        else printf '%s\0meta\x1f%s\n' "$label" "$kw"; fi
    done
}

apply_logo() { # apply_logo <id>
    local id="$1" f
    # an id is <name> or more/<name>; the name has no slash and no leading dot
    local name="${id#more/}"
    case "$name" in ""|*/*|.*) notify_fail "Logo not applied" "Invalid logo: '$id'"; return 1 ;; esac
    f=$(logo_file "$id") || { notify_fail "Logo not applied" "No such logo: $id"; return 1; }
    if ! set_logo "$f"; then
        notify_fail "Logo not applied" "needs ImageMagick (magick/convert) and ~/.config/fastfetch/config.jsonc"
        return 1
    fi
    notify-send -a "theme" "Terminal logo" "$id — open a new terminal to see it" 2>/dev/null || true
    echo "logo set to $id"
}
pick_logo_with_rofi() {
    require_cmd rofi
    local rows ids=() idx
    rows=$(list_logos_sorted)
    if [ -z "$rows" ]; then notify_fail "No logos found" "Expected images in $RICE/themes/logos"; return 1; fi
    while IFS=$'\t' read -r _ _ id _; do ids+=("$id"); done <<<"$rows"
    # newest first, then A-Z; type to search (name, series, character). Esc cancels.
    idx=$(cut -f4,5,6 <<<"$rows" | menu_rows \
          | rofi -dmenu -show-icons -matching fuzzy -i -p "Logo" -format i -no-custom \
                 -theme-str 'window {width: 34em;} listview {lines: 9;} element-icon {size: 3.4em;} element-text {vertical-align: 0.5;}') || return 0
    [ -n "$idx" ] || return 0
    apply_logo "${ids[$idx]}"
}

# ---- optional: the theme's own wallpaper. OFF by default: switching themes never touches your wallpaper
# unless you turn this on (theme-switch.sh --wallpaper on, or the last row of the theme menu).
WALL_FLAG="$RICE/theme-wallpaper"
wallpaper_mode() { [ "$(cat "$WALL_FLAG" 2>/dev/null)" = on ] && echo on || echo off; }
set_wallpaper_mode() { # set_wallpaper_mode on|off
    case "$1" in on|off) ;; *) echo "usage: --wallpaper on|off|status" >&2; return 2 ;; esac
    mkdir -p "$RICE" && printf '%s\n' "$1" > "$WALL_FLAG.tmp.$$" && mv "$WALL_FLAG.tmp.$$" "$WALL_FLAG"
}
# the folder Settings -> Wallpaper lists (same rule as rice_settings/backend.py)
wall_dir() {
    local d
    if [ -n "${RICE_WALLPAPER_DIR:-}" ]; then echo "$RICE_WALLPAPER_DIR"; return 0; fi
    for d in "$HOME/sway_rice/wallpapers" "$HOME/Pictures/wallpapers"; do [ -d "$d" ] && { echo "$d"; return 0; }; done
    echo "$RICE/wallpapers"
}
# theme_wallpaper <slug> — <slug>.png|jpg|jpeg|webp in the wallpaper folder, else in themes/wallpapers
theme_wallpaper() {
    local d ext
    for d in "$(wall_dir)" "$THEMES/wallpapers"; do
        for ext in png jpg jpeg webp; do [ -f "$d/$1.$ext" ] && { echo "$d/$1.$ext"; return 0; }; done
    done
    return 1
}
# apply_theme_wallpaper <slug> <reload> — point current/current-lock at the theme's wallpaper (the same two
# links the Settings app moves) and, when reloading, refresh the background the way Settings does.
# Best effort: a missing wallpaper or failed refresh never fails the theme switch.
apply_theme_wallpaper() {
    local w link
    w=$(theme_wallpaper "$1") || { echo "no wallpaper named $1.* (theme applied, wallpaper left alone)"; return 0; }
    mkdir -p "$RICE/wallpapers" || return 0
    for link in current current-lock; do ln -sfn "$w" "$RICE/wallpapers/$link" || return 0; done
    [ "$2" = 1 ] || return 0
    if command -v swww >/dev/null 2>&1 && swww query >/dev/null 2>&1; then
        swww img "$w" --resize crop >/dev/null 2>&1 || true
    elif command -v systemctl >/dev/null 2>&1; then
        # reset-failed first: a manual restart counts toward the unit's start limit (5 in 10s), so a few
        # quick switches would otherwise trip it and leave the unit failed.
        timeout 10 systemctl --user reset-failed wallpaper-daemon.service >/dev/null 2>&1 || true
        timeout 10 systemctl --user restart wallpaper-daemon.service >/dev/null 2>&1 || true
    fi
    echo "wallpaper: $(basename "$w")"
}

apply_theme() { # apply_theme <slug> <reload: 1|0>
    local slug="$1" reload="$2" src name scratch err rc

    # A slug is a filename stem, never a path — keeps "../../x" out.
    case "$slug" in
        ""|*/*|*..*) notify_fail "Theme not applied" "Invalid theme name: '$slug'"; return 1 ;;
    esac
    src="$THEMES/$slug.env"
    if [ ! -f "$src" ]; then
        notify_fail "Theme not applied" "No such theme: $slug (looked in $THEMES)"
        return 1
    fi
    name=$(env_get "$src" NAME); name="${name:-$slug}"

    # --- 1. dry run through the contrast gate -----------------------------
    scratch=$(mktemp -d) || { notify_fail "Theme not applied" "mktemp failed"; return 1; }
    err=$("$RICE/scripts/theme-gen.py" --palette "$src" --out "$scratch" 2>&1); rc=$?
    # Only hand swaylock a config the generator really produced this time: a
    # setup that stopped generating swaylock.conf must not get a stale one
    # from an earlier deploy copied over its lock screen on every switch.
    local gen_swaylock=0
    [ -f "$scratch/swaylock.conf" ] && gen_swaylock=1
    rm -rf "$scratch"
    if [ $rc -ne 0 ]; then
        notify_fail "Theme '$name' rejected — nothing changed" "${err##*$'\n'}"
        return 1
    fi

    # --- 2. commit: palette -> colors.env, regenerate for real ------------
    mkdir -p "$RICE/theme"
    cp "$src" "$RICE/theme/colors.env.tmp.$$" \
        && mv -f "$RICE/theme/colors.env.tmp.$$" "$RICE/theme/colors.env" \
        || { notify_fail "Theme not applied" "could not write theme/colors.env"; return 1; }
    if ! err=$("$RICE/scripts/theme-gen.py" 2>&1); then
        # Cannot happen after a clean dry run, but never leave it half-done.
        notify_fail "Theme '$name' failed to generate" "${err##*$'\n'}"
        return 1
    fi

    # --- 3. remember the choice -------------------------------------------
    printf '%s\n' "$slug" > "$ACTIVE_FILE"

    # --- 4. distribute (same copies install.sh and the wallpaper path do) --
    # waybar and swaync import a sibling theme.css, so regenerating colors.css
    # alone changes nothing on screen.
    cp "$RICE/theme/colors.css"   "$CFG/waybar/theme.css"   2>/dev/null || true
    cp "$RICE/theme/colors.css"   "$CFG/swaync/theme.css"   2>/dev/null || true
    if [ "$gen_swaylock" = 1 ]; then
        cp "$RICE/theme/swaylock.conf" "$CFG/swaylock/config" 2>/dev/null || true
    fi
    cp "$RICE/theme/rofi.rasi"    "$CFG/rofi/config.rasi"   2>/dev/null || true

    # kitty: this rice's kitty.conf includes theme/kitty.conf directly, but a
    # kitty set up with `kitten themes` (or copied from another dotfiles repo)
    # loads ~/.config/kitty/current-theme.conf instead — in which case the line
    # above changes nothing. If that file exists it is the one kitty reads, so
    # overwrite it with the generated colors. The original is kept once as
    # current-theme.conf.pre-switcher so the first switch is reversible.
    if [ -f "$CFG/kitty/current-theme.conf" ]; then
        [ -e "$CFG/kitty/current-theme.conf.pre-switcher" ] \
            || cp "$CFG/kitty/current-theme.conf" "$CFG/kitty/current-theme.conf.pre-switcher" 2>/dev/null || true
        # a theme may ship its own kitty file (themes/kitty/<slug>.conf, used verbatim);
        # otherwise kitty gets the one generated from the palette
        local kitty_src="$RICE/themes/kitty/$slug.conf"
        [ -f "$kitty_src" ] || kitty_src="$RICE/theme/kitty.conf"
        cp "$kitty_src" "$CFG/kitty/current-theme.conf" 2>/dev/null || true
    fi

    # Terminal logo for this theme (no themes/logos/<slug>.png|jpg: no change).
    local logofile
    if logofile=$(logo_file "$slug"); then set_logo "$logofile" || true; fi

    if [ "$(wallpaper_mode)" = on ]; then apply_theme_wallpaper "$slug" "$reload" || true; fi

    local icons gtk scheme
    icons=$(env_get "$src" ICON_THEME)
    if [ -n "$icons" ] && [ -f "$CFG/qt6ct/qt6ct.conf" ]; then
        sed -i "s/^icon_theme=.*/icon_theme=$icons/" "$CFG/qt6ct/qt6ct.conf" 2>/dev/null || true
    fi

    if [ "$reload" = 1 ]; then
        # --- 5. wake the running apps: each best-effort, none can abort ----
        gtk=$(env_get "$src" GTK_THEME); scheme=$(env_get "$src" COLOR_SCHEME)
        if command -v gsettings >/dev/null 2>&1; then
            [ -n "$gtk" ]    && gsettings set org.gnome.desktop.interface gtk-theme "$gtk" 2>/dev/null || true
            [ -n "$icons" ]  && gsettings set org.gnome.desktop.interface icon-theme "$icons" 2>/dev/null || true
            [ -n "$scheme" ] && gsettings set org.gnome.desktop.interface color-scheme "$scheme" 2>/dev/null || true
        fi
        pkill -USR2 -x waybar 2>/dev/null || true      # reload css in place
        pkill -USR1 -x kitty  2>/dev/null || true      # kitty re-reads its config
        swaync-client -rs >/dev/null 2>&1 || true
        if command -v qs >/dev/null 2>&1; then
            qs -c rice ipc call theme reload >/dev/null 2>&1 || true
        fi
        # sway colors are an include, so a reload is what picks them up.
        command -v swaymsg >/dev/null 2>&1 && swaymsg reload >/dev/null 2>&1 || true
        notify-send -a "theme" "Theme: $name" "Applied" 2>/dev/null || true
    fi
    echo "applied $name"
}

pick_with_rofi() { # pick_with_rofi <reload: 1|0>
    require_cmd rofi
    local reload="${1:-1}"
    local cur idx slug name mark labels=() slugs_arr=() input="" img rows
    cur=$(current)
    # active theme first, then A-Z by name
    rows=$(list_themes | awk -F'\t' '{ print ($3=="*" ? 0 : 1) "\t" tolower($2) "\t" $0 }' \
           | LC_ALL=C sort -t$'\t' -k1,1n -k2,2 | cut -f3-)
    while IFS=$'\t' read -r slug name mark; do
        [ -n "$slug" ] || continue
        slugs_arr+=("$slug")
        if [ "$mark" = "*" ]; then labels+=("●  $name"); else labels+=("   $name"); fi
        img=$(logo_file "$slug") || img="-"       # "-": no image (an empty tab field would collapse in read)
        input+="${labels[-1]}"$'\t'"$img"$'\t'"$slug $name"$'\n'
    done <<<"$rows"
    local n_themes=${#slugs_arr[@]} wmode toggle
    wmode=$(wallpaper_mode)
    if [ "$wmode" = on ]; then toggle="⚙  Wallpaper follows the theme: ON  (select to turn off)"
    else toggle="⚙  Wallpaper follows the theme: off  (select to turn on)"; fi
    input+="$toggle"$'\t'"-"$'\t'"wallpaper setting toggle"$'\n'
    if [ ${#slugs_arr[@]} -eq 0 ]; then
        notify_fail "No themes found" "Expected palettes in $THEMES/*.env"
        return 1
    fi
    # -format i returns the row index, so labels never need parsing back.
    # Esc / click-away exits non-zero with no output: that is "cancel".
    idx=$(printf '%s' "$input" | menu_rows \
        | rofi -dmenu -show-icons -matching fuzzy -i -p "Theme" -format i -selected-row 0 \
               -no-custom -theme-str 'window {width: 28em;} listview {lines: 8;} element-icon {size: 3em;} element-text {vertical-align: 0.5;}') || return 0
    [ -n "$idx" ] || return 0
    if [ "$idx" -ge "$n_themes" ]; then       # the settings row at the bottom
        if [ "$wmode" = on ]; then set_wallpaper_mode off; else set_wallpaper_mode on; fi
        notify-send -a "theme" "Wallpaper follows the theme: $(wallpaper_mode)" 2>/dev/null || true
        return 0
    fi
    apply_theme "${slugs_arr[$idx]}" "$reload"
}

main() {
    local reload=1 name=""
    while [ $# -gt 0 ]; do
        case "$1" in
            --list)      list_themes; return 0 ;;
            --current)   current; return 0 ;;
            --logos)     list_logos; return 0 ;;
            --logo)      shift; if [ $# -gt 0 ]; then apply_logo "$1"; else pick_logo_with_rofi; fi; return $? ;;
            --wallpaper) shift; case "${1:-status}" in status) wallpaper_mode ;; on|off) set_wallpaper_mode "$1" ;;
                             *) echo "usage: --wallpaper on|off|status" >&2; return 2 ;; esac; return $? ;;
            --no-reload) reload=0 ;;
            -h|--help)   sed -n '2,16p' "$0" | sed 's/^# \{0,1\}//'; return 0 ;;
            -*)          echo "unknown option: $1" >&2; return 2 ;;
            *)           name="$1" ;;
        esac
        shift
    done
    if [ -n "$name" ]; then apply_theme "$name" "$reload"; else pick_with_rofi "$reload"; fi
}

main "$@"
