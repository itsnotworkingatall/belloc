# SPDX-License-Identifier: GPL-3.0-or-later
"""Блокі шматфайлавага base-generic (COTR v3), патрэбныя для ui.ui."""
from dataclasses import dataclass
from pathlib import Path
import re
import shutil
import struct
import zlib

from ...install import paths
from . import rmd

_HEADER = struct.Struct("<22I")
_CHUNK = struct.Struct("<3s5sII")
_FILE = struct.Struct("<8I")
_BLOB = struct.Struct("<II8sQ")
_FOLDER = struct.Struct("<7I")
_TOC_BLOCKS = 0x1000
_BLOB_HEADER = b"blBR\x02\x00\x00\x00"
_BLOB_NAME = re.compile(r"\.\./(pc|generic)/(base-generic-[0-9]{3}\.rmdblob)")
_UI_PATH = "data/uiresources/game/ui/ui.ui"


class FormatError(ValueError):
    """Структура base-generic адрозніваецца ад падтрыманага фармату."""


@dataclass(frozen=True)
class Chunk:
    flags: bytes
    offset: int
    size: int
    packed_size: int

    @classmethod
    def read(cls, data, offset):
        flags, pos, size, packed = _CHUNK.unpack_from(data, offset)
        return cls(flags, int.from_bytes(pos, "little"), size, packed)

    def encode(self):
        return _CHUNK.pack(self.flags, self.offset.to_bytes(5, "little"), self.size, self.packed_size)

    @property
    def compressed(self):
        return bool(self.flags[0] & 0x10)

    @property
    def disk_size(self):
        return self.packed_size if self.compressed else self.size

    def unpack(self, packed):
        if len(packed) != self.disk_size:
            raise FormatError("абрэзаны блок RMD")
        try:
            data = rmd.lz4_decompress(packed, 0, len(packed), self.size) if self.compressed else packed
        except (IndexError, ValueError) as exc:
            raise FormatError("не ўдалося распакаваць блок RMD") from exc
        if len(data) != self.size:
            raise FormatError("памер распакаванага блока RMD не супаў")
        return data


