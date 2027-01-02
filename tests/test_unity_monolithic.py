"""Маналітная табліца лакалізацыі і бінарны каталог Addressables.

    python -X utf8 -m unittest discover -s tests

Усё — на сінтэтычных даных: ключы, тэксты і байты каталога сабраныя тут, у тэсце;
ніводнага файла гульні і ніводнага радка яе тэксту.
"""
import hashlib
import json
import os
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "core"))

from belloc import config, payload as payload_mod, tables  # noqa: E402
from belloc.engines import unity_localization  # noqa: E402
from belloc.engines.unity_localization import catalog_bin, english, monolithic  # noqa: E402
from belloc.engines.unity_localization.apply import _targets, payload  # noqa: E402
from belloc.engines.unity_localization.common import _string_bundle  # noqa: E402
from belloc.engines.unity_localization.extract import need_last_resort  # noqa: E402

RULES = {"dialogue": "/dialog_lines$",
         "entities": r"/(?:character_full_name|fullDescription)$"}


class FakeLoc:
    def __init__(self, sec, raw=None, last_resort=None, source_lang="en"):
        self.sec = sec
        self.raw = raw or {}
        self.last_resort = last_resort
        self.source_lang = source_lang

    def section(self, name):
        return self.sec


class SourceRowsTest(unittest.TestCase):
    def test_table_order_and_missing(self):
        table = {"c/dialog_lines": "в", "a/dialog_lines": "а", "b/dialog_lines": "б"}
        eng = {"a/dialog_lines": "A", "c/dialog_lines": "C", "extra/field": "X"}
        rows, missing = monolithic.source_rows(table, eng)
        self.assertEqual(list(rows.items()), [("c/dialog_lines", "C"), ("a/dialog_lines", "A")])
        self.assertEqual(missing, ["b/dialog_lines"])

    def test_no_table_text_as_original(self):
        rows, _ = monolithic.source_rows({"k": "табліца"}, {})
        self.assertEqual(rows, {})


class ExtraKeysTest(unittest.TestCase):
    """Дзве назвы ў базе гульні, адна ў табліцы мовы. Бандл і запіс на дыск імітуем."""
    FIRST = "item/alternativeNames_0"
    SECOND = "item/alternativeNames_1"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / "aa").mkdir()
        (root / "aa" / "test.bundle").touch()
        sec = {"bundles": "aa", "data_dir": "data", "preview_locale": "ru",
               "monolithic_table": "T", "table_bundle": "*.bundle",
               "extra_keys": [self.SECOND, "missing"]}
        self.loc = config.Loc("test", str(root), str(root / "local"), "Тэст", unity_localization.NAME,
                              raw={"unity": sec}, local_raw={"game_dir": str(root)}, last_resort="ru")
        self.data = {"m_keys": [self.FIRST], "m_values": ["А"]}
        self.obj = Mock()
        self.obj.type.name = "MonoBehaviour"
        self.obj.read_typetree.return_value = {"m_Name": "T", "m_data": self.data}
        db = Mock()
        db.type.name = "MonoBehaviour"
        db.read_typetree.return_value = {"references": {"RefIds": [{"rid": 1, "data": {
            "m_shortName": "item", "m_alternativeNames": ["A", "B", "C"]}}]}}
        self.enterContext(patch("UnityPy.load", return_value=Mock(objects=[self.obj, db])))
        self.save = self.enterContext(patch("belloc.engines.unity.bundles.save"))

    def install(self, strings):
        p = payload_mod.build_payload(self.loc, unity_localization)
        p["strings"] = {"system": strings}
        return unity_localization.apply(self.loc.game_dir, p, out=self.loc.build, log=lambda _: None)

    def test_extract_sync_and_patch(self):
        unity_localization.extract(self.loc)
        for lang, expected in [("en", {self.FIRST: "A", self.SECOND: "B"}), ("ru", {self.FIRST: "А"})]:
            path = Path(self.loc.source, lang + ".json")
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), {"system": expected})
        tables.sync(self.loc)
        path = tables.table_path(self.loc, "system")
        rows = tables.read_csv(path)
        self.assertEqual(rows[1], {"key": self.SECOND, "src_hash": tables.src_hash("B"), "bel": "", "note": ""})
        rows[1]["bel"] = "Другая"
        tables.write_csv(path, rows, tables.REPO_COLS)
        tables.sync(self.loc)
        p = payload_mod.build_payload(self.loc, unity_localization)
        self.assertEqual(p["strings"], {"system": {self.SECOND: "Другая"}})
        p["strings"]["system"].update({"missing": "Няма", "item/alternativeNames_2": "Трэцяя"})
        result = unity_localization.apply(self.loc.game_dir, p, out=self.loc.build, log=lambda _: None)
        self.assertEqual(result, {"strings": 1, "missing": 2, "placeholders": 0})
        self.assertEqual(self.data, {"m_keys": [self.FIRST, self.SECOND], "m_values": ["А", "Другая"]})
        self.obj.save_typetree.assert_called_once()
        self.save.assert_called_once()

    def test_existing_key_and_placeholder(self):
        self.loc.raw["from_original"] = ".+"
        self.install({self.FIRST: "Першая"})
        self.assertEqual(self.data["m_keys"], [self.FIRST])
        self.install({self.SECOND: "[]"})
        self.assertEqual(self.data["m_values"], ["Першая", "B"])
        self.install({self.SECOND: "Другая"})
        self.assertEqual(self.data, {"m_keys": [self.FIRST, self.SECOND], "m_values": ["Першая", "Другая"]})

    def test_misaligned_table(self):
        self.data["m_values"].clear()
        with self.assertRaisesRegex(SystemExit, "m_keys"):
            self.install({self.SECOND: "Другая"})
        self.save.assert_not_called()


