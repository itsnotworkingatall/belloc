# SPDX-License-Identifier: GPL-3.0-or-later
"""Штучныя файлы Unity, чатыры малыя файлы замест гульні. Без сеткі і .NET."""

import hashlib
import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
from belloc import engines, tables, twag_tools
from belloc.engines.twag import assets, fonts, strings

engine = engines.get("unity-twag")


def sample(value="Test"):
    text = assets.pack(b"label") + assets.pack(value.encode()) + bytes(4)
    header = bytearray(96)
    struct.pack_into(">4I", header, 0, 64, 104 + len(text), 9, 96)
    header[20:28] = b"4.7.2f1\0"
    struct.pack_into("<4I", header, 28, 5, 0, 0, 2)
    struct.pack_into("<iIIihh", header, 44, 4, 0, 6, 28, 28, 0)
    struct.pack_into("<iIIihh", header, 64, 5, 8, len(text), 49, 49, 0)
    return bytes(header) + b"pixels\0\0" + text


class Format(unittest.TestCase):
    def test_repack(self):
        src = assets.Unity(sample())
        self.assertEqual(src.rewrite({}).a, src.a)
        out = src.rewrite({"label": "Ёё Іі Ўў\nНовая картка"})
        self.assertEqual(out.text, {"label": "Ёё Іі Ўў\nНовая картка"})
        self.assertEqual(fonts.raw(out, 4), b"pixels")

    def test_change_atlas(self):
        out = assets.Unity(sample()).rewrite({}, {4: b"longer fake pixels"})
        self.assertEqual(out.text["label"], "Test")
        self.assertEqual(fonts.raw(out, 4), b"longer fake pixels")

    def test_bad_version_size_and_offset(self):
        for offset in (7, 11, 20, 48, 68):
            data = bytearray(sample())
            data[offset] ^= 1
            with self.assertRaises(ValueError):
                assets.Unity(bytes(data))

    def test_duplicate_ui_key(self):
        rows = list(assets.ui_entries("x = a\nx = b"))
        self.assertEqual([r[0] for r in rows], [("x", 1), ("x", 2)])

    def test_tags_and_subtitles(self):
        for text in ["прыклад", "[B] {0}", "[A] {1}", "[A] {0} -->", "[A] {0}\n\nтэкст"]:
            with self.assertRaises(ValueError):
                strings.validate("key", "[A] {0}", text, "srt")
        strings.validate("key", "[A] {0}", "{0} [A]", "srt")

    def test_bad_keys_and_controls(self):
        for raw in ("", "\0", "а\nx = b", "a=b", None, 1):
            with self.assertRaises(ValueError):
                strings.validate("key", "a", raw, "line")

    def test_stale_hash(self):
        with (
            patch.object(strings, "collect", return_value=({("ui", "a"): ("x", "", ())}, {})),
            self.assertRaisesRegex(ValueError, "арыгінала"),
        ):
            strings.changes(
                {}, {"strings": {"ui": {"a": "тэкст"}}, "src_hash": {"ui": {"a": tables.src_hash("y")}}}
            )

    def test_pl_fallback(self):
        group = {
            assets.UI: type(
                "Fake", (), {"text": {"English": "a = n/a\nb = hi", "Polish": "a = PL\nb = B"}}
            )(),
            assets.DECK: type("Fake", (), {"text": {}})(),
            assets.RES: type("Fake", (), {"text": {}})(),
        }
        index, _ = strings.collect(group)
        self.assertEqual(index["ui", "U0001"][:2], ("", "PL"))
        self.assertEqual(index["ui", "U0002"][:2], ("hi", "B"))
        self.assertEqual(sum(t == "places" for t, uid in index), 51)

    def test_no_tool_execution_on_another_assembly(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "dummy")
            path.write_bytes(b"not a dll")
            with patch.object(twag_tools, "_run") as run, self.assertRaises(ValueError):
                twag_tools.labels(path, Path(tmp, "result"))
            run.assert_not_called()


class Interrupted(BaseException):
    pass


