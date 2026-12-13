# SPDX-License-Identifier: GPL-3.0-or-later
"""Тэкставы адаптар; арыгіналы захоўвае стандартны Target belloc."""
from __future__ import annotations

import json
from contextlib import contextmanager
import os
import shutil
import tempfile
from pathlib import Path

from ... import tables
from ...install import paths
from ...install.target import Target
from . import rmd

NAME, SECTION = "northlight", "northlight"
TABLE = "strings"
STEAM_CHANGED = "Northlight: файлы змяніліся звонку. Спачатку праверце цэласнасць гульні ў Steam."


def _config(p):
    s = p[SECTION]
    # Гэты варыянт фармату правераны толькі для гэтых двух моўных слотаў.
    if s.get("target", "ru") != "ru" or s.get("source", "en") != "en":
        raise SystemExit("northlight: падтрымліваюцца толькі en → ru")
    return s


def _files(root, p, lang):
    s = _config(p)
    return [paths.inside(root, s.get("dir", "data_pack2/pc"), n)
            for n in (f"base-{lang}.rmdtoc", f"base-{lang}-000.rmdblob")]


def check_path(p):
    return _files("", p, "ru")[0]


def _read(root, p, lang):
    a, b = [Target(f).source() for f in _files(root, p, lang)]
    try:
        raw, _ = rmd.read_string_table(a, b)
    except rmd.PairMismatch as exc:
        raise SystemExit(STEAM_CHANGED) from exc
    entries = rmd.parse_st(raw)
    seen = {}
    for key, text in entries:
        if key in seen and seen[key] != text:
            raise SystemExit("northlight: розныя значэнні паўторнага ключа ў гульні")
        seen[key] = text
    return entries


def payload(loc):
    hashes = {r["key"]: r["src_hash"] for r in tables.load_repo(loc).get(TABLE, []) if r["bel"]}
    return {SECTION: loc.section(SECTION), "src_hash": {TABLE: hashes}}


def extract(loc, out=None):
    p = {SECTION: loc.section(SECTION)}
    dest = Path(out or loc.source)
    texts = {lang: dict(_read(loc.game_dir, p, lang)) for lang in ("en", "ru")}
    # Мэта перакладу — рускі слот; EN-only не дадаюцца ў яго без праверкі.
    keys = texts["ru"].keys()
    data = {lang: {TABLE: {k: values.get(k, "") for k in keys}} for lang, values in texts.items()}
    meta = {"steam_buildid": loc.steam_buildid(), "source": "game",
            "strings": {lang: len(values[TABLE]) for lang, values in data.items()}}
    dest.mkdir(parents=True, exist_ok=True)
    for name, values in {**data, "meta": meta}.items():
        with (dest / f"{name}.json").open("w", encoding="utf-8", newline="\n") as f:
            json.dump(values, f, ensure_ascii=False, indent=1)


def installed(game_dir, p):
    return all(Target(f).ours() and Target(f).installed() for f in _files(game_dir, p, "ru"))


def _check_pair(targets):
    if not all(os.path.exists(t.path) for t in targets):
        raise SystemExit("Northlight: няма поўнай пары файлаў. Праверце цэласнасць гульні ў Steam.")
    replaced = [t.replaced() for t in targets]
    if any(replaced) and not all(replaced):
        raise SystemExit(STEAM_CHANGED)
    return replaced


def apply(game_dir, p, out=None, log=print):
    files = _files(game_dir, p, "ru")
    if out and any(os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))
                   for a, b in zip(files, _files(out, p, "ru"))):
        raise SystemExit("Northlight: --out не можа перапісваць зыходныя файлы гульні")
    targets = [Target(f) for f in files]
    _check_pair(targets)
    en = dict(_read(game_dir, p, "en"))
    ru = _read(game_dir, p, "ru")
    translations = p.get("strings", {}).get(TABLE, {})
    hashes = p.get("src_hash", {}).get(TABLE, {})
    result, done, stale = [], 0, 0
    for key, text in ru:
        if key == "EULA_TEXT" or key in p[SECTION].get("keep_source_keys", []):
            text = en.get(key, text)  # арыгінал чытаецца ў гульца, у пакет не кладзецца
        elif key in translations and translations[key]:
            if key not in en or not hashes.get(key) or tables.src_hash(en[key]) != hashes[key]:
                stale += 1
            else:
                text = translations[key]
                done += 1
        result.append((key, text))
    raw = rmd.build_st(result)
    # Спачатку поўная зборка і кантрольнае чытанне, толькі потым запіс у гульню.
    with tempfile.TemporaryDirectory(prefix="belloc-northlight-") as temp:
        staged = [os.path.join(temp, os.path.basename(f)) for f in files]
        try:
            rmd.pack(raw, targets[0].source(), targets[1].source(), *staged)
        except rmd.PairMismatch as exc:
            raise SystemExit(STEAM_CHANGED) from exc
        if rmd.read_string_table(*staged)[0] != raw:
            raise SystemExit("northlight: кантрольнае чытанне не супала")
        if out:
            dest = os.path.dirname(_files(out, p, "ru")[0])
            os.makedirs(dest, exist_ok=True)
            for src, f in zip(staged, files):
                shutil.copyfile(src, os.path.join(dest, os.path.basename(f)))
        else:
            with _transaction(targets):
                for t in targets:
                    t.base()
                for src, t in zip(staged, targets):
                    shutil.copyfile(src, t.path)
                    t.written()
    log(f"Northlight: перакладзена {done}; прапушчана праз зменены або невядомы арыгінал: {stale}")
    return {"strings": done, "stale": stale}


def restore(game_dir, p, log=print):
    targets = [Target(f) for f in _files(game_dir, p, "ru")]
    replaced = _check_pair(targets)
    if not any(os.path.exists(f) for t in targets for f in (t.orig, t.mark)):
        log("Northlight: пераклад ужо выдалены")
        return
    if not all(replaced) and not all(t.installed() for t in targets):
        raise SystemExit("Northlight: няма поўнай пары рэзервовых копій для выдалення")
    with _transaction(targets):
        messages = [t.restore() for t in targets]
    for message in messages:
        log(message)


@contextmanager
def _transaction(targets):
    """Адкаціць звычайны збой запісу: файлы і іх службовыя меткі разам."""
    with tempfile.TemporaryDirectory(prefix="belloc-northlight-rollback-") as temp:
        snapshot = []
        for i, t in enumerate(targets):
            for j, f in enumerate((t.path, t.orig, t.mark)):
                backup = os.path.join(temp, f"{i}-{j}")
                exists = os.path.exists(f)
                if exists:
                    shutil.copyfile(f, backup)
                snapshot.append((f, backup, exists))
        try:
            yield
        except Exception:
            for f, backup, exists in snapshot:
                if exists:
                    shutil.copyfile(backup, f)
                elif os.path.exists(f):
                    os.remove(f)
            raise
