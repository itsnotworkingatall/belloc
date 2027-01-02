# SPDX-License-Identifier: GPL-3.0-or-later
"""The Witcher Adventure Game. Steam 1202166 для Windows, слот Polish.

Усе чатыры файлы маюць фіксаваныя шляхі і правераныя арыгіналы.
Код і інструмент для .NET пастаўляюцца толькі разам з belloc.
"""

import json
import os
import re
import struct
import tempfile
from pathlib import Path

from ... import tables, twag_tools
from ...install.paths import inside
from ...install.target import TMP, Target, sha256
from ..northlight import writes
from . import assets, fonts, strings

NAME = "unity-twag"
SECTION = "twag"
WINDOWS_ONLY = True
PYINSTALLER = [
    "--exclude-module",
    "UnityPy",
    "--exclude-module",
    "cv2",
    "--exclude-module",
    "spylls",
    "--exclude-module",
    "fontTools",
    "--exclude-module",
    "numpy",
]
DATA = "TheWitcherAdventureGame_Data"
DLL = "Managed/Assembly-CSharp.dll"
ORIGINAL = {
    assets.UI: "bfc384d5bc4cb816bfbcc800a116fb68307c71a0db5234fb0ddc1922b3627484",
    assets.DECK: "2d299f38eb08f3c2585195b90f7063572fcd3cb53d527146a20e7eedddba735e",
    assets.RES: "05ce7711eff8e38281a9deba7ddd8894fa4edd0c944bfe0c4bf8a62aa1b1da6f",
    DLL: twag_tools.ORIGINAL,
}
ERRORS = (OSError, ValueError, KeyError, IndexError, TypeError, struct.error, OverflowError)
VERIFY = "Закрыйце гульню і праверце цэласнасць файлаў у Steam."
# Гэтыя два файлы дазваляюць пазнаць асобны пераклад 1.0 без метак belloc.
STANDALONE = {
    assets.UI: "677f1c10ed8b54f47b4f019ac968456c3c7609e03b63aff08145e771e76092d6",
    assets.DECK: "cf149eeef5d75723c99d1d54da949c67844886a2b1a302eb0e3ab5ba773c1adc",
}
SWITCH = (
    "Знойдзены файлы асобнага беларусізатара 1.0. Аперацыя спынена.\n"
    "Каб перайсці на belloc, выканайце наступныя крокі.\n"
    "1. Закрыйце гульню.\n"
    "2. У папцы гульні запусціце _TWAG_BE\\unins000.exe і выдаліце асобны пераклад.\n"
    "   Не выдаляйце ўручную папку _TWAG_BE. Калі файла няма, праверце цэласнасць файлаў у Steam.\n"
    "3. Зноў запусціце ўсталёўшчык belloc."
)


def check_path(p):
    return os.path.join(DATA, assets.UI)


def _targets(root):
    files = []
    for name in ORIGINAL:
        path = Path(inside(root, DATA, *name.split("/")))
        if not path.parent.resolve().is_relative_to(Path(root).resolve()):
            raise ValueError("шлях па-за гульнёй")
        t = Target(str(path))
        paths = [t.path, t.orig, t.mark, t.tmp, t.orig + TMP, t.orig + ".tmp", t.mark + TMP]
        if not files:
            paths.extend((writes.journal_path([t]), writes.journal_path([t]) + TMP))
        for item in paths:
            if os.path.islink(item) or (
                os.path.exists(item) and (not os.path.isfile(item) or os.stat(item).st_nlink > 1)
            ):
                raise ValueError("замест файла знойдзена спасылка або папка")
        files.append(t)
    return files


def _recover(files):
    journal = writes.journal_path(files)
    if os.path.exists(journal):
        plan = json.loads(Path(journal).read_bytes())
        expected = {Path(k).name: v for k, v in ORIGINAL.items()}
        if (
            not isinstance(plan, dict)
            or plan.keys() != expected.keys()
            or not all(isinstance(plan[n], dict) and plan[n].get("orig") == h for n, h in expected.items())
        ):
            raise ValueError("пашкоджаны журнал аперацыі")
        for t, h in zip(files, ORIGINAL.values(), strict=True):
            if os.path.exists(t.orig) and sha256(t.orig) != h:
                raise ValueError("пашкоджана рэзервовая копія")
        writes.recover(files, journal, pairs=0)
    return journal


def _check_original(name, source):
    actual = sha256(source) if source.is_file() else None
    if name in STANDALONE and actual == STANDALONE[name]:
        raise SystemExit(SWITCH)
    if actual != ORIGINAL[name]:
        raise ValueError(f"{name} — патрэбны арыгінал са Steam, зборка 1202166")


def _sources(files):
    sources = {}
    for (name, h), t in zip(ORIGINAL.items(), files, strict=True):
        if os.path.exists(t.orig):
            if not os.path.exists(t.mark) or sha256(t.orig) != h:
                raise ValueError(f"{name} — чужая або пашкоджаная копія .orig")
        elif os.path.exists(t.mark):
            raise ValueError(f"{name} — страчана копія .orig")
        if os.path.exists(t.mark) and not re.fullmatch(
            rb"[0-9a-f]{64}(?:\r?\n[0-9a-f]{64})?\r?\n?", Path(t.mark).read_bytes()
        ):
            raise ValueError(f"{name} — пашкоджана метка .bel")
        source = Path(t.source())
        _check_original(name, source)
        sources[name] = source
    return sources


