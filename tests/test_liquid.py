"""Рухавік liquid на выдуманай «гульні»: localizations (табліцы en, ru, схаваная
portuguese, службовы файл) і common (project.configbin, шрыфт) → extract → наш
пераклад → apply (у папку і ў гульню) → паўтор → Steam абнавіў файлы → restore.
Шрыфт — выдуманы binfont з «у», «й», «У», «Й», «ŭ», «Ŭ», «þ», «A».

    python -X utf8 -m unittest discover -s tests
"""
import io
import json
import os
import random
import shutil
import struct
import sys
import tempfile
import unittest
import zlib
from contextlib import redirect_stdout

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "core"))

from belloc import config, tables  # noqa: E402
from belloc.engines import base, liquid  # noqa: E402
from belloc.engines.liquid import archive, binfont, common, langpack, projectcfg  # noqa: E402

NAME_KEY = "UI/Menu/Settings/LanguageNames/Portuguese"
SEC = {"pack": "localizations", "common": "common",
       "langs": {"en": "english", "ru": "russian"},
       "slot": {"lang": "Portuguese", "native": "Беларуская", "name_key": NAME_KEY, "fonts_like": "Russian"},
       "letters": {"І": "I", "і": "i", "Ў": "Ŭ", "ў": "ŭ"},
       "fonts": ["fonts/x.ttf.binfont", "fonts/missing.ttf.binfont"], "glyphs": {"ŭ": "уй", "Ŭ": "УЙ"},
       "spare": "þŴ",
       "skip": "^\\[NOT USED", "skip_keys": "^TEST_"}

EN_ROWS = [(b"UI/Menu/Start", "Start"), (NAME_KEY.encode(), "Portuguese"),
           (b"Buildings/Tent/Name", "Tent"), (b"Generated/DilemmasConfig/Dilemmas/X/Choices/Won\x92t/Text", "No"),
           (b"Blueprints/Old", "[NOT USED] Old"), (b"TEST_LONG", "long"), (b"UI/Menu/Empty", ""),
           (b"UI/Menu/OnlyEn", "New thing")]
RU_ROWS = [(b"UI/Menu/Start", "Начать"), (NAME_KEY.encode(), "Португальский"),
           (b"Buildings/Tent/Name", "Палатка"), (b"Generated/DilemmasConfig/Dilemmas/X/Choices/Won\x92t/Text", "Нет"),
           (b"Blueprints/Old", "[NOT USED] Old"), (b"TEST_LONG", "long"), (b"UI/Menu/Empty", "")]
PT_ROWS = [(b"UI/Menu/Start", "Iniciar")]        # схаваная мова: табліца няпоўная

TAIL_A, TAIL_B = bytes(range(32)), bytes(range(32, 64))


def lang_file(name):
    return archive.name_id(name + ".lang")


def cfg_bytes(langs, rules):
    s = lambda t: b"\x01" + t.encode() + b"\0"  # noqa: E731
    return (b"\x01\0\0\0" + s("Main") + struct.pack("<I", len(langs)) + b"".join(map(s, langs))
            + struct.pack("<I", 1) + s("Default") + struct.pack("<I", len(rules))
            + b"".join(s(a) + s(b) + s(c) + t for a, b, c, t in rules) + s("Default") + b"\x01\0")


CONFIG = cfg_bytes(["English", "Russian", "Polish"],
                   [("Russian", "josefin.ttf", "NotoSans.otf", TAIL_A),
                    ("Russian", "playfair.ttf", "playfair.ttf", TAIL_B),
                    ("Portuguese", "playfair.ttf", "playfair.ttf", TAIL_A),
                    ("Polish", "josefin.ttf", "josefin.ttf", TAIL_B)])


def font_bytes(glyphs, height=96):
    """Выдуманы binfont: адна старонка; glyphs — {cp: (x, y, w, h, радкі з фарбай)}.
    Фарба — 200 ва ўсіх каналах (MSDF: медыяна > 127), вакол — 0."""
    page = bytearray(binfont.ROW * height)
    recs = []
    for cp in sorted(glyphs):
        x, y, w, h, ink = glyphs[cp]
        for r in ink:
            for c in range(x + 2, x + w - 2):
                page[(y + r) * binfont.ROW + c * 4:(y + r) * binfont.ROW + c * 4 + 3] = b"\xc8\xc8\xc8"
        recs.append(binfont.GLYPH.pack(x, x + w - 0.5, y, y + h - 0.25, w - 2.0, -1.0, 30.0 - h, cp,
                                       binfont.NO_PAGE if cp == 0x20 else 0, 0xBF))
    return (struct.pack("<4I", 0x23F20AE4, 9, 1, height) + bytes(page) + struct.pack("<I", len(recs))
            + b"".join(recs) + struct.pack("<3f", 72.5, 0.0, 38.4))


