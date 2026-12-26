#!/usr/bin/env python3
"""browse-images.py — browse wallpapers and anime art, click to add it to your rice.

    browse-images.py            # opens a page in your browser (Super+Ctrl+B)
    browse-images.py --no-open  # just print the URL

Manual only: nothing runs until you start it, and it stops when you press Quit,
hit Ctrl+C, or leave it idle for 30 minutes. No daemon, no systemd unit.

  Wallpapers tab -> Wallhaven (safe-for-work only), or r/unixporn through dotfiles.lol
                    (searchable by title, window manager, colorscheme, tools; best-scored
                    first). Click one and it is saved to your wallpaper folder (below). r/unixporn posts are screenshots of
                    whole desktops: use the "page" link to find the dotfiles with the wallpaper.
                    Reddit itself refuses scripts (HTTP 403), so it is not queried directly.
  Logos tab      -> Wallhaven + Safebooru. Click one and it is resized to 849 px
                    tall and saved to ~/.config/rice/themes/logos/more/, so it
                    appears in the Super+Ctrl+T logo menu.
  My images tab  -> everything you have added, with a Remove button. Remove sends
                    the file to your desktop Trash (gio trash), so it can be restored.

Safety: the page is served on 127.0.0.1 only, every request needs a random token
that only the page knows (other websites you have open cannot drive it), the
Host header is checked, and the server only ever downloads from ALLOWED_HOSTS
(wallhaven.cc, safebooru.org, dotfiles.lol, i.redd.it, preview.redd.it) using IDs it looks
up itself, never a URL sent by the page.
Safebooru results are filtered against a list of suggestive/gory tags (SAFEBOORU_EXCLUDE).

Where clicks land:
  wallpapers -> the folder Settings -> Wallpaper lists. Same rule as rice_settings/backend.py:
                $RICE_WALLPAPER_DIR, else ~/sway_rice/wallpapers, else ~/Pictures/wallpapers,
                else ~/.config/rice/wallpapers.
  logos      -> ~/.config/rice/themes/logos/more (what the Super+Ctrl+T menu reads), plus a copy in
                your repo checkout, ~/sway_rice/fedora-sway-rice/themes/logos/more.
Remove sends the file (and the logo's repo copy) to the Trash; the wallpaper currently in use is refused.

Env overrides: RICE_DIR, RICE_WALLPAPER_DIR, RICE_REPO (repo checkout; empty = no repo copy),
RICE_BROWSE_TRASH=move to move instead of gio trash (tests).
"""
import errno
import hashlib
import http.client
import http.server
import ipaddress
import json
import os
import re
import secrets
import shutil
import socket
import socketserver
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path

RICE = Path(os.environ.get("RICE_DIR", Path.home() / ".config/rice"))
LOGO_DIR = RICE / "themes/logos/more"


def wallpaper_dir(home=None) -> Path:
    """Same rule as the Settings app (rice_settings/backend.py wallpaper_dir), so a click lands
    in the folder its Wallpaper picker lists."""
    env = os.environ.get("RICE_WALLPAPER_DIR")
    if env:
        return Path(env).expanduser()
    home = Path(home) if home else Path.home()
    for d in (home / "sway_rice" / "wallpapers", home / "Pictures" / "wallpapers"):
        if d.is_dir():
            return d
    return RICE / "wallpapers"


WALL_DIR = wallpaper_dir()


def _find_repo():
    """The repo checkout to keep a copy in. $RICE_REPO if set (empty = no repo copy), else
    ~/sway_rice/fedora-sway-rice when it is there."""
    env = os.environ.get("RICE_REPO")
    if env is not None:
        return Path(env) if env else None
    cand = Path.home() / "sway_rice/fedora-sway-rice"
    return cand if (cand / "install.sh").is_file() else None


REPO = _find_repo()
REPO_WALL = None  # wallpapers live in the folder Settings reads; only logos get a repo copy
REPO_LOGO = REPO / "themes/logos/more" if REPO else None
IMG_EXT = {".jpg", ".jpeg", ".png", ".webp"}
UA = "rice-image-browser/1.0"
IDLE_SECONDS = 30 * 60
MAX_BYTES = 40_000_000
MAX_UPLOAD = 30_000_000   # one dropped file
LOGO_HEIGHT = 849

# Safebooru is user-uploaded; its "safe" rating still lets some suggestive art
# through, so these tags are always excluded from the Logos search.
SAFEBOORU_EXCLUDE = ["breasts", "large_breasts", "huge_breasts", "cleavage", "underwear", "panties",
                     "swimsuit", "bikini", "lingerie", "bunny_girl", "bunnysuit", "playboy_bunny",
                     "ass", "thighs", "sideboob", "underboob", "nude", "bare_shoulders",
                     "blood", "gore", "bdsm", "bondage", "see-through", "skindentation", "torn_clothes", "bikini_top",
                     "leotard", "thong", "naked_shirt", "panty_peek", "pantyshot", "upskirt", "lactation", "groin",
                     "navel", "midriff", "covered_nipples", "cameltoe", "spread_legs", "shirt_lift", "skirt_lift",
                     "wet", "wet_clothes", "crop_top", "no_bra", "topless", "bottomless", "breast_press"]

ALLOWED_HOSTS = ("wallhaven.cc", "safebooru.org", "dotfiles.lol", "i.redd.it", "preview.redd.it",
                 "konachan.net", "yande.re")
BOORU_SITES = {"konachan": "konachan.net", "yandere": "yande.re"}   # Moebooru boorus (safe rating only)

STATE = {"token": "", "last": time.time(), "server": None, "tag": "", "cands": [], "index": None, "index_at": 0.0}


# --------------------------------------------------------------- sources
def http_get(url: str, limit: int = MAX_BYTES) -> bytes:
    host = urllib.parse.urlparse(url).hostname or ""
    if not any(host == d or host.endswith("." + d) for d in ALLOWED_HOSTS):
        raise ValueError(f"refusing to fetch from {host}")
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=40) as r:
        data = r.read(limit + 1)
    if len(data) > limit:
        raise ValueError("file too large")
    return data


def _wallhaven_once(q: str, kind: str, page: int) -> list:
    # Wallhaven's SFW filter still lets in photos of people in swimwear and the like;
    # "women"/"model" are its photo tags (anime art is tagged "anime girls", so it is unaffected)
    q = " ".join([q.strip()] + ["-women", "-model", "-bikini", "-cleavage", "-lingerie", "-underwear"]).strip()
    p = {"q": q, "categories": "010" if kind == "logo" else "110", "purity": "100",
         "sorting": "relevance" if q.split()[0] not in ("-women",) else "toplist", "page": str(page)}
    if kind == "logo":
        p.update(ratios="portrait", atleast="700x1000")
    else:
        p.update(ratios="16x9,16x10", atleast="1920x1080")
    d = json.loads(http_get("https://wallhaven.cc/api/v1/search?" + urllib.parse.urlencode(p)))
    return [{"source": "wallhaven", "id": r["id"], "thumb": r["thumbs"]["small"] if kind == "wall" else r["thumbs"]["large"],
             "res": r["resolution"], "page": "https://wallhaven.cc/w/" + r["id"]} for r in d.get("data", [])]


def wallhaven_search(q: str, kind: str, page: int) -> list:
    """Wallhaven ANDs every word ("nord forest" -> only pictures tagged both, often 1).
    When the full phrase finds little, also search each word alone and merge, phrase first."""
    out = _wallhaven_once(q, kind, page)
    words = [w for w in q.split() if not w.startswith(("-", "+"))]
    if len(out) < 12 and len(words) > 1 and page == 1:
        seen = {r["id"] for r in out}
        for w in words[:4]:                  # each word is a request, and Wallhaven rate-limits (HTTP 429)
            try:
                found = _wallhaven_once(w, kind, 1)
            except (urllib.error.URLError, OSError, ValueError):
                break                        # keep what we have
            for r in found:
                if r["id"] not in seen:
                    seen.add(r["id"])
                    out.append(r)
    return out


