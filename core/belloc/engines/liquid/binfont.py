"""Шрыфт Liquid Engine (`fonts/<шрыфт>.binfont` у архіве common): MSDF-атлас і гліфы.

Фармат (little-endian):

  u32 hash, u32 9, u32 n — колькасць старонак атласа, n × u32 — вышыня кожнай;
  старонкі адна за адной: вышыня × 4096 пікселяў RGBA — у RGB шматканальнае поле
      адлегласці (MSDF: фарба там, дзе медыяна трох каналаў > 127), A = 0;
  u32 колькасць гліфаў, гліфы па 32 байты ў парадку code point:
      7 × f32 — x0, x1, y0, y1 (прамавугольнік у атласе, пікселі), advance,
                bearingX, bearingY (верх гліфа ад верхняй лініі, уніз — плюс);
      u16 code point, u8 старонка (255 — малюнка няма: прабел), u8 — не чытаецца;
  12 байт канца.

Літару ў шрыфт дадаць нельга: калі колькасць гліфаў змянілася, гульня вісне на
загрузцы ўзроўню (меню працуе). Таму patch() малюе новую літару на месцы ўжо наяўнай
і непатрэбнай (ŭ, U+016D) — з дзвюх, што ў шрыфце ёсць: «у» + дужка ад «й» = «ў».
Малюнак кладзецца ў атлас туды, дзе не чытае ніводзін патрэбны гліф: на месца літар
spare (þ, Ŵ…, якіх няма ні ў адной мове гульні) або ў пустое месца. Калі няма і самой
ŭ, яе запісам становіцца запіс адной са spare. Колькасць гліфаў не мяняецца.
"""
from __future__ import annotations

import bisect
import math
import struct

WIDTH = 4096
ROW = WIDTH * 4
GLYPH = struct.Struct("<7fHBB")
END = 12
NO_PAGE = 255
GUARD = 1            # пасля білінейнай выбаркі гліф чытае яшчэ піксель вакол свайго прамавугольніка


class Font:
    def __init__(self, data: bytearray):
        self.data = data
        n = struct.unpack_from("<I", data, 8)[0]
        self.heights = list(struct.unpack_from(f"<{n}I", data, 12))
        self.pages, off = [], 12 + 4 * n
        for h in self.heights:
            self.pages.append(off)
            off += h * ROW
        self.table = off
        count = struct.unpack_from("<I", data, off)[0]
        if off + 4 + GLYPH.size * count + END != len(data):
            raise ValueError("не binfont: табліца гліфаў не там, дзе чакалася")
        self.cps = [self.glyph(i)[7] for i in range(count)]

    def at(self, i: int) -> int:
        return self.table + 4 + GLYPH.size * i

    def glyph(self, i: int) -> list:
        return list(GLYPH.unpack_from(self.data, self.at(i)))

    def set_glyph(self, i: int, g: list):
        GLYPH.pack_into(self.data, self.at(i), *g)

    def index(self, cp: int) -> int | None:
        try:
            return self.cps.index(cp)
        except ValueError:
            return None

    def box(self, g: list) -> tuple[int, int, int, int]:
        """Пікселі, якія чытае гліф: [x0, x1) × [y0, y1)."""
        return math.floor(g[0]), math.floor(g[2]), math.ceil(g[1]), math.ceil(g[3])

    def crop(self, g: list) -> list[bytearray]:
        x0, y0, x1, y1 = self.box(g)
        base = self.pages[g[8]]
        return [self.data[base + (y * WIDTH + x0) * 4:base + (y * WIDTH + x1) * 4] for y in range(y0, y1)]


def _ink(row: bytearray) -> bool:
    return any(sorted(row[i:i + 3])[1] > 127 for i in range(0, len(row), 4))


