# SPDX-License-Identifier: GPL-3.0-or-later
"""Unity 4.7.2f1, серыялізацыя v9. Разбіраем толькі файлы праверанай зборкі."""

import collections
import json
import re
import struct
from itertools import pairwise

UI, DECK, RES = "sharedassets0.assets", "sharedassets1.assets", "resources.assets"
SHEETS = ["cards", "ui", "rules", "credits", "subtitles"]
unpack = struct.unpack_from


def require(ok, context):
    if not ok:
        raise ValueError(str(context))


def align(n, step=4):
    return (n + step - 1) // step * step


def string(b, p=0):
    (size,) = unpack("<I", b, p)
    require(p + 4 + size <= len(b), ("даўжыня радка Unity", p, size))
    return b[p + 4 : p + 4 + size], p + 4 + align(size)


def pack(b):
    return struct.pack("<I", len(b)) + b + b"\0" * (-len(b) % 4)


class Unity:
    def __init__(self, a):
        self.a = a
        _meta, size, rev, self.base = unpack(">IIII", a)
        require(
            size == len(a) and rev == 9 and a[16:28] == b"\0\0\0\0" + b"4.7.2f1\0", "невядомая версія Unity"
        )
        require(unpack("<III", a, 28) == (5, 0, 0), "невядомы фармат метаданых Unity")
        self.objects = {}
        self.text = {}
        self.ids = {}
        end = self.base
        for ix in range(unpack("<I", a, 40)[0]):
            entry = 44 + 20 * ix
            pid, rel, length, _typ, cid, _z = unpack("<iIIihh", a, entry)
            p = self.base + rel
            require(p == align(end, 8) and p + length <= size and pid not in self.objects, ("Object", pid))
            self.objects[pid] = (entry, p, length, cid)
            end = p + length
            if cid == 49:
                name, sp = string(a, p)
                name = name.decode()
                if name in ["GraphCache", "Localization"]:
                    continue
                data, ep = string(a, sp)
                require(a[ep:end] == b"\0" * 4 and name not in self.ids, name)
                self.text[name] = data.decode()
                self.ids[name] = pid
        require(end == size, "лішнія даныя")

    def rewrite(self, changed, updates=None):
        # Астатнія аб’екты захоўваюцца байт у байт.
        patch = dict(updates or {})
        require(patch.keys() <= self.objects.keys(), "невядомы аб’ект шрыфту")
        for name, value in changed.items():
            if self.text[name] == value:
                continue
            patch[self.ids[name]] = pack(name.encode()) + pack(value.encode()) + b"\0" * 4
        buf = bytearray(self.a[: self.base])
        view = memoryview(self.a)
        for pid, (entry, p, n, cid) in self.objects.items():
            buf.extend(b"\0" * (-len(buf) % 8))
            piece = patch.get(pid, view[p : p + n])
            struct.pack_into("<II", buf, entry + 4, len(buf) - self.base, len(piece))
            buf.extend(piece)
        struct.pack_into(">I", buf, 4, len(buf))
        test = Unity(bytes(buf))
        require(test.text == {**self.text, **changed}, "кантрольнае чытанне тэксту")
        other = memoryview(buf)
        require(self.objects.keys() == test.objects.keys(), "нумары аб’ектаў")
        for pid, (entry, p, n, cid) in self.objects.items():
            _, q, m, c = test.objects[pid]
            require(
                c == cid and (other[q : q + m] == patch.get(pid, view[p : p + n])),
                ("змяніўся іншы аб’ект", pid),
            )
        return test


# У EN і PL розная разбіўка. Абзацы правілаў супастаўляем па сэнсе.
BREAKS = {
    "RuleBattles": ([17, 31, 36], [17, 29, 35]),
    "RuleMonsters": ([19, 31], [19, 32]),
    "RuleFoulFate": ([16, 26, 35], [15, 21, 33]),
    "RuleQuestCards": ([17], [14]),
    "RuleWounds": ([19, 31], [17, 25]),
    "RuleEncounteringObstacles": ([16], [15]),
    "RuleYarpen": ([18], [17]),
    "RuleDice": ([13], [17]),
    "RuleLocations": ([17], [18]),
    "RuleVictoryPoints": ([17], [16]),
    "RuleLeads": ([15], [16]),
}


