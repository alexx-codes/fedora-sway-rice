# fedora-sway-rice

Dark, grim Sway desktop for Fedora on a ThinkPad X1 Carbon Gen 11, built for
coding and QEMU/KVM work. **One palette — Ashfall**: near-black surfaces,
desaturated cold accents, ash-on-charcoal text. No modes, no toggle. Stability
first: everything supervised runs as a systemd user service, daily-critical
paths use official-repo packages, and the fancy layer (Quickshell) degrades to
rofi fallbacks instead of breaking.

## Install

```sh
git clone <this repo> && cd fedora-sway-rice
# optional but recommended: drop your wallpaper in first
cp ~/Downloads/lofi-girl-night-cat-3840x2160-15268.jpg wallpapers/night.jpg
./install.sh        # packages + configs + services (asks before the one COPR)
./verify.sh         # health check   (--preflight / --fix also available)
# log out, pick "Sway (rice)" in the display manager, log in
```

Existing configs are moved to `<name>.bak-<epoch>`, never deleted. Edit
configs **in this repo**, then `./install.sh --configs-only` to redeploy —
that keeps git the single source of truth and every change diffable.

## Components

| Role | Tool | Why |
|------|------|-----|
| Compositor | sway + sway-systemd | systemd session target supervises everything (the old runit-style rice died from ad-hoc `exec_always` supervision) |
| Terminal | kitty | GPU-accelerated, ligature-capable |
| Bar | Waybar | workspaces, clock, album art + prominent CPU/RAM/temp/net for VM load, running-VM count (no tray — see HANDOFF.md) |
| Widgets | Quickshell (COPR) | power menu, volume/brightness OSD, keybind popup — IPC-driven, rofi fallbacks |
| Launcher | rofi-wayland | official repo; also the dmenu backend for the clipboard, power menu and cheatsheet fallbacks |
| Notifications | SwayNotificationCenter | daemon + control center in one official package (chosen over mako for the panel) |
| Lock | hyprlock (COPR `dtutila/hyprland`), swaylock fallback | hyprlock gets the blurred wallpaper + clock/date the reference design needs (Catppuccin Mocha, matched to the SilentSDDM greeter); swaylock is the base-package fallback when the COPR lags. Both via `scripts/lock.sh` |
| Idle | swayidle | lock 10 min, screen off 15 min, lock-before-sleep |
| Tiling | autotiling (pipx) | alternates the split direction by window shape; a systemd user unit, not an `exec_always` |
| Wallpaper | swaybg (swww optional) | static; no animated transition needed without a theme toggle |
| Screenshots | grim + slurp + wrapper | area/full/window, clipboard + `~/Pictures/Screenshots` |
| Clipboard | cliphist | text+image history, `$mod+p` picker |
| Theming | one palette + generator with a WCAG gate | see below |
| GTK/Qt | adw-gtk3 + qt6ct | both toolkits use the palette |
| Portals | xdg-desktop-portal-wlr/-gtk | screen share, file pickers, dark/light for libadwaita |
| Polkit | polkit-gnome (or lxqt) | GUI privilege prompts (virt-manager) |
| Prompt | starship | cosmetic; follows terminal palette |

Two third-party repos, each behind its own opt-in prompt during install:
COPR `errornointernet/quickshell` (the shell/widget layer) and COPR
`dtutila/hyprland` (hyprlock, the preferred screen locker — swaylock from
Fedora proper is the fallback).

## Theme

One palette, defined once in `theme/colors.env`. `scripts/theme-gen.py` derives
every app's colors from it — kitty, waybar, sway borders, swaync, rofi,
quickshell, qt6ct — and **refuses to generate anything unreadable**: body text
must clear 7:1 contrast and every text-bearing accent 3:1. That gate is not
decoration; it rejected five colors during an earlier build, and a deliberately
grim palette is exactly where contrast quietly slips.

```
theme/colors.env  ->  scripts/theme-gen.py  ->  theme/{kitty.conf, colors.css,
                          (WCAG gate)            sway-colors.conf, rofi.rasi,
                                                 quickshell.json, qt6ct-colors.conf}

(the lock screen is hyprlock, config/hypr/hyprlock.conf — a fixed Catppuccin
 Mocha palette, not derived from colors.env)
```

To change a color: edit `theme/colors.env`, run `./scripts/theme-gen.py`, then
`./install.sh --configs-only`. There is no dark/light toggle and no active-theme
symlink — both removed as complexity that earned nothing.