class Files(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.data = {k: f"source-{i}".encode() for i, k in enumerate(engine.ORIGINAL)}
        hashes = {k: hashlib.sha256(v).hexdigest() for k, v in self.data.items()}
        self.enterContext(patch.object(engine, "ORIGINAL", hashes))
        self.files = engine._targets(self.root)
        for t, data in zip(self.files, self.data.values()):
            path = Path(t.path)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        self.enterContext(patch.object(engine, "_stage", self.stage))

    def stage(self, sources, payload, tmp):
        result = []
        for i, path in enumerate(sources.values()):
            f = tmp / str(i)
            f.write_bytes(path.read_bytes() + b"-new")
            result.append(str(f))
        return result, 4

    def apply(self, out=None):
        return engine.apply(self.root, {}, out, lambda *_: None)

    def restore(self):
        engine.restore(self.root, {}, lambda *_: None)

    def contents(self):
        return {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}

    def test_cycle(self):
        original = self.contents()
        for _ in range(2):
            self.apply()
            self.assertTrue(engine.installed(self.root, {}))
        self.restore()
        self.restore()
        self.assertEqual(self.contents(), original)

    def test_preview(self):
        original = self.contents()
        with tempfile.TemporaryDirectory() as tmp:
            self.apply(tmp)
            self.assertEqual(self.contents(), original)
            for t in engine._targets(tmp):
                self.assertTrue(Path(t.path).read_bytes().endswith(b"-new"))
        with self.assertRaises(SystemExit):
            self.apply(self.root)

    def test_steam_restored_one(self):
        self.apply()
        t = self.files[1]
        Path(t.path).write_bytes(Path(t.orig).read_bytes())
        self.assertFalse(engine.installed(self.root, {}))
        self.apply()
        self.assertTrue(engine.installed(self.root, {}))

    def test_standalone_stops_before_write(self):
        known = b"previous standalone translation"
        for name in (assets.UI, assets.DECK):
            with self.subTest(name=name), patch.dict(
                engine.STANDALONE, {name: hashlib.sha256(known).hexdigest()}
            ):
                target = self.root / engine.DATA / name
                target.write_bytes(known)
                before = self.contents()
                for action in (self.apply, self.restore):
                    with self.assertRaisesRegex(SystemExit, "unins000"):
                        action()
                    self.assertEqual(before, self.contents())
                target.write_bytes(self.data[name])

    def test_unknown_build(self):
        Path(self.files[-1].path).write_bytes(b"unknown")
        original = self.contents()
        for action in (self.apply, self.restore):
            with self.assertRaisesRegex(SystemExit, "Steam") as error:
                action()
            self.assertNotIn("unins000", str(error.exception))
            self.assertEqual(self.contents(), original)

    def test_foreign_backup(self):
        Path(self.files[0].orig).write_bytes(b"other")
        original = self.contents()
        with self.assertRaises(SystemExit):
            self.apply()
        self.restore()
        self.assertEqual(self.contents(), original)

    def test_damaged_backup(self):
        self.apply()
        Path(self.files[-1].orig).write_bytes(b"corrupt")
        original = self.contents()
        self.assertFalse(engine.installed(self.root, {}))
        for action in (self.restore, self.apply):
            with self.assertRaises(SystemExit):
                action()
            self.assertEqual(self.contents(), original)

    def test_deleted_or_blank_target(self):
        original = self.contents()
        self.apply()
        Path(self.files[0].path).unlink()
        Path(self.files[1].path).write_bytes(bytes(10))
        self.restore()
        self.assertEqual(self.contents(), original)

    def test_rollback_install_and_remove(self):
        real = engine.writes._put
        for action in (self.apply, self.restore):
            original = self.contents()
            with (
                patch.object(engine.writes, "_put", side_effect=self.fail_after_first(real, OSError)),
                self.assertRaises(SystemExit),
            ):
                action()
            self.assertEqual(self.contents(), original)
            action()

    def fail_after_first(self, real, error):
        def put(src, dst):
            if dst == self.files[1].path and not getattr(put, "failed", False):
                put.failed = True
                raise error("test")
            real(src, dst)

        return put

    def test_interrupted_install_and_remove(self):
        original = self.contents()
        real = engine.writes._put
        for action in (self.apply, self.restore):
            with (
                patch.object(engine.writes, "_put", side_effect=self.fail_after_first(real, Interrupted)),
                self.assertRaises(Interrupted),
            ):
                action()
            self.assertTrue(engine.writes.unfinished(self.files))
            self.assertFalse(engine.installed(self.root, {}))
            action()
        self.assertEqual(self.contents(), original)

    def test_bad_marker(self):
        self.apply()
        Path(self.files[0].mark).write_bytes(b"bad")
        original = self.contents()
        with self.assertRaises(SystemExit):
            self.restore()
        self.assertEqual(original, self.contents())

    def test_foreign_journal(self):
        journal = Path(engine.writes.journal_path(self.files))
        journal.write_text(json.dumps({"outside": None}), encoding="utf-8")
        original = self.contents()
        with self.assertRaises(SystemExit):
            self.restore()
        self.assertEqual(self.contents(), original)

    def test_change_while_preparing(self):
        def stage(*args):
            result = self.stage(*args)
            Path(self.files[0].path).write_bytes(b"updated")
            return result

        with patch.object(engine, "_stage", stage), self.assertRaises(SystemExit):
            self.apply()
        self.assertEqual(Path(self.files[0].path).read_bytes(), b"updated")
        self.assertFalse(Path(self.files[1].orig).exists())

    def test_link_instead_of_temp(self):
        import os

        t = self.files[0]
        try:
            os.link(t.path, t.tmp)
        except OSError as exc:
            self.skipTest(str(exc))
        with self.assertRaises(SystemExit):
            self.apply()
