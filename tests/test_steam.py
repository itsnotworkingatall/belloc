"""Пошук гульні ў бібліятэках Steam: Steam з Flatpak.

    python -X utf8 -m unittest discover -s tests
"""
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "core"))

from belloc import steam  # noqa: E402


@unittest.skipIf(sys.platform == "win32", "Flatpak — толькі Linux")
class FlatpakTest(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.env = mock.patch.dict(os.environ, {"HOME": self.home, "USERPROFILE": self.home})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def test_flatpak_library(self):
        root = os.path.join(self.home, ".var", "app", "com.valvesoftware.Steam", ".local", "share", "Steam")
        apps = os.path.join(root, "steamapps")
        os.makedirs(os.path.join(apps, "common", "Demo"))
        with open(os.path.join(apps, "appmanifest_424242.acf"), "w", encoding="utf-8") as f:
            f.write('"AppState"\n{\n\t"installdir"\t\t"Demo"\n\t"buildid"\t\t"7"\n}\n')
        self.assertIn(root, steam.steam_roots())
        self.assertEqual(steam.find_game(424242), (os.path.join(apps, "common", "Demo"), "7"))


if __name__ == "__main__":
    unittest.main()