**Switching themes (manual only).** `themes/` holds selectable palettes —
Ashfall (default), Monochrome (black and white), Gruvbox Dark, Nord, Rosé Pine, Tokyo Night. Press
`$mod+Shift+t` for a rofi menu; the colors change when you pick one and never
otherwise. No daemon, timer or autostart. A palette that fails the contrast gate
is rejected before anything changes, and `install.sh` keeps your pick across
redeploys. From a terminal: `theme-switch.sh --list`, `theme-switch.sh nord`.
To add one, copy `themes/ashfall.env` to `themes/<name>.env` and edit the colors.
The switcher changes colors only — wallpaper is untouched.

Each theme also has its own terminal anime logo (`themes/logos/<theme>.jpg`, shown by
fastfetch when a terminal opens) that swaps in when you switch. `$mod+Ctrl+t` opens a second
menu of every logo — the six defaults plus extras in `themes/logos/more/` (Bleach: Aizen, Grimmjow, Ulquiorra, Rukia, Orihime, plus a few Bunny Girl Senpai and More Than a Married Couple) — if you want a
different one for now. Switching themes puts that theme's own logo back.

Both menus (`$mod+Shift+t` themes, `$mod+Ctrl+t` logos) show a thumbnail beside each name and are
type-to-search: the match is fuzzy and also reads hidden keywords, so "aizen", "bleach" or "rose" find
their rows. The logo menu order is: **starred favourites** (★, A-Z), then logos added in the last 7 days
(newest on top; `RICE_NEW_DAYS=30` widens the window), then everything else A-Z. Star a logo with the ☆ on
its card in the browser's My images tab (it is stored in `themes/logos/favorites.txt`, one id per line).
The theme menu pins the active theme (●) on top, then A-Z. Thumbnails are cached small in
`~/.cache/rice/thumbs` (safe to delete). Esc cancels; Enter applies and shows a notification, as before.

**Wallpaper follows the theme — opt-in, off by default.** Switching themes never touches your wallpaper
unless you turn this on: `theme-switch.sh --wallpaper on|off|status`, or the last row of the theme menu
(it shows the current state). When on, a switch points the wallpaper at `<theme>.png|jpg|jpeg|webp` from
your wallpaper folder (else `themes/wallpapers/`), the same two links the Settings app moves, and refreshes
the background the way Settings does (`swww`, else a restart of `wallpaper-daemon.service`). A theme with no
wallpaper of that name keeps the current one. The setting lives in `~/.config/rice/theme-wallpaper`. Wallpapers for each
theme are listed in `themes/wallpapers/` (`CREDITS.md`, `MORE.md`); they are installed to the
folder Settings → Wallpaper lists, never applied automatically.

`$mod+Ctrl+b` runs `scripts/browse-images.py`: a page in your browser where you search for pictures,
click one and it is saved straight into the right folder.

- **Wallpapers tab:** pick a source with the pills — **Wallhaven** (SFW only; "nord forest" falls back to
  each word when the phrase finds little), **r/unixporn through dotfiles.lol** (about 4,100 rices
  searchable by title, window manager, colorscheme and tools, best-scored first; whole-desktop screenshots,
  and the ↗ link opens the dotfiles.lol page with the dotfiles repo — Reddit itself refuses scripts, so it
  is never queried directly), **Konachan** or **yande.re** (safe rating only, wallpaper-grade art). Chips
  search each theme (Nord, Gruvbox, Rosé Pine, Tokyo Night…).
- **Logos tab — where people get terminal logos:** **Safebooru** (the biggest catalogue), **yande.re**
  (clean high-quality scans, strong for Bleach) or **Wallhaven**. Danbooru, Gelbooru and anime-pictures are
  not used: they sit behind a bot wall or need an API key. Short names are resolved to the site's tags
  ("aizen" → `aizen_sousuke`, "zero two" → `zero_two_(darling_in_the_franxx)`, "mai sakurajima" →
  `sakurajima_mai`) and other candidates show as chips, so a wrong guess is one click to fix. Logos are
  saved 849 px tall.
  - **Transparent only** (Safebooru): art that already has a transparent background. Plenty for popular
    characters (Miku has hundreds), almost none for Bleach. A transparent source is kept as a PNG.
  - **Cut out background on add:** on by default once set up, so every logo you click comes out with a
    transparent background (about 6 s each). Click the pill to turn it off for a session. Needs a one-time
    `scripts/setup-cutout.sh` (a private venv + the anime model, about 800 MB, in
    `~/.local/share/rice/rembg`; delete that folder to undo). Until it is set up the pill is greyed out.
