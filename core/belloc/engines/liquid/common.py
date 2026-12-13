"""Агульнае для extract і apply: канфіг, ключы, табліцы, чытанне моў з архіва гульні."""
from __future__ import annotations

import hashlib
import re
import struct

from ...config import Loc
from ...install.paths import inside, name
from ...install.target import AppendTarget, Target
from . import archive, langpack

NAME = "liquid"

SECTION = "liquid"

# табліцы з другім узроўнем: generated/dilemmas, ui/menu, oneliners/morningoneliners
DEEP = {"generated", "ui", "oneliners"}


def sec(loc: Loc) -> dict:
    return loc.section(SECTION)


def key_hash(key: bytes) -> str:
    """Ключ у CSV. Ключы гульні ўтрымліваюць тэкст (назвы дылем і выбараў:
    …/Choices/<тэкст кнопкі>/Text), таму ў рэпазіторыі — толькі хэш; сам ключ ляжыць
    лакальна ў context.json (ctx)."""
    return hashlib.sha256(key).hexdigest()[:16]


def table_of(key: str) -> str:
    """Generated/DilemmasConfig/… → generated/dilemmas; UI/Menu/… → ui/menu;
    Buildings/Hospice/Name → buildings. Імёны — службовыя, з малых літар (Windows)."""
    p = key.split("/")
    head = p[0].lower()
    if head in DEEP and len(p) > 2:
        sub = re.sub(r"config$", "", p[1].lower()) or p[1].lower()
        return f"{head}/{re.sub(r'[^a-z0-9_-]+', '_', sub)}"
    return re.sub(r"[^a-z0-9_-]+", "_", head)


def files(game_dir: str, pack: str) -> tuple[Target, AppendTarget]:
    """.idx — з копіяй .orig (сотні КБ); .dat — толькі дапісваем (сотні МБ)."""
    pack = name(pack)
    return Target(inside(game_dir, pack + ".idx")), AppendTarget(inside(game_dir, pack + ".dat"))


def lang_id(lang: str) -> int:
    """id табліцы мовы па яе імені ў гульні: english → english.lang."""
    return archive.name_id(name(lang).lower() + ".lang")


def other_langs(game_dir: str, pack: str, skip: int) -> dict[int, list[tuple[bytes, str]]]:
    """Усе табліцы моў архіва, апроч skip (з арыгінала). Табліца пазнаецца па
    загалоўку: першы u32 — памер без яго; астатнія файлы (спіс шрыфтоў, ключоў) — не."""
    idx, dat = files(game_dir, pack)
    with open(idx.source(), "rb") as f:
        entries = archive.read_index(f.read())
    out = {}
    with open(dat.source(), "rb") as f:
        for e in entries:
            if e.id == skip or e.size < 8:
                continue
            f.seek(e.offset)
            data = archive.unpack(f.read(e.packed), e.flag)
            if int.from_bytes(data[:4], "little") != len(data) - 4:
                continue
            try:
                out[e.id] = langpack.parse(data)
            except (SystemExit, UnicodeDecodeError, struct.error):
                continue
    return out


def read_file(game_dir: str, pack: str, fid: int) -> bytes:
    """Файл з арыгінала архіва (.idx.orig і .dat.parts, калі ў гульні ўжо наш)."""
    idx, dat = files(game_dir, pack)
    with open(idx.source(), "rb") as f:
        e = archive.find(archive.read_index(f.read()), fid)
    data = archive.unpack(dat.original(e.offset, e.packed), e.flag)
    if len(data) != e.size:
        raise SystemExit(f"файл {fid:08x}: распакавана {len(data)} байт, чакалася {e.size}")
    return data


def read_lang(game_dir: str, pack: str, lang: str) -> list[tuple[bytes, str]]:
    return langpack.parse(read_file(game_dir, pack, lang_id(lang)))
