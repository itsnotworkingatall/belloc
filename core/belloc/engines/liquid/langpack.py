"""Табліца радкоў мовы ў localizations.dat (Liquid Engine).

  u32 total       — памер табліцы без гэтага поля (len − 4)
  u32 count
  count раз:
    u16 key_len, ключ (байты; ASCII, у некалькіх ключах — cp1252: ’ і –)
    u16 text_len (у кодавых адзінках UTF-16), тэкст UTF-16LE

Ключы — шляхі праз «/» (`UI/Menu/…`, `Generated/DilemmasConfig/…`). Ключ трымаецца
байтамі: так ён вяртаецца ў гульню без змен.
"""
from __future__ import annotations

import struct


def parse(data: bytes) -> list[tuple[bytes, str]]:
    total, n = struct.unpack_from("<II", data, 0)
    if total != len(data) - 4:
        raise SystemExit(f"табліца мовы: памер {total} у загалоўку, а даных {len(data) - 4}")
    p, out = 8, []
    for _ in range(n):
        kl, = struct.unpack_from("<H", data, p)
        p += 2
        key = data[p:p + kl]
        p += kl
        tl, = struct.unpack_from("<H", data, p)
        p += 2
        out.append((key, data[p:p + 2 * tl].decode("utf-16le")))
        p += 2 * tl
    if p != len(data):
        raise SystemExit(f"табліца мовы: прачытана {p} з {len(data)} байт")
    return out


def build(items: list[tuple[bytes, str]]) -> bytes:
    body = bytearray()
    for key, text in items:
        t = text.encode("utf-16le")
        if len(key) > 0xFFFF or len(t) // 2 > 0xFFFF:
            raise SystemExit(f"задоўгі радок для табліцы мовы: {key_text(key)}")
        body += struct.pack("<H", len(key)) + key + struct.pack("<H", len(t) // 2) + t
    return struct.pack("<II", len(body) + 4, len(items)) + bytes(body)


def key_text(key: bytes) -> str:
    return key.decode("cp1252", errors="replace")