class LastResortTest(unittest.TestCase):
    def test_needed_when_rows_lack_original(self):
        with self.assertRaises(SystemExit):
            need_last_resort(FakeLoc({}), "ru", 3)
        with self.assertRaises(SystemExit):
            need_last_resort(FakeLoc({}, last_resort="de"), "ru", 3)

    def test_fine_with_table_language_or_full_original(self):
        need_last_resort(FakeLoc({}, last_resort="ru"), "ru", 3)
        need_last_resort(FakeLoc({}), "ru", 0)


class SplitTest(unittest.TestCase):
    def test_rules_and_rest(self):
        rows = {"card1/dialog_lines": "a", "item/fullName_": "b",
                "item/character_full_name": "c", "menu/button_back": "d"}
        out = monolithic.split(rows, RULES, "system")
        self.assertEqual(list(out), ["dialogue", "entities", "system"])
        self.assertEqual(list(out["dialogue"]), ["card1/dialog_lines"])
        self.assertEqual(list(out["entities"]), ["item/character_full_name"])
        self.assertEqual(list(out["system"]), ["item/fullName_", "menu/button_back"])

    def test_first_rule_wins(self):
        rows = {"x/dialog_lines_fullDescription": "a"}
        out = monolithic.split(rows, {"dialogue": "dialog_lines", "entities": "fullDescription"},
                               "system")
        self.assertEqual(out, {"dialogue": rows})

    def test_no_rules(self):
        rows = {"a": "1", "b": "2"}
        self.assertEqual(monolithic.split(rows, {}, "system"), {"system": rows})

    def test_bad_regex_refused(self):
        with self.assertRaises(SystemExit):
            monolithic.split({}, {"dialogue": "(a+)+"}, "system")


def entry(name: bytes, crc: int, size: int, *, tag: bool = False) -> bytes:
    """Запіс бандла ў бінарным каталогу, як яго піша Addressables 2.x."""
    body = (struct.pack("<I", 32) + b"0" * 32          # m_Hash (32 hex)
            + struct.pack("<II", 1, 2)                  # два зрухі
            + struct.pack("<I", crc) + struct.pack("<I", size))
    head = b"\x11" * 16 if tag else b""
    return name + head + body


def catalog(*entries: bytes) -> bytes:
    return b"\x01\x02\x03\x04" + b"".join(entries) + b"\xff" * 8


