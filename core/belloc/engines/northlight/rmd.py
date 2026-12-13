# SPDX-License-Identifier: GPL-3.0-or-later
"""COTR v3 / blBR: адаптацыя зборшчыка перакладу Дзеда Агея.

Адаптаваны для belloc без шляхоў машыны, Excel і аўтаматычнай зборкі.
Падтрымка абмежаваная структурай моўных пакетаў Control Resonant.
"""
import os
from pathlib import Path
import struct
import zlib


TOC_DATA_OFFSET = 0x1000


class PairMismatch(ValueError):
    """TOC і blob не складаюць адну пару."""


def _toc_offset(raw):
    return int.from_bytes(raw[0x5b:0x60], "little")


def lz4_decompress(src, pos, end, out_size):
    out = bytearray()
    while pos < end:
        tok = src[pos]; pos += 1
        ll = tok >> 4
        if ll == 15:
            while True:
                b = src[pos]; pos += 1; ll += b
                if b != 255: break
        out += src[pos:pos + ll]; pos += ll
        if pos >= end or len(out) >= out_size: break
        off = src[pos] | (src[pos + 1] << 8); pos += 2
        if off == 0 or off > len(out): raise ValueError("LZ4: няправільны зрух")
        ml = tok & 15
        if ml == 15:
            while True:
                b = src[pos]; pos += 1; ml += b
                if b != 255: break
        ml += 4
        st = len(out) - off
        if off >= ml:
            out += out[st:st + ml]
        else:
            for i in range(ml): out.append(out[st + i])
    return bytes(out)

def _lz4_len(out, n):
    while n >= 255: out.append(255); n -= 255
    out.append(n)

def lz4_compress(src):
    """Просты прагны LZ4-кампрэсар (сумяшчальны з LZ4 block format)."""
    n = len(src); out = bytearray(); ht = {}
    anchor = 0; i = 0; mflimit = n - 12; last_lit = n - 5
    while i < mflimit:
        key = src[i:i + 4]
        cand = ht.get(key); ht[key] = i
        if cand is not None and i - cand <= 65535:
            ml = 4
            maxml = last_lit - i
            while ml < maxml and src[cand + ml] == src[i + ml]:
                ml += 1
            lit = i - anchor
            tok_l = 15 if lit >= 15 else lit
            tok_m = 15 if ml - 4 >= 15 else ml - 4
            out.append((tok_l << 4) | tok_m)
            if lit >= 15: _lz4_len(out, lit - 15)
            out += src[anchor:i]
            off = i - cand; out.append(off & 255); out.append(off >> 8)
            if ml - 4 >= 15: _lz4_len(out, ml - 4 - 15)
            i += ml; anchor = i
        else:
            i += 1
    lit = n - anchor
    out.append((15 if lit >= 15 else lit) << 4)
    if lit >= 15: _lz4_len(out, lit - 15)
    out += src[anchor:]
    return bytes(out)

def read_toc(path):
    raw = Path(path).read_bytes()
    if raw[:4] != b"COTR": raise ValueError(path + ": не COTR")
    h = list(struct.unpack_from("<30I", raw, 0))
    if h[1] != 3 or h[3] != 0x10 or h[5] != 1 or h[9] != 1:
        raise ValueError(path + ": нечаканая структура TOC (змяніўся фармат?)")
    off = _toc_offset(raw)
    t = lz4_decompress(raw, off, off + h[25], h[24])
    if len(t) != h[24]: raise ValueError(path + ": памылка распакоўкі TOC")
    return raw, h, bytearray(t)

def _read_blob(blob_path, t):
    blob = Path(blob_path).read_bytes()
    if blob[:8] != b"blBR\x02\x00\x00\x00" or blob[8:16] != t[8:16]:
        raise PairMismatch("blob не адпавядае TOC: " + blob_path)
    return blob


