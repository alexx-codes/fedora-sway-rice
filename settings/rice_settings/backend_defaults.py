"""Default applications (browser, PDF viewer, folders, ...) via GIO. No GTK, no root.

GIO writes ~/.config/mimeapps.list, the same file xdg-mime and every desktop
environment use, so the choice holds for all programs, not just this one.
"""
from __future__ import annotations

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio  # noqa: E402

# (label, tile icon hint, mime types that move together)
GROUPS = (
    ("Web browser", ("x-scheme-handler/http", "x-scheme-handler/https", "text/html")),
    ("Email", ("x-scheme-handler/mailto",)),
    ("PDF documents", ("application/pdf",)),
    ("Text files", ("text/plain",)),
    ("Images", ("image/png", "image/jpeg")),
    ("Video", ("video/mp4", "video/x-matroska")),
    ("Music", ("audio/mpeg", "audio/flac")),
    ("Folders", ("inode/directory",)),
)


def apps_for(mime: str) -> list[Gio.AppInfo]:
    """Installed applications that can open this type, sorted by name, no duplicates."""
    seen, out = set(), []
    for app in Gio.AppInfo.get_all_for_type(mime):
        if app.get_id() in seen or not app.should_show():
            continue
        seen.add(app.get_id())
        out.append(app)
    out.sort(key=lambda a: a.get_display_name().lower())
    # The CURRENT default must always be listed, even if it is a hidden helper
    # (such as kitty-open.desktop): otherwise the picker would show the first
    # entry and silently misreport what is really set.
    cur = Gio.AppInfo.get_default_for_type(mime, False)
    if cur is not None and cur.get_id() not in seen:
        out.insert(0, cur)
    return out


def current_default(mime: str) -> str | None:
    app = Gio.AppInfo.get_default_for_type(mime, False)
    return app.get_id() if app else None


def set_default(app_id: str, mimes: tuple[str, ...]) -> tuple[bool, str]:
    """Make `app_id` the default for every type in the group.

    Refuses an id that is not an installed application that claims to handle the
    first type, so a stray string can never write junk into mimeapps.list."""
    app = next((a for a in apps_for(mimes[0]) if a.get_id() == app_id), None)
    if app is None:
        return False, f"{app_id} is not an application that can open this type"
    try:
        for mime in mimes:
            app.set_as_default_for_type(mime)
    except Exception as exc:        # GLib.Error from a read-only mimeapps.list, say
        return False, str(exc)
    return True, ""
