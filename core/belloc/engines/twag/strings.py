# SPDX-License-Identifier: GPL-3.0-or-later
"""Зыходныя радкі і праверка замен. Каардынаты атрымліваем з файлаў гульца."""

import json
import re
from collections import Counter, defaultdict

from ...tables import src_hash
from .assets import DECK, UI, inventory, require
from .places import sources

# Імёны, рымскія лічбы, коды відэа і лакалі не трапляюць у пераклад.
SKIP = {
    *(f"TrailMagicDeck.{i:03}" for i in (58, 62, 66, 70, 76, 80)),
    "XPTrissDeck.005",
    "XPYarpenDeck.021",
    "XPYarpenDeck.024",
    *(f"U{i:04}" for i in (194, 195, 196, 197, 633, *range(637, 665, 3), 694)),
    *(f"Credits.{i:02}" for i in (*range(3, 20, 2), 25, 28, 30, 32, 34)),
}
ENGLISH = {"U0470", "Credits.21"}  # лагатып і імя з англійскіх тытраў
MARK = re.compile(r"\[[^\]\n]+\]|\{[^{}\n]+\}|\\n|<[^>\n]+>|&\w+;")


def collect(objects):
    rows = inventory({name: obj.text for name, obj in objects.items()})
    index, direct = {}, {}
    for (table, uid, _, _, en, pl), pos in rows:
        if table == "ui" and en.strip().lower() == "n/a":
            en = ""  # Для гэтых дасягненняў сапраўдны арыгінал ёсць толькі ў PL.
        if table == "subtitles":
            # Раздзяляльныя прабелы перад пустым радком не ўваходзяць у рэпліку.
            pl = pl.strip()
        if uid in SKIP:
            continue
        if uid in ENGLISH:
            direct[pos] = en
            continue
        if uid == "Credits.23":
            # Перакладаецца толькі злучнік паміж двума імёнамі.
            file, name, a, b, mode = pos
            start, _, last = pl.rsplit(" ", 2)
            pos = file, name, a + len(start) + 1, b - len(last) - 1, mode
            en, pl = en.rsplit(" ", 2)[1], pl.rsplit(" ", 2)[1]
        index[table, uid] = (en, pl, pos)
    direction = index.get(("ui", "U0173"), ("{0}",))[0]
    for uid, name in sources(direction):
        index["places", uid] = (name, "", None)
    return index, direct


def validate(uid, source, value, mode):
    require(
        isinstance(value, str) and value.strip() and not any(c in value for c in "\0\r"),
        f"{uid} — недапушчальны тэкст",
    )
    expected = Counter(MARK.findall(source))
    actual = Counter(MARK.findall(value))
    if uid == "QuestMagicDeck.017" and not actual["[GoldCoin]"]:
        # За асноўнае заданне не выдаюцца дзве манеты з апісання.
        expected.subtract(["[GoldCoin]"])
    if uid == "RuleSpending.02" and actual["[ClueMarkerGrayWhite]"]:
        # Абодва прыклады ў правілах датычацца зачэпак.
        expected.subtract(["[BadFateMarkerWhite]"] * 2)
        expected.update(["[ClueMarkerGrayWhite]"] * 2)
    require(expected == actual, f"{uid} — змяніліся падстаноўкі, тэгі або значкі")
    if mode in ("line", "place"):
        require("\n" not in value and "=" not in value, f"{uid} — парушаны радок слоўніка")
    if mode == "srt":
        require(
            "-->" not in value
            and "\n\n" not in value
            and value.strip() == value
            and value.count("\n") == source.count("\n"),
            f"{uid} — няправільны субтытр",
        )
    if mode == "rule":
        require(value.strip() == value, f"{uid} — прабел на краі абзаца")


def changes(objects, p):
    index, replacements = collect(objects)
    labels, count = {}, 0
    for table, strings in p["strings"].items():
        hashes = p["src_hash"][table]
        for uid, value in strings.items():
            en, pl, pos = index[table, uid]
            source = en or pl
            require(source and hashes[uid] == src_hash(source), f"{uid} — іншая версія арыгінала")
            validate(uid, source, value, pos[-1] if pos else "place")
            if pos:
                replacements[pos] = value
            else:
                labels[uid] = value
            count += 1
    require(count == len(index), "бракуе радкоў перакладу")
    edits = defaultdict(list)
    for (file, name, start, end, mode), value in replacements.items():
        if mode == "json":
            value = json.dumps(value, ensure_ascii=False)
        edits[file, name].append((start, end, value))
    delta = defaultdict(dict)
    for (file, name), parts in edits.items():
        text = objects[file].text[name]
        last = len(text)
        for start, end, value in sorted(parts, reverse=True):
            require(0 <= start <= end <= last, f"межы замен у {name}")
            text = text[:start] + value + text[end:]
            last = start
        if file == DECK:
            json.loads(text)
        delta[file][name] = text
    ui = delta[UI]["Polish"]
    require("TWAG_" not in ui, "ключы мапы ўжо ёсць у гульні")
    delta[UI]["Polish"] = ui + "".join(f"\n{k} = {labels[k]}" for k, _ in sources())
    return delta, count
