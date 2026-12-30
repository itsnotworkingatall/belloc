"""Логіка лаўнчара без інтэрфейсу: што знойдзена, у якім стане, паставіць, выдаліць.

Тут няма ні input(), ні print(): кансоль (main.py) і акно (app.py) — абалонкі над
гэтымі функцыямі, паведамленні ідуць праз log.
"""
from __future__ import annotations

import datetime
import json
import os
import re
import sys
import tempfile

from belloc import catalog, downloads, engines, epic, steam
from belloc.install import external, paths, state
from belloc.install.process import game_running

VERSION = "0.9.6"               # версія лаўнчара; каталог: "launcher" — навейшы лаўнчар
LABELS = {"none": "не ўсталяваны", "installed": "усталяваны", "unknown": "усталяваны (версія невядомая)",
          "wiped": "зляцеў пасля абнаўлення гульні", "conflict": "канфлікт файлаў"}


NEW_DAYS = 7                    # дзень з'яўлення ў каталогу і наступныя шэсць дзён


class Busy(Exception):
    """Гульня запушчаная — файлы чапаць нельга."""


# ---------------------------------------------------------------- налады лаўнчара

def _old_settings_path() -> str:
    return os.path.join(os.path.dirname(catalog.cache_dir()), "launcher.json")


def settings_path() -> str:
    """launcher.json: папкі гульняў, пазначаныя ўручную. Windows — %LOCALAPPDATA%/belloc,
    Linux — $XDG_CONFIG_HOME/belloc (~/.config/belloc): налады не ў кэшы, які чысцяць."""
    if os.environ.get("LOCALAPPDATA"):
        return _old_settings_path()
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, "belloc", "launcher.json")


def load_settings() -> dict:
    # на Linux налады раней ляжалі ў ~/.cache/belloc — чытаем іх, пакуль няма новых
    for path in (settings_path(), _old_settings_path()):
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
                return data if isinstance(data, dict) else {}
        except OSError:
            continue
        except ValueError:
            return {}
    return {}


def save_json(path: str, data):
    """Пасля перапыненага запісу застанецца ранейшы файл."""
    folder = os.path.dirname(path)
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def save_settings(s: dict):
    save_json(settings_path(), s)


# ---------------------------------------------------------------- спампоўванні

STATS_URL = "https://raw.githubusercontent.com/stopthatnoise/belloc/download-stats/downloads.json"
STATS_LIMIT = 1 << 20


def stats_path() -> str:
    return os.path.join(os.path.dirname(catalog.cache_dir()), "downloads.json")


def cached_stats() -> dict:
    try:
        return downloads.parse(catalog._get(stats_path(), 5, STATS_LIMIT))
    except (OSError, ValueError, RecursionError):
        return {}


def fetch_stats(previous_date: str) -> dict | None:
    data = downloads.parse(catalog._get(STATS_URL, 5, STATS_LIMIT))
    if data["date"] <= previous_date:
        return None
    try:
        save_json(stats_path(), data)
    except OSError:
        pass                        # без кэша лічбы даступныя да канца сеанса
    return data


# Даты першай публікацыі ў catalog.json да з'яўлення поля added. Толькі для сартавання.
FIRST_ADDED = {
    "007-first-light": "2026-11-02", "pony-island": "2026-11-02", "silver-pines": "2026-11-02",
    "indiana-jones-great-circle": "2026-11-04", "probably-stolen": "2026-11-11",
    "battletech": "2026-12-04", "expedition-33": "2026-12-04", "frostpunk": "2026-12-04",
    "control-resonant": "2026-12-12", "how-to-fish": "2026-12-20",
}


def sort_items(items: list[dict], mode: str):
    """Аднолькавыя даты — паводле назвы, невядомыя — у канцы."""
    items.sort(key=lambda i: (i["entry"].get("name", i["id"]).casefold(), i["id"]))
    if mode == "popular":
        items.sort(key=lambda i: i["downloads"] if i.get("downloads") is not None else -1, reverse=True)
    elif mode == "added":
        items.sort(key=lambda i: catalog.iso_date(i["entry"].get("added")) or FIRST_ADDED.get(i["id"], ""),
                   reverse=True)
    elif mode == "date":
        items.sort(key=lambda i: catalog.iso_date(i["entry"].get("date")) or "", reverse=True)
    elif mode == "default":
        def rank(i):
            row = i["row"]
            return 2 if row is None else 0 if action(row) in ("update", "reinstall") else 1
        items.sort(key=rank)


