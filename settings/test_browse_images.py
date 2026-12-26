#!/usr/bin/env python3
"""Tests for scripts/browse-images.py (the click-to-add image browser).

Offline: a real server on 127.0.0.1 in a throwaway RICE_DIR; the network sources
are replaced with fakes, so nothing is downloaded and no real ~/.config file is
touched. Run: python3 -I settings/test_browse_images.py
"""
import json
import http.client
import urllib.error
import time
import threading
import subprocess
import socket
import http.client
import importlib.util
import json
import os
import re
import shutil
import urllib.error
import urllib.parse
import io
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
def _make_png() -> bytes:
    im = shutil.which("magick") or shutil.which("convert")
    if im:
        r = subprocess.run([im, "-size", "8x12", "xc:#c04040", "png:-"], capture_output=True)
        if r.returncode == 0:
            return r.stdout
    return b"\x89PNG\r\n\x1a\n"  # enough for tests that never decode it


PNG = _make_png()


def load(rice: Path, repo: Path | None = None):
    os.environ["RICE_DIR"] = str(rice)
    # never let a test write into the real checkout: no repo copy unless a test asks for one
    os.environ["RICE_REPO"] = str(repo) if repo else ""
    # a real rembg on this machine must not leak in: tests opt in with a fake one
    os.environ["RICE_REMBG_VENV"] = str(rice / "no-rembg")
    # ...and never into the real ~/sway_rice/wallpapers either: Settings' folder rule would pick it
    os.environ["RICE_WALLPAPER_DIR"] = str(rice / "wallpapers")
    os.environ["RICE_BROWSE_TRASH"] = "move"  # never touch the real desktop Trash in tests
    spec = importlib.util.spec_from_file_location("browse_images", REPO / "scripts/browse-images.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.rice = self.tmp / "rice"
        (self.rice / "wallpapers").mkdir(parents=True)
        (self.rice / "themes/logos/more").mkdir(parents=True)
        self.repo = self.tmp / "repo"
        self.m = load(self.rice, self.repo if getattr(self, "WITH_REPO", False) else None)
        self.srv = self.m.make_server(0)
        self.port = self.srv.server_address[1]
        t = threading.Thread(target=self.srv.serve_forever, daemon=True)
        t.start()
        self.addCleanup(lambda: (self.srv.shutdown(), self.srv.server_close()))
        self.tok = self.m.STATE["token"]

    def req(self, method, path, body=None, token="auto", host=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = {"Host": host or f"127.0.0.1:{self.port}", "Content-Type": "application/json"}
        if token == "auto":
            token = self.tok
        if token:
            h["X-Token"] = token
        c.request(method, path, json.dumps(body or {}) if method == "POST" else None, h)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, data


class TestAccessControl(Base):
    def test_no_token_is_refused(self):
        for method, path in (("GET", "/"), ("POST", "/api/mine"), ("POST", "/api/search"),
                             ("POST", "/api/add"), ("POST", "/api/remove"), ("POST", "/api/quit")):
            with self.subTest(path=path):
                self.assertEqual(self.req(method, path, token="")[0], 403)

    def test_wrong_token_is_refused(self):
        self.assertEqual(self.req("POST", "/api/mine", token="guess")[0], 403)

    def test_foreign_host_header_is_refused(self):
        # DNS-rebinding defence: a page on evil.example resolving to 127.0.0.1
        self.assertEqual(self.req("POST", "/api/mine", host="evil.example")[0], 403)

    def test_page_loads_with_token_in_query(self):
        c = http.client.HTTPConnection("127.0.0.1", self.port)
        c.request("GET", f"/?t={self.tok}")
        r = c.getresponse()
        self.assertEqual(r.status, 200)
        self.assertIn(b"Rice image browser", r.read())
        self.assertIn("default-src 'self'", r.getheader("Content-Security-Policy"))

    def test_server_only_listens_on_loopback(self):
        self.assertEqual(self.srv.server_address[0], "127.0.0.1")


class TestAddAndRemove(Base):
    def fake_net(self, ext=".jpg"):
        calls = []
        self.m.resolve_full_url = lambda s, i: f"https://wallhaven.cc/full/{i}{ext}"
        self.m.http_get = lambda url, limit=0: (calls.append(url), PNG)[1]
        return calls

    def test_add_wallpaper_saves_it_in_the_picker_folder(self):
        self.fake_net(".png")
        s, b = self.req("POST", "/api/add", {"kind": "wall", "source": "wallhaven", "id": "abc123"})
        self.assertEqual(s, 200, b)
        self.assertEqual((self.rice / "wallpapers/wallhaven-abc123.png").read_bytes(), PNG)
        s, b = self.req("POST", "/api/add", {"kind": "wall", "source": "wallhaven", "id": "abc123"})
        self.assertIn(b"already added", b)
        self.assertEqual([p.name for p in (self.rice / "wallpapers").iterdir()], ["wallhaven-abc123.png"])

    @unittest.skipUnless(shutil.which("magick") or shutil.which("convert"), "ImageMagick needed")
    def test_add_logo_makes_a_jpg_in_the_logo_menu_folder(self):
        self.fake_net(".png")
        s, b = self.req("POST", "/api/add", {"kind": "logo", "source": "safebooru", "id": "42", "label": "Ulquiorra Cifer!"})
        self.assertEqual(s, 200, b)
        out = self.rice / "themes/logos/more/ulquiorra-cifer-42.jpg"
        self.assertTrue(out.read_bytes().startswith(b"\xff\xd8"))
        self.assertEqual([p.name for p in out.parent.iterdir()], [out.name], "temp files left behind")

    def test_bad_ids_and_kinds_are_rejected_before_any_download(self):
        calls = []
        self.m.http_get = lambda url, limit=0: calls.append(url) or b""
        for body in ({"kind": "wall", "source": "wallhaven", "id": "../../etc"},
                     {"kind": "wall", "source": "wallhaven", "id": "AB CD"},
                     {"kind": "wall", "source": "safebooru", "id": "12abc"},
                     {"kind": "wall", "source": "evil", "id": "abc123"}):
            with self.subTest(body=body):
                s, _ = self.req("POST", "/api/add", {**body, "kind": body["kind"]})
                self.assertEqual(s, 400)
        self.assertEqual(calls, [])
        self.assertEqual(list((self.rice / "wallpapers").iterdir()), [])

    def test_a_url_sent_by_the_page_is_ignored(self):
        calls = []
        self.m.http_get = lambda url, limit=0: calls.append(url) or b'{"data": {"purity": "nsfw", "path": ""}}'
        self.req("POST", "/api/add", {"kind": "wall", "source": "wallhaven", "id": "abc123", "url": "http://evil.example/x.png"})
        self.assertTrue(all(u.startswith("https://wallhaven.cc/") for u in calls), calls)

    def test_fetch_refuses_other_hosts(self):
        m = load(self.rice)  # fresh module, real http_get
        for url in ("http://127.0.0.1:1/x", "https://evil.example/wallhaven.cc", "https://wallhaven.cc.evil.example/a",
                    "https://evilwallhaven.cc/a", "https://notsafebooru.org/a", "file:///etc/passwd"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                m.http_get(url)

    def test_mine_lists_and_remove_moves_to_removed_folder(self):
        (self.rice / "wallpapers/a.jpg").write_bytes(PNG)
        (self.rice / "themes/logos/more/b.jpg").write_bytes(PNG)
        (self.rice / "wallpapers/.hidden.jpg").write_bytes(PNG)
        s, b = self.req("POST", "/api/mine")
        self.assertEqual(json.loads(b), {"wall": ["a.jpg"], "logo": ["b.jpg"], "fav": []})
        s, b = self.req("POST", "/api/remove", {"kind": "wall", "name": "a.jpg"})
        self.assertEqual(s, 200, b)
        self.assertFalse((self.rice / "wallpapers/a.jpg").exists())
        self.assertEqual(len(list((self.rice / ".removed").iterdir())), 1)

    def test_remove_refuses_traversal_symlinks_and_the_active_wallpaper(self):
        w = self.rice / "wallpapers"
        (w / "keep.jpg").write_bytes(PNG)
        (self.tmp / "secret.jpg").write_bytes(PNG)
        os.symlink(self.tmp / "secret.jpg", w / "link.jpg")
        os.symlink(w / "keep.jpg", w / "current")
        for kind, name in (("wall", "../../secret.jpg"), ("wall", "/etc/passwd"), ("wall", "link.jpg"),
                           ("wall", "current"), ("wall", "keep.jpg"), ("logo", "nope.jpg"), ("x", "keep.jpg")):
            with self.subTest(name=name):
                self.assertEqual(self.req("POST", "/api/remove", {"kind": kind, "name": name})[0], 400)
        self.assertTrue((w / "keep.jpg").exists())
        self.assertTrue((self.tmp / "secret.jpg").exists())

    def test_image_route_serves_only_files_from_the_two_folders(self):
        (self.rice / "wallpapers/a.png").write_bytes(PNG)
        (self.tmp / "secret.png").write_bytes(PNG)
        c = http.client.HTTPConnection("127.0.0.1", self.port)
        for path, want in ((f"/img/wall/a.png?t={self.tok}", 200), (f"/img/wall/..%2F..%2Fsecret.png?t={self.tok}", 404),
                           (f"/img/wall/a.png", 403)):
            c.request("GET", path)
            r = c.getresponse(); r.read()
            self.assertEqual(r.status, want, path)

    def test_quit_stops_the_server(self):
        self.assertEqual(self.req("POST", "/api/quit")[0], 200)
        import time
        time.sleep(0.5)          # shutdown() runs on its own thread after the reply
        self.srv.server_close()  # release the listening socket, then nothing should answer
        with self.assertRaises(OSError):
            self.req("POST", "/api/mine")


class TestSearchQueries(Base):
    def test_safebooru_search_drops_suggestive_posts_and_landscape_ones(self):
        rows = [dict(id=1, directory="1", image="a.jpg", width=900, height=1400, tags="ulquiorra solo bleach"),
                dict(id=2, directory="1", image="b.jpg", width=900, height=1400, tags="ulquiorra solo large_breasts"),
                dict(id=3, directory="1", image="c.jpg", width=900, height=1400, tags="solo cleavage"),
                dict(id=4, directory="1", image="d.jpg", width=1800, height=900, tags="ulquiorra solo"),
                dict(id=5, directory="1", image="e.jpg", width=500, height=900, tags="ulquiorra solo")]
        seen = []
        tag_index = (b'<tags><tag type="0" count="4" name="ulquiorra" id="1"/>'
                     b'<tag type="4" count="900" name="ulquiorra_cifer" id="2"/>'
                     b'<tag type="1" count="999" name="ulquiorra0" id="3"/>'
                     b'<tag type="0" count="800" name="ulquiorra_cifer_(hollow)" id="4"/></tags>')

        def fake(url, limit=0):
            seen.append(url)
            return tag_index if "s=tag" in url else json.dumps(rows).encode()
        self.m.http_get = fake
        out = self.m.safebooru_search("Ulquiorra", 1)
        self.assertEqual([o["id"] for o in out], ["1"])
        # the busiest real tag wins: not the 4-post alias, not ulquiorra0 (a user), not the (hollow) variant
        self.assertIn("ulquiorra_cifer", seen[-1])
        self.assertNotIn("ulquiorra0", seen[-1])

    def test_wallhaven_search_is_always_sfw(self):
        seen = []
        self.m.http_get = lambda url, limit=0: (seen.append(url), b'{"data": []}')[1]
        self.m.wallhaven_search("forest", "wall", 1)
        self.m.wallhaven_search("", "logo", 1)
        from urllib.parse import unquote_plus
        for u in seen:
            self.assertIn("purity=100", u)
            for tag in ("-women", "-model", "-bikini", "-cleavage"):
                self.assertIn(tag, unquote_plus(u))

    def test_wallhaven_download_refuses_non_sfw(self):
        m = load(self.rice)
        m.http_get = lambda url, limit=0: b'{"data": {"purity": "sketchy", "path": "https://w.wallhaven.cc/full/x.jpg"}}'
        with self.assertRaises(ValueError):
            m.resolve_full_url("wallhaven", "abc123")


INDEX_HTML = (
    '<script>self.__next_f.push([1,"[{\\"id\\":\\"reddit-aaa111\\",\\"title\\":\\"[Sway] I like blue\\",'
    '\\"preview_image\\":\\"https://i.redd.it/one.png\\",\\"is_gallery\\":false,\\"author\\":\\"x\\",'
    '\\"gallery_images\\":[],\\"utils_used\\":[\\"waybar\\",\\"kitty\\"],\\"wm\\":\\"Sway\\",\\"distro\\":\\"Arch\\",'
    '\\"colorscheme\\":\\"Nord\\",\\"score\\":900,\\"source\\":\\"reddit\\"},'
    '{\\"id\\":\\"reddit-bbb222\\",\\"title\\":\\"[i3] warm\\",\\"preview_image\\":\\"https://i.redd.it/two.jpg\\",'
    '\\"gallery_images\\":[],\\"utils_used\\":[],\\"wm\\":\\"i3\\",\\"distro\\":\\"Fedora\\",\\"colorscheme\\":\\"Gruvbox\\",'
    '\\"score\\":50,\\"source\\":\\"reddit\\"},'
    '{\\"id\\":\\"reddit-ccc333\\",\\"title\\":\\"no image\\",\\"preview_image\\":\\"\\",\\"wm\\":\\"sway\\",\\"score\\":9999}]"])</script>'
)


class TestUnixporn(Base):
    def fake_index(self):
        self.m.http_get = lambda url, limit=0: INDEX_HTML.encode() if "dotfiles.lol" in url else PNG

    def test_index_is_parsed_and_rices_without_an_image_are_skipped(self):
        self.fake_index()
        self.assertEqual([r["id"] for r in self.m.unixporn_index()], ["reddit-aaa111", "reddit-bbb222"])

    def test_search_matches_every_word_across_wm_colorscheme_tools_and_sorts_by_score(self):
        self.fake_index()
        self.assertEqual([r["id"] for r in self.m.unixporn_search("", 1)], ["reddit-aaa111", "reddit-bbb222"])
        self.assertEqual([r["id"] for r in self.m.unixporn_search("sway nord", 1)], ["reddit-aaa111"])
        self.assertEqual([r["id"] for r in self.m.unixporn_search("kitty", 1)], ["reddit-aaa111"])   # a tool
        self.assertEqual(self.m.unixporn_search("sway gruvbox", 1), [])
        item = self.m.unixporn_search("blue", 1)[0]
        self.assertEqual(item["page"], "https://dotfiles.lol/rices/reddit-aaa111")
        self.assertIn("Nord", item["res"])

    def test_index_is_cached(self):
        calls = []
        self.m.http_get = lambda url, limit=0: (calls.append(url), INDEX_HTML.encode())[1]
        self.m.unixporn_index(); self.m.unixporn_index()
        self.assertEqual(len(calls), 1)

    def test_add_screenshot_uses_the_url_from_the_index_not_from_the_page(self):
        fetched = []
        self.m.http_get = lambda url, limit=0: (fetched.append(url), INDEX_HTML.encode() if "dotfiles" in url else PNG)[1]
        s, b = self.req("POST", "/api/add", {"kind": "wall", "source": "unixporn", "id": "reddit-aaa111",
                                              "url": "https://evil.example/x.png"})
        self.assertEqual(s, 200, b)
        self.assertEqual((self.rice / "wallpapers/unixporn-aaa111.png").read_bytes(), PNG)
        self.assertIn("https://i.redd.it/one.png", fetched)
        self.assertFalse(any("evil" in u for u in fetched))

    def test_bad_rice_ids_and_logo_use_are_refused(self):
        self.fake_index()
        for body in ({"source": "unixporn", "id": "../x", "kind": "wall"},
                     {"source": "unixporn", "id": "reddit-zzz999", "kind": "wall"},
                     {"source": "unixporn", "id": "reddit-aaa111", "kind": "logo", "label": "x"}):
            with self.subTest(body=body):
                self.assertEqual(self.req("POST", "/api/add", body)[0], 400)
        self.assertEqual(list((self.rice / "wallpapers").iterdir()), [])

    def test_search_endpoint_serves_the_unixporn_source(self):
        self.fake_index()
        s, b = self.req("POST", "/api/search", {"kind": "wall", "source": "unixporn", "q": "nord", "page": 1})
        self.assertEqual(s, 200)
        self.assertEqual([i["id"] for i in json.loads(b)["items"]], ["reddit-aaa111"])

    def test_allowed_hosts(self):
        m = load(self.rice)
        calls = []
        import urllib.request as ur
        real = ur.urlopen
        class R:  # minimal response
            def __enter__(s): return s
            def __exit__(s, *a): pass
            def read(s, n=-1): return b"ok"
        ur.urlopen = lambda req, timeout=0: (calls.append(req.full_url), R())[1]
        self.addCleanup(setattr, ur, "urlopen", real)
        for good in ("https://i.redd.it/a.png", "https://dotfiles.lol/rices", "https://preview.redd.it/a.jpg"):
            self.assertEqual(m.http_get(good), b"ok")
        for bad in ("https://i.imgur.com/a.png", "https://reddit.com/r/unixporn", "https://evildotfiles.lol/x",
                    "https://www.reddit.com/r/unixporn/top.json"):
            with self.subTest(url=bad), self.assertRaises(ValueError):
                m.http_get(bad)
        self.assertEqual(len(calls), 3)


class TestSearchQuality(Base):
    TAGS = (b'<tags>'
            b'<tag type="4" count="344" name="aizen_sousuke" id="1"/>'
            b'<tag type="4" count="259" name="aizen_kunitoshi" id="2"/>'
            b'<tag type="1" count="900" name="aizen_(artist)" id="3"/>'
            b'<tag type="4" count="2580" name="zero_two_(darling_in_the_franxx)" id="4"/>'
            b'<tag type="4" count="34" name="zero_two" id="5"/>'
            b'<tag type="3" count="20000" name="bleach" id="6"/>'
            b'<tag type="4" count="30" name="noba_(bleach)" id="7"/>'
            b'<tag type="4" count="40" name="sakurajima_mai" id="8"/>'
            b'<tag type="0" count="9" name="aizen0" id="9"/>'
            b'</tags>')

    def tags(self, word):
        self.m.http_get = lambda url, limit=0: self.TAGS
        return [n for n, _ in self.m.safebooru_candidates(word)]

    def test_busiest_character_tag_comes_first(self):
        t = self.tags("aizen")
        self.assertEqual(t[:2], ["aizen_sousuke", "aizen_kunitoshi"])
        self.assertNotIn("aizen0", t)

    def test_parenthesised_character_tags_are_kept_and_beat_a_small_exact_match(self):
        self.assertEqual(self.tags(["zero", "two"])[0], "zero_two_(darling_in_the_franxx)")

    def test_a_series_name_finds_the_series_tag(self):
        self.assertEqual(self.tags(["bleach"])[0], "bleach")

    def test_family_name_first_order_is_matched(self):
        self.assertEqual(self.tags(["mai", "sakurajima"])[0], "sakurajima_mai")

    def test_wallhaven_falls_back_to_single_words_when_the_phrase_finds_little(self):
        def fake(url, limit=0):
            from urllib.parse import parse_qs, urlparse
            q = parse_qs(urlparse(url).query)["q"][0].split()[0]
            ids = {"nord": ["a1", "a2"], "forest": ["b1", "b2"]}.get("nord" if q == "nord" else q, [])
            if "nord" in parse_qs(urlparse(url).query)["q"][0] and "forest" in parse_qs(urlparse(url).query)["q"][0]:
                ids = ["a1"]
            return json.dumps({"data": [{"id": i, "thumbs": {"small": "s", "large": "l"}, "resolution": "1x1"} for i in ids]}).encode()
        self.m.http_get = fake
        got = [r["id"] for r in self.m.wallhaven_search("nord forest", "wall", 1)]
        self.assertEqual(got, ["a1", "a2", "b1", "b2"])   # phrase match first, then each word, no duplicates


class TestWhereClicksLand(Base):
    """Wallpapers go where Settings looks; logos go to the logo menu folder and the repo checkout."""
    WITH_REPO = True

    def fake_net(self, ext=".png"):
        self.m.resolve_full_url = lambda s, i: f"https://wallhaven.cc/full/{i}{ext}"
        self.m.http_get = lambda url, limit=0: PNG

    def test_wallpaper_goes_to_the_folder_settings_reads_and_not_into_the_repo(self):
        self.fake_net()
        s, b = self.req("POST", "/api/add", {"kind": "wall", "source": "wallhaven", "id": "abc123"})
        self.assertEqual(s, 200, b)
        live = self.rice / "wallpapers/wallhaven-abc123.png"
        self.assertEqual(live.read_bytes(), PNG)
        self.assertEqual(json.loads(b)["saved"], [str(live)])
        self.assertFalse((self.repo / "wallpapers").exists())

    def test_wallpaper_dir_follows_the_settings_rule(self):
        home = self.tmp / "home"
        old = os.environ.pop("RICE_WALLPAPER_DIR")
        self.addCleanup(os.environ.__setitem__, "RICE_WALLPAPER_DIR", old)
        self.assertEqual(self.m.wallpaper_dir(home), self.rice / "wallpapers")          # nothing else exists
        (home / "Pictures/wallpapers").mkdir(parents=True)
        self.assertEqual(self.m.wallpaper_dir(home), home / "Pictures/wallpapers")
        (home / "sway_rice/wallpapers").mkdir(parents=True)
        self.assertEqual(self.m.wallpaper_dir(home), home / "sway_rice/wallpapers")     # preferred over Pictures
        os.environ["RICE_WALLPAPER_DIR"] = str(self.tmp / "elsewhere")
        self.assertEqual(self.m.wallpaper_dir(home), self.tmp / "elsewhere")            # explicit override wins

    def test_the_same_rule_as_the_settings_app(self):
        # The rule is copied from rice_settings/backend.py; make sure the two cannot drift apart.
        # (Skips until the Settings version that prefers ~/sway_rice/wallpapers is in this tree.)
        src = (REPO / "settings/rice_settings/backend.py").read_text()
        body = src[src.index("def wallpaper_dir"):src.index("def list_wallpapers")]
        if "sway_rice" not in body:
            self.skipTest("this backend.py still uses the older Pictures-only rule")
        self.assertLess(body.index("sway_rice"), body.index("Pictures"))
        mine = (REPO / "scripts/browse-images.py").read_text()
        mbody = mine[mine.index("def wallpaper_dir"):mine.index("WALL_DIR = wallpaper_dir()")]
        self.assertLess(mbody.index("sway_rice"), mbody.index("Pictures"))

    @unittest.skipUnless(shutil.which("magick") or shutil.which("convert"), "ImageMagick needed")
    def test_logo_lands_in_the_logo_menu_folder_and_the_repo_copy(self):
        self.fake_net()
        s, b = self.req("POST", "/api/add", {"kind": "logo", "source": "safebooru", "id": "42", "label": "Aizen"})
        self.assertEqual(s, 200, b)
        self.assertTrue((self.rice / "themes/logos/more/aizen-42.jpg").is_file())
        self.assertTrue((self.repo / "themes/logos/more/aizen-42.jpg").is_file())

    @unittest.skipUnless(shutil.which("magick") or shutil.which("convert"), "ImageMagick needed")
    def test_an_unwritable_repo_does_not_fail_a_logo_add(self):
        self.fake_net()
        (self.tmp / "repo").write_text("a file where the repo folder should be")
        s, b = self.req("POST", "/api/add", {"kind": "logo", "source": "safebooru", "id": "42", "label": "Aizen"})
        self.assertEqual(s, 200, b)
        self.assertEqual(len(json.loads(b)["saved"]), 1)
        self.assertTrue((self.rice / "themes/logos/more/aizen-42.jpg").is_file())

    @unittest.skipUnless(shutil.which("magick") or shutil.which("convert"), "ImageMagick needed")
    def test_removing_a_logo_takes_the_repo_copy_too(self):
        self.fake_net()
        self.req("POST", "/api/add", {"kind": "logo", "source": "safebooru", "id": "42", "label": "Aizen"})
        s, b = self.req("POST", "/api/remove", {"kind": "logo", "name": "aizen-42.jpg"})
        self.assertEqual(s, 200, b)
        self.assertFalse((self.rice / "themes/logos/more/aizen-42.jpg").exists())
        self.assertFalse((self.repo / "themes/logos/more/aizen-42.jpg").exists())

    def test_the_wallpaper_in_use_is_refused_even_when_its_link_lives_in_the_rice_folder(self):
        mine = self.tmp / "library"; mine.mkdir()
        os.environ["RICE_WALLPAPER_DIR"] = str(mine)
        m = load(self.rice); m.WALL_DIR = mine            # library elsewhere, links in rice/wallpapers
        (mine / "wallpaper.jpg").write_bytes(PNG)
        (self.rice / "wallpapers").mkdir(exist_ok=True)
        os.symlink(mine / "wallpaper.jpg", self.rice / "wallpapers/current")
        with self.assertRaises(ValueError):
            m.remove_image("wall", "wallpaper.jpg")
        self.assertTrue((mine / "wallpaper.jpg").exists())

    def test_tests_cannot_reach_the_real_wallpaper_folder(self):
        self.assertEqual(self.m.WALL_DIR, self.rice / "wallpapers")
        self.assertNotEqual(self.m.WALL_DIR, Path.home() / "sway_rice/wallpapers")


def alpha_png(path: Path):
    """A small PNG with a transparent border, made by ImageMagick."""
    im = shutil.which("magick") or shutil.which("convert")
    subprocess.run([im, "-size", "40x80", "xc:none", "-fill", "red", "-draw", "rectangle 10,10 29,69", f"PNG32:{path}"], check=True)
    return path


class TestMoreSources(Base):
    """yande.re / Konachan search, Safebooru cut-outs, and the optional background remover."""

    def post(self, rid, w, h, rating="s", tags="bleach rukia"):
        return {"id": rid, "width": w, "height": h, "rating": rating, "tags": tags,
                "preview_url": f"https://yande.re/data/preview/{rid}.jpg", "file_url": f"https://files.yande.re/image/{rid}.png"}

    def fake_booru(self, rows):
        calls = []

        def get(url, limit=0):
            calls.append(url)
            if "/tag.json" in url:
                return json.dumps([{"type": 4, "count": 44, "name": "kuchiki_rukia"},
                                   {"type": 0, "count": 900, "name": "rukia_moon"}]).encode()
            return json.dumps(rows).encode()
        self.m.http_get = get
        return calls

    def test_yandere_logo_search_keeps_portrait_safe_clean_posts(self):
        calls = self.fake_booru([self.post(1, 800, 1200), self.post(2, 1600, 900),            # landscape: dropped
                                 self.post(3, 800, 1200, rating="q"),                          # not safe: dropped
                                 self.post(4, 800, 1200, tags="bleach rukia cleavage"),        # excluded tag
                                 self.post(5, 300, 600)])                                      # too small
        s, b = self.req("POST", "/api/search", {"kind": "logo", "q": "rukia", "source": "yandere", "page": 1})
        j = json.loads(b)
        self.assertEqual([i["id"] for i in j["items"]], ["1"])
        self.assertEqual(j["tag"], "kuchiki_rukia")
        self.assertTrue(any("tags=kuchiki_rukia+rating%3Asafe+order%3Ascore" in c for c in calls))
        self.assertTrue(all(c.startswith("https://yande.re/") for c in calls))

    def test_konachan_wallpaper_search_wants_wide_big_images(self):
        self.fake_booru([self.post(1, 800, 1200), self.post(2, 1920, 1080), self.post(3, 1200, 700)])
        j = json.loads(self.req("POST", "/api/search", {"kind": "wall", "q": "landscape", "source": "konachan", "page": 1})[1])
        self.assertEqual([i["id"] for i in j["items"]], ["2"])

    def test_safebooru_cutout_filter_adds_the_transparent_tag(self):
        seen = []
        self.m.http_get = lambda url, limit=0: (seen.append(url) or b"[]")
        self.m.safebooru_candidates = lambda words: []
        self.req("POST", "/api/search", {"kind": "logo", "q": "rukia", "source": "safebooru", "page": 1, "cutout": True})
        self.req("POST", "/api/search", {"kind": "logo", "q": "rukia", "source": "safebooru", "page": 1})
        self.assertIn("transparent_background", seen[0])
        self.assertNotIn("transparent_background", seen[1])

    def test_resolve_refuses_unsafe_and_bad_booru_posts(self):
        self.m.http_get = lambda url, limit=0: json.dumps([self.post(9, 800, 1200, rating="e")]).encode()
        for pid in ("../x", "1 2"):
            self.assertEqual(self.req("POST", "/api/add", {"kind": "logo", "source": "yandere", "id": pid, "label": "x"})[0], 400)
        s, b = self.req("POST", "/api/add", {"kind": "logo", "source": "yandere", "id": "9", "label": "x"})
        self.assertEqual(s, 400)
        self.assertIn("safe", json.loads(b)["error"])

    def test_the_new_hosts_are_allowlisted_exactly(self):
        m = load(self.rice)
        for url in ("https://konachan.net/x", "https://yande.re/x", "https://files.yande.re/x", "https://assets.yande.re/x"):
            host = m.urllib.parse.urlparse(url).hostname
            self.assertTrue(any(host == d or host.endswith("." + d) for d in m.ALLOWED_HOSTS), url)
        for url in ("https://evilyande.re/x", "https://yande.re.evil.com/x", "https://notkonachan.net/x"):
            with self.assertRaises(ValueError):
                m.http_get(url)

    @unittest.skipUnless(shutil.which("magick") or shutil.which("convert"), "ImageMagick needed")
    def test_a_transparent_png_stays_a_png_and_an_opaque_one_becomes_a_jpg(self):
        a = alpha_png(self.tmp / "a.png")
        self.m.resolve_full_url = lambda s, i: f"https://safebooru.org/images/1/{i}.png"
        self.m.http_get = lambda url, limit=0: a.read_bytes()
        j = json.loads(self.req("POST", "/api/add", {"kind": "logo", "source": "safebooru", "id": "7", "label": "Miku"})[1])
        self.assertEqual(j["file"], "miku-7.png")
        out = self.rice / "themes/logos/more/miku-7.png"
        # saved as PNG32: the alpha channel is kept (the figure itself may be fully opaque after the trim)
        self.assertTrue(subprocess.run([self.m.have_magick(), str(out), "-format", "%[channels]", "info:"],
                                       capture_output=True, text=True).stdout.startswith("srgba"))
        self.m.http_get = lambda url, limit=0: PNG
        j = json.loads(self.req("POST", "/api/add", {"kind": "logo", "source": "safebooru", "id": "8", "label": "Miku"})[1])
        self.assertEqual(j["file"], "miku-8.jpg")

    @unittest.skipUnless(shutil.which("magick") or shutil.which("convert"), "ImageMagick needed")
    def test_other_sites_get_a_site_prefix_so_ids_cannot_collide(self):
        self.m.resolve_full_url = lambda s, i: f"https://files.yande.re/image/{i}.png"
        self.m.http_get = lambda url, limit=0: PNG
        j1 = json.loads(self.req("POST", "/api/add", {"kind": "logo", "source": "yandere", "id": "5", "label": "Rukia"})[1])
        j2 = json.loads(self.req("POST", "/api/add", {"kind": "logo", "source": "safebooru", "id": "5", "label": "Rukia"})[1])
        self.assertEqual((j1["file"], j2["file"]), ("rukia-y5.jpg", "rukia-5.jpg"))

    def fake_rembg(self):
        d = self.tmp / "bin"; d.mkdir()
        # stand-in for `rembg i -m isnet-anime in out`: ignores the input, writes a cut-out
        cutout = alpha_png(self.tmp / "cutout.png")
        (d / "rembg").write_text(f'#!/bin/sh\n[ "$1" = i ] && [ "$2" = -m ] && [ "$3" = isnet-anime ] || exit 2\ncp "{cutout}" "$5"\n')
        (d / "rembg").chmod(0o755)
        old = os.environ.get("PATH", "")
        os.environ["PATH"] = f"{d}:{old}"
        self.addCleanup(os.environ.__setitem__, "PATH", old)

    @unittest.skipUnless(shutil.which("magick") or shutil.which("convert"), "ImageMagick needed")
    def test_cut_out_background_makes_a_trimmed_png(self):
        os.environ["RICE_REMBG_VENV"] = str(self.tmp / "none")
        self.fake_rembg()
        self.m.resolve_full_url = lambda s, i: f"https://files.yande.re/image/{i}.png"
        self.m.http_get = lambda url, limit=0: PNG        # opaque original
        self.assertTrue(json.loads(self.req("POST", "/api/info", {})[1])["cutout"])
        s, b = self.req("POST", "/api/add", {"kind": "logo", "source": "yandere", "id": "5", "label": "Rukia", "cutout": True})
        self.assertEqual(s, 200, b)
        j = json.loads(b)
        self.assertEqual((j["file"], j["note"]), ("rukia-y5.png", "cut out"))
        out = self.rice / "themes/logos/more/rukia-y5.png"
        dims = subprocess.run([self.m.have_magick(), str(out), "-format", "%w %h", "info:"], capture_output=True, text=True).stdout
        self.assertEqual(dims, "283 849")                     # 20x60 figure, trimmed, scaled to 849 tall
        self.assertEqual([p.name for p in out.parent.iterdir()], ["rukia-y5.png"])   # no temp leftovers

    @unittest.skipUnless(shutil.which("magick") or shutil.which("convert"), "ImageMagick needed")
    def test_cut_out_is_automatic_when_set_up_and_can_be_switched_off(self):
        os.environ["RICE_REMBG_VENV"] = str(self.tmp / "none")
        self.fake_rembg()
        self.m.resolve_full_url = lambda s, i: f"https://files.yande.re/image/{i}.png"
        self.m.http_get = lambda url, limit=0: PNG
        j = json.loads(self.req("POST", "/api/add", {"kind": "logo", "source": "yandere", "id": "5", "label": "Rukia"})[1])
        self.assertEqual((j["file"], j["note"]), ("rukia-y5.png", "cut out"))          # no flag: automatic
        j = json.loads(self.req("POST", "/api/add", {"kind": "logo", "source": "yandere", "id": "6", "label": "Rukia", "cutout": False})[1])
        self.assertEqual(j["file"], "rukia-y6.jpg")                                   # switched off: left alone

    @unittest.skipUnless(shutil.which("magick") or shutil.which("convert"), "ImageMagick needed")
    def test_automatic_without_the_remover_still_just_adds_the_logo(self):
        self.m.resolve_full_url = lambda s, i: f"https://files.yande.re/image/{i}.png"
        self.m.http_get = lambda url, limit=0: PNG
        j = json.loads(self.req("POST", "/api/add", {"kind": "logo", "source": "yandere", "id": "5", "label": "Rukia"})[1])
        self.assertEqual(j["file"], "rukia-y5.jpg")

    def test_cut_out_without_the_remover_says_how_to_set_it_up(self):
        os.environ["RICE_REMBG_VENV"] = str(self.tmp / "none")
        old = os.environ["PATH"]; os.environ["PATH"] = "/usr/bin:/bin"
        self.addCleanup(os.environ.__setitem__, "PATH", old)
        if shutil.which("rembg"):
            self.skipTest("a real rembg is installed")
        self.m.resolve_full_url = lambda s, i: f"https://files.yande.re/image/{i}.png"
        self.m.http_get = lambda url, limit=0: PNG
        self.assertFalse(json.loads(self.req("POST", "/api/info", {})[1])["cutout"])
        s, b = self.req("POST", "/api/add", {"kind": "logo", "source": "yandere", "id": "5", "label": "x", "cutout": True})
        self.assertEqual(s, 400)
        self.assertIn("setup-cutout.sh", json.loads(b)["error"])
        self.assertEqual(list((self.rice / "themes/logos/more").iterdir()), [])

    def test_page_csp_allows_the_new_thumbnail_hosts_only(self):
        import urllib.request
        r = urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{self.port}/?t={self.tok}"))
        csp = r.headers["Content-Security-Policy"]
        self.assertIn("https://konachan.net", csp)
        self.assertIn("https://*.yande.re", csp)
        self.assertNotIn("*;", csp.replace("*.", ""))


class TestDrop(Base):
    """Files dropped on the Drop tab: type sniffed from the bytes, optional automatic cut-out."""

    def up(self, data, kind="logo", name="pic.png", cutout=None, token="auto"):
        import http.client
        q = f"/api/upload?kind={kind}&name={urllib.parse.quote(name)}" + (f"&cutout={cutout}" if cutout is not None else "")
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=60)
        h = {"Content-Type": "application/octet-stream"}
        if token == "auto":
            h["X-Token"] = self.tok
        c.request("POST", q, body=data, headers=h)
        r = c.getresponse()
        body = r.read()
        c.close()
        return r.status, body

    def fake_rembg(self):
        d = self.tmp / "bin"; d.mkdir()
        cutout = alpha_png(self.tmp / "cutout.png")
        (d / "rembg").write_text(f'#!/bin/sh\ncp "{cutout}" "$5"\n'); (d / "rembg").chmod(0o755)
        old = os.environ.get("PATH", "")
        os.environ["PATH"] = f"{d}:{old}"
        self.addCleanup(os.environ.__setitem__, "PATH", old)
        os.environ["RICE_REMBG_VENV"] = str(self.tmp / "none")

    def test_dropped_wallpaper_is_saved_under_a_safe_name_with_the_sniffed_type(self):
        s, b = self.up(PNG, kind="wall", name="../../My Pic!.jpg")     # wrong extension, hostile name
        self.assertEqual(s, 200, b)
        f = json.loads(b)["file"]
        self.assertRegex(f, r"^drop-[\w-]+-[0-9a-f]{6}\.png$")           # .png from the bytes, not .jpg
        self.assertEqual((self.rice / "wallpapers" / f).read_bytes(), PNG)
        self.assertEqual([p.name for p in self.rice.rglob("*") if p.is_file()], [f])

    def test_only_real_png_jpeg_webp_are_accepted(self):
        for data in (b"<html>x</html>", b"<svg xmlns='http://www.w3.org/2000/svg'/>", b"GIF89a....", b"MZ\x90\x00exe", b"x"):
            s, b = self.up(data, name="evil.png")
            self.assertEqual(s, 400, data)
            self.assertIn("not a PNG", json.loads(b)["error"])
        self.assertEqual([p for p in self.rice.rglob("*") if p.is_file()], [])

    def test_token_size_and_kind_are_enforced(self):
        self.assertEqual(self.up(PNG, token=None)[0], 403)
        self.assertEqual(self.up(b"")[0], 413)
        self.m.MAX_UPLOAD = 10
        self.assertEqual(self.up(PNG)[0], 413)
        self.m.MAX_UPLOAD = 30_000_000
        self.assertEqual(self.up(PNG, kind="../x")[0], 400)

    def test_the_host_check_covers_uploads(self):
        import http.client
        c = http.client.HTTPConnection("127.0.0.1", self.port)
        c.request("POST", "/api/upload?kind=wall", body=PNG, headers={"X-Token": self.tok, "Host": "evil.example"})
        self.assertEqual(c.getresponse().status, 403)

    @unittest.skipUnless(shutil.which("magick") or shutil.which("convert"), "ImageMagick needed")
    def test_dropped_logo_is_cut_out_automatically_when_set_up(self):
        self.fake_rembg()
        s, b = self.up(PNG, name="Aizen Pose.png")
        self.assertEqual(s, 200, b)
        j = json.loads(b)
        self.assertRegex(j["file"], r"^aizen-pose-u[0-9a-f]{10}\.png$")
        self.assertEqual(j["note"], "cut out")
        self.assertEqual(self.up(PNG, name="Aizen Pose.png")[0], 200)
        self.assertEqual(json.loads(self.up(PNG, name="Aizen Pose.png")[1])["note"], "already added")

    @unittest.skipUnless(shutil.which("magick") or shutil.which("convert"), "ImageMagick needed")
    def test_an_already_transparent_drop_skips_the_remover(self):
        self.fake_rembg()
        j = json.loads(self.up(alpha_png(self.tmp / "t.png").read_bytes(), name="miku.png")[1])
        self.assertEqual(j["note"], "transparent")          # automatic mode: nothing to cut out
        self.assertTrue(j["file"].endswith(".png"))

    @unittest.skipUnless(shutil.which("magick") or shutil.which("convert"), "ImageMagick needed")
    def test_without_the_remover_a_drop_is_still_added_and_forcing_it_explains(self):
        os.environ["RICE_REMBG_VENV"] = str(self.tmp / "none")
        old = os.environ["PATH"]; os.environ["PATH"] = "/usr/bin:/bin"
        self.addCleanup(os.environ.__setitem__, "PATH", old)
        if shutil.which("rembg"):
            self.skipTest("a real rembg is installed")
        s, b = self.up(PNG, name="a.png")
        self.assertEqual((s, json.loads(b)["file"][-4:]), (200, ".jpg"))
        s, b = self.up(PNG, name="b.png", cutout="true")
        self.assertEqual(s, 400)
        self.assertIn("setup-cutout.sh", json.loads(b)["error"])

    @unittest.skipUnless(shutil.which("magick") or shutil.which("convert"), "ImageMagick needed")
    def test_cutout_false_leaves_the_picture_alone(self):
        self.fake_rembg()
        j = json.loads(self.up(PNG, name="x.png", cutout="false")[1])
        self.assertTrue(j["file"].endswith(".jpg"))

    def test_the_page_has_a_drop_tab_and_allows_blob_previews_but_google_is_gone(self):
        import urllib.request
        r = urllib.request.urlopen(f"http://127.0.0.1:{self.port}/?t={self.tok}")
        page, csp = r.read().decode(), r.headers["Content-Security-Policy"]
        self.assertIn("Drop images here", page)
        self.assertIn("blob:", csp)
        self.assertNotIn("gstatic", csp)
        self.assertNotIn("googleapis", page.lower())


class TestLinksAndStars(Base):
    """Pasted image links (fetched with strict limits) and favourite stars."""

    def post(self, path, body):
        s, b = self.req("POST", path, body)
        return s, json.loads(b)

    # ---- links
    def test_a_pasted_link_goes_through_the_same_pipeline_as_a_dropped_file(self):
        got = []
        self.m.fetch_public = lambda url, limit=0: (got.append(url) or PNG)
        s, j = self.post("/api/fetch", {"url": "https://img.example.org/a/Nord%20Forest.png?x=1", "kind": "wall"})
        self.assertEqual(s, 200, j)
        self.assertEqual(got, ["https://img.example.org/a/Nord%20Forest.png?x=1"])
        self.assertRegex(j["file"], r"^drop-nord-forest-[0-9a-f]{6}\.png$")
        self.assertEqual((self.rice / "wallpapers" / j["file"]).read_bytes(), PNG)

    def test_a_link_that_is_not_an_image_is_refused_and_nothing_is_saved(self):
        self.m.fetch_public = lambda url, limit=0: b"<html>login</html>"
        s, j = self.post("/api/fetch", {"url": "https://example.org/x.png", "kind": "wall"})
        self.assertEqual(s, 400)
        self.assertIn("not a PNG", j["error"])
        self.assertEqual([p for p in self.rice.rglob("*") if p.is_file()], [])

    def test_bad_links_are_refused_before_any_connection(self):
        self.m.fetch_public = lambda *a, **k: self.fail("must not fetch")
        for url in ("", "javascript:alert(1)", "https://a b/c.png", "x" * 3000, "file:///etc/passwd"):
            s, j = self.post("/api/fetch", {"url": url, "kind": "wall"})
            self.assertEqual(s, 400, url[:30])

    def test_fetch_only_plain_https_on_port_443(self):
        for url in ("http://example.org/a.png", "file:///etc/passwd", "https://example.org:8080/a.png",
                    "https://user:pw@example.org/a.png", "ftp://example.org/a.png", "https:///a.png"):
            with self.assertRaises(ValueError, msg=url):
                self.m.fetch_public(url)

    def test_fetch_refuses_private_addresses_even_when_dns_says_public(self):
        import http.client as hc
        for ip in ("127.0.0.1", "10.1.2.3", "192.168.0.9", "169.254.169.254", "::1", "fd00::1"):
            class FakeSock:
                def getpeername(self, ip=ip): return (ip, 443)
                def close(self): pass
            orig = hc.HTTPSConnection.connect
            hc.HTTPSConnection.connect = lambda c, fs=FakeSock: setattr(c, "sock", fs())
            try:
                with self.assertRaises(ValueError, msg=ip):
                    self.m._PublicHTTPS("example.org").connect()
            finally:
                hc.HTTPSConnection.connect = orig

    def test_a_private_address_is_refused_before_any_connection_is_attempted(self):
        import http.client as hc
        calls = []
        orig = hc.HTTPSConnection.connect
        hc.HTTPSConnection.connect = lambda c: calls.append("connect")
        og = self.m.socket.getaddrinfo
        try:
            for ip in ("10.0.0.5", "127.0.0.1", "169.254.169.254", "::1", "192.168.1.1"):
                self.m.socket.getaddrinfo = lambda *a, ip=ip, **k: [(2, 1, 6, "", (ip, 443))]
                with self.assertRaises(ValueError, msg=ip):
                    self.m._PublicHTTPS("evil.example").connect()
            # one private answer among public ones is enough to refuse (DNS-rebinding style)
            self.m.socket.getaddrinfo = lambda *a, **k: [(2, 1, 6, "", ("93.184.216.34", 443)), (2, 1, 6, "", ("10.0.0.5", 443))]
            with self.assertRaises(ValueError):
                self.m._PublicHTTPS("evil.example").connect()
        finally:
            hc.HTTPSConnection.connect = orig
            self.m.socket.getaddrinfo = og
        self.assertEqual(calls, [])

    def test_network_errors_come_back_as_a_json_error_not_a_dropped_connection(self):
        def boom(*a, **k):
            raise ConnectionRefusedError(111, "Connection refused")
        self.m.fetch_public = boom
        s, j = self.post("/api/fetch", {"url": "https://example.org/a.png", "kind": "wall"})
        self.assertEqual(s, 400)
        self.assertIn("could not reach that site", j["error"])
        self.assertIn("ConnectionRefusedError", j["error"])

    def test_fetch_follows_redirects_but_rechecks_each_hop(self):
        class Resp:
            def __init__(s, status, loc=None, body=b""): s.status, s._loc, s._b = status, loc, body
            def getheader(s, n): return s._loc
            def read(s, n): return s._b[:n]
        hops, script = [], [Resp(302, "http://169.254.169.254/latest")]

        class Conn:
            def __init__(s, host, timeout=0): hops.append(host)
            def request(s, *a, **k): pass
            def getresponse(s): return script.pop(0)
            def close(s): pass
        self.m._PublicHTTPS = Conn
        with self.assertRaises(ValueError):               # redirect to plain http: refused before any connect
            self.m.fetch_public("https://example.org/a.png")
        self.assertEqual(hops, ["example.org"])
        script[:] = [Resp(302, "/b.png"), Resp(200, body=PNG)]
        self.assertEqual(self.m.fetch_public("https://example.org/a.png"), PNG)

    def test_fetch_caps_size(self):
        class Resp:
            status = 200
            def getheader(s, n): return None
            def read(s, n): return b"x" * n
        class Conn:
            def __init__(s, *a, **k): pass
            def request(s, *a, **k): pass
            def getresponse(s): return Resp()
            def close(s): pass
        self.m._PublicHTTPS = Conn
        with self.assertRaises(ValueError):
            self.m.fetch_public("https://example.org/a.png", limit=100)

    def test_the_page_has_the_link_box_and_stars(self):
        import urllib.request
        page = urllib.request.urlopen(f"http://127.0.0.1:{self.port}/?t={self.tok}").read().decode()
        self.assertIn("paste an image link", page)
        self.assertIn("/api/star", page)

    # ---- stars
    def logo(self, name="aizen-1.jpg"):
        (self.rice / "themes/logos/more" / name).write_bytes(PNG)
        return name

    def favs(self):
        f = self.rice / "themes/logos/favorites.txt"
        return f.read_text().splitlines() if f.exists() else []

    def test_star_and_unstar_write_the_file_the_menu_reads(self):
        n = self.logo()
        self.assertEqual(self.post("/api/star", {"name": n, "on": True})[0], 200)
        self.assertEqual(self.favs(), ["more/aizen-1"])
        self.post("/api/star", {"name": n, "on": True})                          # twice: still one line
        self.assertEqual(self.favs(), ["more/aizen-1"])
        self.assertEqual(self.post("/api/mine", {})[1]["fav"], [n])
        self.post("/api/star", {"name": n, "on": False})
        self.assertEqual(self.favs(), [])
        self.assertEqual(self.post("/api/mine", {})[1]["fav"], [])

    def test_stars_keep_your_own_comments_and_other_lines(self):
        n = self.logo()
        f = self.rice / "themes/logos/favorites.txt"
        f.write_text("# my picks\nrose-pine\n")
        self.post("/api/star", {"name": n, "on": True})
        self.post("/api/star", {"name": n, "on": False})
        self.assertEqual(f.read_text(), "# my picks\nrose-pine\n")

    def test_star_refuses_unknown_names_and_traversal(self):
        for name in ("nope.jpg", "../../etc/passwd", ".hidden.jpg", "/etc/passwd", ""):
            self.assertEqual(self.post("/api/star", {"name": name, "on": True})[0], 400, name)
        self.assertEqual(self.favs(), [])

    def test_removing_a_logo_removes_its_star(self):
        n = self.logo()
        self.post("/api/star", {"name": n, "on": True})
        self.assertEqual(self.post("/api/remove", {"kind": "logo", "name": n})[0], 200)
        self.assertEqual(self.favs(), [])

    def test_star_needs_the_token(self):
        n = self.logo()
        self.assertEqual(self.req("POST", "/api/star", {"name": n, "on": True}, token=None)[0], 403)
        self.assertEqual(self.favs(), [])


class TestRobustness(Base):
    """Requests that used to drop the connection, hang a thread or lose data."""

    def raw(self, head: str, body: bytes = b"", wait: float = 5.0) -> bytes:
        c = socket.create_connection(("127.0.0.1", self.port), timeout=wait)
        try:
            c.sendall(head.encode() + body)
            data = b""
            while True:                      # the server closes after replying ("Connection: close")
                chunk = c.recv(65536)
                if not chunk:
                    return data
                data += chunk
                if b"\r\n\r\n" in data and b"Content-Length: 0" in data:
                    return data
                head_part, _, rest = data.partition(b"\r\n\r\n")
                m = re.search(rb"Content-Length: (\d+)", head_part)
                if m and len(rest) >= int(m.group(1)):
                    return data
        finally:
            c.close()

    def post_raw(self, path, body: bytes, extra="", length=None):
        n = len(body) if length is None else length
        head = (f"POST {path} HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\nX-Token: {self.tok}\r\n"
                f"Content-Type: application/json\r\nContent-Length: {n}\r\n{extra}Connection: close\r\n\r\n")
        return self.raw(head, body)

    def test_a_json_body_that_is_not_an_object_gets_a_400_not_a_dropped_connection(self):
        for body in (b"[1, 2]", b"null", b'"text"', b"42"):
            with self.subTest(body=body):
                reply = self.post_raw("/api/search", body)
                self.assertTrue(reply.startswith(b"HTTP/1.0 400") or reply.startswith(b"HTTP/1.1 400"), reply[:60])
                self.assertIn(b"JSON object", reply)

    def test_a_negative_content_length_does_not_hang_the_handler(self):
        # read(-5) waits for the client to close; the client here keeps the socket open
        reply = self.post_raw("/api/mine", b"", length=-5)
        self.assertIn(b" 200 ", reply.split(b"\r\n")[0])

    def test_an_idle_connection_is_dropped_instead_of_holding_a_thread_forever(self):
        self.assertIsNotNone(self.m.Handler.timeout)
        self.m.Handler.timeout = 1                       # per-connection, read when the connection opens
        c = socket.create_connection(("127.0.0.1", self.port), timeout=6)
        self.addCleanup(c.close)
        self.assertEqual(c.recv(10), b"")                # the server closed it; it did not wait for us

    def test_local_and_tool_failures_are_not_blamed_on_the_network(self):
        def boom(exc):
            def f(*a, **k): raise exc
            return f
        self.m.mine = boom(PermissionError(13, "denied"))
        st, data = self.req("POST", "/api/mine")
        self.assertEqual(st, 400); self.assertIn("could not save", json.loads(data)["error"])
        self.m.mine = boom(subprocess.TimeoutExpired("magick", 1))
        st, data = self.req("POST", "/api/mine")
        self.assertEqual(st, 400); self.assertIn("too long", json.loads(data)["error"])
        self.m.mine = boom(ConnectionRefusedError())
        st, data = self.req("POST", "/api/mine")
        self.assertIn("could not reach that site", json.loads(data)["error"])

    def test_wallhaven_keeps_what_it_found_when_a_later_word_search_is_rate_limited(self):
        calls = []
        def once(q, kind, page):
            calls.append(q)
            if len(calls) == 1:
                return [{"source": "wallhaven", "id": "aaa111", "thumb": "", "res": "1x1", "page": ""}]
            raise urllib.error.HTTPError("u", 429, "Too Many Requests", {}, None)
        self.m._wallhaven_once = once
        out = self.m.wallhaven_search("one two three four five six seven", "wall", 1)
        self.assertEqual([r["id"] for r in out], ["aaa111"])
        self.assertLessEqual(len(calls), 2)              # it stopped at the first 429

    def test_wallhaven_looks_up_at_most_four_words(self):
        calls = []
        self.m._wallhaven_once = lambda q, kind, page: calls.append(q) or []
        self.m.wallhaven_search(" ".join("w%d" % i for i in range(30)), "wall", 1)
        self.assertEqual(len(calls), 1 + 4)

    def test_two_stars_at_once_are_both_kept(self):
        logos = self.rice / "themes/logos/more"
        names = [f"logo{i}.png" for i in range(8)]
        for n in names:
            (logos / n).write_bytes(PNG)
        real_read = self.m.read_favs
        def slow_read():                                 # widen the read-modify-write window
            lines = real_read(); time.sleep(0.03); return lines
        self.m.read_favs = slow_read
        errors = []
        def star(n):
            try: self.m.set_star(n, True)
            except Exception as e: errors.append(repr(e))
        ts = [threading.Thread(target=star, args=(n,)) for n in names]
        [t.start() for t in ts]; [t.join() for t in ts]
        self.assertEqual(errors, [])
        self.assertEqual(sorted(l for l in real_read() if l), sorted(f"more/logo{i}" for i in range(8)))


if __name__ == "__main__":
    unittest.main()
