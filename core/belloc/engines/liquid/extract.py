"""extract: localizations.dat гульні → local/<гульня>/source/."""
from __future__ import annotations

import json
import os
from collections import Counter

from ... import tables
from ...config import Loc
from .common import key_hash, read_lang, sec, table_of
from .langpack import key_text


def write_json(path: str, data):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def skip_rules(s: dict):
    text = tables.regex(s["skip"], "liquid.skip") if s.get("skip") else None
    keys = tables.regex(s["skip_keys"], "liquid.skip_keys") if s.get("skip_keys") else None
    return text, keys


def extract(loc: Loc, out: str | None = None):
    s = sec(loc)
    out = out or loc.source
    os.makedirs(out, exist_ok=True)
    pack = s.get("pack", "localizations")
    langs = [loc.source_lang] + [c for c in tables.hint_langs(loc) if c != loc.source_lang]
    texts = {c: dict(read_lang(loc.game_dir, pack, s["langs"][c])) for c in langs}
    skip_text, skip_keys = skip_rules(s)

    res: dict[str, dict[str, dict[str, str]]] = {c: {} for c in langs}
    context: dict[str, dict[str, str]] = {}
    seen: dict[str, bytes] = {}
    skipped = Counter()
    for key, text in texts[loc.source_lang].items():
        k = key_text(key)
        if not text.strip():
            skipped["пустыя"] += 1
            continue
        if skip_text and skip_text.search(text) or skip_keys and skip_keys.search(k):
            skipped["службовыя"] += 1
            continue
        h = key_hash(key)
        if seen.setdefault(h, key) != key:
            raise SystemExit(f"key_hash: калізія ключоў {k} і {key_text(seen[h])}")
        t = table_of(k)
        for c in langs:
            res[c].setdefault(t, {})[h] = texts[c].get(key, "")
        context.setdefault(t, {})[h] = k

    for c in langs:
        write_json(os.path.join(out, f"{c}.json"), res[c])
    write_json(os.path.join(out, "context.json"), context)
    src = res[loc.source_lang]
    meta = {"steam_buildid": loc.steam_buildid(), "pack": pack,
            "strings": {c: sum(1 for kv in res[c].values() for v in kv.values() if v) for c in langs},
            "words": sum(len(v.split()) for kv in src.values() for v in kv.values())}
    write_json(os.path.join(out, "meta.json"), meta)
    print(f"радкоў: {meta['strings'][loc.source_lang]} у {len(src)} табліцах, слоў {meta['words']}; "
          f"адкінута: {', '.join(f'{k} {v}' for k, v in skipped.items()) or '—'}")
    print("з падказкай: " + ", ".join(f"{c} {meta['strings'][c]}" for c in langs[1:]))