def safebooru_candidates(words) -> list:
    """Safebooru tags use full names (grimmjow_jaegerjaquez, kuchiki_rukia), so "grimmjow"
    alone finds nothing. Ask its tag index for tags containing the word (500 at most, or
    aizen_sousuke falls off the list) and rank them: character or series tags before
    others, then post count (an exact match counts five times, so "bleach" finds the series).
    Several words ("mai sakurajima") match tags holding all of them in any order
    (sakurajima_mai). Returns [(name, count), ...], busiest first."""
    words = [words] if isinstance(words, str) else list(words)
    # one LIKE pattern per word order: %zero%two% finds zero_two_(...), %two%zero% the reverse
    patterns = ["%".join(words)] + (["%".join(reversed(words))] if len(words) > 1 else [])
    rows = []
    for pat in patterns:
        try:
            url = "https://safebooru.org/index.php?" + urllib.parse.urlencode(
                {"page": "dapi", "s": "tag", "q": "index", "name_pattern": f"%{pat}%", "limit": "500"})
            xml = http_get(url, 600_000).decode("utf-8", "replace")
        except (ValueError, urllib.error.URLError, OSError):
            continue
        rows += [(int(m.group(1)), int(m.group(2)), m.group(3)) for m in re.finditer(
            r'<tag [^>]*?type="(\d+)"[^>]*?count="(\d+)"[^>]*?name="([^"]+)"', xml)]
    return rank_tags(rows, words)


def best_safebooru_tag(words) -> str:
    cands = safebooru_candidates(words)
    STATE["cands"] = [{"tag": n, "count": c} for n, c in cands]
    return cands[0][0] if cands else (words if isinstance(words, str) else "_".join(words))


def safebooru_search(q: str, page: int, cutout: bool = False) -> list:
    tags = "_".join(re.sub(r"[^\w\-]", " ", q).lower().split())  # "ulquiorra cifer" -> ulquiorra_cifer
    STATE["cands"] = []
    words = re.sub(r"[^\w\-]", " ", q).lower().split()
    if words and "_" not in q:  # a full tag like aizen_sousuke is used exactly as typed
        tags = best_safebooru_tag(words)
    STATE["tag"] = tags
    parts = ([tags] if tags else []) + ["highres", "solo", "sort:score:desc"] + (["transparent_background"] if cutout else [])
    url = "https://safebooru.org/index.php?" + urllib.parse.urlencode(
        {"page": "dapi", "s": "post", "q": "index", "json": "1", "limit": "100", "pid": str(page - 1),
         "tags": " ".join(parts)})
    raw = http_get(url).decode("utf-8", "replace").strip()
    rows = json.loads(raw) if raw else []
    bad = set(SAFEBOORU_EXCLUDE)
    out = []
    for r in rows:
        # Safebooru limits how many tags a query may exclude, so the clean-up is
        # done here, on every tag of every post, instead of in the query.
        if bad & set(str(r.get("tags", "")).split()):
            continue
        if r["height"] < r["width"] * 1.1 or r["width"] < 700:
            continue
        base = r["image"].rsplit(".", 1)[0]
        out.append({"source": "safebooru", "id": str(r["id"]),
                    "thumb": f"https://safebooru.org/thumbnails/{r['directory']}/thumbnail_{base}.jpg",
                    "res": f"{r['width']}x{r['height']}",
                    "page": f"https://safebooru.org/index.php?page=post&s=view&id={r['id']}"})
    return out


def rank_tags(rows, words) -> list:
    """rows: (type, count, name). Keep tags holding every word as a whole token, rank character
    and series tags first, then by post count (exact match x5). Returns [(name, count)]."""
    out, seen = [], set()
    for ttype, c, name in rows:
        if (name not in seen and all(w in re.split(r"[_()]+", name) for w in words)
                and not re.search(r"\d$|_\(cosplay\)$", name) and c > 0):
            seen.add(name)
            boost = 5 if name == "_".join(words) else 1
            out.append((ttype in (3, 4), c * boost, c, name))
    out.sort(reverse=True)
    return [(n, c) for _, _, c, n in out[:10]]


def moebooru_candidates(host: str, words) -> list:
    rows = []
    for w in sorted(set(words), key=len, reverse=True)[:3]:
        try:
            raw = http_get(f"https://{host}/tag.json?" + urllib.parse.urlencode(
                {"name": w, "order": "count", "limit": "200"}), 600_000)
            rows += [(int(t.get("type", 0)), int(t.get("count", 0)), str(t.get("name", "")))
                     for t in json.loads(raw)]
        except (ValueError, urllib.error.URLError, OSError):
            continue
    return rank_tags(rows, words)


def moebooru_search(site: str, q: str, kind: str, page: int) -> list:
    """Konachan / yande.re: smaller catalogues than Safebooru but clean, well-tagged art."""
    host = BOORU_SITES[site]
    words = re.sub(r"[^\w\-]", " ", q).lower().split()
    tag, STATE["cands"] = "", []
    if words and "_" in q:
        tag = "_".join(words)
    elif words:
        cands = moebooru_candidates(host, words)
        STATE["cands"] = [{"tag": n, "count": c} for n, c in cands]
        tag = cands[0][0] if cands else "_".join(words)
    STATE["tag"] = tag
    qs = urllib.parse.urlencode({"tags": f"{tag} rating:safe order:score".strip(), "limit": "100", "page": str(page)})
    rows = json.loads(http_get(f"https://{host}/post.json?{qs}") or b"[]")
    bad, out = set(SAFEBOORU_EXCLUDE), []
    for r in rows:
        if r.get("rating") != "s" or bad & set(str(r.get("tags", "")).split()):
            continue
        w, h = int(r.get("width", 0)), int(r.get("height", 0))
        if kind == "logo" and (h < w * 1.1 or w < 500):   # portrait art only
            continue
        if kind == "wall" and (w < 1600 or w < h):
            continue
        out.append({"source": site, "id": str(r["id"]), "thumb": r["preview_url"], "res": f"{w}x{h}",
                    "page": f"https://{host}/post/show/{r['id']}"})
    return out


UNIX_ID = re.compile(r"reddit-[a-z0-9]{4,10}")


def unixporn_index() -> list:
    """dotfiles.lol embeds every r/unixporn rice it knows (~4000) in one page: id, title, WM,
    distro, colorscheme, tools, score and the i.redd.it screenshot. Fetched once, kept 15 min."""
    if STATE["index"] is not None and time.time() - STATE["index_at"] < 900:
        return STATE["index"]
    html = http_get("https://dotfiles.lol/rices", 12_000_000).decode("utf-8", "replace").replace('\\"', '"')
    dec, out, pos = json.JSONDecoder(), [], 0
    while True:
        i = html.find('{"id":"reddit-', pos)
        if i < 0:
            break
        try:
            obj, end = dec.raw_decode(html, i)
        except json.JSONDecodeError:
            pos = i + 1
            continue
        pos = end
        if isinstance(obj, dict) and UNIX_ID.fullmatch(str(obj.get("id", ""))) and obj.get("preview_image"):
            out.append(obj)
    STATE["index"], STATE["index_at"] = out, time.time()
    return out


