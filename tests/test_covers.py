# SPDX-License-Identifier: GPL-3.0-or-later
"""Вокладкі з каталога: адрас толькі на CDN крамы Steam, кэш на дыску, толькі JPEG/PNG."""
import io
import json
import os
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from belloc import catalog

URL = "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/7/abc/header.jpg?t=1"
JPEG = b"\xff\xd8\xff\xe0" + bytes(100)


class CoverUrlTest(unittest.TestCase):
    def test_only_steam_cdn_images(self):
        self.assertEqual(catalog.cover_url(URL), URL)
        self.assertTrue(catalog.cover_url("https://shared.cloudflare.steamstatic.com/a/header.png"))
        for bad in ("http://shared.akamai.steamstatic.com/a/header.jpg",       # не https
                    "https://steamstatic.com.example.org/a/header.jpg",       # чужы хост
                    "https://examplesteamstatic.com/a/header.jpg",
                    "https://user@shared.akamai.steamstatic.com/a/header.jpg",
                    "https://shared.akamai.steamstatic.com:8443/a/header.jpg",
                    "https://shared.akamai.steamstatic.com/a/header.exe",      # не выява
                    "https://shared.akamai.steamstatic.com/a/b c.jpg",
                    "file:///C:/header.jpg", None, 7):
            self.assertIsNone(catalog.cover_url(bad), bad)

    def test_catalog_entry_drops_bad_cover(self):
        e = {"stores": {"steam": 7}, "package": {"url": "https://github.com/x/y.zip"},
             "cover": "https://example.org/header.jpg"}
        self.assertTrue(catalog._entry_ok(e, False))
        self.assertIsNone(e["cover"])
        e["cover"] = URL
        self.assertTrue(catalog._entry_ok(e, False))
        self.assertEqual(e["cover"], URL)

    def test_cover_download_refuses_other_hosts(self):
        with self.assertRaises(ValueError):
            catalog._get("https://github.com/x/header.jpg", 1, 10, cover=True)
        with self.assertRaises(ValueError):           # лакальны файл — толькі для каталога, не для вокладкі
            catalog._get(__file__, 1, 10, cover=True)


class FetchCoverTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def fetch(self, gid, url, data):
        calls = []

        def get(src, timeout, limit, cover=False):
            calls.append((src, cover, limit))
            if isinstance(data, Exception):
                raise data
            return data
        with patch.object(catalog, "_get", get):
            return catalog.fetch_cover(gid, url, self.dir), calls

    def test_cached_after_first_download(self):
        path, calls = self.fetch("demo", URL, JPEG)
        self.assertEqual(calls, [(URL, True, catalog.MAX_COVER)])
        with open(path, "rb") as f:
            self.assertEqual(f.read(), JPEG)
        self.assertEqual(catalog.cached_cover("demo", URL, self.dir), path)
        again, calls = self.fetch("demo", URL, OSError("сеткі няма"))
        self.assertEqual((again, calls), (path, []))

    def test_new_url_replaces_old_file_of_same_game_only(self):
        old, _ = self.fetch("demo", URL, JPEG)
        other, _ = self.fetch("demo-two", URL, JPEG)
        new, _ = self.fetch("demo", URL.replace("t=1", "t=2"), JPEG)
        self.assertNotEqual(old, new)
        self.assertFalse(os.path.exists(old))
        self.assertTrue(os.path.exists(new))
        self.assertTrue(os.path.exists(other))

    def test_not_an_image_or_no_network(self):
        self.assertEqual(self.fetch("demo", URL, b"<html>")[0], None)
        self.assertEqual(self.fetch("demo", URL, OSError("сеткі няма"))[0], None)
        self.assertEqual(self.fetch("demo", "https://example.org/a.jpg", JPEG), (None, []))
        self.assertEqual(os.listdir(self.dir), [])

    def test_bad_game_id_refused(self):
        with self.assertRaises(SystemExit):
            self.fetch("../x", URL, JPEG)


class FillCoversTest(unittest.TestCase):
    def test_fills_missing_only(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        path = os.path.join(tmp, "catalog.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"schema": 1, "games": {"a": {"stores": {"steam": 1}},
                                              "b": {"stores": {"steam": 2}, "cover": URL},
                                              "c": {"stores": {}}}}, f)
        asked = []
        with patch.dict(os.environ, {"BELLOC_CATALOG_KEY": os.path.join(tmp, "няма.pem")}), \
                patch.object(catalog, "steam_header", lambda appid: asked.append(appid) or (URL if appid else None)), \
                redirect_stdout(io.StringIO()):
            self.assertEqual(catalog.fill_covers(path), ["a"])
        self.assertEqual(asked, [1, None])
        with open(path, encoding="utf-8") as f:
            games = json.load(f)["games"]
        self.assertEqual(games["a"]["cover"], URL)
        self.assertNotIn("cover", games["c"])


if __name__ == "__main__":
    unittest.main()