- **Drop tab — your own pictures, e.g. from Google Images:** drag image files onto the page, click to choose
  files, copy an image (right-click → Copy image) and press Ctrl+V, or paste an image link (`https://…`) into
  the box (or press Ctrl+V with a copied link). A link is fetched by the tool under strict limits: https on
  port 443 only, public addresses only (names are resolved and refused before any connection, and checked
  again on the connection actually made and on every redirect), 30 MB, and it must really be a PNG, JPEG or
  WebP. Choose *Logo* (the default: the
  background is cut out automatically, then it lands in the logo menu) or *Wallpaper* (saved as is). Several
  files at once work. The file type is read from the bytes, so only real PNG, JPEG and WebP are accepted
  (30 MB each), and the name you give it is cleaned. The tool never downloads anything on your behalf here:
  if a drag from a web page carries only a link, it tells you to Copy image or save the file instead. A
  picture that already has a transparent background is left alone.
- **My images tab:** everything you added, with a Remove button (it goes to the Trash).

It runs only while you have it open — Quit, Ctrl+C or 30 minutes idle stops it — and listens on
127.0.0.1 behind a random token; it only ever downloads from wallhaven.cc, safebooru.org, konachan.net, yande.re,
dotfiles.lol, i.redd.it and preview.redd.it, using IDs it looks up itself. Suggestive and gory tags are filtered out. Folders:
Wallpapers go to the folder Settings → Wallpaper lists (`~/sway_rice/wallpapers/` if it exists — the same rule as `rice_settings/backend.py`, or `$RICE_WALLPAPER_DIR`). Logos go to `~/.config/rice/themes/logos/more/` (what the Super+Ctrl+T menu reads) and are copied into this checkout's `themes/logos/more/`. Remove sends files to the Trash and refuses the wallpaper in use.

**matugen is back, for surfaces only.** `scripts/theme-from-wallpaper.sh` derives
the surface, text and accent roles from the current wallpaper and merges them onto
`colors.env`:

```
wallpaper ──matugen──> BG/BG_ALT/FG/ACCENT/…  ─┐
                                               ├──> theme-gen.py ──> theme/*
theme/colors.env ── RED/GREEN/ORANGE + ANSI ──┘      (WCAG gate)
```

The split is the point. Semantic colors and the ANSI block are NOT wallpaper-
derived: a critical-battery badge that turns wallpaper-brown is decoration
rather than a warning, and re-hueing ANSI per wallpaper makes every language
look wrong in kitty. The contrast gate still runs on the merged result — it just
nudges a failing color until it clears instead of aborting, because a wallpaper
change must never leave you with an unreadable bar.

matugen is `optional` in `packages.tsv` (it is not in the Fedora repos —
`cargo install matugen`). Without it the static Ashfall palette is used and
nothing breaks.

## Keybinds

`keybinds.tsv` is the single source of truth. It generates
`config/sway/keybinds.conf` and [`config/sway/KEYBINDS.md`](config/sway/KEYBINDS.md)
(via `scripts/keybinds-gen.py`), and the `$mod+Shift+/` popup (Quickshell,
rofi fallback) reads the same TSV at runtime. The generator also fails
the build if any bind directive appears in a sway config file outside the
generated one, so the popup and docs can't silently drift; the one allowed
exception is bindsym inside a mode block (resize mode), which the TSV
documents with a doc row. Conventions kept: `$mod+Return` terminal,
`$mod+q` kill, `$mod+1…0` workspaces, `$mod+a` launcher, `$mod+b` browser.

Workspaces: **1** terminal · **2** VS Code · **3** browser · **4** VMs ·
5–9 free · 10 misc. `$mod+Shift+c/w/v` jump to 2/3/4 and launch the app if
it isn't running.

## Virtualization & VS Code notes

- Waybar's VM module polls `virsh` (one call/15 s, hidden when libvirt is
  unreachable). `verify.sh` checks `/dev/kvm` and `libvirt` group membership
  and prints the fix commands — it never changes group membership itself.
- VS Code runs native Wayland via `ELECTRON_OZONE_PLATFORM_HINT=auto`
  (environment.d) **and** an overridden `code.desktop` with explicit ozone
  flags; `verify.sh` confirms a running window is Wayland-native, not XWayland.
- virt-manager: consoles tile on the current workspace; its dialogs float
  (`config/sway/windowrules.conf`).

## Troubleshooting

- `systemctl --user status waybar swaync quickshell wallpaper-daemon`
- `journalctl --user -u <unit> -e`
- Waybar temperature reading wrong sensor → `verify.sh` lists hwmon paths;
  set `hwmon-path` in `config/waybar/config.jsonc`.
- Quickshell broken after a Fedora Qt update → COPR lag; everything falls
  back to rofi until the COPR rebuilds.
