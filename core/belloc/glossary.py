"""Гласарый уласных назваў — агульны фармат для ўсіх лакалізацый.

glossary.json:
  {
    "_about": "…",                       # секцыі на «_» — каментары
    "<секцыя>": {                        # characters, places, items, terms, …
      "<арыгінал>": {
        "bel": "…",                      # наш варыянт; пуста = не вырашана
        "gender": "м|ж|н|мн",            # неабавязкова
        "note": "…",                     # неабавязкова
        "alt": ["…"],                    # іншыя законныя перадачы (для лінтэра)
        "lint_overrides": {"…": "…"},    # арыгінальны радок або "hash:<src_hash>" → чаканы выраз
        "aliases": ["…"],                # іншыя напісанні ў арыгінале (Motele, Motol)
        "ru": "…", "de": "…", "key": "…"  # падказкі: як у RU/DE, дзе ў гульні
      }
    }
  }

Усе палі, акрамя bel, неабавязковыя.

Крыжаваныя спасылкі: "bel": "гл. <ключ>" — ключ мусіць існаваць.

Слаі ад агульнага да прыватнага (гл. AGENTS.md):
  dicts/ui.json                       секцыя menu — цэлыя подпісы кнопак і пунктаў меню
  games/<гульня>/glossary.json        публічны — назвы па некалькі слоў, без апісанняў і цытат
  local/<гульня>/glossary.local.json  лакальны, неабавязковы — той жа фармат: рашэнні, дзе
                                      ключ або заўвага — цытата тэксту гульні (дэвізы, рэплікі,
                                      фразы). Пры аднолькавым ключы ў той жа секцыі
                                      перамагае апошні слой.

    python -m belloc glossary <гульня>            # праверка + local/<гульня>/build/glossary.md
    python -m belloc glossary <гульня> --check    # код 1, калі md састарэў
"""
from __future__ import annotations

import json
import os
import re

from .ortho import text_problems

GRAMMAR_LABELS = ("м", "ж", "н", "мн")

TITLES = {
    "characters": "Персанажы", "places": "Месцы", "items": "Прадметы",
    "organizations": "Арганізацыі", "races": "Расы", "terms": "Тэрміны",
    "factions": "Фракцыі", "mechs": "Мехі", "vehicles": "Тэхніка",
    "ships": "Караблі", "menu": "Меню і налады",
}


