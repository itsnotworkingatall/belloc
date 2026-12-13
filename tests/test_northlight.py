# SPDX-License-Identifier: GPL-3.0-or-later
"""Праверкі на штучных даных, без тэкстаў і файлаў гульні."""
import json
import os
import struct
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from belloc import catalog, tables
from belloc.engines.northlight import adapter as engine, rmd


def fixture(folder, lang, entries):
    data = rmd.build_st(entries)
    guid = b"TESTGUID"
    blob = b"blBR\x02\0\0\0" + guid + data
    table = bytearray(144)
    table[8:16] = guid
    struct.pack_into("<Q", table, 16, len(blob))
    struct.pack_into("<6I", table, 32, 0, 16, 0, 0, 0, len(data))
    table[64:68] = b"DMKP"
    struct.pack_into("<Q", table, 100, len(data))
    struct.pack_into("<I", table, 108, rmd.zlib.crc32(data))
    table[128:144] = bytes(3) + (16).to_bytes(5, "little") + struct.pack("<II", len(data), 0)
    compressed = rmd.lz4_compress(bytes(table))
    h = [0] * 30
    h[0], h[1], h[3], h[5], h[8], h[9] = int.from_bytes(b"COTR", "little"), 3, 16, 1, 32, 1
    h[14], h[20], h[21], h[24], h[25] = 64, 128, 16, len(table), len(compressed)
    header = bytearray(4096)
    struct.pack_into("<30I", header, 0, *h)
    header[88:96] = bytes(3) + (4096).to_bytes(5, "little")
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"base-{lang}.rmdtoc").write_bytes(header + compressed)
    (folder / f"base-{lang}-000.rmdblob").write_bytes(blob)


class NorthlightTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.pc = self.root / "data_pack2/pc"
        self.en = [("TEST_A", "Synthetic sample {0}\r\n"), ("EULA_TEXT", "Synthetic agreement")]
        self.ru = [("TEST_A", "Штучны зыходнік {0}\r\n"), ("EULA_TEXT", "Штучнае пагадненне")]
        fixture(self.pc, "en", self.en)
        fixture(self.pc, "ru", self.ru)
        self.p = {"northlight": {}, "strings": {"strings": {"TEST_A": "І Ў і ў {0}\r\n"}},
                  "src_hash": {"strings": {"TEST_A": tables.src_hash(self.en[0][1])}}}
        self.initial = {f.name: f.read_bytes() for f in self.pc.iterdir()}

    def tearDown(self):
        self.temp.cleanup()

    def test_extract_writes_lf_and_preserves_subtitle_breaks(self):
        dest = self.root / "extract"
        loc = SimpleNamespace(game_dir=str(self.root), source=str(dest),
                              section=lambda name: self.p[name], steam_buildid=lambda: "42")
        engine.extract(loc)
        for name in ("en", "ru", "meta"):
            with self.subTest(name=name):
                raw = (dest / f"{name}.json").read_bytes()
                self.assertIn(b"\n", raw)
                self.assertNotIn(b"\r", raw)
        self.assertEqual(json.loads((dest / "ru.json").read_bytes())["strings"]["TEST_A"], self.ru[0][1])
        self.assertEqual(json.loads((dest / "meta.json").read_bytes())["steam_buildid"], "42")

    def test_out_preserves_source(self):
        dest = self.root / "out"
        engine.apply(str(self.root), self.p, str(dest), lambda *_: None)
        self.assertEqual({f.name: f.read_bytes() for f in self.pc.iterdir()}, self.initial)
        got = dict(engine._read(str(dest), self.p, "ru"))
        self.assertEqual(got["TEST_A"], self.p["strings"]["strings"]["TEST_A"])
        self.assertEqual(got["EULA_TEXT"], self.en[1][1])

    def test_install_repeat_restore(self):
        engine.apply(str(self.root), self.p, log=lambda *_: None)
        probe = catalog.probe_of(self.p)           # лаўнчар пытае стан і выдаляе па запісе каталога
        self.assertNotIn("src_hash", probe)
        self.assertTrue(engine.installed(str(self.root), probe))
        first = {f: Path(f).read_bytes() for f in engine._files(str(self.root), self.p, "ru")}
        engine.apply(str(self.root), self.p, log=lambda *_: None)
        self.assertEqual(first, {f: Path(f).read_bytes() for f in first})
        engine.restore(str(self.root), probe, log=lambda *_: None)
        self.assertFalse(engine.installed(str(self.root), probe))
        self.assertEqual({f.name: f.read_bytes() for f in self.pc.iterdir()}, self.initial)

    def test_out_cannot_overwrite_game(self):
        with self.assertRaises(SystemExit):
            engine.apply(str(self.root), self.p, str(self.root))
        self.assertEqual({f.name: f.read_bytes() for f in self.pc.iterdir()}, self.initial)

    def test_restore_is_repeatable(self):
        engine.apply(str(self.root), self.p, log=lambda *_: None)
        engine.restore(str(self.root), self.p, log=lambda *_: None)
        engine.restore(str(self.root), self.p, log=lambda *_: None)
        self.assertEqual({f.name: f.read_bytes() for f in self.pc.iterdir()}, self.initial)

    def test_restore_failure_rolls_back(self):
        engine.apply(str(self.root), self.p, log=lambda *_: None)
        before = {f.name: f.read_bytes() for f in self.pc.iterdir()}
        original = engine.shutil.copyfile
        failed = False
        def copy(src, dst, *args, **kwargs):
            nonlocal failed
            if not failed and str(src).endswith("base-ru-000.rmdblob.orig"):
                failed = True
                raise OSError("штучны збой адкату")
            return original(src, dst, *args, **kwargs)
        with patch.object(engine.shutil, "copyfile", side_effect=copy):
            with self.assertRaises(OSError):
                engine.restore(str(self.root), self.p, log=lambda *_: None)
        self.assertEqual({f.name: f.read_bytes() for f in self.pc.iterdir()}, before)

    def test_stale_source(self):
        self.p["src_hash"]["strings"]["TEST_A"] = "changed"
        dest = self.root / "out"
        result = engine.apply(str(self.root), self.p, str(dest), lambda *_: None)
        self.assertEqual(result["stale"], 1)
        self.assertEqual(dict(engine._read(str(dest), self.p, "ru"))["TEST_A"], self.ru[0][1])

    def test_keep_original_english_without_publishing_text(self):
        self.p["northlight"]["keep_source_keys"] = ["TEST_A"]
        dest = self.root / "out"
        engine.apply(str(self.root), self.p, str(dest), lambda *_: None)
        self.assertEqual(dict(engine._read(str(dest), self.p, "ru"))["TEST_A"], self.en[0][1])

    def test_identical_source_duplicates_allowed(self):
        fixture(self.pc, "en", self.en + [self.en[0]])
        engine.apply(str(self.root), self.p, str(self.root / "out"), lambda *_: None)

    def test_conflicting_source_duplicates_rejected(self):
        fixture(self.pc, "en", self.en + [("TEST_A", "Іншы штучны тэкст")])
        with self.assertRaises(SystemExit):
            engine.apply(str(self.root), self.p, str(self.root / "out"), lambda *_: None)

    def test_steam_replaced_files(self):
        engine.apply(str(self.root), self.p, log=lambda *_: None)
        fixture(self.pc, "ru", [("TEST_A", "Новы штучны арыгінал"), self.ru[1]])
        self.assertFalse(engine.installed(str(self.root), self.p))
        engine.restore(str(self.root), self.p, log=lambda *_: None)
        self.assertFalse(any(self.pc.glob("*.orig")))
        engine.apply(str(self.root), self.p, log=lambda *_: None)
        engine.restore(str(self.root), self.p, log=lambda *_: None)
        self.assertEqual(dict(engine._read(str(self.root), self.p, "ru"))["TEST_A"], "Новы штучны арыгінал")

    def test_partial_steam_replacement_rejected(self):
        engine.apply(str(self.root), self.p, log=lambda *_: None)
        blob = self.pc / "base-ru-000.rmdblob"
        blob.write_bytes(self.initial[blob.name])
        before = {f.name: f.read_bytes() for f in self.pc.iterdir()}
        dest = self.root / "out"
        with self.assertRaisesRegex(SystemExit, "праверце цэласнасць гульні ў Steam"):
            engine.apply(str(self.root), self.p)
        with self.assertRaisesRegex(SystemExit, "праверце цэласнасць гульні ў Steam"):
            engine.apply(str(self.root), self.p, str(dest))
        with self.assertRaisesRegex(SystemExit, "праверце цэласнасць гульні ў Steam"):
            engine.restore(str(self.root), self.p, log=lambda *_: None)
        self.assertEqual({f.name: f.read_bytes() for f in self.pc.iterdir()}, before)
        self.assertFalse(dest.exists())

    def test_write_failure_rolls_back(self):
        original = engine.shutil.copyfile
        failed = False
        def copy(src, dst, *args, **kwargs):
            nonlocal failed
            if not failed and str(dst).endswith("base-ru-000.rmdblob"):
                failed = True
                raise OSError("штучны збой запісу")
            return original(src, dst, *args, **kwargs)
        with patch.object(engine.shutil, "copyfile", side_effect=copy):
            with self.assertRaises(OSError):
                engine.apply(str(self.root), self.p, log=lambda *_: None)
        self.assertEqual({f.name: f.read_bytes() for f in self.pc.iterdir()}, self.initial)

    def test_path_escape_rejected(self):
        self.p["northlight"]["dir"] = "../../outside"
        with self.assertRaises(SystemExit):
            engine.apply(str(self.root), self.p)

    def test_mismatched_blob_rejected_before_writes(self):
        blob = self.pc / "base-ru-000.rmdblob"
        for index in (8, 16):
            with self.subTest(index=index):
                data = bytearray(self.initial[blob.name])
                data[index] ^= 1
                blob.write_bytes(data)
                before = {f.name: f.read_bytes() for f in self.pc.iterdir()}
                with self.assertRaisesRegex(SystemExit, "праверце цэласнасць гульні ў Steam"):
                    engine.apply(str(self.root), self.p)
                self.assertEqual({f.name: f.read_bytes() for f in self.pc.iterdir()}, before)

    def test_pack_rejects_toc_data_at_a_different_offset(self):
        toc = self.pc / "base-ru.rmdtoc"
        blob = self.pc / "base-ru-000.rmdblob"
        raw = bytearray(toc.read_bytes())
        raw[0x5B:0x60] = (0x1010).to_bytes(5, "little")
        raw[0x1000:0x1000] = bytes(16)
        toc.write_bytes(raw)
        out_toc, out_blob = self.root / "out.rmdtoc", self.root / "out.rmdblob"
        with self.assertRaisesRegex(ValueError, "0x1000"):
            rmd.pack(rmd.build_st(self.ru), str(toc), str(blob), str(out_toc), str(out_blob))
        self.assertFalse(out_toc.exists())
        self.assertFalse(out_blob.exists())

    def test_pack_rejects_nonzero_chunk_offset(self):
        toc = self.pc / "base-ru.rmdtoc"
        blob = self.pc / "base-ru-000.rmdblob"
        raw, header, table = rmd.read_toc(str(toc))
        struct.pack_into("<I", table, header[8], 16)
        compressed = rmd.lz4_compress(bytes(table))
        raw = bytearray(raw[:0x1000])
        struct.pack_into("<I", raw, 25 * 4, len(compressed))
        toc.write_bytes(raw + compressed)
        out_toc, out_blob = self.root / "out.rmdtoc", self.root / "out.rmdblob"
        with self.assertRaisesRegex(ValueError, "c_off"):
            rmd.pack(rmd.build_st(self.ru), str(toc), str(blob), str(out_toc), str(out_blob))
        self.assertFalse(out_toc.exists())
        self.assertFalse(out_blob.exists())


if __name__ == "__main__":
    unittest.main()