def unixporn_search(q: str, page: int) -> list:
    words = [w for w in re.sub(r"[^\w\- ]", " ", q.lower()).split() if w]
    rows = []
    for r in unixporn_index():
        hay = " ".join([str(r.get("title", "")), str(r.get("wm", "")), str(r.get("distro", "")),
                        str(r.get("colorscheme", "")), " ".join(map(str, r.get("utils_used") or [])),
                        str(r.get("author", ""))]).lower()
        if all(w in hay for w in words):
            rows.append(r)
    rows.sort(key=lambda r: r.get("score") or 0, reverse=True)
    start = (page - 1) * 40
    return [{"source": "unixporn", "id": r["id"], "thumb": r["preview_image"],
             "res": f"{r.get('wm') or '?'} · {r.get('colorscheme') or '-'} · ▲{r.get('score') or 0}",
             "title": str(r.get("title", ""))[:120],
             "page": "https://dotfiles.lol/rices/" + r["id"]} for r in rows[start:start + 40]]


class _PublicHTTPS(http.client.HTTPSConnection):
    """Refuses to talk to a private/loopback/link-local address: checked on the address actually
    connected to, so a DNS answer that changes between lookup and connect gains nothing."""
    def connect(self):
        # resolve first and refuse before any connection is attempted ...
        for fam, _, _, _, addr in socket.getaddrinfo(self.host, self.port or 443, type=socket.SOCK_STREAM):
            if not ipaddress.ip_address(addr[0].split("%")[0]).is_global:
                raise ValueError("refusing to fetch from a private address")
        super().connect()
        # ... and check again on the address actually connected to (DNS can change between the two)
        ip = self.sock.getpeername()[0]
        if not ipaddress.ip_address(ip.split("%")[0]).is_global:
            self.sock.close()
            raise ValueError("refusing to fetch from a private address")


def fetch_public(url: str, limit: int = MAX_BYTES) -> bytes:
    """Download from a link the user pasted. https only, port 443, public addresses
    only (also across redirects), size capped. The caller sniffs the content."""
    for _ in range(4):
        u = urllib.parse.urlparse(url)
        if u.scheme != "https" or not u.hostname or u.port not in (None, 443) or u.username:
            raise ValueError("only plain https image links are fetched")
        conn = _PublicHTTPS(u.hostname, timeout=30)
        try:
            conn.request("GET", (u.path or "/") + (f"?{u.query}" if u.query else ""),
                         headers={"User-Agent": UA, "Accept": "image/*"})
            r = conn.getresponse()
            if r.status in (301, 302, 303, 307, 308) and r.getheader("Location"):
                url = urllib.parse.urljoin(url, r.getheader("Location"))
                continue
            if r.status != 200:
                raise ValueError(f"that site answered HTTP {r.status}")
            data = r.read(limit + 1)
        finally:
            conn.close()
        if len(data) > limit:
            raise ValueError("file too large")
        return data
    raise ValueError("too many redirects")


def sniff_ext(data: bytes) -> str:
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png"
    if data[:3] == b"\xff\xd8\xff":
        return ".jpg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    raise ValueError("that link is not a PNG, JPEG or WebP image")


def resolve_full_url(source: str, pid: str) -> str:
    """Look the image URL up ourselves from the ID. Never trust a URL from the page."""
    if source == "wallhaven":
        if not re.fullmatch(r"[a-z0-9]{4,10}", pid):
            raise ValueError("bad id")
        d = json.loads(http_get(f"https://wallhaven.cc/api/v1/w/{pid}"))["data"]
        if d.get("purity") != "sfw":
            raise ValueError("not a safe-for-work image")
        return d["path"]
    if source == "safebooru":
        if not re.fullmatch(r"\d{1,10}", pid):
            raise ValueError("bad id")
        raw = http_get("https://safebooru.org/index.php?" + urllib.parse.urlencode(
            {"page": "dapi", "s": "post", "q": "index", "json": "1", "id": pid})).decode()
        rows = json.loads(raw) if raw.strip() else []
        if not rows:
            raise ValueError("no such post")
        r = rows[0]
        return f"https://safebooru.org/images/{r['directory']}/{r['image']}"
    if source in BOORU_SITES:
        if not re.fullmatch(r"\d{1,10}", pid):
            raise ValueError("bad id")
        host = BOORU_SITES[source]
        rows = json.loads(http_get(f"https://{host}/post.json?" + urllib.parse.urlencode({"tags": f"id:{pid}"})) or b"[]")
        if not rows or rows[0].get("rating") != "s":
            raise ValueError("no such safe post")
        return str(rows[0]["file_url"])
    if source == "unixporn":
        if not UNIX_ID.fullmatch(pid):
            raise ValueError("bad id")
        for r in unixporn_index():
            if r["id"] == pid:
                return str(r["preview_image"])
        raise ValueError("no such rice")
    raise ValueError("unknown source")


# --------------------------------------------------------------- actions
def have_magick() -> str:
    return shutil.which("magick") or shutil.which("convert") or ""


def rembg_bin() -> str:
    """Optional background remover: on PATH, or the venv scripts/setup-cutout.sh makes."""
    own = Path(os.environ.get("RICE_REMBG_VENV") or Path.home() / ".local/share/rice/rembg") / "bin/rembg"
    return shutil.which("rembg") or (str(own) if own.is_file() else "")


def is_opaque(im: str, path: Path) -> bool:
    r = subprocess.run([im, f"{path}[0]", "-format", "%[opaque]", "info:"], capture_output=True, text=True, timeout=60)
    return r.stdout.strip().lower() != "false"


def safe_name(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:24] or "image"


def mirror(src: Path, dest_dir) -> "str | None":
    """Best-effort copy into the repo checkout; never makes the add fail."""
    if dest_dir is None:
        return None
    try:
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / src.name
        if not dest.exists():
            tmp = dest.with_name(f".{dest.name}.part")
            shutil.copy2(src, tmp)
            os.replace(tmp, dest)
        return str(dest)
    except OSError:
        return None


def _trash(p: Path) -> str:
    if os.environ.get("RICE_BROWSE_TRASH") != "move" and shutil.which("gio"):
        r = subprocess.run(["gio", "trash", str(p)], capture_output=True, text=True)
        if r.returncode == 0:
            return "moved to Trash"
    trash = RICE / ".removed"
    trash.mkdir(parents=True, exist_ok=True)
    shutil.move(str(p), trash / f"{int(time.time())}-{p.name}")
    return f"moved to {trash}"


def _saved(dest: Path, repo_dir, note: str = "") -> dict:
    out = {"ok": True, "file": dest.name, "saved": [str(dest)]}
    m = mirror(dest, repo_dir)
    if m:
        out["saved"].append(m)
    if note:
        out["note"] = note
    return out


def add_image(source: str, pid: str, kind: str, label: str, cutout: "bool | None" = None) -> dict:
    """cutout: True = require background removal, False = never, None = automatic (on when rembg is set up)."""
    url = resolve_full_url(source, pid)
    data = http_get(url)
    ext = Path(urllib.parse.urlparse(url).path).suffix.lower()
    if ext not in IMG_EXT:
        raise ValueError("unexpected file type")
    if kind == "logo" and source == "unixporn":
        raise ValueError("r/unixporn posts are whole-desktop screenshots; use them as wallpapers only")
    # ids from different sites can match, so only Safebooru keeps the bare id (older files)
    key = pid if source == "safebooru" else f"{source[0]}{pid}"
    return store_image(data, ext, kind, f"{source}-{pid.removeprefix('reddit-')}", key, label, cutout)


