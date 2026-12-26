#!/usr/bin/env python3
"""Tests for scripts/browse-images.py (the click-to-add image browser).

Offline: a real server on 127.0.0.1 in a throwaway RICE_DIR; the network sources
are replaced with fakes, so nothing is downloaded and no real ~/.config file is
touched. Run: python3 -I settings/test_browse_images.py
"""
import http.client
import importlib.util
import json
import os
import shutil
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


def load(rice: Path):
    os.environ["RICE_DIR"] = str(rice)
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
        self.m = load(self.rice)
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
        self.assertEqual(json.loads(b), {"wall": ["a.jpg"], "logo": ["b.jpg"]})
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


if __name__ == "__main__":
    unittest.main()