def change_history(gid: str, entry: dict) -> list[tuple[str, str, str]]:
    """Апісанні з падпісанага каталога і падрабязныя запісы з камплекта лаўнчара."""
    releases = {}
    past = entry.get("history")
    for r in [entry, *(past[:50] if isinstance(past, list) else [])]:
        v = r.get("version") if isinstance(r, dict) else None
        if isinstance(v, str) and len(v) <= 32 and catalog.VERSION_RE.fullmatch(v):
            releases.setdefault(v, (catalog.show_date(catalog.iso_date(r.get("date"))), str(r.get("changes") or "")))
    root = getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    path = paths.inside(root, "games", paths.game_id(gid), "CHANGELOG.md")
    try:
        with open(path, encoding="utf-8") as f:
            sections = re.split(r"^## ", f.read(), flags=re.M)[1:]
    except (OSError, UnicodeError):
        sections = []
    for section in sections:
        heading, _, body = section.partition("\n")
        version, _, date = heading.strip().partition(" — ")
        if not catalog.VERSION_RE.fullmatch(version) or catalog.newer(version, entry["version"]):
            continue
        text = re.sub(r"^[-*] ", "• ", re.sub(r"\n +", " ", body.strip()), flags=re.M)
        if text:
            releases[version] = (catalog.show_date(date) or date or releases.get(version, ("", ""))[0], text)
    return [(v, *releases[v]) for v in sorted(releases, key=catalog.version_key, reverse=True)]


# ---------------------------------------------------------------- новыя пераклады

def is_new(entry: dict, today: datetime.date | None = None) -> bool:
    """Пераклад нядаўна з'явіўся ў каталогу (новая версія старога — не навінка)."""
    added = catalog.iso_date(entry.get("added"))
    return bool(added) and ((today or datetime.date.today()) - datetime.date.fromisoformat(added)).days < NEW_DAYS


def seen_news() -> set[str]:
    """Адкрытыя гульцом карткі. Схаваная паласа навінак захоўваецца асобна."""
    seen = load_settings().get("news_seen")
    return {gid for gid in seen if isinstance(gid, str)} if isinstance(seen, list) else set()


def save_seen_news(seen: set[str]):
    s = load_settings()
    s["news_seen"] = sorted(seen)
    save_settings(s)


def news(items: list[dict]) -> list[dict]:
    """Навінкі, якія гулец яшчэ не схаваў: спачатку навейшыя."""
    hidden = load_settings().get("news_hidden")
    hidden = hidden if isinstance(hidden, list) else []
    fresh = [i for i in items if is_new(i["entry"]) and i["id"] not in hidden]
    fresh.sort(key=lambda i: i["entry"].get("name", i["id"]).casefold())
    return sorted(fresh, key=lambda i: i["entry"]["added"], reverse=True)


def hide_news(items: list[dict]):
    """Схаваць гэтыя навінкі; наступныя пакажуцца зноў."""
    s = load_settings()
    old = s.get("news_hidden")
    s["news_hidden"] = sorted({*(old if isinstance(old, list) else []), *(i["id"] for i in items)})
    save_settings(s)


# ---------------------------------------------------------------- пошук гульняў

def store_found() -> bool:
    """Ці ёсць на камп'ютары Steam (хоць адна бібліятэка) або лаўнчар Epic."""
    return any(os.path.isdir(os.path.join(r, "steamapps")) for r in steam.steam_roots()) or epic.installed()


def epic_game(e: dict, installed: dict[str, list[dict]]) -> dict | None:
    """Гэтая гульня сярод усталяваных з Epic. Папка з тым жа namespace, але без файлаў
    гульні (іншая праграма выдання), не падыходзіць."""
    ids = epic.ids(e.get("stores", {}).get("epic"))
    found = installed.get(ids["namespace"], []) if ids else []
    if not catalog.supported(e):
        return found[0] if found else None
    return next((g for g in found if fits(e, g["dir"])), None)


def has_exe(folder: str, exe: str, depth: int = 2) -> bool:
    """Ці ёсць exe гульні ў папцы або на глыбіні да depth (007: Retail/007FirstLight.exe)."""
    for dirpath, dirs, files in os.walk(folder):
        if exe.lower() in (f.lower() for f in files):
            return True
        if os.path.relpath(dirpath, folder).count(os.sep) + 1 >= depth and dirpath != folder:
            dirs[:] = []
    return False


def fits(e: dict, folder: str) -> bool:
    """Ці падобная папка на каталог гэтай гульні: ёсць тое, па чым яе пазнае рухавік
    (check_path), і exe гульні."""
    if not catalog.supported(e):
        return False
    if e["engine"] == external.NAME:
        return external.fits(folder, e)
    if not os.path.exists(os.path.join(folder, engines.get(e["engine"]).check_path(e["probe"]))):
        return False
    return not e.get("exe") or has_exe(folder, e["exe"])


def match_folder(cat: dict, folder: str) -> list[str]:
    """Якім гульням каталога падыходзіць папка, якую пазначыў гулец."""
    return [gid for gid, e in cat.get("games", {}).items() if fits(e, folder)]


