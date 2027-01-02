"""Змесціва games/: праверкі без файлаў і тэкстаў гульняў.

game.json чытаецца, payload збіраецца (з ім — праверкі шляхоў і рэгулярак), CSV —
толькі наш слой (key, src_hash, bel, note; без ctx: з гульні), гласарый без памылак,
у файлах няма лакальных шляхоў машыны.

    python -X utf8 -m unittest discover -s tests
"""
import csv
import glob
import io
import json
import os
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(ROOT, "core"))

from belloc import config, engines, glossary, payload, tables  # noqa: E402

GAMES = sorted(os.path.basename(os.path.dirname(p))
               for p in glob.glob(os.path.join(ROOT, "games", "*", "game.json")))
HASH = re.compile(r"[0-9a-f]{16}")
LOCAL_PATH = re.compile(r"\b[A-Za-z]:[\\/]+(?:Users|SteamLibrary|GamePass|Program Files|bel-localization|belloc)"
                        r"|/home/[a-z]|/Users/[A-Za-z]")
RELEASE = ("title", "version", "exe", "file", "contents", "how")    # + language_name або replaces


class GamesTest(unittest.TestCase):
    """Па гульні на тэст — subTest, каб бачыць усе памылкі адразу."""

    @classmethod
    def setUpClass(cls):
        # без local/ гэтай машыны: CI бачыць толькі рэпазіторый
        cls.tmp = tempfile.TemporaryDirectory()
        os.environ["BELLOC_LOCAL"] = cls.tmp.name

    @classmethod
    def tearDownClass(cls):
        os.environ.pop("BELLOC_LOCAL", None)
        cls.tmp.cleanup()

    def games_for(self, group):
        selected = os.environ.get("BELLOC_TEST_GAMES")
        if not selected:
            return GAMES
        games = json.loads(selected)[group]
        self.assertTrue(games)
        self.assertFalse(set(games) - set(GAMES))
        return games

    def test_games_found(self):
        self.assertGreaterEqual(len(GAMES), 1)

    def test_config_and_payload(self):
        for gid in self.games_for("csv"):
            with self.subTest(gid):
                loc = config.load(os.path.join(ROOT, "games", gid))
                self.assertEqual(loc.id, gid)
                engine = engines.get(loc.engine)
                p = payload.build_payload(loc, engine)
                self.assertTrue(p["strings"], "пусты пераклад")
                for rel in p.get("assets", []):
                    self.assertTrue(os.path.exists(payload.asset(p, rel)), rel)
                rel = loc.raw.get("release")
                if rel:
                    self.assertEqual([k for k in RELEASE if not rel.get(k)], [])
                    self.assertTrue(rel.get("language_name") or rel.get("replaces"))

    def test_translation_csv(self):
        for gid in self.games_for("csv"):
            with self.subTest(gid):
                base = os.path.join(ROOT, "games", gid, "translation")
                paths = glob.glob(os.path.join(base, "**", "*.csv"), recursive=True)
                self.assertTrue(paths)
                for p in paths:
                    with open(p, encoding="utf-8", newline="") as f:
                        rows = list(csv.reader(f))
                    rel = os.path.relpath(p, base)
                    self.assertEqual(rows[0], tables.REPO_COLS, rel)
                    for r in rows[1:]:
                        self.assertEqual(len(r), 4, f"{rel}: {r[:1]}")
                        key, h, bel, note = r
                        self.assertTrue(key, rel)
                        self.assertTrue(not h or HASH.fullmatch(h), f"{rel} {key}: src_hash")
                        self.assertFalse(any(x.startswith("ctx: ") for x in note.split(" | ")),
                                         f"{rel} {key}: ctx: з гульні ў note")

    def test_glossary(self):
        for gid in self.games_for("glossary"):
            with self.subTest(gid):
                loc = config.load(os.path.join(ROOT, "games", gid))
                data = glossary.load_layers(loc.glossaries)
                self.assertEqual(glossary.validate(data), [])
                overrides = {k for info in data["menu"].values() for k in info.get("by_key", {})}
                if overrides:
                    keys = {f"{t}/{r['key']}" for t, rows in tables.load_repo(loc).items() for r in rows}
                    self.assertFalse(overrides - keys, f"Невядомыя ключы меню: {overrides - keys}")

    def test_no_local_paths(self):
        for gid in self.games_for("paths"):
            with self.subTest(gid):
                for p in glob.glob(os.path.join(ROOT, "games", gid, "**", "*"), recursive=True):
                    if os.path.isdir(p) or p.endswith((".ttf", ".otf", ".png", ".ico", ".csv")):
                        continue
                    with open(p, encoding="utf-8", errors="ignore") as f:
                        m = LOCAL_PATH.search(f.read())
                    self.assertIsNone(m, f"{os.path.relpath(p, ROOT)}: {m and m.group()}")


if __name__ == "__main__":
    unittest.main()
