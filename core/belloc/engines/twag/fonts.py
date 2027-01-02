# SPDX-License-Identifier: GPL-3.0-or-later
"""NGUI. Да растраў гульца дадаём толькі новыя літары з вольных шрыфтоў."""

import json
from pathlib import Path
from struct import pack, pack_into, unpack_from

from ...payload import asset
from .assets import DECK, UI, require, string

# Левы верхні кут вобласці і новая вышыня старонкі шрыфту.
LAYOUT = {
    3639: (0, 1031, 1500),
    3635: (4, 2540, 636),
    3631: (520, 2540, 636),
    3633: (4, 3190, 636),
    1123: (1170, 2060, 830),
    3637: (1170, 2900, 830),
    3590: (530, 0, 256),
}
FILES = [
    "fonts/glyphs.json",
    "fonts/Serif-OFL.txt",
    "fonts/Arimo-OFL.txt",
    *(f"fonts/{i}.png" for i in LAYOUT),
]


def raw(obj, pid):
    _, pos, size, _ = obj.objects[pid]
    return obj.a[pos : pos + size]


def _sprites(meta):
    pos = 36
    entries = {}
    for _ in range(unpack_from("<I", meta, 32)[0]):
        key, pos = string(meta, pos)
        entries[bytes(key)] = (pos, *unpack_from("<12i", meta, pos))
        pos += 48
    return entries


def _image(blob):
    from PIL import Image

    _, pos = string(blob)
    w, h, size, fmt = unpack_from("<4i", blob, pos)
    require(fmt in (5, 12) and len(blob) == pos + 56 + size, "невядомы атлас")
    decoder = ("bcn", 3) if fmt == 12 else ("raw", "ARGB")
    return (
        Image.frombytes("RGBA", (w, h), blob[pos + 56 :], *decoder).transpose(
            Image.Transpose.FLIP_TOP_BOTTOM
        ),
        bytearray(blob[: pos + 56]),
        pos,
    )


def _font(blob, values, width, height, rect):
    x, y, full_h, left, top, bottom, w = rect
    _, pos = string(blob, 64)
    count = unpack_from("<I", blob, pos)[0]
    start = pos + 4
    end = start + 40 * count
    codes = {unpack_from("<i", blob, i)[0] for i in range(start, end, 40)}
    head = bytearray(blob[:end])
    orig_w = unpack_from("<I", blob, 56)[0]
    pack_into(
        "<4f",
        head,
        32,
        (x - left) / width,
        1 - (y - top + full_h) / height,
        orig_w / width,
        full_h / height,
    )
    pack_into("<i", head, 60, full_h)
    require(isinstance(values, list) and 0 < len(values) <= 256, "колькасць літар")
    for row in values:
        require(
            isinstance(row, list)
            and len(row) == 10
            and all(type(v) is int and -512 <= v <= 65535 for v in row),
            "метрыкі літары",
        )
        code, gx, gy, gw, gh, dx, dy, advance, channel, kern = row
        require(
            code not in codes
            and 32 <= code < 0xD800
            and not (channel or kern)
            and 0 <= gx <= gx + gw <= w + left
            and 0 <= gy <= gy + gh <= full_h - bottom
            and abs(dx) <= 128
            and abs(dy) <= 128
            and 0 < advance <= 160,
            "межы літары",
        )
        head.extend(pack("<10i", *row))
        codes.add(code)
    require(set(map(ord, "ІіЎўЁё")) <= codes, "няма беларускіх літар")
    pack_into("<I", head, pos, len(codes))
    return bytes(head) + blob[end:]


