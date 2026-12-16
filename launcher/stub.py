"""Запускальнік belloc.exe: запускае лаўнчар з app-<версія>/ па versions.json (гл. update.py).

Толькі стандартная бібліятэка: ён маленькі (--onefile) і амаль не мяняецца. Парадак:
current, потым good, потым астатнія app-* ад навейшай. Версію, якая яшчэ ні разу не
запускалася (current ≠ good), ён пільнуе: калі за WATCH секунд лаўнчар выйшаў з памылкай
і не паспеў пазначыць сябе good — запускае наступную і пераключае на яе current.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time

VERSIONS = "versions.json"
APP_EXE = "belloc.exe"
APP_DIR = re.compile(r"app-(\d+(?:\.\d+)*)")
WATCH = 30
APP_ID = "Belloc.Launcher"             # адзін для запускальніка, акна і ярлыкоў усіх версій


def set_app_id():
    """Windows групуе акно з ярлыком запускальніка, хоць шлях да exe акна мяняецца."""
    if sys.platform == "win32":
        import ctypes
        try:
            ctypes.oledll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
        except OSError:
            pass                       # без групавання лаўнчар усё роўна мусіць запусціцца


def key(v: str) -> tuple:
    return tuple(int(x) for x in v.split("."))


def read(root: str) -> dict:
    try:
        with open(os.path.join(root, VERSIONS), encoding="utf-8") as f:
            d = json.load(f)
        return {k: v for k, v in d.items() if k in ("current", "good") and isinstance(v, str)
                and re.fullmatch(r"\d+(?:\.\d+)*", v)}
    except (OSError, ValueError, AttributeError):
        return {}


def write(root: str, d: dict):
    path = os.path.join(root, VERSIONS)
    try:
        with open(path + ".tmp", "w", encoding="utf-8", newline="\n") as f:
            json.dump(d, f)
        os.replace(path + ".tmp", path)
    except OSError:
        pass


def candidates(root: str) -> list[str]:
    """Версіі па парадку спроб: current, good, астатнія ад навейшай; толькі тыя, што ёсць."""
    v = read(root)
    found = sorted((m.group(1) for n in os.listdir(root) if (m := APP_DIR.fullmatch(n))
                    and os.path.isfile(os.path.join(root, n, APP_EXE))), key=key, reverse=True)
    order = [x for x in (v.get("current"), v.get("good")) if x in found]
    return order + [x for x in found if x not in order]


def launch(root: str, version: str, args: list[str]) -> bool:
    """True — лаўнчар працуе (або нармальна скончыў); False — упаў, не пазначыўшы сябе good."""
    folder = os.path.join(root, f"app-{version}")
    try:
        p = subprocess.Popen([os.path.join(folder, APP_EXE), *args], cwd=folder)
    except OSError:
        return False
    if read(root).get("good") == version:
        return True
    end = time.time() + WATCH
    while time.time() < end:
        if read(root).get("good") == version:
            return True
        code = p.poll()
        if code is not None:
            return code == 0
        time.sleep(0.3)
    return True


def message(text: str):
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, "belloc", 0x10)
    except Exception:
        print(text, file=sys.stderr)


def main(argv: list[str] | None = None, root: str | None = None) -> int:
    set_app_id()
    args = sys.argv[1:] if argv is None else argv
    root = root or os.path.dirname(os.path.abspath(sys.executable if getattr(sys, "frozen", False) else __file__))
    tried = []
    for version in candidates(root):
        if launch(root, version, args):
            if tried:                              # навейшая не запусцілася — больш яе не спрабуем
                write(root, {**read(root), "current": version, "good": version})
            return 0
        tried.append(version)
    message("Лаўнчар belloc не запусціўся" + (f" (спрабаваў {', '.join(tried)})" if tried else
                                             ": побач няма папкі app-<версія>") +
            ".\nСпампуйце яго нанова: https://github.com/stopthatnoise/belloc/releases/latest")
    return 1


if __name__ == "__main__":
    sys.exit(main())
