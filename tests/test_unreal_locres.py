"""Рухавік unreal-locres (core/belloc/engines/unreal_locres/).

    python -X utf8 -m unittest discover -s tests
"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "core"))

from belloc.engines.unreal_locres.apply import check_path  # noqa: E402


class CheckPathTest(unittest.TestCase):
    def test_check_path_is_dir(self):
        """Усталёўшчык і лаўнчар пазнаюць гульню праз isdir(check_path) — гэта папка, не пак."""
        p = {"unreal": {"pak": "Game/Content/Paks/pakchunk0-Windows.pak"}}
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "Game", "Content", "Paks"))
            open(os.path.join(d, "Game", "Content", "Paks", "pakchunk0-Windows.pak"), "wb").close()
            self.assertTrue(os.path.isdir(os.path.join(d, check_path(p))))


if __name__ == "__main__":
    unittest.main()
