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

# env_get <file> <KEY> — read KEY=value from a palette without sourcing it.
env_get() { sed -n "s/^$2=//p" "$1" | head -n1 | tr -d '"'; }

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

list_logos() {
    local f s n name series base
    for s in $(slugs); do
        logo_file "$s" >/dev/null || continue
        name=$(env_get "$THEMES/$s.env" NAME)
        printf '%s\t%s\n' "$s" "${name:-$s} theme (default)"
    done
    for f in "$RICE"/themes/logos/more/*.png "$RICE"/themes/logos/more/*.jpg; do
        [ -f "$f" ] || continue
        n=$(basename "$f"); n="${n%.*}"
        # names are <what you searched>-<id>: "zero-two-123" -> "zero two · 123"
        base="${n%-*}"; [ "$base" = "$n" ] && base="$n"
        series=$(logo_series "$base"); [ "$series" = "$base" ] && series="${base//-/ }"
        printf 'more/%s\t%s · %s\n' "$n" "$series" "${n##*-}"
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
    local ids=() labels=() id label idx
    while IFS=$'\t' read -r id label; do ids+=("$id"); labels+=("$label"); done < <(list_logos)
    if [ ${#ids[@]} -eq 0 ]; then notify_fail "No logos found" "Expected images in $RICE/themes/logos"; return 1; fi
    idx=$(printf '%s\n' "${labels[@]}" | rofi -dmenu -i -p "Logo" -format i -no-custom \
          -theme-str 'window {width: 30em;}') || return 0
    [ -n "$idx" ] || return 0
    apply_logo "${ids[$idx]}"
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
    local cur idx i=0 sel=0 slug name mark labels=() slugs_arr=()
    cur=$(current)
    while IFS=$'\t' read -r slug name mark; do
        slugs_arr+=("$slug")
        if [ "$mark" = "*" ]; then labels+=("●  $name"); sel=$i; else labels+=("   $name"); fi
        i=$((i + 1))
    done < <(list_themes)
    if [ ${#slugs_arr[@]} -eq 0 ]; then
        notify_fail "No themes found" "Expected palettes in $THEMES/*.env"
        return 1
    fi
    # -format i returns the row index, so labels never need parsing back.
    # Esc / click-away exits non-zero with no output: that is "cancel".
    idx=$(printf '%s\n' "${labels[@]}" \
        | rofi -dmenu -i -p "Theme" -format i -selected-row "$sel" \
               -no-custom -theme-str 'window {width: 24em;}') || return 0
    [ -n "$idx" ] || return 0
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
