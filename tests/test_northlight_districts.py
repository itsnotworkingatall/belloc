"""Сінтэтычны ui.ui ў шматфайлавым COTR з асобным blob для заставак."""
import copy
import hashlib
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch
import zlib

from belloc import catalog, payload, tables
from belloc.engines.northlight import adapter, districts, generic
from belloc.install import state

from test_northlight import fixture

ZONE = "zone_test"
TARGET = "base-generic-007.rmdblob"
SOURCE = "base-generic-006.rmdblob"
ORIGINAL = b'<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1">' + b" " * 256 + b"</svg>"
REPLACEMENT = b'<svg xmlns="http://www.w3.org/2000/svg"><path d="M0 0H1"/></svg>\n'


def graphics_fixture(pc, original=ORIGINAL):
    doctype = b"<!doctype html>"
    name = f"uiresources/game/symbols/district_names/{ZONE}/{ZONE}_ru.svg".encode()
    ui = (name + districts._TAG + bytes(4) + districts._RECORD
          + struct.pack("<QQ", len(doctype), len(original)) + doctype + original)
    magic = b"blBR\x02\x00\x00\x00"
    first_id, next_id = b"12345678", b"87654321"
    (pc / SOURCE).write_bytes(magic + first_id + ui)
    (pc / TARGET).write_bytes(magic + next_id + b"placeholder")

    pool = bytearray()

    def string(text):
        value = text.encode("utf-8")
        fields = len(pool), len(value)
        pool.extend(value)
        return fields

    blobs = struct.pack("<II8sQ", *string(f"../pc/{SOURCE}"), first_id, (pc / SOURCE).stat().st_size)
    blobs += struct.pack("<II8sQ", *string(f"../pc/{TARGET}"), next_id, (pc / TARGET).stat().st_size)
    folders = bytearray(28)
    for parent, name in enumerate(("data", "uiresources", "game", "ui")):
        folders += struct.pack("<7I", parent, 0, 0, 0, 0, *string(name))
    entry = struct.pack("<8I", 0, 16, 4, *string("ui.ui"), len(ui), 0, 0x30)
    meta = bytearray(0x30)
    meta[:4] = b"DMKP"
    struct.pack_into("<I", meta, 0x2c, zlib.crc32(ui))
    chunks = generic.Chunk(bytes(3), 16, len(ui), 0).encode()
    meta_at = len(blobs + folders + entry + pool)
    chunk_at = meta_at + len(meta)
    data = blobs + folders + entry + pool + meta + chunks
    header = [0] * 22
    header[:4] = [int.from_bytes(b"COTR", "little"), 3, 88, 32]
    header[5:12] = [2, len(blobs), 5, len(blobs + folders), 1, len(blobs + folders + entry), len(pool)]
    header[14], header[20], header[21] = meta_at, chunk_at, len(chunks)
    toc = bytearray(struct.pack("<22I", *header)) + bytes(4096 - 88)
    for i, part in enumerate((data[:64], data[64:])):
        toc += bytes(-len(toc) % 16)
        start = 88 + i * 16
        toc[start:start + 16] = generic.Chunk(bytes(3), len(toc), len(part), 0).encode()
        toc += part
    (pc / districts.TOC).write_bytes(toc)
    return hashlib.sha256(ui).hexdigest()


class DistrictsTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.pc = self.root / "data_pack2/pc"
        self.pc.mkdir(parents=True)
        fixture(self.pc, "en", [("TEST_A", "A synthetic sentence")])
        fixture(self.pc, "ru", [("TEST_A", "Штучны арыгінал")])
        sha = graphics_fixture(self.pc)
        self.relative = f"districts/{ZONE}_be.svg"
        self.svg = self.root / "assets" / self.relative
        self.svg.parent.mkdir(parents=True)
        self.svg.write_bytes(REPLACEMENT)
        self.text = {
            "schema": 1, "game_id": "control-resonant", "version": "0.9", "engine": "northlight",
            "northlight": {}, "strings": {"strings": {"TEST_A": "Штучны пераклад"}},
            "src_hash": {"strings": {"TEST_A": tables.src_hash("A synthetic sentence")}},
        }
        self.full = copy.deepcopy(self.text)
        self.full.update(schema=4, version="0.9.1", assets=[self.relative], assets_root=str(self.svg.parents[1]))
        self.full["northlight"]["districts"] = {"blob": TARGET, "ui_sha256": sha, "zones": [ZONE]}
        self.initial = self.snapshot()

    def snapshot(self):
        return {p.name: p.read_bytes() for p in self.pc.iterdir()}

    def install(self, p):
        output = adapter.apply(str(self.root), p, log=lambda *_: None)
        state.write(str(self.root), p, "launcher")
        return output

    def ui(self, pc=None):
        folder = pc or self.pc
        name = f"../pc/{TARGET}"
        archive = generic.GenericArchive(self.pc.parent, folder / districts.TOC, {name: folder / TARGET})
        return archive.read_ui()[0]

    def test_upgrade_reinstall_and_remove(self):
        self.install(self.text)
        self.assertIn(ORIGINAL, self.ui())
        probe = catalog.probe_of(payload.dump(self.full))
        self.assertEqual(state.status(str(self.root), adapter, probe)[0], "installed")
        self.assertTrue(catalog.newer("0.9.1", "0.9"))
        self.assertEqual(self.install(self.full), {"strings": 1, "stale": 0, "districts": 1})
        self.assertIn(REPLACEMENT, self.ui())
        self.assertEqual(self.snapshot()[SOURCE], self.initial[SOURCE])
        patched = self.snapshot()
        self.install(self.full)
        self.assertEqual(self.snapshot(), patched)
        adapter.restore(str(self.root), probe, log=lambda *_: None)
        self.assertEqual(self.snapshot(), self.initial)

    def test_out_only(self):
        out = self.root / "out"
        adapter.apply(str(self.root), self.full, str(out), log=lambda *_: None)
        self.assertEqual(self.snapshot(), self.initial)
        self.assertIn(REPLACEMENT, self.ui(out / "data_pack2/pc"))
        self.assertEqual(len(list((out / "data_pack2/pc").iterdir())), 4)

    def test_changed_ui_does_not_change_text_or_metadata(self):
        self.install(self.text)
        before = self.snapshot()
        mark = state.read(str(self.root))
        self.full["northlight"]["districts"]["ui_sha256"] = "0" * 64
        with self.assertRaisesRegex(SystemExit, "ui.ui змяніўся"):
            self.install(self.full)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(state.read(str(self.root)), mark)

    def test_invalid_svg_and_missing_asset_leave_files_intact(self):
        invalid = (
            b'<svg xmlns="http://www.w3.org/2000/svg"><image href="example.png"/></svg>',
            b'<svg xmlns="http://www.w3.org/2000/svg"><g filter="url(example.svg)"/></svg>',
            b'<svg xmlns="http://www.w3.org/2000/svg"><g></svg>',
            REPLACEMENT + bytes(2000),
            None,
        )
        for data in invalid:
            with self.subTest(data=data):
                if data is None:
                    self.svg.unlink()
                else:
                    self.svg.write_bytes(data)
                with self.assertRaises(SystemExit):
                    self.install(self.full)
                self.assertEqual(self.snapshot(), self.initial)

    def test_steam_replacing_graphics_pair_reports_wiped_and_reinstalls(self):
        self.install(self.full)
        for name in (districts.TOC, TARGET):
            (self.pc / name).write_bytes(self.initial[name])
        self.assertEqual(state.status(str(self.root), adapter, self.full)[0], "wiped")
        self.install(self.full)
        self.assertIn(REPLACEMENT, self.ui())

    def test_steam_replacing_one_file_refuses_apply_and_restore(self):
        self.install(self.full)
        (self.pc / TARGET).write_bytes(self.initial[TARGET])
        changed = self.snapshot()
        for operation in (adapter.apply, adapter.restore):
            with self.assertRaisesRegex(SystemExit, "праверце цэласнасць"):
                operation(str(self.root), self.full)
            self.assertEqual(self.snapshot(), changed)

    def test_lost_graphics_marks_do_not_hide_missing_graphics(self):
        self.install(self.full)
        for name in (districts.TOC, TARGET):
            (self.pc / name).write_bytes(self.initial[name])
            for suffix in (".orig", ".bel"):
                (self.pc / (name + suffix)).unlink()
        self.assertEqual(state.status(str(self.root), adapter, self.full)[0], "wiped")

    def test_write_failure_restores_both_pairs(self):
        self.install(self.text)
        before = self.snapshot()
        original_copy = adapter.shutil.copyfile
        failed = False

        def copy_file(src, dst, *args, **kwargs):
            nonlocal failed
            if not failed and Path(dst) == self.pc / TARGET:
                failed = True
                raise OSError("штучны збой")
            return original_copy(src, dst, *args, **kwargs)

        with patch.object(adapter.shutil, "copyfile", side_effect=copy_file):
            with self.assertRaisesRegex(OSError, "штучны збой"):
                self.install(self.full)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(state.read(str(self.root))["version"], "0.9")

    def test_restore_failure_leaves_both_pairs_installed(self):
        self.install(self.full)
        before = self.snapshot()
        original_copy = adapter.shutil.copyfile
        failed = False

        def copy_file(src, dst, *args, **kwargs):
            nonlocal failed
            if not failed and Path(dst) == self.pc / TARGET:
                failed = True
                raise OSError("штучны збой адкату")
            return original_copy(src, dst, *args, **kwargs)

        with patch.object(adapter.shutil, "copyfile", side_effect=copy_file):
            with self.assertRaisesRegex(OSError, "штучны збой адкату"):
                adapter.restore(str(self.root), self.full)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(state.status(str(self.root), adapter, self.full)[0], "installed")

    def test_steam_change_during_staging_aborts_write(self):
        original_stage = districts.stage
        changed = self.initial[TARGET] + b"Steam"

        def stage(*args):
            original_stage(*args)
            (self.pc / TARGET).write_bytes(changed)

        with patch.object(districts, "stage", side_effect=stage):
            with self.assertRaisesRegex(SystemExit, "праверце цэласнасць"):
                self.install(self.full)
        self.assertEqual(self.snapshot(), self.initial | {TARGET: changed})

    def test_missing_blob_rejected(self):
        (self.pc / SOURCE).unlink()
        before = self.snapshot()
        with self.assertRaisesRegex(SystemExit, "праверце цэласнасць"):
            self.install(self.full)
        self.assertEqual(self.snapshot(), before)

    def test_old_launcher_must_upgrade(self):
        entry = {"engine": "northlight", "payload_schema": 4}
        self.assertTrue(catalog.supported(entry))
        with patch.object(payload, "SCHEMA", 3):
            self.assertFalse(catalog.supported(entry))
