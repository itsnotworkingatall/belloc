"""Архіў Liquid Engine (11 bit studios): пара <імя>.idx + <імя>.dat.

.idx — загаловак 11 байт: `00 02 01`, u32 колькасць запісаў, u32 0; далей запісы па
29 байт (little-endian):

  u32 id         — ідэнтыфікатар файла: name_id(імя) (імёнаў у архіве няма)
  u64 packed     — колькі байт файл займае ў .dat
  u64 size       — памер распакаванага
  u64 offset     — дзе ён у .dat
  u8  flag       — 1: gzip, 0: як ёсць

Сціснуты файл — адзін gzip-член без канцавога блока і без CRC: загаловак, deflate,
`Z_SYNC_FLUSH` (00 00 ff ff). zlib чытае яго як ёсць (eof не наступае).

Імёны файлаў (`english.lang`, `project.configbin`, `fonts/<шрыфт>.ttf.binfont`) — з
малых літар, праз «/»; id — MurmurHash2 імені з зернем = даўжыня імені.

Каб замяніць файл, новыя байты дапісваюцца ў канец .dat, а ў .idx мяняецца толькі
яго запіс: астатняе застаецца байт у байт. Шрыфты так мяняць нельга (гл. binfont.py):
іх новыя байты пішуцца на старое месца і таго ж памеру (refit).
"""
from __future__ import annotations

import struct
import zlib
from dataclasses import dataclass

HEAD = b"\x00\x02\x01"
HEAD_SIZE = 11
ENTRY = struct.Struct("<IQQQB")


@dataclass
class Entry:
    id: int
    packed: int
    size: int
    offset: int
    flag: int
    pos: int                      # дзе запіс у .idx


_M = 0x5BD1E995


def name_id(file_name: str) -> int:
    """id файла ў архіве: MurmurHash2 (32 біты) байтаў імені, зерне — іх колькасць."""
    data = file_name.encode("ascii")
    n = len(data)
    h, i = n, 0
    while n - i >= 4:
        k, = struct.unpack_from("<I", data, i)
        k = (k * _M) & 0xFFFFFFFF
        k ^= k >> 24
        k = (k * _M) & 0xFFFFFFFF
        h = ((h * _M) & 0xFFFFFFFF) ^ k
        i += 4
    rest = data[i:]
    if len(rest) == 3:
        h ^= rest[2] << 16
    if len(rest) >= 2:
        h ^= rest[1] << 8
    if rest:
        h ^= rest[0]
        h = (h * _M) & 0xFFFFFFFF
    h ^= h >> 13
    h = (h * _M) & 0xFFFFFFFF
    return h ^ (h >> 15)


def read_index(data: bytes) -> list[Entry]:
    if data[:3] != HEAD:
        raise SystemExit(f"не .idx Liquid Engine: {data[:4].hex()}")
    n, = struct.unpack_from("<I", data, 3)
    if len(data) < HEAD_SIZE + n * ENTRY.size:
        raise SystemExit(".idx карацейшы, чым кажа загаловак")
    out = []
    for i in range(n):
        pos = HEAD_SIZE + i * ENTRY.size
        out.append(Entry(*ENTRY.unpack_from(data, pos), pos))
    return out


def find(entries: list[Entry], fid: int) -> Entry:
    for e in entries:
        if e.id == fid:
            return e
    raise SystemExit(f"у архіве няма файла {fid:08x}")


def unpack(raw: bytes, flag: int) -> bytes:
    if not flag:
        return raw
    out = []
    while raw:
        d = zlib.decompressobj(31)
        out.append(d.decompress(raw))
        out.append(d.flush())
        raw = d.unused_data if d.eof else b""
    return b"".join(out)


def pack(*chunks: bytes) -> bytes:
    """Як у гульні: gzip-загаловак (XFL = 0, OS = 0), deflate узроўню 6 (як у гульні:
    памер супадае байт у байт), sync flush, без канца і CRC. chunks — кавалкі аднаго
    файла: так вялікі файл не трэба склейваць у памяці."""
    c = zlib.compressobj(6, zlib.DEFLATED, 31)
    out = bytearray()
    for chunk in chunks:
        out += c.compress(chunk)
    out += c.flush(zlib.Z_SYNC_FLUSH)
    out[8] = out[9] = 0
    return bytes(out)


def read_file(idx_path: str, dat_path: str, fid: int) -> bytes:
    with open(idx_path, "rb") as f:
        e = find(read_index(f.read()), fid)
    return read_entry(dat_path, e)


def read_entry(dat_path: str, e: Entry) -> bytes:
    fid = e.id
    with open(dat_path, "rb") as f:
        f.seek(e.offset)
        raw = f.read(e.packed)
    data = unpack(raw, e.flag)
    if len(data) != e.size:
        raise SystemExit(f"файл {fid:08x}: распакавана {len(data)} байт, чакалася {e.size}")
    return data


