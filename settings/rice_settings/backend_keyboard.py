"""Keyboard options (Caps Lock behaviour, Compose key) as sway `xkb_options`.

GUI-free. The choices become ONE sway directive,
    input type:keyboard xkb_options <comma separated options>
written through backend.apply_and_save (applied live, validated by the real sway
parser, saved atomically in the managed block of settings.conf, hand edits kept).
"""
from __future__ import annotations

from pathlib import Path

from . import backend as b

KEY = "input type:keyboard xkb_options"

# label -> xkb option token ('' means "leave the default")
CAPS_CHOICES = (
    ("Caps Lock (default)", ""),
    ("Control", "ctrl:nocaps"),
    ("Escape", "caps:escape"),
    ("Swap with Escape", "caps:swapescape"),
)
COMPOSE_CHOICES = (
    ("None", ""),
    ("Right Alt", "compose:ralt"),
    ("Right Ctrl", "compose:rctrl"),
    ("Menu key", "compose:menu"),
)


def build_options(caps_index: int, compose_index: int) -> str:
    """Indexes into CAPS_CHOICES / COMPOSE_CHOICES -> 'ctrl:nocaps,compose:ralt' ('' if none)."""
    tokens = [CAPS_CHOICES[caps_index][1], COMPOSE_CHOICES[compose_index][1]]
    return ",".join(t for t in tokens if t)


def parse_options(options: str) -> tuple[int, int]:
    """The reverse: an options string -> (caps_index, compose_index). Tokens we do not
    manage are ignored here (and preserved by apply_choices)."""
    present = {t.strip() for t in options.split(",") if t.strip()}
    caps = next((i for i, (_l, t) in enumerate(CAPS_CHOICES) if t and t in present), 0)
    comp = next((i for i, (_l, t) in enumerate(COMPOSE_CHOICES) if t and t in present), 0)
    return caps, comp


def _managed_tokens() -> set[str]:
    return {t for _l, t in CAPS_CHOICES + COMPOSE_CHOICES if t}


def merge_options(existing: str, caps_index: int, compose_index: int) -> str:
    """Replace only the options this page manages; keep any other xkb options the
    user wrote by hand (for example 'grp:alt_shift_toggle')."""
    others = [t.strip() for t in existing.split(",")
              if t.strip() and t.strip() not in _managed_tokens()]
    ours = build_options(caps_index, compose_index)
    return ",".join(others + ([ours] if ours else []))


def current_options(path: Path | None = None) -> str:
    """The xkb_options value currently saved in the managed block, or ''."""
    entries = b.read_managed(path) if path is not None else b.read_managed()
    line = entries.get(KEY, "")
    return line[len(KEY):].strip().strip('"') if line.startswith(KEY) else ""


def apply_choices(caps_index: int, compose_index: int) -> tuple[bool, str]:
    """Apply live and save. An empty result clears the directive back to the layout default."""
    merged = merge_options(current_options(), caps_index, compose_index)
    if merged:
        return b.apply_and_save(f"{KEY} {merged}")
    okd, out = b.apply_live(f'{KEY} ""')
    if okd:
        try:
            b.clear_setting(KEY)
        except (ValueError, OSError) as exc:
            return False, f"applied for this session but not saved: {exc}"
    return okd, out