class GenericArchive:
    def __init__(self, data_dir, toc, overrides):
        with toc.open("rb") as f:
            self.raw = f.read()
        if len(self.raw) < _TOC_BLOCKS or self.raw[:4] != b"COTR":
            raise FormatError("нечаканы загаловак base-generic.rmdtoc")
        self.header = h = _HEADER.unpack_from(self.raw)
        if h[1] != 3 or h[2] != _HEADER.size or not 0 < h[3] <= _TOC_BLOCKS - h[2] - _CHUNK.size \
                or h[3] % _CHUNK.size:
            raise FormatError("нечаканая табліца блокаў base-generic.rmdtoc")
        self.blocks = [Chunk.read(self.raw, i) for i in range(h[2], h[2] + h[3], _CHUNK.size)]
        pieces = []
        end = _TOC_BLOCKS
        for block in self.blocks:
            if block.offset < end or block.offset % 16 or block.disk_size <= 0:
                raise FormatError("нечаканы зрух блока TOC")
            end = block.offset + block.disk_size
            pieces.append(block.unpack(self.raw[block.offset:end]))
        self.table = bytearray(b"".join(pieces))
        if not (
            0 < h[5] <= 256 and h[5] * _BLOB.size <= h[6]
            and h[6] + h[7] * _FOLDER.size <= h[8]
            and h[8] + h[9] * _FILE.size <= h[10]
            and h[10] + h[11] <= h[14] <= h[20]
            and h[20] + h[21] == len(self.table) and h[21] % _CHUNK.size == 0
        ):
            raise FormatError("нечаканая раскладка табліц TOC")
        self.blobs = {}
        self.sizes = []
        for index in range(h[5]):
            offset, length, identifier, size = _BLOB.unpack_from(self.table, index * _BLOB.size)
            name = self._name(offset, length).replace("\\", "/")
            match = _BLOB_NAME.fullmatch(name)
            if not match or name in self.blobs:
                raise FormatError("нечаканае імя файла ў TOC")
            path = overrides.get(name) or Path(paths.inside(str(data_dir), *match.groups()))
            if not path.is_file():
                raise rmd.PairMismatch(f"{path.name} адсутнічае")
            with path.open("rb") as f:
                if f.read(16) != _BLOB_HEADER + identifier or path.stat().st_size != size:
                    raise rmd.PairMismatch(f"{path.name} не адпавядае TOC")
            self.blobs[name] = path
            self.sizes.append(size)

    def _name(self, offset, length):
        if offset + length > self.header[11]:
            raise FormatError("імя па-за табліцай радкоў TOC")
        start = self.header[10] + offset
        return self.table[start:start + length].decode("utf-8")

    def _folder(self, folder):
        names = []
        seen = set()
        while folder:
            if folder >= self.header[7] or folder in seen:
                raise FormatError("нечаканы каталог рэсурсу ў TOC")
            seen.add(folder)
            parent, _, _, _, _, offset, length = _FOLDER.unpack_from(
                self.table, self.header[6] + folder * _FOLDER.size,
            )
            names.append(self._name(offset, length))
            folder = parent
        return "/".join(reversed(names))

    def ui_record(self):
        found = []
        offset = self.header[8]
        for entry in _FILE.iter_unpack(self.table[offset:offset + self.header[9] * _FILE.size]):
            if self._name(entry[3], entry[4]) == "ui.ui" and self._folder(entry[2]) + "/ui.ui" == _UI_PATH:
                found.append((offset, entry))
            offset += _FILE.size
        if len(found) != 1:
            raise FormatError("не знойдзены адзіны рэсурс ui.ui")
        return found[0]

    def read_ui(self):
        offset, entry = self.ui_record()
        start, length = entry[:2]
        if length == 0 or start % _CHUNK.size or length % _CHUNK.size or start + length > self.header[21]:
            raise FormatError("нечаканы спіс блокаў ui.ui")
        table_start = self.header[20]
        chunks = [Chunk.read(self.table, table_start + i) for i in range(start, start + length, _CHUNK.size)]
        sources = list(self.blobs.values())
        data = bytearray()
        for chunk in chunks:
            index = chunk.flags[1]
            if index >= len(sources) or chunk.offset < 16 or chunk.offset + chunk.disk_size > self.sizes[index]:
                raise rmd.PairMismatch("блок ui.ui па-за файлам blob")
            with sources[index].open("rb") as f:
                f.seek(chunk.offset)
                data += chunk.unpack(f.read(chunk.disk_size))
        if len(data) < entry[5]:
            raise FormatError("няпоўны ui.ui")
        del data[entry[5]:]
        meta = self.header[14] + entry[6]
        if entry[7] < 0x30 or meta + entry[7] > table_start or self.table[meta:meta + 4] != b"DMKP":
            raise FormatError("нечаканыя метаданыя ui.ui")
        if struct.unpack_from("<I", self.table, meta + 0x2c)[0] != zlib.crc32(data):
            raise rmd.PairMismatch("кантрольная сума ui.ui не супала")
        return data, chunks, offset, meta

    def write_ui(self, ui, chunks, offset, meta, target_name, out_toc, out_blob):
        if target_name not in self.blobs:
            raise FormatError("мэтавы blob адсутнічае ў TOC")
        index = list(self.blobs).index(target_name)
        shutil.copyfile(self.blobs[target_name], out_blob)
        new_chunks = bytearray()
        cursor = 0
        with out_blob.open("ab") as f:
            for chunk in chunks:
                data = bytes(ui[cursor:cursor + chunk.size])
                cursor += len(data)
                if not data:
                    break
                packed = rmd.lz4_compress(data)
                compressed = len(packed) < len(data)
                f.write(bytes(-f.tell() % 16))
                flags = bytes((0x10 if compressed else 0, index, chunk.flags[2]))
                new_chunks += Chunk(flags, f.tell(), len(data), len(packed) if compressed else 0).encode()
                f.write(packed if compressed else data)
            new_size = f.tell()
        if cursor != len(ui):
            raise FormatError("застаецца непакрытая частка ui.ui")
        table = self.table.copy()
        struct.pack_into("<II", table, offset, self.header[21], len(new_chunks))
        struct.pack_into("<I", table, meta + 0x2c, zlib.crc32(ui))
        struct.pack_into("<Q", table, index * _BLOB.size + 16, new_size)
        table += new_chunks
        self._write_toc(table, out_toc)

    def _write_toc(self, table, out_toc):
        # Табліца блокаў запісваецца нанова, незанятая частка загалоўка нулявая.
        header = bytearray(self.raw[:_HEADER.size]) + bytes(_TOC_BLOCKS - _HEADER.size)
        struct.pack_into("<I", header, 21 * 4, len(table) - self.header[20])
        out = bytearray(header)
        cursor = 0
        for index, old in enumerate(self.blocks):
            end = cursor + old.size if index + 1 < len(self.blocks) else len(table)
            part = bytes(table[cursor:end])
            old_body = self.raw[old.offset:old.offset + old.disk_size]
            if part == old.unpack(old_body):
                flags, packed_size, body = old.flags, old.packed_size, old_body
            else:
                flags = bytes((0x10, *old.flags[1:]))
                body = rmd.lz4_compress(part)
                packed_size = len(body)
            out += bytes(-len(out) % 16)
            entry = _HEADER.size + index * _CHUNK.size
            out[entry:entry + _CHUNK.size] = Chunk(flags, len(out), len(part), packed_size).encode()
            out += body
            cursor = end
        out_toc.write_bytes(out)