class CatalogBinTest(unittest.TestCase):
    NAME = b"aaaa_assets_all_0000.bundle"
    OTHER = b"bbbb_assets_all_1111.bundle"

    def data(self, crc=0xDEADBEEF, tag=False):
        return catalog(entry(self.NAME, crc, 1000, tag=tag),
                       entry(self.OTHER, 0x0BADF00D, 2000))

    def test_zero_only_asked(self):
        for tag in (False, True):
            with self.subTest(tag=tag):
                src = self.data(tag=tag)
                out, n, absent = catalog_bin.zero_crc(src, {self.NAME.decode(): 1000})
                self.assertEqual(n, 1)
                self.assertEqual(absent, [])
                self.assertEqual(len(out), len(src))
                self.assertEqual(out.count(b"\0" * 4), src.count(b"\0" * 4) + 1)
                # другі бандл не чапаецца
                self.assertIn(struct.pack("<I", 0x0BADF00D), out)
                self.assertNotIn(struct.pack("<I", 0xDEADBEEF), out)

    def test_idempotent(self):
        src = self.data()
        once, n, _ = catalog_bin.zero_crc(src, {self.NAME.decode(): 1000})
        twice, m, _ = catalog_bin.zero_crc(once, {self.NAME.decode(): 1000})
        self.assertEqual((n, m), (1, 0))
        self.assertEqual(once, twice)

    def test_unknown_bundle(self):
        out, n, absent = catalog_bin.zero_crc(self.data(), {"cccc_assets_all_2222.bundle": 5})
        self.assertEqual((n, absent), (0, ["cccc_assets_all_2222.bundle"]))
        self.assertEqual(out, self.data())

    def test_name_without_record_refused(self):
        # імя ёсць, але памер не той — значыць фармат каталога не такі, як чакалі
        with self.assertRaises(ValueError):
            catalog_bin.zero_crc(self.data(), {self.NAME.decode(): 999})

    def test_ambiguous_refused(self):
        src = catalog(entry(self.NAME, 1, 1000), entry(self.NAME, 2, 1000))
        with self.assertRaises(ValueError):
            catalog_bin.zero_crc(src, {self.NAME.decode(): 1000})

    def test_hash_is_md5_hex(self):
        self.assertEqual(catalog_bin.hash_hex(b""), hashlib.md5(b"").hexdigest().encode())
        self.assertEqual(len(catalog_bin.hash_hex(b"x")), 32)
        self.assertTrue(catalog_bin.hash_hex(b"x").isalnum())


