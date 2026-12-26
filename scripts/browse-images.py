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
import http.server
import json
import os
import re
import secrets
import shutil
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

ALLOWED_HOSTS = ("wallhaven.cc", "safebooru.org", "dotfiles.lol", "i.redd.it", "preview.redd.it")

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
        for w in words:
            for r in _wallhaven_once(w, kind, 1):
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
    rows, seen = [], set()
    for pat in patterns:
        try:
            url = "https://safebooru.org/index.php?" + urllib.parse.urlencode(
                {"page": "dapi", "s": "tag", "q": "index", "name_pattern": f"%{pat}%", "limit": "500"})
            xml = http_get(url, 600_000).decode("utf-8", "replace")
        except (ValueError, urllib.error.URLError, OSError):
            continue
        for m in re.finditer(r'<tag [^>]*?type="(\d+)"[^>]*?count="(\d+)"[^>]*?name="([^"]+)"', xml):
            ttype, c, name = int(m.group(1)), int(m.group(2)), m.group(3)
            # all words as whole tokens (kuchiki_rukia, inoue_orihime); no numbered user tags
            # (rukia0), cosplay variants or empty tags. Tags like zero_two_(darling_in_the_franxx)
            # stay: that is how Safebooru names characters that share a name.
            if (name not in seen and all(w in re.split(r"[_()]+", name) for w in words)
                    and not re.search(r"\d$|_\(cosplay\)$", name) and c > 0):
                seen.add(name)
                boost = 5 if name == "_".join(words) else 1  # exact match: a boost, not a win
                rows.append((ttype in (3, 4), c * boost, c, name))
    rows.sort(reverse=True)
    return [(n, c) for _, _, c, n in rows[:10]]


def best_safebooru_tag(words) -> str:
    cands = safebooru_candidates(words)
    STATE["cands"] = [{"tag": n, "count": c} for n, c in cands]
    return cands[0][0] if cands else (words if isinstance(words, str) else "_".join(words))


def safebooru_search(q: str, page: int) -> list:
    tags = "_".join(re.sub(r"[^\w\-]", " ", q).lower().split())  # "ulquiorra cifer" -> ulquiorra_cifer
    STATE["cands"] = []
    words = re.sub(r"[^\w\-]", " ", q).lower().split()
    if words and "_" not in q:  # a full tag like aizen_sousuke is used exactly as typed
        tags = best_safebooru_tag(words)
    STATE["tag"] = tags
    parts = ([tags] if tags else []) + ["highres", "solo", "sort:score:desc"]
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


def add_image(source: str, pid: str, kind: str, label: str) -> dict:
    url = resolve_full_url(source, pid)
    data = http_get(url)
    ext = Path(urllib.parse.urlparse(url).path).suffix.lower()
    if ext not in IMG_EXT:
        raise ValueError("unexpected file type")
    if kind == "wall":
        WALL_DIR.mkdir(parents=True, exist_ok=True)
        dest = WALL_DIR / f"{source}-{pid.removeprefix('reddit-')}{ext}"
        if dest.exists():
            return _saved(dest, REPO_WALL, "already added")
        tmp = dest.with_name(f".{dest.name}.part")
        tmp.write_bytes(data)
        os.replace(tmp, dest)
        return _saved(dest, REPO_WALL)
    if kind == "logo" and source == "unixporn":
        raise ValueError("r/unixporn posts are whole-desktop screenshots; use them as wallpapers only")
    if kind == "logo":
        im = have_magick()
        if not im:
            raise ValueError("ImageMagick (magick) is needed to prepare logos")
        LOGO_DIR.mkdir(parents=True, exist_ok=True)
        dest = LOGO_DIR / f"{safe_name(label)}-{pid}.jpg"
        if dest.exists():
            return _saved(dest, REPO_LOGO, "already added")
        src = LOGO_DIR / f".{pid}.src{ext}"
        tmp = LOGO_DIR / f".{dest.name}.part.jpg"
        try:
            src.write_bytes(data)
            r = subprocess.run([im, f"{src}[0]", "-background", "white", "-alpha", "remove", "-alpha", "off",
                                "-resize", f"x{LOGO_HEIGHT}", "-strip", "-quality", "90", str(tmp)],
                               capture_output=True, text=True, timeout=120)
            if r.returncode != 0 or not tmp.exists():
                raise ValueError("could not read that image")
            os.replace(tmp, dest)
        finally:
            src.unlink(missing_ok=True)
            tmp.unlink(missing_ok=True)
        return _saved(dest, REPO_LOGO)
    raise ValueError("unknown kind")