def remember(gid: str, folder: str):
    s = load_settings()
    s.setdefault("folders", {})[gid] = folder
    save_settings(s)


def scan(cat: dict, apps: dict | None = None, epic_apps: dict | None = None) -> list[dict]:
    """Гульні з каталога, якія ёсць на камп'ютары: Steam, потым Epic, потым папкі, пазначаныя
    ўручную. Гульня стаіць у дзвюх крамах — паказваем тую, што ў Steam."""
    if epic_apps is None:
        epic_apps = epic.installed_apps() if apps is None else {}       # падстаўны спіс (тэсты) — без Epic
    apps = steam.installed_apps() if apps is None else apps
    manual = load_settings().get("folders", {})
    found = []
    for gid, e in sorted(cat.get("games", {}).items(), key=lambda x: x[1].get("name", x[0])):
        appid = e.get("stores", {}).get("steam")
        in_epic = None
        if appid in apps:
            folder, buildid = apps[appid]["dir"], apps[appid]["buildid"]
        elif in_epic := epic_game(e, epic_apps):
            folder, buildid = in_epic["dir"], None
        elif gid in manual and os.path.isdir(manual[gid]) and fits(e, manual[gid]):
            folder, buildid = manual[gid], steam.buildid(manual[gid], appid)
        else:
            continue
        try:
            found.append(refresh({"id": gid, "entry": e, "appid": appid, "dir": folder,
                                  "buildid": buildid, "supported": catalog.supported(e), "epic": in_epic}))
        except (SystemExit, KeyError, TypeError, AttributeError):
            continue                        # бітая запіс каталога не ламае астатнія гульні
    return found


def others(cat: dict, rows: list[dict]) -> list[dict]:
    """Пераклады з каталога для гульняў, якіх на камп'ютары няма."""
    have = {r["id"] for r in rows}
    return [{"id": gid, "entry": e, "appid": e.get("stores", {}).get("steam")}
            for gid, e in sorted(cat.get("games", {}).items(), key=lambda x: x[1].get("name", x[0]))
            if gid not in have]


def store_url(appid) -> str | None:
    """Старонка гульні ў Steam; appid — толькі лік (каталог правярае тое ж)."""
    return f"https://store.steampowered.com/app/{appid}/" if type(appid) is int and appid > 0 else None


def launch_url(row: dict) -> str | None:
    """Адрас, па якім крама запускае гульню; для папкі, пазначанай уручную, — Steam, калі гульня там ёсць."""
    if row.get("epic"):
        return epic.launch_url(row["epic"])
    appid = row["appid"]
    return f"steam://rungameid/{appid}" if type(appid) is int and appid > 0 else None


def store_page(e: dict) -> tuple[str, str] | None:
    """(назва крамы, старонка гульні): Steam, а калі гульні там няма — Epic."""
    stores = e.get("stores", {})
    url = store_url(stores.get("steam"))
    if url:
        return "Steam", url
    url = epic.page_url((epic.ids(stores.get("epic")) or {}).get("slug"))
    return ("Epic", url) if url else None


def refresh(row: dict) -> dict:
    """Стан перакладу ў гульні — нанова (пасля ўсталёўкі або выдалення)."""
    e = row["entry"]
    if row["supported"] and e["engine"] == external.NAME:
        row["state"], row["mark"] = external.status(row["dir"], row["id"], e)
    elif row["supported"]:
        row["state"], row["mark"] = state.status(row["dir"], engines.get(e["engine"]), e["probe"])
    else:
        row["state"], row["mark"] = "none", state.read(row["dir"])
    return row


def installed_version(row: dict) -> str | None:
    return (row["mark"] or {}).get("version") if row["state"] == "installed" else None


def windows_only(row: dict) -> bool:
    """Рухавік збірае пераклад праграмай для Windows, а мы на іншай сістэме."""
    return (sys.platform != "win32" and row["supported"] and row["entry"]["engine"] != external.NAME
            and getattr(engines.get(row["entry"]["engine"]), "WINDOWS_ONLY", False))


def update_available(row: dict) -> bool:
    v = installed_version(row)
    return bool(v) and catalog.newer(row["entry"]["version"], v)


def action(row: dict) -> str | None:
    """Што прапанаваць: "install", "update", "reinstall" (зляцеў) або None (усё стаіць
    або паставіць тут нельга)."""
    if not row["supported"] or windows_only(row) or row["state"] == "conflict":
        return None
    if row["state"] == "installed":
        return "update" if update_available(row) else None
    return "reinstall" if row["state"] == "wiped" else "install"