def compose(font: Font, base: int, mark: int) -> tuple[list[bytearray], list]:
    """Літара base (у) з дужкай ад mark (й): радкі пікселяў і метрыка
    [шырыня, вышыня, advance, bearingX, bearingY]."""
    b, s = font.glyph(font.index(base)), font.glyph(font.index(mark))
    ba, sa = font.crop(b), font.crop(s)
    bx0, by0 = font.box(b)[:2]
    sx0, sy0 = font.box(s)[:2]
    # гліфавыя каардынаты левага верхняга пікселя выразаў
    bgx, bgy = b[5] - (b[0] - bx0), b[6] - (b[2] - by0)
    sgx, sgy = s[5] - (s[0] - sx0), s[6] - (s[2] - sy0)
    ink = [y for y, row in enumerate(sa) if _ink(row)]
    gap = next((k for k in range(len(ink) - 1) if ink[k + 1] - ink[k] > 1), None)
    if gap is None:
        raise ValueError(f"U+{mark:04X}: не знайшла дужкі над літарай")
    # дужка з адным радком поля пад ёй: ніжэй у полі ўжо відаць засечкі «и», і на мяжы з
    # полем «у» білінейная выбарка дае рыскі; але не ніжэй за сярэдзіну прамежку
    cut = min(ink[gap] + 2, (ink[gap] + ink[gap + 1] + 1) // 2)
    breve = sa[:cut]
    ox = round(sgx + (b[4] - s[4]) / 2 - bgx)           # дужка — па цэнтры (паводле advance)
    oy = round(sgy - bgy)
    minx, miny = min(0, ox), min(0, oy)
    bw, sw = len(ba[0]) // 4, len(sa[0]) // 4
    w = max(bw, ox + sw) - minx
    h = max(len(ba), oy + cut) - miny
    rows = [bytearray(w * 4) for _ in range(h)]
    # верхнія радкі поля «у» (не бліжэй за 2 да яе фарбы) — шэрыя (m, m, m): на шве з полем
    # дужкі каналы двух палёў пры білінейнай выбарцы змешваюцца ў медыяну > 127 (рыскі),
    # а шэры піксель з любым іншым не дае больш за іх медыяны. Краёў фарбы гэта не чапае
    first = next((y for y, row in enumerate(ba) if _ink(row)), 0)
    for row in ba[:max(0, first - 1)]:
        for i in range(0, len(row), 4):
            m = sorted(row[i:i + 3])[1]
            row[i:i + 3] = bytes((m, m, m))
    for y, row in enumerate(ba):
        rows[y - miny][-minx * 4:(-minx + bw) * 4] = row
    for y, row in enumerate(breve):         # аб'яднанне палёў: піксель цалкам з той літары, дзе
        dst = rows[y + oy - miny]           # медыяна большая (max па каналах дае рыскі каля дужкі)
        at = (ox - minx) * 4
        for i in range(0, len(row), 4):
            if sorted(row[i:i + 3])[1] > sorted(dst[at + i:at + i + 3])[1]:
                dst[at + i:at + i + 4] = row[i:i + 4]
    right = max(b[1] - bx0, ox + (s[1] - sx0)) - minx
    bottom = max(b[3] - by0, oy + cut) - miny
    return rows, [right, bottom, b[4], bgx + minx, bgy + miny]


class Atlas:
    """Дзе ў атласе чытаюць патрэбныя гліфы (прамавугольнікі + GUARD) і пошук месца."""

    def __init__(self, font: Font, free: set[int]):
        self.font = font
        self.busy: list[list[tuple[int, int, int, int]]] = [[] for _ in font.heights]   # (y0, x0, x1, y1)
        self.tall = [0] * len(font.heights)
        self.spots: list[tuple[int, int, int]] = []
        for i, cp in enumerate(font.cps):
            g = font.glyph(i)
            if g[8] == NO_PAGE or g[8] >= len(font.heights):
                continue
            x0, y0, x1, y1 = font.box(g)
            if cp in free:
                self.spots.append((g[8], y0, x0))
            else:
                self.busy[g[8]].append((y0 - GUARD, x0 - GUARD, x1 + GUARD, y1 + GUARD))
                self.tall[g[8]] = max(self.tall[g[8]], y1 - y0 + 2 * GUARD)
        for p, rects in enumerate(self.busy):
            rects.sort()
            for y0, x0, x1, y1 in rects:
                self.spots += [(p, y0, x1), (p, y1, x0 + GUARD), (p, y0 + GUARD, WIDTH)]

    def _add(self, p: int, x0: int, y0: int, x1: int, y1: int):
        bisect.insort(self.busy[p], (y0, x0, x1, y1))
        self.tall[p] = max(self.tall[p], y1 - y0)

    def _fits(self, p: int, x: int, y: int, w: int, h: int) -> bool:
        if x < 0 or y < 0 or x + w > WIDTH or y + h > self.font.heights[p]:
            return False
        rects = self.busy[p]
        lo = bisect.bisect_left(rects, (y - self.tall[p],))
        hi = bisect.bisect_left(rects, (y + h,))
        return not any(x0 < x + w and x < x1 and y < y1 for _, x0, x1, y1 in rects[lo:hi])

    def take(self, w: int, h: int) -> tuple[int, int, int]:
        """Месца w×h, бліжэйшае да канца файла (тады мяняецца толькі хвост сціснутага)."""
        for p, y, x in sorted(set(self.spots), reverse=True):
            x = min(x, WIDTH - w)
            if self._fits(p, x, y, w, h):
                self._add(p, x - GUARD, y - GUARD, x + w + GUARD, y + h + GUARD)
                self.spots += [(p, y, x + w + GUARD), (p, y + h + GUARD, x)]
                return p, x, y
        raise ValueError("у атласе няма месца для новай літары")


def patch(data: bytearray, glyphs: dict[str, str], spare: str = "") -> tuple[int | None, list[str]]:
    """Літары glyphs ({"ŭ": "уй"}: дзе малюем ← аснова + літара з дужкай) — у шрыфт data
    (мяняецца на месцы). Вынік: першы зменены байт (None — нічога) і што зроблена."""
    font = Font(data)
    jobs = []
    for target, (base, mark) in glyphs.items():
        if font.index(ord(base)) is not None and font.index(ord(mark)) is not None:
            jobs.append((ord(target), *compose(font, ord(base), ord(mark))))
    spares = [ord(c) for c in spare if font.index(ord(c)) is not None and c not in glyphs]
    atlas = Atlas(font, set(spares) | {cp for cp, _, _ in jobs})
    cut, done, moved = None, [], False
    for cp, rows, (w, h, adv, bx, by) in jobs:
        i = font.index(cp)
        if i is None:
            if not spares:
                continue
            i, moved = font.index(spares.pop(0)), True
        # з рамкай GUARD з нулёў: гульня чытае і піксель вакол гліфа, а там былі б рэшткі
        # старой літары-запаса (на складзенай літары — плямкі па краі)
        pad = bytes(GUARD * 4)
        rows = [bytearray(len(rows[0]) + 2 * len(pad))] * GUARD + \
               [pad + row + pad for row in rows] + [bytearray(len(rows[0]) + 2 * len(pad))] * GUARD
        p, x, y = atlas.take(len(rows[0]) // 4, len(rows))
        base = font.pages[p] + (y * WIDTH + x) * 4
        for k, row in enumerate(rows):
            data[base + k * ROW:base + k * ROW + len(row)] = row
        x, y = x + GUARD, y + GUARD
        junk = font.glyph(i)[9]
        font.set_glyph(i, [float(x), x + w, float(y), y + h, adv, bx, by, cp, p, junk])
        font.cps[i] = cp
        cut = min(base, font.at(i)) if cut is None else min(cut, base, font.at(i))
        done.append(chr(cp))
    order = sorted(range(len(font.cps)), key=font.cps.__getitem__)
    first = next((k for k, i in enumerate(order) if k != i), None)
    if moved and first is not None:             # запісы — у парадку code point
        recs = [bytes(data[font.at(i):font.at(i + 1)]) for i in order]
        data[font.at(0):font.at(len(order))] = b"".join(recs)
        font.cps = [font.cps[i] for i in order]
        cut = min(cut, font.at(first))
    return cut, done