class EnglishTest(unittest.TestCase):
    def texts(self, tree):
        return english.texts(tree)

    def test_card_fields(self):
        tree = {"references": {"RefIds": [
            {"rid": 1, "data": {"m_cardId": "card1",
                                "m_cardData": {"m_keys": ["dialog_lines", "character_short_name"],
                                               "m_values": [{"rid": 2}, {"rid": 3}]}}},
            {"rid": 2, "data": {"m_value": "Line"}},
            {"rid": 3, "data": {"m_value": "Name"}},
        ]}}
        self.assertEqual(self.texts(tree),
                         {"card1/dialog_lines": "Line", "card1/character_short_name": "Name"})

    def test_card_modifier_explanation(self):
        tree = {"references": {"RefIds": [
            {"rid": 1, "data": {"m_cardId": "card1",
                                "m_cardData": {"m_keys": ["modifier"], "m_values": [{"rid": 2}]}}},
            {"rid": 2, "data": {"m_childProperties": [{"rid": 3}]}},
            {"rid": 3, "data": {"m_name": "some", "m_childProperties": [{"rid": 4}]}},
            {"rid": 4, "data": {"m_name": "Explanation", "m_value": "Because"}},
        ]}}
        self.assertEqual(self.texts(tree), {"card1.modifier[0]/explanation": "Because"})

    def test_entity_fields(self):
        tree = {"references": {"RefIds": [{"rid": 1, "data": {
            "m_shortName": "item", "m_fullName": "Thing", "m_description": "Long",
            "m_shortDescription": "Short", "m_alternativeNames": ["Alt"],
            "m_gearModifiersCollection": {"SkillModifiers": [{"Description": "Mod"}]},
        }}]}}
        got = self.texts(tree)
        self.assertEqual(got["item/character_full_name"], "Thing")
        self.assertEqual(got["item/fullDescription"], "Long")
        self.assertEqual(got["item/description"], "Short")
        self.assertEqual(got["item/alternativeNames_0"], "Alt")
        self.assertEqual(got["item.gearModifiers.skillModifiers[0]/description"], "Mod")

    def test_entity_listener_and_tasks(self):
        tree = {"references": {"RefIds": [{"rid": 1, "data": {
            "m_shortName": "eff",
            "m_counterListener": {"Description": "More"},
            "m_subTasks": {"m_values": [{"ID": 7, "Name": "Task",
                                         "Updates": {"m_values": [{"ID": 8, "Entry": "Entry"}]}}]},
        }}]}}
        got = self.texts(tree)
        self.assertEqual(got["eff.counter_listener/description"], "More")
        self.assertEqual(got["eff.subTasks{7}/name"], "Task")
        self.assertEqual(got["eff.subTasks{7}.updates{8}/entry"], "Entry")

    def test_entity_source_property_path(self):
        tree = {"references": {"RefIds": [{"rid": 1, "data": {
            "m_shortName": "eff",
            "m_nodes": [{"Description": "Deep", "SourcePropertyPath": "a.b"}],
        }}]}}
        self.assertEqual(self.texts(tree)["eff.a.b/description"], "Deep")

    def test_localization_table(self):
        tree = {"references": {"RefIds": [{"rid": 1, "data": {
            "m_entityType": "localization_table", "m_shortName": "menu",
            "m_entries": {"m_keys": ["button_back", "button_ok"],
                          "m_values": ['{"description": "", "text": "Back"}', "OK"]},
        }}]}}
        got = self.texts(tree)
        self.assertEqual(got["menu/button_back"], "Back")
        self.assertEqual(got["menu/button_ok"], "OK")

    def test_empty_and_non_string_skipped(self):
        tree = {"references": {"RefIds": [
            {"rid": 1, "data": {"m_cardId": "c", "m_cardData": {
                "m_keys": ["a", "b"], "m_values": [{"rid": 2}, {"rid": 3}]}}},
            {"rid": 2, "data": {"m_value": "   "}},
            {"rid": 3, "data": {"m_value": 42}},
        ]}}
        self.assertEqual(self.texts(tree), {})

    def test_first_value_wins(self):
        dup = {"m_shortName": "item", "m_fullName": "First"}
        tree = {"references": {"RefIds": [{"rid": 1, "data": dup},
                                          {"rid": 2, "data": {**dup, "m_fullName": "Second"}}]}}
        self.assertEqual(self.texts(tree)["item/character_full_name"], "First")


class FromOriginalTest(unittest.TestCase):
    """`[]` у перакладзе ← кавалак арыгінала (tables.expand, from_original)."""

    PAT = "(?s)\\[[^]]*\\]|.+"

    def test_source_prefers_english(self):
        self.assertEqual(monolithic.original({"k": "english"}, "k", "табліца"), "english")

    def test_source_falls_back_to_table(self):
        # англійскай у гульні няма — арыгінал для гульца гэта тэкст табліцы
        self.assertEqual(monolithic.original({}, "k", "табліца"), "табліца")

    def test_expand_whole_line(self):
        from belloc import tables
        pat = tables.from_original(self.PAT)
        self.assertEqual(tables.expand("[]", "Original line", pat), "Original line")
        self.assertEqual(tables.expand("Наш радок", "Original line", pat), "Наш радок")