def replace_entry(idx: bytes, fid: int, packed: int, size: int, offset: int) -> bytes:
    """Новы .idx: запіс fid паказвае на новыя байты (flag = 1)."""
    e = find(read_index(idx), fid)
    out = bytearray(idx)
    ENTRY.pack_into(out, e.pos, fid, packed, size, offset, 1)
    return bytes(out)


CHUNK = 1 << 24


def _empty_blocks(k: int) -> bytes:
    """k пустых deflate-блокаў з фіксаваным Хафманам + пусты stored-блок (канчаецца на
    мяжы байта): нічога не распакоўваюць, займаюць месца."""
    acc = n = 0
    out = bytearray()
    for _ in range(k):
        acc |= 0b010 << n                    # BFINAL 0, BTYPE 01; код 256 (канец блока) — сем нулёў
        n += 10
    n += 3                                   # BFINAL 0, BTYPE 00
    out += acc.to_bytes((n + 7) // 8, "little")
    return bytes(out) + b"\x00\x00\xff\xff"


_PADS = {k: _empty_blocks(k) for k in range(12)}


def padding(n: int) -> bytes | None:
    """Роўна n байт пустых блокаў (None — калі n у 1…4: менш за stored-блок не бывае)."""
    if n == 0:
        return b""
    stored = _PADS[0]
    for a in _PADS.values():
        if len(a) == n:
            return a
        for b in _PADS.values():
            rest = n - len(a) - len(b)
            if rest >= 0 and rest % len(stored) == 0:
                return a + b + stored * (rest // len(stored))
    return None


def _same_prefix(a, b) -> int:
    """Колькі першых байт a і b супадае."""
    n = min(len(a), len(b))
    a, b = memoryview(a), memoryview(b)
    lo = 0
    while lo + CHUNK <= n and a[lo:lo + CHUNK] == b[lo:lo + CHUNK]:
        lo += CHUNK
    hi = min(n, lo + CHUNK)
    while lo < hi:
        mid = (lo + hi) // 2
        if a[lo:mid + 1] == b[lo:mid + 1]:
            lo = mid + 1
        else:
            hi = mid
    return lo


def _unpacks_to(parts, data) -> bool:
    d, pos, view = zlib.decompressobj(31), 0, memoryview(data)
    for part in parts:
        part = memoryview(part)
        for i in range(0, len(part), CHUNK):
            out = d.decompress(part[i:i + CHUNK])
            if view[pos:pos + len(out)] != out:
                return False
            pos += len(out)
    out = d.flush()
    return view[pos:pos + len(out)] == out and pos + len(out) == len(data) and not d.unused_data


def refit(raw: bytes, data, cut: int) -> tuple[int, bytes]:
    """Сціснуць змененыя data так, каб яны занялі роўна len(raw) байт — месца старых.
    raw — сціснуты арыгінал (pack), cut — першы зменены байт data. Вынік — (start, rest):
    raw[:start] застаецца, з start пішацца rest.

    Спачатку пачатак патоку бярэцца як ёсць: zlib 6 да cut дае тыя ж байты, што ў raw, —
    потым full flush і хвост на ўзроўні 9 са слоўнікам з папярэдніх 32 КБ (сціскае лепш
    за 6 і пакрывае новыя пікселі). Не змясціўся — увесь файл на ўзроўні 9. Рэшта — пустыя
    блокі."""
    view, packed = memoryview(data), len(raw)
    tries = []
    if cut >= 1 << 16:
        c = zlib.compressobj(6, zlib.DEFLATED, 31)
        head = bytearray()
        for i in range(0, cut, CHUNK):
            head += c.compress(view[i:min(cut, i + CHUNK)])
        head[8] = head[9] = 0
        if len(head) > 10 and memoryview(raw)[:len(head)] == head:
            t = zlib.compressobj(9, zlib.DEFLATED, -15, 9, zdict=bytes(view[cut - 32768:cut]))
            rest = c.flush(zlib.Z_FULL_FLUSH) + t.compress(view[cut:]) + t.flush(zlib.Z_SYNC_FLUSH)
            tries.append((len(head), rest))
    for mem, strategy in ((9, zlib.Z_DEFAULT_STRATEGY), (8, zlib.Z_DEFAULT_STRATEGY), (9, zlib.Z_FILTERED)):
        if tries and padding(packed - tries[0][0] - len(tries[0][1])) is not None:
            break
        c = zlib.compressobj(9, zlib.DEFLATED, 31, mem, strategy)
        out = bytearray()
        for i in range(0, len(view), CHUNK):
            out += c.compress(view[i:i + CHUNK])
        out += c.flush(zlib.Z_SYNC_FLUSH)
        out[8] = out[9] = 0
        start = _same_prefix(out, raw)
        tries.append((start, bytes(out[start:])))
    for start, rest in tries:
        pad = padding(packed - start - len(rest)) if start + len(rest) <= packed else None
        if pad is not None and _unpacks_to((memoryview(raw)[:start], rest + pad), data):
            return start, rest + pad
    raise ValueError(f"не змяшчаецца ў {packed} байт")