def read_string_table(toc_path, blob_path):
    _, h, t = read_toc(toc_path)
    blob = _read_blob(blob_path, t)
    fe = h[8]
    c_off, c_len, folder, n_off, n_len, size = struct.unpack_from("<6I", t, fe)
    cto = h[20]
    data = bytearray()
    for i in range(c_off // 16, (c_off + c_len) // 16):
        e = t[cto + 16 * i: cto + 16 * i + 16]
        off = int.from_bytes(e[3:8], "little"); un, co = struct.unpack_from("<II", e, 8)
        if e[0] & 0x10: data += lz4_decompress(blob, off, off + co, un)
        else: data += blob[off:off + un]
    data = bytes(data[:size])
    e0 = h[14]
    if t[e0:e0 + 4] == b"DMKP" and struct.unpack_from("<I", t, e0 + 0x2c)[0] != zlib.crc32(data) & 0xffffffff:
        raise PairMismatch("CRC не супадае: " + blob_path)
    return data, t[8:16]

def parse_st(b):
    n = struct.unpack_from("<I", b, 0)[0]; p = 4; res = []
    for _ in range(n):
        kl = struct.unpack_from("<I", b, p)[0]; p += 4
        k = b[p:p + kl].decode("utf-8"); p += kl
        tl = struct.unpack_from("<I", b, p)[0]; p += 4
        s = b[p:p + 2 * tl].decode("utf-16-le", "surrogatepass"); p += 2 * tl
        res.append((k, s))
    if p != len(b): raise ValueError("string_table: лішнія байты")
    return res

def build_st(entries):
    out = bytearray(struct.pack("<I", len(entries)))
    for k, s in entries:
        kb = k.encode("utf-8"); tb = s.encode("utf-16-le", "surrogatepass")
        out += struct.pack("<I", len(kb)) + kb + struct.pack("<I", len(tb) // 2) + tb
    return bytes(out)

def pack(new_st, toc_path, blob_path, out_toc, out_blob):
    raw, h, t = read_toc(toc_path)
    if _toc_offset(raw) != TOC_DATA_OFFSET:
        raise ValueError("Northlight: блок даных TOC павінен пачынацца на 0x1000.")
    fe = h[8]
    c_off, c_len = struct.unpack_from("<II", t, fe)
    if c_off != 0:
        raise ValueError("Northlight: зрух чанкаў моўнай табліцы павінен быць 0 (c_off).")
    cto, chunk_size = h[20:22]
    if c_len != chunk_size or chunk_size % 16 or cto + chunk_size != len(t):
        raise ValueError("Northlight: нечаканая табліца чанкаў у TOC.")
    oblob = _read_blob(blob_path, t)
    blob = bytearray(oblob[:16])
    CH = 0x100000
    n = max(1, len(new_st) // CH)            # як у арыгінале: астатак далучаецца да апошняга чанка
    tab = bytearray()
    for i in range(n):
        a = i * CH; b = (i + 1) * CH if i < n - 1 else len(new_st)
        part = new_st[a:b]; c = lz4_compress(part)
        if lz4_decompress(c, 0, len(c), len(part)) != part: raise RuntimeError("LZ4 самаправерка не прайшла")
        while len(blob) % 16: blob.append(0)
        off = len(blob); blob += c
        tab += bytes([0x10, 0, 0]) + off.to_bytes(5, "little") + struct.pack("<II", len(part), len(c))
    t = t[:cto] + tab
    h[21] = len(tab)
    old_size = struct.unpack_from("<I", t, fe + 20)[0]
    struct.pack_into("<I", t, fe + 4, len(tab)); struct.pack_into("<I", t, fe + 20, len(new_st))
    e0 = h[14]
    if t[e0:e0 + 4] != b"DMKP" or struct.unpack_from("<Q", t, e0 + 0x24)[0] != old_size:
        raise RuntimeError("нечаканыя метаданыя рэсурсу")
    struct.pack_into("<Q", t, e0 + 0x24, len(new_st))
    struct.pack_into("<I", t, e0 + 0x2c, zlib.crc32(new_st) & 0xffffffff)
    struct.pack_into("<Q", t, 0x10, len(blob))                 # памер blob-файла
    comp = lz4_compress(bytes(t))
    h[24] = len(t); h[25] = len(comp)
    hdr = bytearray(raw[:TOC_DATA_OFFSET]); struct.pack_into("<30I", hdr, 0, *h)
    os.makedirs(os.path.dirname(out_toc), exist_ok=True)
    with open(out_toc, "wb") as f: f.write(bytes(hdr) + comp)
    with open(out_blob, "wb") as f: f.write(bytes(blob))