def additions(objects, payload):
    from PIL import Image

    metrics = json.loads(Path(asset(payload, FILES[0])).read_bytes())
    require(isinstance(metrics, dict) and set(metrics) == set(map(str, LAYOUT)), "набор шрыфтоў")
    updates = {UI: {}, DECK: {}}
    for file, tex, sid, size in [(UI, 4, 1122, (2048, 4096)), (DECK, 183, 3591, (1024, 512))]:
        src = objects[file]
        original, head, pos = _image(raw(src, tex))
        out = Image.new("RGBA", size)
        out.paste(original)
        meta = bytearray(raw(src, sid))
        sprites = _sprites(meta)
        pages = {}
        for pid in LAYOUT:
            if (file == DECK) != (pid == 3590):
                continue
            font_file = UI if pid == 1123 else DECK
            page = raw(objects[font_file], pid)
            name, _ = string(page, 64)
            pages[name] = (pid, font_file, page)
        occupied = []
        for name, (_, x, y, w, h, *_) in sprites.items():
            box = (x, y, x + w, y + h)
            if name in pages:
                out.paste((0, 0, 0, 0), box)
            else:
                occupied.append(box)
        for name, (pid, font_file, page) in pages.items():
            off, ox, oy, w, h, _, _, _, _, left, _, top, bottom = sprites[name]
            x, y, full_h = LAYOUT[pid]
            if pid == 3590:
                bottom = 2
            new_h = full_h - top - bottom
            require(
                x + w <= size[0]
                and y + new_h <= size[1]
                and all(
                    x + w <= x1 or y + new_h <= y1 or x >= x2 or y >= y2 for x1, y1, x2, y2 in occupied
                ),
                "перакрыццё ў атласе",
            )
            occupied.append((x, y, x + w, y + new_h))
            out.paste(original.crop((ox, oy, ox + w, oy + h)), (x, y))
            with Image.open(asset(payload, f"fonts/{pid}.png"), formats=["PNG"]) as strip:
                require(strip.mode == "RGBA" and strip.size == (w, new_h - h), "памер паласы літар")
                out.paste(strip, (x, y + h))
            pack_into("<4i", meta, off, x, y, w, new_h)
            pack_into("<i", meta, off + 44, bottom)
            updates[font_file][pid] = _font(
                page, metrics[str(pid)], *size, (x, y, full_h, left, top, bottom, w)
            )
        red, green, blue, alpha = out.transpose(Image.Transpose.FLIP_TOP_BOTTOM).split()
        pixels = Image.merge("RGBA", (alpha, red, green, blue)).tobytes()
        pack_into("<4i", head, pos, *size, len(pixels), 5)
        pack_into("<i", head, pos + 52, len(pixels))
        updates[file][sid] = bytes(meta)
        updates[file][tex] = bytes(head) + pixels
    return updates


def check_places(updates, labels):
    """Шырыні для надпісаў на мапе і абедзвюх версій карткі."""
    from .places import PLACES

    def widths(pid):
        page = updates[DECK][pid]
        _, pos = string(page, 64)
        start = pos + 4
        return {
            chr(g[0]): g[7]
            for g in (
                unpack_from("<10i", page, start + ix * 40) for ix in range(unpack_from("<I", page, pos)[0])
            )
        }

    bold, regular = widths(3631), widths(3635)
    icons = {"[Gray]": 34, "[Red]": 28, "[Green]": 33, "[Yellow]": 33, "[Blue]": 33, "[Violet]": 32}
    for i, (_, symbol, limit) in enumerate(PLACES):
        banner = labels[f"TWAG_Banner_{i:02d}"]
        place = labels[f"TWAG_Place_{i:02d}"]
        direction = labels[f"TWAG_Direction_{i:02d}"]
        require(
            banner.startswith(symbol)
            and banner.endswith(symbol)
            and banner[len(symbol) : -len(symbol)].strip() == place.upper(),
            f"не супалі назвы месца {i}",
        )
        require(
            sum(bold[ch] for ch in banner.replace(symbol, "")) + 2 * icons[symbol] <= limit
            and sum(bold[ch] for ch in direction) <= 220
            and sum(regular[ch] for ch in place) <= 350,
            f"не змяшчаецца назва месца {i}",
        )