def notes(row: dict) -> list[str]:
    """Папярэджанні для гульца."""
    e, out = row["entry"], []
    if not row["supported"]:
        out.append("патрэбна новая версія лаўнчара")
    elif windows_only(row):
        out.append("гэты пераклад пакуль ставіцца толькі на Windows")
    elif row["state"] == "conflict":
        out.append(external.CONFLICT)
    # Зборка пры ўсталёўцы можа быць навейшая за тую, з якой бралі тэкст.
    mark = row.get("mark") if row.get("state") == "installed" else None
    expected = (mark or {}).get("translation_buildid") or e.get("steam_buildid")
    if expected and row["buildid"] and expected != row["buildid"]:
        out.append("версія гульні іншая, чым пры перакладзе — новыя радкі могуць быць неперакладзенымі")
    return out


def launcher_notice(cat: dict | None) -> str | None:
    """«Ёсць новы лаўнчар» для кансолі і акна, калі ў каталогу ён навейшы за гэты."""
    upd = catalog.launcher_update(cat, VERSION)
    if not upd:
        return None
    return f"Ёсць новы лаўнчар {upd['version']} (у вас {VERSION}): {upd['page']}"


def describe(row: dict) -> str:
    """Адзін радок для кансолі."""
    e = row["entry"]
    s = f"{e['name']}: пераклад {LABELS[row['state']]}"
    if row["state"] == "installed":
        s += f" — {installed_version(row)}"
        if update_available(row):
            s += f"; ёсць новая версія {e['version']}"
    elif not windows_only(row) and row["state"] != "conflict":
        s += f"; можна паставіць {e['version']}"
    return s + "".join(f" ({n})" for n in notes(row))


def install(row: dict, log=print, progress=None):
    """Спампаваць пакет (sha256), паставіць, пакінуць метку. Busy — гульня запушчаная."""
    e = row["entry"]
    if not row["supported"]:
        raise SystemExit("Гэты пераклад патрабуе навейшага лаўнчара.")
    if windows_only(row):
        raise SystemExit("Гэты пераклад пакуль ставіцца толькі на Windows.")
    if game_running(e["exe"], row["dir"], row["appid"]):
        raise Busy(f"Зачыніце {e['name']} і паспрабуйце нанова.")
    if e["engine"] == external.NAME:
        if refresh(row)["state"] == "conflict":
            raise SystemExit(external.CONFLICT)
        log(f"Спампоўваю пераклад з рэлізу аўтара. {e['credits']}")
    else:
        log("Атрымліваю пакет перакладу…")
    size = e["package"].get("size")
    last_percent = None

    def received(n):
        nonlocal last_percent
        if type(size) is int and 0 < n <= size:
            percent = n * 100 // size
            if percent != last_percent:
                progress("Спампоўванне", percent)
                last_percent = percent

    if progress:
        progress("Спампоўванне", None)
    pkg = catalog.download(e, catalog.cache_dir(), progress=received if progress else None)
    if e["engine"] == external.NAME:
        if game_running(e["exe"], row["dir"], row["appid"]):
            raise Busy(f"Зачыніце {e['name']} і паспрабуйце нанова.")
        if progress:
            progress("Усталёўка", None)
        external.install(row["dir"], row["id"], e, pkg, catalog.MAX_PACKAGE, catalog.MAX_FILES)
    else:
        if progress:
            progress("Распакоўванне", None)
        p = catalog.open_package(pkg, catalog.unpack_dir(row["id"]))
        if p.get("game_id") != row["id"] or p.get("engine") != e["engine"]:
            raise SystemExit("Пакет перакладу не для гэтай гульні — усталёўка спынена.")
        if progress:
            progress("Усталёўка", None)
        engines.get(p["engine"]).apply(row["dir"], p, None, log)
        state.write(row["dir"], p, "launcher")
    if progress:
        progress("Праверка", None)
    refresh(row)
    if row["state"] != "installed":
        raise SystemExit("Пасля ўсталёўкі не ўдалося пацвердзіць наяўнасць перакладу. Праверце файлы гульні.")
    log(f"Гатова. У гульні выберыце мову «{e['language_name']}».")


def remove(row: dict, log=print, progress=None):
    e = row["entry"]
    if game_running(e["exe"], row["dir"], row["appid"]):
        raise Busy(f"Зачыніце {e['name']} і паспрабуйце нанова.")
    if progress:
        progress("Аднаўленне файлаў", None)
    if e["engine"] == external.NAME:
        if not row["supported"]:
            raise SystemExit("Гэты пераклад патрабуе навейшага лаўнчара.")
        external.remove(row["dir"], row["id"], e)
    else:
        engines.get(e["engine"]).restore(row["dir"], e["probe"], log)
        state.remove(row["dir"])
    refresh(row)
    if row["state"] != "none":
        raise SystemExit("Пасля выдалення засталіся файлы перакладу.")
    log("Гатова: гульня зноў з арыгінальнымі файламі.")