def _objects(sources):
    return {k: assets.Unity(path.read_bytes()) for k, path in sources.items() if k != DLL}


def extract(loc, out=None):
    try:
        files = _targets(loc.game_dir)
        if writes.unfinished(files):
            raise ValueError("спачатку завяршыце ўсталёўку або выдаленне")
        index, _ = strings.collect(_objects(_sources(files)))
        folder = Path(out or loc.source)
        folder.mkdir(parents=True, exist_ok=True)
        for lang, col in (("en", 0), ("pl", 1), ("meta", None)):
            data = {}
            if col is None:
                data = {"steam_buildid": loc.steam_buildid(), "source": "game"}
            else:
                for (table, uid), row in index.items():
                    if row[col]:
                        data.setdefault(table, {})[uid] = row[col]
            with (folder / f"{lang}.json").open("w", encoding="utf-8", newline="\n") as f:
                json.dump(data, f, ensure_ascii=False, indent=1)
    except ERRORS as exc:
        raise SystemExit(f"TWAG: {exc}. {VERIFY}") from exc


def fonts_report(loc, chars=None):
    """Прачытаць сямёрку абноўленых шрыфтоў без запісу ў гульню."""
    objects = _objects(_sources(_targets(loc.game_dir)))
    additions = fonts.additions(objects, {"assets_root": loc.dir})
    for pid in fonts.LAYOUT:
        page = additions[assets.UI if pid == 1123 else assets.DECK][pid]
        name, pos = assets.string(page, 64)
        count = struct.unpack_from("<I", page, pos)[0]
        codes = {struct.unpack_from("<I", page, pos + 4 + i * 40)[0] for i in range(count)}
        missing = set(chars or ()) - codes
        print(f"{name.decode()}: {count}, бракуе {len(missing)}")
        if missing:
            raise SystemExit("Няма знакаў " + "".join(map(chr, sorted(missing))))


def payload(loc):
    hashes = {
        name: {r["key"]: r["src_hash"] for r in rows if r["bel"]}
        for name, rows in tables.load_repo(loc).items()
    }
    return {SECTION: {}, "src_hash": hashes, "assets": list(fonts.FILES)}


def _stage(sources, p, tmp):
    objects = _objects(sources)
    delta, count = strings.changes(objects, p)
    additions = fonts.additions(objects, p)
    fonts.check_places(additions, p["strings"]["places"])
    staged = []
    for name, source in sources.items():
        temp = tmp / Path(name).name
        if name == DLL:
            twag_tools.labels(source, temp)
        else:
            changed = objects.pop(name).rewrite(delta[name], additions.get(name))
            temp.write_bytes(changed.a)
            if temp.read_bytes() != changed.a:
                raise ValueError(f"не супала кантрольнае чытанне {name}")
            del changed
        staged.append(str(temp))
    return staged, count


def apply(game_dir, p, out=None, log=print):
    try:
        files = _targets(game_dir)
        if out:
            dest = _targets(out)
            if writes.unfinished(files) or any(
                Path(a.path).resolve() == Path(b.path).resolve() for a, b in zip(files, dest, strict=True)
            ):
                raise ValueError("праверце журнал або выберыце іншую выходную папку")
        else:
            dest = files
            journal = _recover(files)
        before = writes.file_state(files + dest)
        sources = _sources(files)
        with tempfile.TemporaryDirectory(prefix="belloc-twag-") as tmp:
            staged, count = _stage(sources, p, Path(tmp))
            if writes.file_state(_targets(game_dir) + _targets(out or game_dir)) != before:
                raise ValueError("падчас зборкі файлы змяніліся. Паўтарыце ўсталёўку")
            if out:
                with writes.transaction(dest):
                    for src, target in zip(staged, dest, strict=True):
                        Path(target.path).parent.mkdir(parents=True, exist_ok=True)
                        writes._put(src, target.path)
            else:
                writes.publish(staged, files, journal)
        log(f"TWAG: запісана {count} радкоў. Выберыце Options → Language → Беларуская.")
        return {"strings": count, "stale": 0}
    except ERRORS as exc:
        raise SystemExit(f"TWAG: {exc}. {VERIFY}") from exc


def installed(game_dir, p):
    try:
        files = _targets(game_dir)
        return not writes.unfinished(files) and all(
            t.ours() and os.path.exists(t.orig) and sha256(t.orig) == h
            for t, h in zip(files, ORIGINAL.values(), strict=True)
        )
    except ERRORS:
        return False


def restore(game_dir, p, log=print):
    try:
        files = _targets(game_dir)
        journal = _recover(files)
        if not any(os.path.exists(t.mark) for t in files):
            # Без метак belloc нельга паабяцаць, што гульня ўжо з арыгіналамі.
            for name, t in zip(ORIGINAL, files, strict=True):
                _check_original(name, Path(t.path))
            log("TWAG: пераклад belloc не ўсталяваны.")
            return
        _sources(files)
        writes.remove(files, journal, pairs=0)
        log("TWAG: арыгіналы адноўленыя.")
    except ERRORS as exc:
        raise SystemExit(f"TWAG: {exc}. {VERIFY}") from exc