def load(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def load_layers(paths: list[str]) -> dict:
    """Секцыі зліваюцца, наступны слой перамагае."""
    data: dict = {}
    for path in paths:
        for key, value in load(path).items():
            if isinstance(value, dict) and isinstance(data.get(key), dict):
                data[key] = {**data[key], **value}
            else:
                data[key] = value
    return data


def sections(data: dict):
    for key, entries in data.items():
        if not key.startswith("_") and isinstance(entries, dict):
            yield key, entries


def validate(data: dict) -> list[str]:
    errors = []
    seen = set()
    if "menu" in data and not isinstance(data["menu"], dict):
        errors.append("menu: секцыя мусіць быць аб'ектам")
    keys = {en for _, entries in sections(data) for en in entries}
    # «armor class» → ключ «armor class (AC)» / «black mage, black magician»
    heads = {k.lower() for k in keys} | {re.split(r" \(|, ", k.lower())[0] for k in keys}
    for sec, entries in sections(data):
        for en, info in entries.items():
            if not isinstance(info, dict):
                errors.append(f"{sec}/{en}: запіс мусіць быць аб'ектам")
                continue
            if info.get("gender", "") not in (*GRAMMAR_LABELS, ""):
                errors.append(f"{sec}/{en}: невядомы род")
            if sec == "menu":
                label = " ".join(en.split()).casefold()
                if not label or label in seen:
                    errors.append(f"menu/{en}: пусты або паўторны подпіс")
                seen.add(label)
                alt = info.get("alt", [])
                by_key = info.get("by_key", {})
                if not isinstance(alt, list) or not isinstance(by_key, dict) or any(
                        not all(key.partition("/")) for key in by_key):
                    errors.append(f"menu/{en}: alt — спіс, by_key — слоўнік «табліца/ключ → пераклад»")
                    continue
                for value in [info.get("bel"), *alt, *by_key.values()]:
                    if not isinstance(value, str) or not value.strip():
                        errors.append(f"menu/{en}: патрэбны непусты пераклад")
                    else:
                        errors.extend(f"menu/{en}: {msg}" for msg in text_problems(value))
                continue
            if "bel" not in info:
                errors.append(f"{sec}/{en}: няма поля bel")
            # «1) гл. dexterity 2) …» — нумар наступнага значэння не частка ключа
            for ref in re.findall(r"гл\.(?: тс\.)? ([^,;()]+?)(?=\s+\d+\)|[,;()]|$)",
                                  info.get("bel", "")):
                if ref.strip().lower() not in heads:
                    errors.append(f"{sec}/{en}: спасылка на неіснуючы ключ «{ref.strip()}»")
            for name in ("alt", "aliases"):
                value = info.get(name, [])
                if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
                    errors.append(f"{sec}/{en}: {name} мусіць быць спісам непустых радкоў")
            for alias in info.get("aliases", []) if isinstance(info.get("aliases"), list) else []:
                if isinstance(alias, str) and alias[:1].islower():
                    errors.append(f"{sec}/{en}: aliases «{alias}» з малой літары — гэта агульнае "
                                  f"слова, а не назва; лінтэр яго не ўлічвае")
            bel = info.get("bel", "")
            if isinstance(bel, str):
                for msg in text_problems(bel):
                    errors.append(f"{sec}/{en}: {msg}")
    return errors


def row(*cells: str) -> str:
    return "|" + "|".join(f" {c.replace('|', chr(92) + '|')} " if c else " "
                          for c in cells) + "|"


def render(data: dict, title: str) -> str:
    out = [f"# Гласарый — {title} (беларускі пераклад)\n",
           "> Уласныя назвы і тэрміны. Поле «род»: м/ж/н/мн.",
           "> Крыніцы — `dicts/ui.json`, гласарый гульні і лакальны слой.\n"]
    for sec, entries in sections(data):
        if not entries:
            continue
        out += ["---\n", f"## {TITLES.get(sec, sec)}\n",
                "| Арыгінал | Беларуская | Род | Заўвага |", "|---|---|---|---|"]
        for en in sorted(entries):
            info = entries[en]
            note = info.get("note", "")
            if sec == "menu":
                details = [note]
                if info.get("alt"):
                    details.append("Таксама можна «" + "», «".join(info["alt"]) + "»")
                details.extend(f"`{key}` → {bel}" for key, bel in info.get("by_key", {}).items())
                note = " · ".join(filter(None, details))
            # У даведнік ідзе толькі ўмоўная пазнака граматычнага роду або ліку.
            label = next((s for s in GRAMMAR_LABELS if s == info.get("gender")), "")
            out.append(row(en, info.get("bel", ""), label, note))
        out.append("")
    return "\n".join(out)


def run(glossary_paths: list[str], md_path: str, title: str, check: bool) -> int:
    data = load_layers(glossary_paths)
    errors = validate(data)
    for e in errors:
        print("  памылка:", e)
    if errors:
        return 1
    total = sum(len(e) for _, e in sections(data))
    empty = sum(1 for _, e in sections(data) for i in e.values()
                if isinstance(i, dict) and not i.get("bel"))
    print(f"запісаў {total}, без bel {empty}, памылак {len(errors)}")
    text = render(data, title)
    if check:
        current = open(md_path, encoding="utf-8").read() if os.path.exists(md_path) else None
        if current != text:
            print(f"{md_path} састарэў")
            return 1
        return 0
    os.makedirs(os.path.dirname(os.path.abspath(md_path)), exist_ok=True)
    with open(md_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print("запісана:", md_path)
    return 0
