"""Шляхі лаўнчара на Linux: налады ў $XDG_CONFIG_HOME, кэш у $XDG_CACHE_HOME,
старыя налады з кэша чытаюцца, пакуль новых няма.

    python -X utf8 -m unittest discover -s tests
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, "..", "core"))
sys.path.insert(0, os.path.join(HERE, "..", "launcher"))

from belloc import catalog  # noqa: E402
import games  # noqa: E402


class XdgTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        env = {"XDG_CONFIG_HOME": os.path.join(self.tmp, "config"),
               "XDG_CACHE_HOME": os.path.join(self.tmp, "cache")}
        self.env = mock.patch.dict(os.environ, env)
        self.env.start()
        os.environ.pop("LOCALAPPDATA", None)

    def tearDown(self):
        self.env.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_paths(self):
        self.assertEqual(catalog.cache_dir(), os.path.join(self.tmp, "cache", "belloc", "packages"))
        self.assertEqual(games.settings_path(), os.path.join(self.tmp, "config", "belloc", "launcher.json"))

    def test_old_settings_read_then_saved_to_config(self):
        old = os.path.join(self.tmp, "cache", "belloc", "launcher.json")
        os.makedirs(os.path.dirname(old))
        with open(old, "w", encoding="utf-8") as f:
            json.dump({"folders": {"demo": "/games/demo"}}, f)
        s = games.load_settings()
        self.assertEqual(s["folders"]["demo"], "/games/demo")
        s["folders"]["x"] = "/games/x"
        games.save_settings(s)
        self.assertTrue(os.path.exists(games.settings_path()))
        self.assertEqual(games.load_settings()["folders"]["x"], "/games/x")

    def test_windows_unchanged(self):
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": os.path.join(self.tmp, "appdata")}):
            self.assertEqual(games.settings_path(), os.path.join(self.tmp, "appdata", "belloc", "launcher.json"))
            self.assertEqual(catalog.cache_dir(), os.path.join(self.tmp, "appdata", "belloc", "packages"))


if __name__ == "__main__":
    unittest.main()