def spans(text, base, lang, cuts):
    starts = [m.end() for m in re.finditer("\n", text)]
    edges = {0, len(text)}
    for n in cuts.get(base, ([], []))[lang]:
        edges.add(starts[n - 1])
    for m in re.finditer(r"</?font\b[^>]*>", text):
        edges.update(m.span())
    edges = sorted(edges)
    for a, b in pairwise(edges):
        s = text[a:b]
        if not any(c.isalnum() for c in re.sub(r"<[^>]*>|&\w+;|\[[^]]+\]", "", s)):
            continue
        a += len(s) - len(s.lstrip())
        b -= len(s) - len(s.rstrip())
        yield a, b, text[a:b]


def fields(obj, trail=()):
    if isinstance(obj, dict):
        if "values" in obj and "key" in obj:
            pl, en = obj["values"]
            require((pl["lang"], en["lang"]) == ("Polish", "English"), trail)
            yield trail, obj["key"], en["val"], pl["val"]
        for key, val in obj.items():
            yield from fields(val, trail + (key,))
    elif isinstance(obj, list):
        for key, val in enumerate(obj):
            yield from fields(val, trail + (key,))


def ui_entries(text):
    count = collections.Counter()
    for m in re.finditer(r"(?m)^([^=\n]+)=[ \t]*([^\n]*)$", text):
        k = m[1].strip()
        count[k] += 1
        yield (k, count[k]), m.span(2), m[2]


def inventory(group, lang="Polish", cuts=BREAKS):
    # Захоўваем межы канкрэтнага значэння, каб не замяняць усе супадзенні.
    lines = []

    def add(sheet, uid, context, key, en, pl, filename, name, start, end, mode):
        lines.append(([SHEETS[sheet], uid, context, key, en, pl], (filename, name, start, end, mode)))

    for n, t in sorted(group[DECK].items()):
        j = json.loads(t)
        values = list(fields(j))
        matches = list(
            re.finditer(r'"lang"\s*:\s*"' + lang + r'"\s*,\s*"val"\s*:\s*("(?:[^"\\]|\\.)*")', t)
        )
        require(len(values) == len(matches) == t.count('"' + lang + '"'), n)
        for num, ((trail, key, en, pl), m) in enumerate(zip(values, matches), 1):
            require(json.loads(m[1]) == (pl if lang == "Polish" else en), (n, key))
            card = j["cards"][trail[1]]["id"] if trail[0] == "cards" else "Калода"
            add(0, f"{n}.{num:03d}", card, key, en, pl, DECK, n, *m.span(1), "json")
    plui = {k: (pos, v) for k, pos, v in ui_entries(group[UI]["Polish"])}
    for num, (k, ep, en) in enumerate(ui_entries(group[UI]["English"]), 1):
        pp, pl = plui.pop(k)
        if not (en or pl):
            continue
        add(1, f"U{num:04d}", str(k[1]), k[0], en, pl, UI, lang, *(pp if lang == "Polish" else ep), "line")
    require(not plui, "ключы інтэрфейсу не супадаюць")
    for n, t in sorted(group[RES].items()):
        if n.endswith("-English"):
            base = n[:-8]
            e = list(spans(t, base, 0, cuts))
            p = list(spans(group[RES][base + "-Polish"], base, 1, cuts))
            require(len(e) == len(p), (base, len(e), len(p)))
            for num, (en, pl) in enumerate(zip(e, p), 1):
                a, b, _ = pl if lang == "Polish" else en
                add(
                    3 if base == "Credits" else 2,
                    f"{base}.{num:02d}",
                    f"{num:02d}",
                    base,
                    en[2],
                    pl[2],
                    RES,
                    base + "-" + lang,
                    a,
                    b,
                    "rule",
                )
        elif "-->" in t:
            matches = list(re.finditer(r"(?m)^(\d+)\n([\d:,]+ --> [\d:,]+)\n([\s\S]+?)(?=\n\n|\Z)", t))
            require(len(matches) == t.count("-->"), n)
            for ix, m in enumerate(matches):
                add(4, f"{n[:-7]}.{ix:03d}", n[:-7], m[2], "", m[3], RES, n, *m.span(3), "srt")
    require(len({r[1] for r, _ in lines}) == len(lines), "паўтор ключа")
    return lines
