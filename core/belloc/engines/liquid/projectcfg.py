"""`project.configbin` у common.dat (Liquid Engine): налады праекта, у тым ліку мовы
і шрыфты для кожнай мовы. Радкі — `01`, ASCII, `00`; лікі — little-endian.

  …загаловак праекта…
  u32 n, n радкоў          — мовы ў меню наладаў (унутраныя імёны: English, Russian…)
  u32 1, радок "Default"
  u32 m, m правілаў:       мова, шрыфт у інтэрфейсе, шрыфт для гэтай мовы (радкі)
                           + 32 байты: маштаб, зрухі, памер атласа (не чапаем)
  …астатняе…

Схаваную мову (ёсць у гульні, але не ў спісе — Portuguese у Frostpunk) меню паказвае,
калі дапісаць яе ў спіс. Шрыфтоў для яе няма — бяруцца правілы мовы-ўзору (Russian:
josefin → шрыфт з кірыліцай), апроч тых, што ў мовы ўжо ёсць.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass

RULE_TAIL = 32


@dataclass
class Config:
    langs: list[str]
    list_pos: int           # зрух u32 n
    list_end: int
    rules: list[tuple[str, str, str, bytes]]
    rules_pos: int          # зрух u32 m
    rules_end: int


def _str(data: bytes, i: int) -> tuple[str, int]:
    if data[i] != 1:
        raise SystemExit(f"project.configbin: чакаўся радок на {i}")
    j = data.index(b"\0", i + 1)
    return data[i + 1:j].decode("ascii"), j + 1


def _enc(s: str) -> bytes:
    return b"\x01" + s.encode("ascii") + b"\0"


def parse(data: bytes, first: str = "English") -> Config:
    """Спіс моў шукаецца па першай мове ў ім (first)."""
    at = data.find(_enc(first))
    if at < 4:
        raise SystemExit(f"project.configbin: няма спісу моў (мова {first})")
    list_pos = at - 4
    n, = struct.unpack_from("<I", data, list_pos)
    i, langs = list_pos + 4, []
    for _ in range(n):
        s, i = _str(data, i)
        langs.append(s)
    list_end = i
    if struct.unpack_from("<I", data, i)[0] != 1:
        raise SystemExit("project.configbin: пасля спісу моў нечаканае")
    _, i = _str(data, i + 4)
    rules_pos = i
    m, = struct.unpack_from("<I", data, i)
    i += 4
    rules = []
    for _ in range(m):
        lang, i = _str(data, i)
        src, i = _str(data, i)
        dst, i = _str(data, i)
        rules.append((lang, src, dst, data[i:i + RULE_TAIL]))
        i += RULE_TAIL
    return Config(langs, list_pos, list_end, rules, rules_pos, i)


def add_language(data: bytes, lang: str, fonts_like: str) -> tuple[bytes, bool, int]:
    """lang — у спіс моў (калі яго там няма) і правілы шрыфтоў fonts_like — для lang
    (тыя, шрыфт інтэрфейсу якіх у lang яшчэ не перавызначаны). Вынік — (новыя байты,
    ці дададзена ў спіс, колькі правілаў дададзена)."""
    c = parse(data)
    if fonts_like not in c.langs:
        raise SystemExit(f"project.configbin: мовы-ўзору {fonts_like} няма ў спісе")
    have = {src for ln, src, _, _ in c.rules if ln == lang}
    new = [(lang, src, dst, tail) for ln, src, dst, tail in c.rules if ln == fonts_like and src not in have]
    listed = lang not in c.langs
    out = bytearray(data[:c.list_pos])
    out += struct.pack("<I", len(c.langs) + listed) + data[c.list_pos + 4:c.list_end]
    if listed:
        out += _enc(lang)
    out += data[c.list_end:c.rules_pos] + struct.pack("<I", len(c.rules) + len(new))
    out += data[c.rules_pos + 4:c.rules_end]
    out += b"".join(_enc(ln) + _enc(src) + _enc(dst) + tail for ln, src, dst, tail in new)
    out += data[c.rules_end:]
    check = parse(bytes(out))
    if lang not in check.langs or len(check.rules) != len(c.rules) + len(new):
        raise SystemExit("project.configbin: пасля праўкі не чытаецца")
    return bytes(out), listed, len(new)