def upload_image(data: bytes, kind: str, name: str, cutout: "bool | None" = None) -> dict:
    """A file the user dropped on the page. The type is sniffed from the bytes, never from the name."""
    ext = sniff_ext(data)
    sha = hashlib.sha1(data).hexdigest()
    stem = safe_name(Path(name).stem) or "dropped"
    return store_image(data, ext, kind, f"drop-{stem}-{sha[:6]}", f"u{sha[:10]}", stem, cutout)


def fetch_url_image(url: str, kind: str, cutout: "bool | None" = None) -> dict:
    """An image link the user pasted: fetched with fetch_public's limits, then stored like a dropped file."""
    url = url.strip()
    if len(url) > 2000 or not re.fullmatch(r"\S+", url):
        raise ValueError("that does not look like a link")
    if not url.lower().startswith("https://"):
        raise ValueError("only https:// image links are fetched; copy the image address, or save the file and drop it")
    data = fetch_public(url, MAX_UPLOAD)
    name = Path(urllib.parse.unquote(urllib.parse.urlparse(url).path)).name or "linked"
    return upload_image(data, kind, name, cutout)


def store_image(data: bytes, ext: str, kind: str, wall_stem: str, key: str, label: str,
                cutout: "bool | None") -> dict:
    if kind == "wall":
        WALL_DIR.mkdir(parents=True, exist_ok=True)
        dest = WALL_DIR / f"{wall_stem}{ext}"
        if dest.exists():
            return _saved(dest, REPO_WALL, "already added")
        tmp = dest.with_name(f".{dest.name}.part")
        tmp.write_bytes(data)
        os.replace(tmp, dest)
        return _saved(dest, REPO_WALL)
    if kind != "logo":
        raise ValueError("unknown kind")
    im = have_magick()
    if not im:
        raise ValueError("ImageMagick (magick) is needed to prepare logos")
    rb = rembg_bin() if cutout is not False else ""
    if cutout is True and not rb:
        raise ValueError("background removal is not set up: run scripts/setup-cutout.sh once")
    LOGO_DIR.mkdir(parents=True, exist_ok=True)
    base = f"{safe_name(label)}-{key}"
    if any((LOGO_DIR / f"{base}{e}").exists() for e in (".png", ".jpg")):
        return _saved(next(LOGO_DIR / f"{base}{e}" for e in (".png", ".jpg") if (LOGO_DIR / f"{base}{e}").exists()),
                      REPO_LOGO, "already added")
    src = LOGO_DIR / f".{key}.src{ext}"
    cut = LOGO_DIR / f".{key}.cut.png"
    tmp = LOGO_DIR / f".{base}.part"
    try:
        src.write_bytes(data)
        work = src
        # automatic mode leaves a picture that is already transparent alone (nothing to cut out)
        if rb and cutout is None and not is_opaque(im, src):
            rb = ""
        if rb:
            r = subprocess.run([rb, "i", "-m", "isnet-anime", str(src), str(cut)],
                               capture_output=True, text=True, timeout=300)
            if r.returncode != 0 or not cut.exists():
                raise ValueError("background removal failed")
            work = cut
        # a cut-out (made here, or already transparent at the source) stays a PNG with its alpha,
        # trimmed to the figure; a plain picture becomes a JPG as before
        keep_alpha = bool(rb) or not is_opaque(im, work)
        if keep_alpha:
            dest = LOGO_DIR / f"{base}.png"
            cmd = [im, f"{work}[0]", "-trim", "+repage", "-resize", f"x{LOGO_HEIGHT}", "-strip", f"PNG32:{tmp}"]
        else:
            dest = LOGO_DIR / f"{base}.jpg"
            cmd = [im, f"{work}[0]", "-background", "white", "-alpha", "remove", "-alpha", "off",
                   "-resize", f"x{LOGO_HEIGHT}", "-strip", "-quality", "90", f"JPEG:{tmp}"]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        if r.returncode != 0 or not tmp.exists():
            raise ValueError("could not read that image")
        os.replace(tmp, dest)
    finally:
        for f in (src, cut, tmp):
            f.unlink(missing_ok=True)
    return _saved(dest, REPO_LOGO, "cut out" if rb else ("transparent" if keep_alpha else ""))


FAV_FILE_REL = "themes/logos/favorites.txt"


def fav_path() -> Path:
    return RICE / FAV_FILE_REL


def read_favs() -> list:
    """Lines of favorites.txt (ids like more/aizen-4713931); comments and blanks are kept as they are."""
    try:
        return fav_path().read_text().splitlines()
    except OSError:
        return []


_FAV_LOCK = threading.RLock()    # the server is threaded: read-modify-write of favorites.txt must not interleave


def write_favs(lines) -> None:
    f = fav_path()
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f".{f.name}.part")
    tmp.write_text("\n".join(lines) + ("\n" if lines else ""))
    os.replace(tmp, f)


def set_star(name: str, on: bool) -> dict:
    """Star or unstar a logo in My images; the logo menu lists starred ones first."""
    if name != os.path.basename(name) or name.startswith(".") or not (LOGO_DIR / name).is_file():
        raise ValueError("no such logo")
    fid = f"more/{Path(name).stem}"
    with _FAV_LOCK:
        lines = [l for l in read_favs() if l.strip() != fid]
        if on:
            lines.append(fid)
        write_favs(lines)
    return {"ok": True, "starred": on}


def mine() -> dict:
    def ls(d: Path):
        if not d.is_dir():
            return []
        return sorted(p.name for p in d.iterdir()
                      if p.is_file() and not p.is_symlink() and p.suffix.lower() in IMG_EXT and not p.name.startswith("."))
    favs = {l.strip() for l in read_favs()}
    logos = ls(LOGO_DIR)
    return {"wall": ls(WALL_DIR), "logo": logos, "fav": [n for n in logos if f"more/{Path(n).stem}" in favs]}


def remove_image(kind: str, name: str) -> dict:
    d = {"wall": WALL_DIR, "logo": LOGO_DIR}.get(kind)
    if d is None or name != os.path.basename(name) or name.startswith("."):
        raise ValueError("bad name")
    p = d / name
    if not p.is_file() or p.is_symlink():
        raise ValueError("no such file")
    # the wallpaper currently in use must not be pulled out from under swaylock/the daemon
    for link in {RICE / "wallpapers/current", RICE / "wallpapers/current-lock",
                 WALL_DIR / "current", WALL_DIR / "current-lock"}:
        if link.is_symlink() and os.path.realpath(link) == str(p.resolve()):
            raise ValueError("that is the wallpaper in use right now; pick another one first")
    note = _trash(p)
    if kind == "logo":                                    # a removed logo must not linger as a star
        with _FAV_LOCK:
            if read_favs():
                write_favs([l for l in read_favs() if l.strip() != f"more/{Path(name).stem}"])
    twin = REPO_WALL if kind == "wall" else REPO_LOGO
    if twin is not None and (twin / name).is_file() and not (twin / name).is_symlink():
        try:
            _trash(twin / name)   # otherwise the repo copy would sit there as if still wanted
        except OSError:
            pass
    return {"ok": True, "note": note}