class PayloadTest(unittest.TestCase):
    BASE = {"bundles": "aa/Win", "preview_locale": "ru"}

    def test_extra_keys(self):
        sec = {**self.BASE, "monolithic_table": "T", "table_bundle": "*.bundle",
               "crc_catalog_bin": "aa/catalog.bin", "hash_file": "aa/catalog.hash"}
        p = payload(FakeLoc({**sec, "extra_keys": ["x", "x", "y"]}))
        self.assertEqual(p["schema"], 9)
        self.assertLessEqual(p["schema"], payload_mod.SCHEMA)
        self.assertEqual(p["extra_keys"], ["x", "y"])
        self.assertEqual(payload(FakeLoc({**sec, "extra_keys": []}))["schema"], 3)
        for keys in ("x", [""], [1], None):
            with self.subTest(keys=keys), self.assertRaises(SystemExit):
                payload(FakeLoc({**sec, "extra_keys": keys}))
        with self.assertRaises(SystemExit):
            payload(FakeLoc({**self.BASE, "extra_keys": ["x"]}))

    def test_schema_three(self):
        p = payload(FakeLoc({**self.BASE, "monolithic_table": "T", "table_bundle": "*.bundle"}))
        self.assertEqual(p["schema"], 3)
        self.assertEqual(p["monolithic_table"], "T")
        self.assertLessEqual(p["schema"], payload_mod.SCHEMA)

    def test_catalog_bin_needs_hash_file(self):
        sec = {**self.BASE, "crc_catalog_bin": "aa/catalog.bin"}
        with self.assertRaises(SystemExit):
            payload(FakeLoc(sec))
        sec["hash_file"] = "aa/catalog.hash"
        self.assertEqual(payload(FakeLoc(sec))["schema"], 5)
        self.assertLessEqual(5, payload_mod.SCHEMA)
        mono = {**sec, "monolithic_table": "T", "table_bundle": "*.bundle"}
        self.assertEqual(payload(FakeLoc(mono))["schema"], 3)

    def test_monolithic_needs_bundle(self):
        with self.assertRaises(SystemExit):
            payload(FakeLoc({**self.BASE, "monolithic_table": "T"}))

    def test_plain_stays_low(self):
        self.assertNotIn("schema", payload(FakeLoc(self.BASE)))
        self.assertEqual(payload(FakeLoc({**self.BASE, "crc_catalog": "aa/catalog.json"}))["schema"], 2)

    def test_from_original_supported(self):
        self.assertTrue(getattr(unity_localization, "FROM_ORIGINAL", False))

    def test_from_original_only_monolithic(self):
        raw = {"from_original": ".+"}
        with self.assertRaises(SystemExit):
            payload(FakeLoc(self.BASE, raw=raw))
        p = payload(FakeLoc({**self.BASE, "monolithic_table": "T", "table_bundle": "*.bundle"},
                            raw=raw))
        self.assertEqual(p["schema"], 3)


class TargetsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.game = self.tmp.name
        os.makedirs(os.path.join(self.game, "aa", "Win"))
        for name in ("x_assets_all_1.bundle", "font.bundle"):
            with open(os.path.join(self.game, "aa", "Win", name), "wb") as f:
                f.write(b"\0")
        with open(os.path.join(self.game, "aa", "catalog.bin"), "wb") as f:
            f.write(b"\0")
        with open(os.path.join(self.game, "aa", "catalog.hash"), "wb") as f:
            f.write(b"0" * 32)

    def tearDown(self):
        self.tmp.cleanup()

    def payload(self, **extra):
        return {"bundles_dir": "aa/Win", "locale": "ru", "font_bundles": ["font.bundle"],
                "data_dir": None, "crc_catalog": None,
                "table_bundle": "x_assets_all_*.bundle", **extra}

    def test_monolithic_targets(self):
        paths = [os.path.normpath(t.path) for t in _targets(self.game, self.payload(
            monolithic_table="T", crc_catalog_bin="aa/catalog.bin", hash_file="aa/catalog.hash"))]
        win = os.path.join(self.game, "aa", "Win")
        for path in (os.path.join(win, "x_assets_all_1.bundle"),
                     os.path.join(win, "font.bundle"),
                     os.path.join(self.game, "aa", "catalog.bin"),
                     os.path.join(self.game, "aa", "catalog.hash")):
            self.assertIn(path, paths)

    def test_string_bundle_names(self):
        root = Path(self.game, "aa", "Win")
        base = "localization-string-tables-example(ru)_assets_all"
        plain, hashed = root / (base + ".bundle"), root / (base + "_" + "ab" * 16 + ".bundle")
        (root / (base + "_copy.bundle")).touch()
        (root / (base + "_copy_assets_all.bundle")).touch()
        (root / (base + "_" + "a" * 31 + ".bundle")).touch()
        with self.assertRaises(SystemExit):
            _string_bundle(str(root), "ru")
        hashed.touch()
        self.assertEqual(_string_bundle(str(root), "ru"), str(hashed))
        plain.touch()
        with self.assertRaises(SystemExit):
            _string_bundle(str(root), "ru")
        hashed.unlink()
        self.assertEqual(_string_bundle(str(root), "ru"), str(plain))

    def test_string_table_catalog(self):
        root = Path(self.game, "aa")
        bundle = root / "Win" / ("localization-string-tables-example(ru)_assets_all_" + "a" * 32 + ".bundle")
        bundle.write_bytes(b"abc")
        binary, digest = root / "catalog.bin", root / "catalog.hash"
        orig = catalog(entry(bundle.name.encode(), 11, 3, tag=True), entry(b"font.bundle", 22, 1))
        p = self.payload(strings={}, font_bundles=[],
                         crc_catalog_bin="aa/catalog.bin", hash_file="aa/catalog.hash")

        def write(base, dst, want):
            self.assertEqual(Path(base).read_bytes(), b"abc")
            Path(dst).write_bytes(b"changed")
            return 1

        mod = "belloc.engines.unity_localization.apply."
        with patch(mod + "_shared", return_value={}), patch(mod + "_patch_strings", write):
            # Калі памер не супадае з запісам у каталогу, бандл павінен застацца некранутым.
            binary.write_bytes(catalog(entry(bundle.name.encode(), 11, 42)))
            with self.assertRaises(ValueError):
                unity_localization.apply(self.game, p, log=lambda _: None)
            self.assertEqual(bundle.read_bytes(), b"abc")
            self.assertFalse(list(root.rglob("*.orig")))
            binary.write_bytes(orig)
            # Правяраем --out і дзве ўсталёўкі запар. Другі раз памер для пошуку
            # ў каталогу трэба ўзяць з .orig, бо запісаны бандл ужо даўжэйшы.
            for out in (str(root / "out"), None, None):
                result = unity_localization.apply(self.game, p, out, log=lambda _: None)
                self.assertEqual(result["crc"], 1)
                dest = Path(out) if out else root
                expected = catalog(entry(bundle.name.encode(), 0, 3, tag=True), entry(b"font.bundle", 22, 1))
                self.assertEqual((dest / binary.name).read_bytes(), expected)
                self.assertEqual((dest / digest.name).read_bytes(), catalog_bin.hash_hex(expected))
                self.assertEqual(unity_localization.installed(self.game, p), not out)
                if out:
                    self.assertEqual(binary.read_bytes(), orig)
                    self.assertEqual(bundle.read_bytes(), b"abc")
            # Steam можа аднавіць толькі каталог або яго хэш, пакінуўшы наш бандл.
            for path, original in ((binary, orig), (digest, b"0" * 32)):
                with self.subTest(restored=path.name):
                    path.write_bytes(original)
                    self.assertEqual(bundle.read_bytes(), b"changed")
                    self.assertFalse(unity_localization.installed(self.game, p))
                    unity_localization.apply(self.game, p, log=lambda _: None)
                    self.assertTrue(unity_localization.installed(self.game, p))
                    self.assertEqual(binary.read_bytes(), expected)
                    self.assertEqual(digest.read_bytes(), catalog_bin.hash_hex(expected))
        unity_localization.restore(self.game, p, log=lambda _: None)
        self.assertEqual(binary.read_bytes(), orig)
        self.assertEqual(digest.read_bytes(), b"0" * 32)
        self.assertEqual(bundle.read_bytes(), b"abc")

    def test_outside_refused(self):
        with self.assertRaises(SystemExit):
            _targets(self.game, self.payload(monolithic_table="T",
                                             crc_catalog_bin="../catalog.bin",
                                             hash_file="aa/catalog.hash"))


if __name__ == "__main__":
    unittest.main()
