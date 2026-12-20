"""Пакрыццё беларускага тэксту шрыфтам (fonts/coverage.py).

    python -X utf8 -m unittest discover -s tests
"""
import importlib.util
import io
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "core"))

from belloc import cli  # noqa: E402
from belloc.fonts import coverage  # noqa: E402


def make_font(path, chars):
    """Найменшы TTF, у якім ёсць толькі гэтыя знакі (кожны — пусты гліф)."""
    from fontTools.fontBuilder import FontBuilder
    from fontTools.pens.ttGlyphPen import TTGlyphPen

    names = [".notdef"] + [f"u{ord(c):04X}" for c in chars]
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(names)
    fb.setupCharacterMap({ord(c): f"u{ord(c):04X}" for c in chars})
    empty = TTGlyphPen(None).glyph()
    fb.setupGlyf({n: empty for n in names})
    fb.setupHorizontalMetrics({n: (500, 0) for n in names})
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({"familyName": "Test", "styleName": "Regular"})
    fb.setupOS2()
    fb.setupPost()
    fb.save(path)


@unittest.skipUnless(importlib.util.find_spec("fontTools"), "патрэбны fonttools")
class CoverageTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.full = os.path.join(self.tmp, "full.ttf")
        make_font(self.full, coverage.BELARUSIAN)
        self.no_u = os.path.join(self.tmp, "no-u.ttf")
        make_font(self.no_u, coverage.BELARUSIAN.replace("ў", "").replace("«", ""))

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def test_full_set(self):
        self.assertEqual(coverage.missing(self.full, coverage.required()), "")

    def test_missing_letters_and_quotes(self):
        self.assertEqual(coverage.missing(self.no_u, coverage.required()), "«ў")

    def test_script(self):
        self.assertIn("א", coverage.missing(self.full, coverage.required(["he"])))

    def test_unknown_script(self):
        with self.assertRaises(SystemExit):
            coverage.required(["xx"])

    def test_text_chars_skip_whitespace_but_keep_nbsp(self):
        text = os.path.join(self.tmp, "t.md")
        with open(text, "w", encoding="utf-8") as f:
            f.write("Ёсць\tšč\n1927 г.\r\n")
        self.assertEqual(coverage.text_chars([text]), "".join(sorted(set("Ёсцьšč1927г. "))))
        self.assertEqual(coverage.missing(self.full, coverage.required(texts=[text])), "čš")

    def test_cli_exit_code(self):
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(cli.main(["font-coverage", self.full]), 0)
            self.assertEqual(cli.main(["font-coverage", self.tmp]), 1)
        self.assertIn("no-u.ttf: няма « ў", out.getvalue())

    def test_broken_file_is_reported_and_the_rest_checked(self):
        with open(os.path.join(self.tmp, "broken.TTF"), "wb") as f:
            f.write(b"not a font")
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(cli.main(["font-coverage", self.tmp]), 1)
        self.assertIn("broken.TTF: не чытаецца", out.getvalue())
        self.assertIn("full.ttf: усё ёсць", out.getvalue())

    def test_folder_with_brackets_and_upper_case(self):
        d = os.path.join(self.tmp, "fonts [draft]")
        os.makedirs(d)
        shutil.copy(self.full, os.path.join(d, "FULL.TTF"))
        self.assertEqual(coverage.font_files([d]), [(os.path.join(d, "FULL.TTF"), "FULL.TTF")])

    def test_fonts_in_subfolders(self):
        """Шрыфты з асобнымі ліцэнзіямі звычайна ляжаць у розных каталогах."""
        a = os.path.join(self.tmp, "fonts", "Noto")
        b = os.path.join(self.tmp, "fonts", "Other", "Bold")
        os.makedirs(a)
        os.makedirs(b)
        shutil.copy(self.full, os.path.join(a, "full.ttf"))
        shutil.copy(self.no_u, os.path.join(b, "no-u.otf"))
        self.assertEqual(coverage.font_files([os.path.join(self.tmp, "fonts")]),
                         [(os.path.join(a, "full.ttf"), os.path.join("Noto", "full.ttf")),
                          (os.path.join(b, "no-u.otf"), os.path.join("Other", "Bold", "no-u.otf"))])

    def test_same_file_name_in_two_subfolders_is_told_apart(self):
        for sub in ("orig", "patched"):
            os.makedirs(os.path.join(self.tmp, "fonts", sub))
        shutil.copy(self.full, os.path.join(self.tmp, "fonts", "orig", "a.ttf"))
        shutil.copy(self.no_u, os.path.join(self.tmp, "fonts", "patched", "a.ttf"))
        with redirect_stdout(io.StringIO()) as out:
            cli.main(["font-coverage", os.path.join(self.tmp, "fonts")])
        self.assertIn(os.path.join("orig", "a.ttf") + ": усё ёсць", out.getvalue())
        self.assertIn(os.path.join("patched", "a.ttf") + ": няма « ў", out.getvalue())

    def test_game_chars_come_from_bel_only(self):
        """--game: знакі са слупка bel; ключы, хэшы і заўвагі не лічацца."""
        game = os.path.join(self.tmp, "demo")
        os.makedirs(os.path.join(game, "translation", "ui"))
        with open(os.path.join(game, "game.json"), "w", encoding="utf-8") as f:
            f.write('{"name": "Demo", "engine": "csv-folder"}')
        with open(os.path.join(game, "translation", "ui", "menu.csv"), "w", encoding="utf-8",
                  newline="") as f:
            f.write("key,src_hash,bel,note\n"
                    "Menu_Start_ł,9f0cb58c90aeeb48,Пачаць № 1 (š),заўвага ž\n")
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(cli.main(["font-coverage", self.full, "--game", game]), 1)
        self.assertIn("full.ttf: няма š\n", out.getvalue())

    def test_game_chars_skip_control_and_bom(self):
        """--game, як і --text: нябачныя службовыя сімвалы і BOM у bel шрыфт маляваць не павінен."""
        game = os.path.join(self.tmp, "demo")
        os.makedirs(os.path.join(game, "translation", "ui"))
        with open(os.path.join(game, "game.json"), "w", encoding="utf-8") as f:
            f.write('{"name": "Demo", "engine": "csv-folder"}')
        with open(os.path.join(game, "translation", "ui", "menu.csv"), "w", encoding="utf-8",
                  newline="") as f:
            f.write("key,src_hash,bel,note\n"
                    "Menu_Start,9f0cb58c90aeeb48," + chr(0xFEFF) + "Пачаць" + chr(1) + ",\n")
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(cli.main(["font-coverage", self.full, "--game", game]), 0)
        self.assertIn("full.ttf: усё ёсць", out.getvalue())

    def test_ttf_glyphs_leaves_backups_untouched(self):
        """І праверка, і запіс ахопліваюць толькі шрыфты ў самой папцы."""
        folder = Path(self.tmp) / "fonts"
        backup = folder / "backup" / "original.ttf"
        backup.parent.mkdir(parents=True)
        font = folder / "LATIN.TTF"
        make_font(font, "Ii" + coverage.BELARUSIAN.replace("І", "").replace("і", ""))
        original = font.read_bytes()
        backup.write_bytes(original)
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(cli.main(["ttf-glyphs", str(folder)]), 1)
        self.assertIn("LATIN.TTF: трэба дадаць U+0406", out.getvalue())
        self.assertNotIn("original.ttf", out.getvalue())
        self.assertEqual(font.read_bytes(), original)
        with redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(["ttf-glyphs", str(folder), "--apply"]), 0)
        self.assertEqual(coverage.missing(font, "Іі"), "")
        self.assertEqual(backup.read_bytes(), original)

    def test_empty_folder_is_an_error(self):
        d = os.path.join(self.tmp, "empty")
        os.makedirs(d)
        with self.assertRaises(SystemExit):
            coverage.font_files([self.full, d])

    def test_text_not_utf8(self):
        text = os.path.join(self.tmp, "cp1251.txt")
        with open(text, "wb") as f:
            f.write("Беларусь".encode("cp1251"))
        with self.assertRaises(SystemExit):
            coverage.text_chars([text])

    def test_soft_hyphen_kept_bom_dropped(self):
        text = os.path.join(self.tmp, "shy.txt")
        with open(text, "w", encoding="utf-8-sig") as f:
            f.write("пера" + chr(0xAD) + "клад")
        chars = coverage.text_chars([text])
        self.assertIn(chr(0xAD), chars)
        self.assertNotIn(chr(0xFEFF), chars)
        self.assertEqual(coverage.show(chr(0xAD)), "U+00AD")

    def test_nbsp_shown_by_code(self):
        self.assertEqual(coverage.show("ў "), "ў U+00A0")


if __name__ == "__main__":
    unittest.main()