# --------------------------------------------------------------- server
PAGE = r"""<!doctype html><meta charset=utf-8><title>Rice image browser</title>
<meta name=viewport content="width=device-width,initial-scale=1"><meta name=referrer content=no-referrer>
<style>
:root{color-scheme:dark;--bg:#0d0e11;--bg2:#101217;--hl:#1a1d24;--sel:#2c313b;--line:#242830;--fg:#c8ccd2;--dim:#a2a9b3;--mut:#737b87;--acc:#8fa0b3;--acc2:#a8899a;--ok:#7fb08f;--bad:#c9736f}
*{box-sizing:border-box}body{margin:0;font:14px/1.4 system-ui,-apple-system,"Segoe UI",sans-serif;background:var(--bg);color:var(--fg)}
button,input,select{font:inherit;color:inherit}button{cursor:pointer}
header{position:sticky;top:0;z-index:5;background:color-mix(in srgb,var(--bg) 88%,transparent);backdrop-filter:blur(14px);border-bottom:1px solid var(--line)}
.bar{display:flex;align-items:center;gap:14px;padding:12px 22px;flex-wrap:wrap}
.brand{font-weight:650;letter-spacing:.02em;color:var(--fg);display:flex;align-items:center;gap:9px;margin-right:6px}
.brand i{width:10px;height:10px;border-radius:3px;background:linear-gradient(135deg,var(--acc),var(--acc2));display:inline-block}
.seg{display:inline-flex;background:var(--bg2);border:1px solid var(--line);border-radius:11px;padding:3px;gap:2px}
.seg button{background:none;border:0;border-radius:8px;padding:6px 14px;color:var(--dim);transition:background .15s,color .15s}
.seg button:hover{color:var(--fg)}.seg button.on{background:var(--sel);color:#fff;box-shadow:0 1px 0 #ffffff12 inset}
.seg .n{margin-left:6px;font-size:11px;color:var(--mut)}
.search{flex:1;min-width:260px;max-width:560px;display:flex;align-items:center;gap:8px;background:var(--bg2);border:1px solid var(--line);border-radius:11px;padding:0 6px 0 14px;transition:border-color .15s,box-shadow .15s}
.search:focus-within{border-color:var(--acc);box-shadow:0 0 0 3px #8fa0b322}
.search input{flex:1;background:none;border:0;outline:0;padding:9px 0;min-width:0}.search input::placeholder{color:var(--mut)}
.search kbd{font:11px ui-monospace,monospace;color:var(--mut);border:1px solid var(--line);border-radius:5px;padding:1px 6px}
.go{background:var(--acc);color:#0d0e11;border:0;border-radius:8px;padding:6px 14px;font-weight:600}.go:hover{filter:brightness(1.1)}
.ghost{background:none;border:1px solid var(--line);border-radius:9px;padding:6px 12px;color:var(--dim)}.ghost:hover{border-color:var(--mut);color:var(--fg)}
.sub{display:flex;align-items:center;gap:10px;padding:0 22px 12px;flex-wrap:wrap}
.pill{background:var(--bg2);border:1px solid var(--line);border-radius:999px;padding:4px 13px;color:var(--dim);font-size:13px;transition:all .15s}
.pill:hover{border-color:var(--mut);color:var(--fg)}.pill.on{background:#8fa0b31f;border-color:var(--acc);color:#dfe6ee}
.pill.off{opacity:.55;cursor:help}.sep{width:1px;height:20px;background:var(--line)}
main{padding:18px 22px 60px;max-width:1700px;margin:0 auto}
.hint{color:var(--mut);margin:0 0 12px;max-width:80ch}.chips{display:flex;gap:7px;flex-wrap:wrap;margin:0 0 16px}
.chips .pill{font-size:12px;padding:3px 11px}
.grid{display:grid;gap:14px;grid-template-columns:repeat(auto-fill,minmax(var(--w),1fr))}
.card{position:relative;background:var(--hl);border:1px solid var(--line);border-radius:14px;overflow:hidden;cursor:pointer;transition:transform .15s,border-color .15s,box-shadow .2s}
.card:hover{transform:translateY(-3px);border-color:var(--acc);box-shadow:0 10px 28px #0009}
.ph{height:var(--h);display:block;background:#15171c}
.logo .ph{background:conic-gradient(#1b1e25 25%,#14161b 0 50%,#1b1e25 0 75%,#14161b 0) 0 0/18px 18px}
.card img{width:100%;height:100%;display:block;object-fit:cover;opacity:0;transition:opacity .35s}.card img.ld{opacity:1}
.logo .card img{object-fit:contain}
.ov{position:absolute;inset:auto 0 0 0;display:flex;align-items:center;justify-content:space-between;gap:8px;padding:26px 10px 9px;background:linear-gradient(transparent,#000d);font-size:12px;color:#cfd3da;opacity:0;transition:opacity .15s}
.card:hover .ov{opacity:1}.ov b{background:var(--acc);color:#0d0e11;border-radius:7px;padding:3px 10px;font-weight:650}
.t{padding:8px 11px;font-size:12px;color:var(--dim);line-height:1.3;max-height:3.9em;overflow:hidden}
.pg{position:absolute;top:8px;left:8px;background:#000a;color:#fff;border-radius:8px;padding:2px 8px;font-size:12px;text-decoration:none;opacity:0;transition:opacity .15s;z-index:1}
.card:hover .pg{opacity:1}
.badge{position:absolute;top:8px;right:8px;border-radius:8px;padding:3px 10px;font-size:12px;font-weight:650;display:none;z-index:1}
.card.done{border-color:var(--ok)}.card.done .badge{display:block;background:var(--ok);color:#0d0e11}
.card.busy{opacity:.55;pointer-events:none}.card.err{border-color:var(--bad)}
.star{position:absolute;top:8px;left:8px;background:#000a;border:0;border-radius:8px;color:#fff;padding:2px 9px;font-size:16px;z-index:1;opacity:.0;transition:opacity .15s}.card:hover .star,.star.on{opacity:1}.star.on{color:#f0c36d}
.rm{position:absolute;top:8px;right:8px;background:#a04440ee;border:0;border-radius:8px;color:#fff;padding:3px 11px;z-index:1;opacity:0;transition:opacity .15s}.card:hover .rm{opacity:1}
.sk{height:var(--h);border-radius:14px;background:linear-gradient(100deg,var(--hl) 30%,#232731 50%,var(--hl) 70%) 0 0/300% 100%;animation:sh 1.3s infinite}
@keyframes sh{to{background-position:-300% 0}}
.empty{grid-column:1/-1;text-align:center;color:var(--mut);padding:60px 0}.empty b{display:block;color:var(--dim);font-size:16px;margin-bottom:6px}
#more{display:block;margin:24px auto 0}
.dz{border:2px dashed var(--line);border-radius:18px;background:var(--bg2);padding:54px 20px;text-align:center;cursor:pointer;display:flex;flex-direction:column;gap:6px;transition:all .15s}
.dz b{font-size:18px;color:var(--fg)}.dz span{color:var(--mut)}.dz:hover,.dz.over{border-color:var(--acc);background:#8fa0b312}
.dlink{display:flex;gap:10px;margin:14px 0 0;max-width:760px}.dlink input{flex:1;background:var(--bg2);border:1px solid var(--line);border-radius:11px;padding:9px 14px;outline:0}.dlink input:focus{border-color:var(--acc);box-shadow:0 0 0 3px #8fa0b322}
.dopts{display:flex;align-items:center;gap:14px;flex-wrap:wrap;margin:14px 0 18px}
#toast{position:fixed;left:50%;bottom:22px;transform:translate(-50%,30px);background:var(--sel);border:1px solid var(--line);border-radius:12px;padding:10px 18px;max-width:80vw;overflow-wrap:anywhere;box-shadow:0 12px 36px #000a;opacity:0;pointer-events:none;transition:all .25s;z-index:9}
#toast.show{opacity:1;transform:translate(-50%,0)}#toast.bad{border-color:var(--bad)}#toast.good{border-color:var(--ok)}
</style>
<header>
<div class=bar>
 <span class=brand><i></i>Rice images</span>
 <span class=seg id=tabs><button class="tab on" data-t=wall>Wallpapers</button><button class=tab data-t=logo>Logos</button><button class=tab data-t=drop>Drop</button><button class=tab data-t=mine>My images<span class=n id=mn></span></button></span>
 <label class=search id=sf><input type=text id=q placeholder="Search a character, theme or place…" autocomplete=off><kbd>/</kbd><button class=go id=go>Search</button></label>
 <span style="flex:1"></span><button class=ghost id=quit>Quit</button>
</div>
<div class=sub id=sub><span class=seg id=srcs></span><span class=sep id=sep style="display:none"></span><span id=filters style="display:flex;gap:8px"></span></div>
</header>
<main><section id=drop style="display:none">
 <div class=dz id=dz><b>Drop images here</b><span>or click to choose files · or copy an image (or its link) and press Ctrl+V</span>
  <input type=file id=file accept="image/png,image/jpeg,image/webp" multiple hidden></div>
 <div class=dlink><input type=text id=url placeholder="…or paste an image link (https://…) and press Enter" autocomplete=off><button class=go id=urlgo>Add link</button></div>
 <div class=dopts><span class=seg id=dkind><button data-k=logo class=on>Logo · background cut out</button><button data-k=wall>Wallpaper</button></span>
  <span class=hint style="margin:0">From Google Images: drag the picture in, or right-click → Copy image and press Ctrl+V here. Logos are cut out automatically.</span></div>
 <div class=grid id=dgrid style="--w:190px;--h:270px"></div></section>
<p class=hint id=hint></p><div class=chips id=chips></div><div class=grid id=grid></div><button class=ghost id=more style="display:none">Load more</button></main>
<div id=toast></div>
<script>
const P=new URLSearchParams(location.search),T=P.get('t');let tab='wall',src='wallhaven',page=1,info={},cut=false,cc=true,tt;
const $=s=>document.querySelector(s),esc=x=>String(x).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
function toast(t,k){const e=$('#toast');e.textContent=t;e.className='show '+(k||'');clearTimeout(tt);tt=setTimeout(()=>e.className='',k==='bad'?7000:4500)}
async function api(path,body){const r=await fetch(path,{method:'POST',headers:{'X-Token':T,'Content-Type':'application/json'},body:JSON.stringify(body||{})});
 const j=await r.json().catch(()=>({ok:false,error:'bad response'}));if(!r.ok||j.ok===false)throw new Error(j.error||r.status);return j}
const SRC={wall:[['wallhaven','Wallhaven'],['unixporn','r/unixporn'],['konachan','Konachan'],['yandere','yande.re']],
 logo:[['safebooru','Safebooru'],['yandere','yande.re'],['wallhaven','Wallhaven']]};
const SH={wallhaven:'Wallhaven, safe-for-work only',unixporn:'whole-desktop screenshots from r/unixporn via dotfiles.lol — the ↗ on a card opens its page with the dotfiles repo',konachan:'Konachan (safe rating): wallpaper-grade anime art, searched by tag (landscape, city, night…) or character',yandere:'yande.re (safe rating): high-quality scans',safebooru:'Safebooru: the biggest catalogue, best for characters'};
const THEMEQ={wallhaven:[['Nord','nord'],['Nord · snow','nord snow'],['Gruvbox','gruvbox'],['Rosé Pine','rose pine'],['Tokyo Night','tokyo night'],['Minimal dark','minimal dark'],['Black & white','monochrome'],['Cyberpunk city','cyberpunk city']],
 unixporn:[['sway','sway'],['hyprland','hyprland'],['Nord','nord'],['Gruvbox','gruvbox'],['Rosé Pine','rose pine'],['Tokyo Night','tokyo night'],['Catppuccin','catppuccin'],['minimal','minimal'],['black & white','monochrome']],
 konachan:[['landscape','landscape'],['city','city'],['night','night'],['sunset','sunset'],['sky','sky'],['forest','forest'],['snow','snow']],yandere:[['landscape','landscape'],['scenic','scenic'],['night','night'],['sky','sky'],['snow','snow']]};
const LOGOQ=[['Aizen','aizen'],['Ulquiorra','ulquiorra'],['Grimmjow','grimmjow'],['Rukia','rukia'],['Orihime','orihime'],['Ichigo','ichigo'],['Zero Two','zero two'],['Mai Sakurajima','mai sakurajima']];
function chips(list){const c=$('#chips');c.innerHTML='';for(const [l,q] of list){const b=document.createElement('button');b.className='pill';b.textContent=l;b.onclick=()=>{$('#q').value=q;search(true)};c.appendChild(b)}}
function pills(){$('#srcs').innerHTML=SRC[tab].map(([v,l])=>`<button data-s=${v} class="${v===src?'on':''}">${l}</button>`).join('');
 document.querySelectorAll('#srcs button').forEach(b=>b.onclick=()=>{src=b.dataset.s;pills();hints();search(true)});
 const f=$('#filters');f.innerHTML='';let any=false;
 if(tab==='logo'){any=true;
  if(src==='safebooru'){const b=document.createElement('button');b.className='pill'+(cut?' on':'');b.textContent='Transparent only';b.title='Only art that already has a transparent background';b.onclick=()=>{cut=!cut;pills();search(true)};f.appendChild(b)}
  const c=document.createElement('button');c.className='pill'+(cc&&info.cutout?' on':'')+(info.cutout?'':' off');c.textContent='Cut out background on add';
  c.title=info.cutout?'On by default: the background is removed automatically when you click Add. Click to turn off.':'Not set up. Run scripts/setup-cutout.sh once (about 800 MB), then restart this tool.';
  c.onclick=()=>{if(!info.cutout)return toast('Cut-outs need a one-time setup: run scripts/setup-cutout.sh, then restart this tool.','bad');cc=!cc;pills()};f.appendChild(c)}
 $('#sep').style.display=any?'':'none'}
function hints(){$('#hint').textContent=tab==='drop'?'':tab==='mine'?'Everything you added. ☆ pins a logo at the top of the Super+Ctrl+T menu. Remove sends a file to the Trash, so you can restore it.':
 (tab==='wall'?'Click a wallpaper to save it where Settings → Wallpaper lists it. ':'Click a picture to add it as a terminal logo (Super+Ctrl+T picks it). ')+(SH[src]||'')+'.'}
function setTab(t){tab=t;page=1;document.querySelectorAll('.tab').forEach(b=>b.classList.toggle('on',b.dataset.t===t));
 const dr=t==='drop',m=t==='mine'||dr;$('#drop').style.display=dr?'':'none';$('#grid').style.display=dr?'none':'';$('#sf').style.display=m?'none':'';$('#sub').style.display=m?'none':'';$('#chips').innerHTML='';
 if(!m){if(!SRC[t].some(x=>x[0]===src))src=SRC[t][0][0];pills()}
 const g=$('#grid');g.className='grid '+t;g.style.setProperty('--w',t==='wall'?'280px':'190px');g.style.setProperty('--h',t==='wall'?'165px':'270px');
 hints();dr?($('#more').style.display='none'):m?loadMine():(chips(t==='logo'?LOGOQ:(THEMEQ[src]||[])),search(true))}
async function search(reset){const g=$('#grid');if(reset){g.innerHTML='';page=1;$('#more').style.display='none'}
 const sk=[];for(let i=0;i<8;i++){const d=document.createElement('div');d.className='sk';g.appendChild(d);sk.push(d)}
 try{const j=await api('/api/search',{kind:tab,q:$('#q').value,source:src,page,cutout:cut});sk.forEach(d=>d.remove());
  if(j.cands&&j.cands.length>1)chips(j.cands.slice(0,8).map(c=>[c.tag+' · '+c.count,c.tag]));
  for(const it of j.items)card(it);$('#more').style.display=j.items.length?'':'none';
  if(!g.children.length)g.innerHTML=`<div class=empty><b>Nothing found${j.tag?' for “'+esc(j.tag)+'”':''}</b>${tab==='logo'&&cut?'Try turning off “Transparent only”, or ':'Try '}another source above or another spelling.</div>`;
  else if(j.tag&&reset)toast('Showing tag “'+j.tag+'”. Wrong one? Pick another chip.')}
 catch(e){sk.forEach(d=>d.remove());toast('Search failed: '+e.message,'bad')}}
function card(it){const d=document.createElement('div');d.className='card';
 d.innerHTML=`<a class=pg href="${esc(it.page)}" target=_blank rel="noopener noreferrer">↗</a><span class=badge>✓ Added</span><span class=ph><img referrerpolicy=no-referrer src="${esc(it.thumb)}"></span><div class=ov><span>${esc(it.res)}${it.source==='unixporn'?'':' · '+esc(it.source)}</span><b>＋ Add</b></div>${it.title?`<div class=t>${esc(it.title)}</div>`:''}`;
 const im=d.querySelector('img');im.onload=()=>im.classList.add('ld');im.onerror=()=>{im.classList.add('ld');im.alt='preview unavailable'};
 d.querySelector('.pg').onclick=e=>e.stopPropagation();
 d.onclick=async()=>{if(d.classList.contains('done'))return;d.classList.add('busy');toast(cc&&info.cutout&&tab==='logo'?'Adding and cutting out the background… (a few seconds)':'Adding…');
  try{const j=await api('/api/add',{kind:tab,source:it.source,id:it.id,label:$('#q').value,cutout:tab==='logo'?(cc&&!!info.cutout):undefined});d.classList.remove('busy','err');d.classList.add('done');
   toast((j.note==='already added'?'Already had it: ':'Saved'+(j.note?' ('+j.note+')':'')+': ')+j.saved.join('  +  '),'good');cnt()}
  catch(e){d.classList.remove('busy');d.classList.add('err');toast('Could not add: '+e.message,'bad')}};$('#grid').appendChild(d)}
async function cnt(){try{const j=await api('/api/mine');$('#mn').textContent=j.wall.length+j.logo.length}catch(e){}}
async function loadMine(){const g=$('#grid');g.innerHTML='';$('#more').style.display='none';const j=await api('/api/mine');
 for(const k of ['wall','logo'])for(const n of j[k]){const d=document.createElement('div');d.className='card '+k;d.style.cursor='default';
  const fv=(j.fav||[]).includes(n);
  d.innerHTML=`<span class=ph><img class=ld loading=lazy src="/img/${k}/${encodeURIComponent(n)}?t=${T}"></span><div class=t>${k==='wall'?'wallpaper':'logo'} · ${esc(n)}</div>${k==='logo'?`<button class="star${fv?' on':''}" title="Favourite: pinned at the top of the logo menu">${fv?'★':'☆'}</button>`:''}<button class=rm>Remove</button>`;
  if(k==='logo')d.querySelector('.star').onclick=async e=>{e.stopPropagation();const b=e.currentTarget,on=!b.classList.contains('on');try{await api('/api/star',{name:n,on});b.classList.toggle('on',on);b.textContent=on?'★':'☆';toast(on?'Starred: it will be at the top of the logo menu':'Unstarred','good')}catch(x){toast('Could not star: '+x.message,'bad')}};
  d.querySelector('.rm').onclick=async()=>{try{const r=await api('/api/remove',{kind:k,name:n});d.remove();toast(r.note,'good');cnt()}catch(e){toast('Could not remove: '+e.message,'bad')}};g.appendChild(d)}
 $('#mn').textContent=j.wall.length+j.logo.length;if(!g.children.length)g.innerHTML='<div class=empty><b>Nothing added yet</b>Pick something from Wallpapers or Logos.</div>'}

let dk='logo';document.querySelectorAll('#dkind button').forEach(b=>b.onclick=()=>{dk=b.dataset.k;document.querySelectorAll('#dkind button').forEach(x=>x.classList.toggle('on',x===b))});
async function upload(f){const d=document.createElement('div');d.className='card busy '+dk;const u=URL.createObjectURL(f);
 d.innerHTML=`<span class=badge>✓ Added</span><span class=ph><img class=ld src="${u}"></span><div class=t>${esc(f.name||'pasted image')}</div>`;$('#dgrid').prepend(d);
 try{const r=await fetch('/api/upload?kind='+dk+'&name='+encodeURIComponent(f.name||'pasted')+(dk==='logo'?'&cutout='+(cc&&info.cutout):''),{method:'POST',headers:{'X-Token':T},body:f});
  const j=await r.json().catch(()=>({ok:false,error:'bad response'}));if(!r.ok||j.ok===false)throw new Error(j.error||r.status);
  d.classList.remove('busy');d.classList.add('done');toast((j.note==='already added'?'Already had it: ':'Saved'+(j.note?' ('+j.note+')':'')+': ')+j.saved.join('  +  '),'good');cnt()}
 catch(e){d.classList.remove('busy');d.classList.add('err');toast('Could not add '+(f.name||'image')+': '+e.message,'bad')}}
function takeFiles(list){const fs=[...list].filter(f=>/^image\//.test(f.type)||/\.(png|jpe?g|webp)$/i.test(f.name));
 if(!fs.length)return toast('No image in that drop. If you dragged from a web page, right-click the image → Copy image, then press Ctrl+V here (or save it and drop the file).','bad');
 (async()=>{for(const f of fs)await upload(f)})()}

async function addLink(u){u=(u||'').trim();if(!u)return;if(!/^https:\/\/\S+$/.test(u))return toast('Only https:// image links work. Copy the image address, or save the file and drop it.','bad');
 const d=document.createElement('div');d.className='card busy '+dk;d.innerHTML=`<span class=badge>✓ Added</span><span class=ph></span><div class=t>${esc(u.slice(0,90))}</div>`;$('#dgrid').prepend(d);toast('Fetching…');
 try{const j=await api('/api/fetch',{url:u,kind:dk,cutout:dk==='logo'?(cc&&!!info.cutout):undefined});
  d.classList.remove('busy');d.classList.add('done');toast((j.note==='already added'?'Already had it: ':'Saved'+(j.note?' ('+j.note+')':'')+': ')+j.saved.join('  +  '),'good');cnt();$('#url').value=''}
 catch(e){d.classList.remove('busy');d.classList.add('err');toast('Could not add that link: '+e.message,'bad')}}
$('#urlgo').onclick=()=>addLink($('#url').value);$('#url').onkeydown=e=>{if(e.key==='Enter')addLink($('#url').value)};
const dz=$('#dz');dz.onclick=()=>$('#file').click();$('#file').onchange=e=>{takeFiles(e.target.files);e.target.value=''};
for(const ev of ['dragenter','dragover'])window.addEventListener(ev,e=>{e.preventDefault();if(tab==='drop')dz.classList.add('over')});
window.addEventListener('dragleave',e=>{if(!e.relatedTarget)dz.classList.remove('over')});
window.addEventListener('drop',e=>{e.preventDefault();dz.classList.remove('over');if(tab!=='drop')setTab('drop');takeFiles(e.dataTransfer.files)});
window.addEventListener('paste',e=>{if(document.activeElement===$('#url'))return;const fs=[...(e.clipboardData?e.clipboardData.files:[])];if(!fs.length){const t=(e.clipboardData&&e.clipboardData.getData('text')||'').trim();if(/^https:\/\/\S+$/.test(t)&&tab==='drop'){e.preventDefault();addLink(t)}return}if(tab!=='drop')setTab('drop');takeFiles(fs)});
document.querySelectorAll('.tab').forEach(b=>b.onclick=()=>setTab(b.dataset.t));
$('#go').onclick=e=>{e.preventDefault();search(true)};$('#q').onkeydown=e=>{if(e.key==='Enter')search(true)};
document.addEventListener('keydown',e=>{if(e.key==='/'&&document.activeElement!==$('#q')&&tab!=='mine'){e.preventDefault();$('#q').focus()}});
$('#more').onclick=()=>{page++;search(false)};
$('#quit').onclick=async()=>{await api('/api/quit').catch(()=>{});document.body.innerHTML='<p style="padding:3em;color:#a2a9b3">Stopped. You can close this tab.</p>'};
(async()=>{try{info=await api('/api/info')}catch(e){}cnt();
 if(P.get('q'))$('#q').value=P.get('q');const t0=['wall','logo','drop','mine'].includes(P.get('tab'))?P.get('tab'):'wall';
 if(P.get('src'))src=P.get('src');setTab(t0)})();
</script>"""