GLYPHS = {0x20: (0, 0, 0, 0, []),
          0x41: (10, 10, 14, 20, range(4, 18)),                       # A — патрэбная, не чапаем
          0x423: (30, 10, 14, 20, range(4, 18)),                      # У
          0x419: (50, 10, 14, 26, list(range(1, 4)) + list(range(8, 24))),   # Й: дужка + літара
          0x443: (70, 10, 12, 18, range(5, 17)),                      # у: верх — як у літары «й»
          0x439: (90, 10, 12, 20, list(range(1, 4)) + list(range(7, 18))),    # й
          0xFE: (110, 10, 12, 30, range(2, 28)),                      # þ — запасная
          0x16C: (130, 10, 14, 22, range(1, 20)),                     # Ŭ
          0x16D: (150, 10, 12, 18, range(1, 16))}                     # ŭ
FONT = font_bytes(GLYPHS)


def loose(data):
    """Сціснуць горш, чым гульня (zlib 1): выдуманы шрыфт сціскаецца ў некалькі КБ, і
    новым пікселям няма месца — у сапраўдных шрыфтах яго дае ўзровень 9."""
    c = zlib.compressobj(1, zlib.DEFLATED, 31)
    out = bytearray(c.compress(data) + c.flush(zlib.Z_SYNC_FLUSH))
    out[8] = out[9] = 0
    return bytes(out)


def write_archive(d, pack, files):
    """files — [(id, байты)]: усе сціснутыя, па чарзе ў .dat (шрыфт — loose)."""
    idx, dat = bytearray(b"\x00\x02\x01" + struct.pack("<II", len(files), 0)), bytearray()
    for fid, data in sorted(files):
        blob = loose(data) if data is FONT else archive.pack(data)
        idx += struct.pack("<IQQQB", fid, len(blob), len(data), len(dat), 1)
        dat += blob
    for ext, b in (("idx", idx), ("dat", dat)):
        with open(os.path.join(d, f"{pack}.{ext}"), "wb") as f:
            f.write(b)


def read_bytes(path):
    with open(path, "rb") as f:
        return f.read()


def read(d, pack, fid):
    return archive.read_file(os.path.join(d, pack + ".idx"), os.path.join(d, pack + ".dat"), fid)


def table(d, lang):
    return dict(langpack.parse(read(d, "localizations", lang_file(lang))))


class LiquidTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.game_dir = os.path.join(self.tmp, "game")
        os.makedirs(self.game_dir)
        self.write_game()
        game = os.path.join(self.tmp, "games", "demo")
        os.makedirs(game)
        with open(os.path.join(game, "game.json"), "w", encoding="utf-8") as f:
            json.dump({"name": "Demo", "engine": "liquid", "hint_lang": "ru", "liquid": SEC}, f)
        os.environ["BELLOC_LOCAL"] = os.path.join(self.tmp, "local")
        os.makedirs(os.path.join(self.tmp, "local", "demo"))
        with open(os.path.join(self.tmp, "local", "demo", "local.json"), "w") as f:
            json.dump({"game_dir": self.game_dir}, f)
        self.loc = config.load(game)
        with redirect_stdout(io.StringIO()):
            liquid.extract(self.loc)
            tables.sync(self.loc)

    def write_game(self):
        write_archive(self.game_dir, "localizations",
                      [(archive.name_id("fonts.config"), b"fonts"), (lang_file("english"), langpack.build(EN_ROWS)),
                       (lang_file("russian"), langpack.build(RU_ROWS)),
                       (lang_file("portuguese"), langpack.build(PT_ROWS))])
        write_archive(self.game_dir, "common",
                      [(archive.name_id("project.configbin"), CONFIG),
                       (archive.name_id("fonts/x.ttf.binfont"), FONT)])

    def tearDown(self):
        os.environ.pop("BELLOC_LOCAL", None)
        shutil.rmtree(self.tmp)

    def translate(self):
        res = tables.load_all(self.loc)
        for t, rows in res.items():
            for r in rows:
                r["bel"] = {"Start": "Пачаць", "No": "Не", "New thing": "Ўвага: і Ісці"}.get(r["en"], r["bel"])
            tables.save(self.loc, t, rows)

    def dat(self, pack):
        with open(os.path.join(self.game_dir, pack + ".dat"), "rb") as f:
            return f.read()

    def sizes(self):
        return {p: os.path.getsize(os.path.join(self.game_dir, p + ".dat")) for p in ("localizations", "common")}

    def test_name_id(self):
        # id з архіваў Frostpunk
        self.assertEqual(archive.name_id("english.lang"), 0x781880B4)
        self.assertEqual(archive.name_id("portuguese.lang"), 0x96C4B5A6)
        self.assertEqual(archive.name_id("project.configbin"), 0xDD232BE3)
        self.assertEqual(archive.name_id("fonts.config"), 0x63D607E3)

    def test_langpack_roundtrip(self):
        data = langpack.build(RU_ROWS)
        self.assertEqual(langpack.parse(data), RU_ROWS)
        self.assertEqual(struct.unpack_from("<I", data)[0], len(data) - 4)

    def test_projectcfg(self):
        data, listed, n = projectcfg.add_language(CONFIG, "Portuguese", "Russian")
        c = projectcfg.parse(data)
        self.assertTrue(listed)
        self.assertEqual(c.langs, ["English", "Russian", "Polish", "Portuguese"])
        self.assertEqual(n, 1)                                       # playfair у Portuguese ужо ёсць
        self.assertIn(("Portuguese", "josefin.ttf", "NotoSans.otf", TAIL_A), c.rules)
        self.assertTrue(data.endswith(b"\x01Default\0\x01\0"))
        again, listed, n = projectcfg.add_language(data, "Portuguese", "Russian")
        self.assertEqual((again, listed, n), (data, False, 0))

    def test_extract_hides_keys(self):
        repo = tables.load_repo(self.loc)
        self.assertEqual(sorted(repo), ["buildings", "generated/dilemmas", "ui/menu"])
        keys = [r["key"] for rows in repo.values() for r in rows]
        self.assertTrue(all(len(k) == 16 and int(k, 16) >= 0 for k in keys))   # толькі хэшы
        self.assertEqual(len(keys), 5)              # без пустых, [NOT USED] і TEST_
        with open(os.path.join(self.loc.source, "context.json"), encoding="utf-8") as f:
            ctx = json.load(f)
        self.assertIn("Generated/DilemmasConfig/Dilemmas/X/Choices/Won’t/Text", ctx["generated/dilemmas"].values())

    def test_apply_out(self):
        self.translate()
        out = os.path.join(self.tmp, "out")
        with redirect_stdout(io.StringIO()):
            base.patch(self.loc, liquid, out)
        pt = table(out, "portuguese")
        self.assertEqual(pt[b"UI/Menu/Start"], "Пачаць")
        self.assertEqual(pt[b"Generated/DilemmasConfig/Dilemmas/X/Choices/Won\x92t/Text"], "Не")
        self.assertEqual(pt[b"UI/Menu/OnlyEn"], "Ŭвага: i Iсц" + "i")        # літар, якіх няма ў шрыфтах
        self.assertEqual(pt[b"Buildings/Tent/Name"], "Tent")           # не перакладзена — арыгінал
        self.assertEqual(pt[NAME_KEY.encode()], "Беларуская")
        self.assertEqual(len(pt), len(EN_ROWS))
        ru, en = table(out, "russian"), table(out, "english")
        self.assertEqual(ru[NAME_KEY.encode()], "Беларуская")         # назва ў спісе моў — на ўсіх
        self.assertEqual(en[NAME_KEY.encode()], "Беларуская")
        self.assertEqual(ru[b"UI/Menu/Start"], "Начать")               # руская не мяняецца
        self.assertEqual(en[b"UI/Menu/Start"], "Start")
        self.assertEqual(read(out, "localizations", archive.name_id("fonts.config")), b"fonts")
        cfg = projectcfg.parse(read(out, "common", archive.name_id("project.configbin")))
        self.assertIn("Portuguese", cfg.langs)
        font = read(out, "common", archive.name_id("fonts/x.ttf.binfont"))
        self.assertNotEqual(font, FONT)
        self.assertEqual(len(font), len(FONT))
        cidx, oidx = (archive.read_index(read_bytes(os.path.join(d, "common.idx"))) for d in (out, self.game_dir))
        fid = archive.name_id("fonts/x.ttf.binfont")
        self.assertEqual(archive.find(cidx, fid), archive.find(oidx, fid))    # тое ж месца і памер
        # гульня не змянілася
        self.assertEqual(table(self.game_dir, "portuguese")[b"UI/Menu/Start"], "Iniciar")
        self.assertEqual(sorted(os.listdir(self.game_dir)),
                         ["common.dat", "common.idx", "localizations.dat", "localizations.idx"])

    def test_patch_twice_steam_and_restore(self):
        self.translate()
        p = base.build_payload(self.loc, liquid)
        orig = self.sizes()
        original_common = self.dat("common")
        with redirect_stdout(io.StringIO()):
            liquid.apply(self.game_dir, p)
            first = self.sizes()
            self.assertTrue(all(first[k] > orig[k] for k in orig))
            self.assertFalse(os.path.exists(os.path.join(self.game_dir, "common.dat.orig")))   # без копіі
            self.assertTrue(os.path.exists(os.path.join(self.game_dir, "common.dat.parts")))   # шрыфт на месцы
            patched = self.dat("common")
            self.assertNotEqual(read(self.game_dir, "common", archive.name_id("fonts/x.ttf.binfont")), FONT)
            self.assertEqual(common.read_file(self.game_dir, "common", archive.name_id("fonts/x.ttf.binfont")),
                             FONT)                             # арыгінал чытаецца і з нашым шрыфтам
            liquid.apply(self.game_dir, p)                     # паўтор — ад арыгінала, не расце
            self.assertEqual(self.sizes(), first)
            self.assertEqual(self.dat("common"), patched)
            self.assertTrue(liquid.installed(self.game_dir, p))
            self.assertEqual(table(self.game_dir, "portuguese")[b"UI/Menu/Start"], "Пачаць")

            self.write_game()                                  # Steam вярнуў файлы гульні
            self.assertFalse(liquid.installed(self.game_dir, p))
            liquid.apply(self.game_dir, p)                     # аснова — новыя файлы
            self.assertEqual(self.sizes(), first)
            self.assertTrue(liquid.installed(self.game_dir, p))
            liquid.restore(self.game_dir, p)
        self.assertEqual(self.sizes(), orig)
        self.assertEqual(self.dat("common"), original_common)
        self.assertEqual(table(self.game_dir, "portuguese")[b"UI/Menu/Start"], "Iniciar")
        self.assertEqual(projectcfg.parse(read(self.game_dir, "common", archive.name_id("project.configbin"))).langs,
                         ["English", "Russian", "Polish"])
        self.assertFalse(liquid.installed(self.game_dir, p))
        self.assertEqual(sorted(os.listdir(self.game_dir)),
                         ["common.dat", "common.idx", "localizations.dat", "localizations.idx"])

    def test_binfont_breve(self):
        data = bytearray(FONT)
        cut, done = binfont.patch(data, {"ŭ": "уй", "Ŭ": "УЙ"}, "þŴ")
        self.assertEqual(done, ["ŭ", "Ŭ"])
        f, old = binfont.Font(data), binfont.Font(bytearray(FONT))
        self.assertEqual(f.cps, old.cps)                               # колькасць і парадак гліфаў тыя ж
        self.assertEqual(len(data), len(FONT))
        self.assertTrue(data[:cut] == FONT[:cut])
        for cp in (0x41, 0x423, 0x419, 0x443, 0x439):                   # патрэбныя гліфы і іх пікселі
            g = f.glyph(f.index(cp))
            self.assertEqual(g, old.glyph(old.index(cp)))
            self.assertEqual(f.crop(g), old.crop(g))

        def ink_rows(font, cp):
            return [y for y, row in enumerate(font.crop(font.glyph(font.index(cp)))) if binfont._ink(row)]

        u, new = f.glyph(f.index(0x16D)), ink_rows(f, 0x16D)
        self.assertEqual(len(new), 3 + 12)                              # дужка ад «й» + «у»
        self.assertEqual(new[3] - new[2], 4)                            # прамежак паміж імі — як у «й»
        self.assertEqual(u[4], 10.0)                                    # advance «у»
        self.assertEqual(u[6], old.glyph(old.index(0x439))[6])         # верх — як у «й»
        self.assertNotEqual(u[:4], old.glyph(old.index(0x16D))[:4])
        self.assertEqual(len(ink_rows(f, 0x16C)), 3 + 14)

        # шрыфт без ŭ/Ŭ: іх запісамі становяцца запісы запасных літар
        lean = {k: v for k, v in GLYPHS.items() if k not in (0x16C, 0x16D)}
        lean[0x100] = (170, 10, 12, 18, range(4, 16))                   # Ā: þ → ŭ мяняе парадак запісаў
        data = bytearray(font_bytes(lean))
        cut, done = binfont.patch(data, {"ŭ": "уй"}, "þŴ")
        f = binfont.Font(data)
        self.assertEqual(done, ["ŭ"])
        self.assertEqual(f.cps, sorted(set(lean) - {0xFE} | {0x16D}))
        self.assertEqual(len(ink_rows(f, 0x16D)), 15)

    def test_binfont_guard(self):
        # атлас па-за патрэбнымі гліфамі — у «рэштках» (як месцы літар-запасаў у сапраўдных
        # шрыфтах): гульня чытае і піксель вакол гліфа, таму вакол новай літары мусяць быць
        # нулі, а не рэшткі (інакш — плямкі па краі літары)
        data = bytearray(FONT)
        f = binfont.Font(data)
        keep = set()
        for cp in (0x41, 0x423, 0x419, 0x443, 0x439):
            x0, y0, x1, y1 = f.box(f.glyph(f.index(cp)))
            keep |= {(x, y) for y in range(y0 - 1, y1 + 1) for x in range(x0 - 1, x1 + 1)}
        for y in range(f.heights[0]):
            for x in range(binfont.WIDTH):
                if (x, y) not in keep:
                    at = f.pages[0] + (y * binfont.WIDTH + x) * 4
                    data[at:at + 3] = bytes((255, 255, 255))
        binfont.patch(data, {"ŭ": "уй", "Ŭ": "УЙ"}, "þŴ")
        f = binfont.Font(data)
        for cp in (0x16C, 0x16D):
            g = f.glyph(f.index(cp))
            x0, y0, x1, y1 = f.box(g)
            page = f.pages[g[8]]
            ring = [bytes(f.data[page + (y * binfont.WIDTH + x) * 4:page + (y * binfont.WIDTH + x) * 4 + 3])
                    for y in range(y0 - 1, y1 + 1) for x in range(x0 - 1, x1 + 1)
                    if not (y0 <= y < y1 and x0 <= x < x1)]
            self.assertTrue(all(p == bytes(3) for p in ring), chr(cp))

    def test_refit(self):
        data = bytearray(FONT)
        raw = loose(data)
        cut, _ = binfont.patch(data, {"ŭ": "уй", "Ŭ": "УЙ"}, "þŴ")
        start, rest = archive.refit(raw, data, cut)                  # увесь файл — на ўзроўні 9
        self.assertEqual(start + len(rest), len(raw))
        self.assertEqual(archive.unpack(raw[:start] + rest, 1), bytes(data))
        # сціснуты як у гульні: пачатак патоку застаецца, новы — толькі хвост
        rnd = random.Random(1)
        data = bytearray(b"".join(bytes([rnd.randrange(4)]) * rnd.randrange(1, 40) for _ in range(100000)))
        raw = archive.pack(data)
        cut = len(data) - 30000
        data[cut:cut + 2000] = bytes(2000)
        start, rest = archive.refit(raw, data, cut)
        self.assertEqual(start + len(rest), len(raw))
        self.assertGreater(start, len(raw) // 2)
        self.assertEqual(archive.unpack(raw[:start] + rest, 1), bytes(data))
        with self.assertRaises(ValueError):
            archive.refit(raw, bytearray(rnd.randbytes(len(data))), 0)
        for n in (0, 5, 6, 7, 9, 10, 11, 40):
            self.assertEqual(len(archive.padding(n)), n)

    def test_table_of(self):
        self.assertEqual(common.table_of("Generated/Templates/GameEntities/X"), "generated/templates")
        self.assertEqual(common.table_of("Oneliners/MorningOneliners/1"), "oneliners/morningoneliners")
        self.assertEqual(common.table_of("Technologies/Sawmill/Name"), "technologies")
        self.assertEqual(common.table_of("CREDITS"), "credits")

    def test_payload_has_no_paths(self):
        p = base.build_payload(self.loc, liquid)
        self.assertEqual(liquid.check_path(p), "localizations.idx")
        self.assertNotIn(self.tmp, json.dumps(p))


if __name__ == "__main__":
    unittest.main()