def mine() -> dict:
    def ls(d: Path):
        if not d.is_dir():
            return []
        return sorted(p.name for p in d.iterdir()
                      if p.is_file() and not p.is_symlink() and p.suffix.lower() in IMG_EXT and not p.name.startswith("."))
    return {"wall": ls(WALL_DIR), "logo": ls(LOGO_DIR)}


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
:root{color-scheme:dark}body{margin:0;font:14px system-ui,sans-serif;background:#14151a;color:#d8dae0}
header{position:sticky;top:0;background:#1b1d24;padding:10px 16px;display:flex;gap:10px;align-items:center;flex-wrap:wrap;border-bottom:1px solid #2c2f3a;z-index:2}
button,input,select{background:#262933;color:inherit;border:1px solid #3a3e4c;border-radius:6px;padding:6px 10px;font:inherit}
button{cursor:pointer}button:hover{background:#31353f}.tab.on{background:#5b6ee1;border-color:#5b6ee1;color:#fff}
input[type=text]{width:22em}main{padding:14px 16px}.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(var(--w),1fr));gap:10px}
.card{position:relative;background:#1b1d24;border-radius:8px;overflow:hidden;cursor:pointer;border:2px solid transparent}
.card:hover{border-color:#5b6ee1}.card img{width:100%;height:var(--h);object-fit:cover;display:block;background:#222}
.card .m{padding:3px 6px;background:#14151a;font-size:11px;color:#9aa0b0}
.card.done{border-color:#4caf7a}.card.done::after{content:"✓ added";position:absolute;top:6px;right:6px;background:#4caf7a;color:#000;padding:2px 8px;border-radius:10px;font-size:12px}
.card.busy{opacity:.5}.card.err{border-color:#d9534f}.rm{position:absolute;top:6px;right:6px;background:#d9534fdd;border:0;color:#fff}
#msg{margin-left:auto;color:#9aa}#chips{margin:0 0 10px;display:flex;gap:6px;flex-wrap:wrap}#chips button{padding:3px 10px;border-radius:14px;font-size:12px}.card .t{padding:4px 6px;font-size:11px;line-height:1.25;max-height:3.8em;overflow:hidden;color:#b8bccb}.card a.pg{position:absolute;top:6px;left:6px;background:#000b;color:#fff;border-radius:10px;padding:1px 7px;font-size:11px;text-decoration:none;z-index:1}.hint{color:#8a8fa0;margin:0 0 10px}
</style>
<header>
<button class="tab on" data-t=wall>Wallpapers</button><button class=tab data-t=logo>Logos</button><button class=tab data-t=mine>My images</button>
<span id=sf><input type=text id=q placeholder="search, e.g. aizen, nord, forest, city night">
<select id=src></select>
<button id=go>Search</button></span><span id=msg></span><button id=quit>Quit</button>
</header><main><p class=hint id=hint></p><div id=chips></div><div class=grid id=grid></div>
<p><button id=more style="display:none">Load more</button></p></main>
<script>
const T=new URLSearchParams(location.search).get('t');let tab='wall',page=1;
const $=s=>document.querySelector(s),msg=t=>$('#msg').textContent=t;
async function api(path,body){const r=await fetch(path,{method:'POST',headers:{'X-Token':T,'Content-Type':'application/json'},body:JSON.stringify(body||{})});
 const j=await r.json().catch(()=>({ok:false,error:'bad response'}));if(!r.ok||j.ok===false)throw new Error(j.error||r.status);return j}
const SRC={wall:[['wallhaven','Wallhaven'],['unixporn','r/unixporn (dotfiles.lol)']],logo:[['safebooru','Safebooru (characters)'],['wallhaven','Wallhaven']]};
const THEMEQ={wall:[['Nord','nord'],['Nord · snow','nord snow'],['Gruvbox','gruvbox'],['Rosé Pine','rose pine'],['Tokyo Night','tokyo night'],['Minimal dark','minimal dark'],['Black & white','monochrome'],['Cyberpunk city','cyberpunk city']],
 unixporn:[['sway','sway'],['hyprland','hyprland'],['Nord','nord'],['Gruvbox','gruvbox'],['Rosé Pine','rose pine'],['Tokyo Night','tokyo night'],['Catppuccin','catppuccin'],['minimal','minimal'],['black & white','monochrome']]};
function chips(list){const c=$('#chips');c.innerHTML='';for(const [label,q] of list){const b=document.createElement('button');b.textContent=label;b.onclick=()=>{$('#q').value=q;search(true)};c.appendChild(b)}}
function setTab(t){tab=t;page=1;document.querySelectorAll('.tab').forEach(b=>b.classList.toggle('on',b.dataset.t===t));
 $('#sf').style.display=t==='mine'?'none':'';$('#chips').innerHTML='';
 if(t!=='mine'){const keep=$('#src').value;$('#src').innerHTML=SRC[t].map(([v,l])=>`<option value=${v}>${l}</option>`).join('');if(SRC[t].some(x=>x[0]===keep))$('#src').value=keep;$('#src').onchange=()=>{chips(THEMEQ[$('#src').value]||[]);search(true)};chips(THEMEQ[$('#src').value]||[])}
 const g=$('#grid');g.style.setProperty('--w',t==='wall'?'260px':'170px');g.style.setProperty('--h',t==='wall'?'150px':'240px');
 $('#hint').textContent=t==='wall'?'Click a wallpaper to add it to ~/.config/rice/wallpapers (Settings → Wallpaper lists it). "r/unixporn" posts are whole-desktop screenshots: the ↗ link on a card opens its dotfiles.lol page, where the wallpaper and dotfiles repo are linked.':
  t==='logo'?'Click a picture to add it as a terminal logo (Super+Ctrl+T picks it). Type a character (ulquiorra); if the tag is wrong, click the right one in the chips.':
  'Everything you added. Remove sends a file to the Trash, so you can restore it.';
 t==='mine'?loadMine():search(true)}
async function search(reset){if(reset){$('#grid').innerHTML='';page=1}msg('searching…');
 try{const j=await api('/api/search',{kind:tab,q:$('#q').value,source:$('#src').value,page});
  if(j.cands&&j.cands.length>1)chips(j.cands.slice(0,8).map(c=>[c.tag+' ('+c.count+')',c.tag]));for(const it of j.items)card(it);$('#more').style.display=j.items.length?'':'none';msg(j.items.length?(j.tag?'tag: '+j.tag+' — wrong character? pick another chip above':''):'nothing found'+(j.tag?' for tag '+j.tag:''))}catch(e){msg('error: '+e.message)}}
function card(it){const d=document.createElement('div');d.className='card';
 const esc=x=>String(x).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
 d.innerHTML=`<a class=pg href="${esc(it.page)}" target=_blank rel="noopener noreferrer">↗</a><img loading=lazy referrerpolicy=no-referrer src="${esc(it.thumb)}"><div class=m>${esc(it.res)}${it.source==='unixporn'?'':' · '+esc(it.source)}</div>${it.title?`<div class=t>${esc(it.title)}</div>`:''}`;
 d.querySelector('.pg').onclick=e=>e.stopPropagation();
 d.onclick=async()=>{if(d.classList.contains('done')||d.classList.contains('busy'))return;d.classList.add('busy');msg('adding…');
  try{const j=await api('/api/add',{kind:tab,source:it.source,id:it.id,label:$('#q').value});d.classList.remove('busy','err');d.classList.add('done');msg((j.note==='already added'?'already had ':'saved ')+j.saved.join('  +  '))}
  catch(e){d.classList.remove('busy');d.classList.add('err');msg('error: '+e.message)}};$('#grid').appendChild(d)}
async function loadMine(){$('#grid').innerHTML='';$('#more').style.display='none';const j=await api('/api/mine');
 for(const k of ['wall','logo'])for(const n of j[k]){const d=document.createElement('div');d.className='card';d.style.cursor='default';
  d.innerHTML=`<img loading=lazy src="/img/${k}/${encodeURIComponent(n)}?t=${T}"><div class=m>${k==='wall'?'wallpaper':'logo'} · ${n}</div><button class=rm>Remove</button>`;
  d.querySelector('.rm').onclick=async()=>{try{const r=await api('/api/remove',{kind:k,name:n});d.remove();msg(r.note)}catch(e){msg('error: '+e.message)}};
  $('#grid').appendChild(d)}if(!$('#grid').children.length)msg('nothing added yet')}
document.querySelectorAll('.tab').forEach(b=>b.onclick=()=>setTab(b.dataset.t));
$('#go').onclick=()=>search(true);$('#q').onkeydown=e=>{if(e.key==='Enter')search(true)};
$('#more').onclick=()=>{page++;search(false)};$('#quit').onclick=async()=>{await api('/api/quit').catch(()=>{});document.body.innerHTML='<p style=padding:2em>Stopped. You can close this tab.</p>'};
const P=new URLSearchParams(location.search);if(P.get('q'))$('#q').value=P.get('q');const T0=['wall','logo','mine'].includes(P.get('tab'))?P.get('tab'):'wall';if(P.get('src')&&T0!=='mine'){tab=T0;$('#src').innerHTML=SRC[T0].map(([v,l])=>`<option value=${v}>${l}</option>`).join('');$('#src').value=P.get('src');}setTab(T0);
</script>"""


class Handler(http.server.BaseHTTPRequestHandler):
    server_version = "rice-browse"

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
                         "default-src 'self'; img-src 'self' https://*.wallhaven.cc https://safebooru.org https://i.redd.it https://preview.redd.it data:; "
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
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(min(n, 20000)) or b"{}")
            path = self.path.split("?")[0]
            if path == "/api/search":
                kind, q, src, page = body.get("kind"), str(body.get("q", ""))[:80], body.get("source"), int(body.get("page", 1))
                page = max(1, min(page, 50))
                if kind == "wall" and src == "unixporn":
                    items = unixporn_search(q, page)
                elif kind == "wall":
                    items = wallhaven_search(q, "wall", page)
                elif kind == "logo" and src == "safebooru":
                    items = safebooru_search(q, page)
                elif kind == "logo":
                    items = wallhaven_search(q, "logo", page)
                else:
                    raise ValueError("bad search")
                return self._json(200, {"ok": True, "items": items,
                                        "tag": STATE["tag"] if (kind == "logo" and src == "safebooru") else "",
                                        "cands": STATE["cands"] if (kind == "logo" and src == "safebooru") else []})
            if path == "/api/add":
                return self._json(200, add_image(str(body.get("source")), str(body.get("id")),
                                                 str(body.get("kind")), str(body.get("label", ""))))
            if path == "/api/mine":
                return self._json(200, mine())
            if path == "/api/remove":
                return self._json(200, remove_image(str(body.get("kind")), str(body.get("name"))))
            if path == "/api/quit":
                self._json(200, {"ok": True})
                threading.Thread(target=STATE["server"].shutdown, daemon=True).start()
                return
            self._json(404, {"ok": False, "error": "not found"})
        except (ValueError, KeyError, TypeError, urllib.error.URLError, json.JSONDecodeError) as e:
            self._json(400, {"ok": False, "error": str(e)[:200]})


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