class Handler(http.server.BaseHTTPRequestHandler):
    server_version = "rice-browse"
    timeout = 30        # per socket read: an idle or stalled connection is dropped instead of holding a thread

    def log_message(self, *a):  # quiet
        pass

    def _ok_host(self) -> bool:
        host = (self.headers.get("Host") or "").split(":")[0]
        return host in ("127.0.0.1", "localhost")

    def _ok_token(self, qs=None) -> bool:
        tok = self.headers.get("X-Token") or (qs or {}).get("t", [""])[0]
        return bool(tok) and secrets.compare_digest(tok, STATE["token"])

    def _send(self, code: int, body: bytes, ctype="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; img-src 'self' https://*.wallhaven.cc https://safebooru.org https://i.redd.it https://preview.redd.it https://konachan.net https://*.yande.re blob: data:; "
                         "style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, obj):
        self._send(code, json.dumps(obj).encode())

    def do_GET(self):
        STATE["last"] = time.time()
        u = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(u.query)
        if not self._ok_host() or not self._ok_token(qs):
            return self._json(403, {"ok": False, "error": "forbidden"})
        if u.path == "/":
            return self._send(200, PAGE.encode(), "text/html; charset=utf-8")
        m = re.fullmatch(r"/img/(wall|logo)/([^/]+)", u.path)
        if m:
            d = WALL_DIR if m.group(1) == "wall" else LOGO_DIR
            name = urllib.parse.unquote(m.group(2))
            p = d / name
            if name != os.path.basename(name) or not p.is_file() or p.suffix.lower() not in IMG_EXT:
                return self._json(404, {"ok": False, "error": "not found"})
            ctype = {".png": "image/png", ".webp": "image/webp"}.get(p.suffix.lower(), "image/jpeg")
            return self._send(200, p.read_bytes(), ctype)
        self._json(404, {"ok": False, "error": "not found"})

    def do_POST(self):
        STATE["last"] = time.time()
        if not self._ok_host() or not self._ok_token():
            return self._json(403, {"ok": False, "error": "forbidden"})
        try:
            path = self.path.split("?")[0]
            if path == "/api/upload":
                qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                n = int(self.headers.get("Content-Length") or 0)
                if not 0 < n <= MAX_UPLOAD:
                    return self._json(413, {"ok": False, "error": "file is empty or over 30 MB"})
                data = self.rfile.read(n)
                cut = qs.get("cutout", [""])[0]
                return self._json(200, upload_image(data, qs.get("kind", [""])[0], qs.get("name", [""])[0][:100],
                                                    {"true": True, "false": False}.get(cut)))
            n = max(0, int(self.headers.get("Content-Length") or 0))     # read(-1) would wait for EOF
            body = json.loads(self.rfile.read(min(n, 20000)) or b"{}")
            if not isinstance(body, dict):
                raise ValueError("the request body must be a JSON object")
            if path == "/api/search":
                kind, q, src, page = body.get("kind"), str(body.get("q", ""))[:80], body.get("source"), int(body.get("page", 1))
                page = max(1, min(page, 50))
                if kind == "wall" and src == "unixporn":
                    items = unixporn_search(q, page)
                elif src in BOORU_SITES and kind in ("wall", "logo"):
                    items = moebooru_search(src, q, kind, page)
                elif kind == "wall":
                    items = wallhaven_search(q, "wall", page)
                elif kind == "logo" and src == "safebooru":
                    items = safebooru_search(q, page, bool(body.get("cutout")))
                elif kind == "logo":
                    items = wallhaven_search(q, "logo", page)
                else:
                    raise ValueError("bad search")
                tagged = src in BOORU_SITES or (kind == "logo" and src == "safebooru")
                return self._json(200, {"ok": True, "items": items,
                                        "tag": STATE["tag"] if tagged else "",
                                        "cands": STATE["cands"] if tagged else []})
            if path == "/api/add":
                return self._json(200, add_image(str(body.get("source")), str(body.get("id")),
                                                 str(body.get("kind")), str(body.get("label", "")),
                                                 body.get("cutout") if isinstance(body.get("cutout"), bool) else None))
            if path == "/api/star":
                return self._json(200, set_star(str(body.get("name")), bool(body.get("on"))))
            if path == "/api/fetch":
                return self._json(200, fetch_url_image(str(body.get("url", "")), str(body.get("kind")),
                                                       body.get("cutout") if isinstance(body.get("cutout"), bool) else None))
            if path == "/api/info":
                return self._json(200, {"ok": True, "cutout": bool(rembg_bin()), "magick": bool(have_magick())})
            if path == "/api/mine":
                return self._json(200, mine())
            if path == "/api/remove":
                return self._json(200, remove_image(str(body.get("kind")), str(body.get("name"))))
            if path == "/api/quit":
                self._json(200, {"ok": True})
                threading.Thread(target=STATE["server"].shutdown, daemon=True).start()
                return
            self._json(404, {"ok": False, "error": "not found"})
        except (ValueError, KeyError, TypeError, AttributeError, urllib.error.URLError, json.JSONDecodeError) as e:
            self._json(400, {"ok": False, "error": str(e)[:200]})
        except subprocess.SubprocessError as e:             # magick / rembg timed out or failed to run
            self._json(400, {"ok": False, "error": f"the image tool failed or took too long ({type(e).__name__})"})
        except (OSError, http.client.HTTPException) as e:    # still a JSON answer
            local = isinstance(e, (PermissionError, FileNotFoundError, IsADirectoryError, NotADirectoryError)) \
                or getattr(e, "errno", None) in (errno.ENOSPC, errno.EROFS, errno.EDQUOT)
            msg = (f"could not save the file ({type(e).__name__})" if local
                   else f"could not reach that site ({type(e).__name__})")
            self._json(400, {"ok": False, "error": msg})


class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True


def make_server(port: int = 0) -> Server:
    STATE["token"] = secrets.token_urlsafe(24)
    srv = Server(("127.0.0.1", port), Handler)
    STATE["server"] = srv
    return srv


def main() -> int:
    if "-h" in sys.argv or "--help" in sys.argv:
        print(__doc__)
        return 0
    srv = make_server()
    url = f"http://127.0.0.1:{srv.server_address[1]}/?t={STATE['token']}"

    def idle_watch():
        while True:
            time.sleep(30)
            if time.time() - STATE["last"] > IDLE_SECONDS:
                srv.shutdown()
                return
    threading.Thread(target=idle_watch, daemon=True).start()
    print(f"Image browser: {url}\n(press Quit in the page or Ctrl+C here to stop)", flush=True)
    if "--no-open" not in sys.argv:
        try:
            webbrowser.open(url)
        except Exception:
            pass
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
