"""Зборка лаўнчара: zip для гульцоў з запускальнікам і папкай версіі (раскладка — update.py).

    belloc-launcher/
      belloc.exe        запускальнік (stub.py, PyInstaller --onefile, толькі stdlib)
      versions.json     {"current": <версія>, "good": <версія>}
      app-<версія>/     лаўнчар (app.py, PyInstaller --onedir), у ім таксама belloc.exe

Лаўнчар нясе ўсе рухавікі: аргументы PyInstaller — PYINSTALLER з кожнага
engines/<рухавік>/__init__.py; выключаецца толькі тое, што выключаюць усе рухавікі
(напр. spylls — ён патрэбны толькі лінтэру). --onedir, а не --onefile: з Qt, UnityPy і
OpenCV exe важыць пад 200 МБ, і --onefile распакоўваў бы яго пры кожным запуску.

    python launcher/build.py            → local/launcher/belloc-launcher_<версія>.zip

Іконка — icon.ico (16–256 px; белая «b» Bahnschrift Bold на чырвоным #c8102e): у абодвух
exe праз --icon і побач з лаўнчарам для акна (app.ICON).

Праверка зборкі — `app-<версія>/belloc.exe --selftest <шлях> --catalog <файл>` (гл. app.selftest):
усе рухавікі імпартуюцца, акно будуецца, каталог чытаецца. Тое ж робіць аўтаабнаўленне
перад тым, як пераключыцца на новую версію. Зборка запускае яе сама (check) — з пустым
LOCALAPPDATA, як у новага гульца: без кэша вокладак і пакетаў (лаўнчар 0.6 з кэшам
праходзіў праверку, а ў гульцоў — не).
"""
from __future__ import annotations

import importlib
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "core"))
sys.path.insert(0, HERE)

from belloc import engines, oodle, release, retoc  # noqa: E402
import update  # noqa: E402

NAME = "belloc"
# запускальніку патрэбныя json, re, subprocess — усё буйное з stdlib не бярэцца
STUB_EXCLUDES = ("tkinter", "unittest", "pydoc", "email", "http", "xml", "sqlite3", "asyncio", "multiprocessing")


def engine_args() -> list[str]:
    """Аргументы PyInstaller для ўсіх рухавікоў разам."""
    keep, excludes = [], None
    for mod in engines.ENGINES.values():
        args = getattr(importlib.import_module(f"belloc.engines.{mod}"), "PYINSTALLER", [])
        ex, i = set(), 0
        while i < len(args):
            if args[i] == "--exclude-module":
                ex.add(args[i + 1])
            elif args[i].startswith("--"):
                pair = args[i:i + 2]
                if all(pair != keep[j:j + 2] for j in range(0, len(keep), 2)):
                    keep += pair
            i += 2
        excludes = ex if excludes is None else excludes & ex
    return keep + [x for m in sorted(excludes or ()) for x in ("--exclude-module", m)]


def engine_modules() -> list[str]:
    """Усе модулі belloc.engines.* — яўна: рухавік грузіцца па імені з каталога (importlib),
    і --collect-submodules у зборцы з --paths іх не знаходзіць."""
    import pkgutil
    import belloc.engines as pkg
    return [m.name for m in pkgutil.walk_packages(pkg.__path__, "belloc.engines.")]


def build() -> str:
    from games import VERSION
    release.check_lock()                 # тыя ж залежнасці, што ў requirements-release.txt
    oodle.check()                        # лаўнчар нясе ўсе рухавікі, у тым ліку ooz.pyd
    from belloc import twag_tools
    tools = retoc.bundle_args() + twag_tools.bundle_args()
    work = os.path.join(ROOT, "local", "launcher")
    for d in ("dist", "stub"):
        shutil.rmtree(os.path.join(work, d), ignore_errors=True)
    os.makedirs(work, exist_ok=True)
    history = []
    for path in sorted(Path(ROOT, "games").glob("*/CHANGELOG.md")):
        history.extend(["--add-data", str(path) + os.pathsep + "games/" + path.parent.name])
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--onedir", "--windowed",
           "--name", NAME, "--distpath", os.path.join(work, "dist"),
           "--workpath", os.path.join(work, "pyi"), "--specpath", work,
           "--paths", os.path.join(ROOT, "core"), "--paths", HERE,
           *[x for m in engine_modules() for x in ("--hidden-import", m)],
           "--icon", os.path.join(HERE, "icon.ico"),            # exe ў Правадніку і на панэлі задач
           "--add-data", os.path.join(HERE, "icon.ico") + os.pathsep + ".",   # акно (app.ICON)
           "--exclude-module", "tkinter",
           *release.TLS_METADATA, *history, *tools, *engine_args(), os.path.join(HERE, "app.py")]
    print("PyInstaller: лаўнчар…")
    subprocess.run(cmd, check=True, cwd=work, stdout=subprocess.DEVNULL)
    print("PyInstaller: запускальнік…")
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--onefile", "--windowed",
                    "--name", NAME, "--distpath", os.path.join(work, "stub"),
                    "--workpath", os.path.join(work, "pyi-stub"), "--specpath", os.path.join(work, "pyi-stub"),
                    "--icon", os.path.join(HERE, "icon.ico"),
                    *[x for m in STUB_EXCLUDES for x in ("--exclude-module", m)],
                    os.path.join(HERE, "stub.py")], check=True, cwd=work, stdout=subprocess.DEVNULL)
    built = os.path.join(work, "dist", NAME)
    # відэа-плагін OpenCV (30 МБ): cv2 патрэбны толькі для надпісаў на тэкстурах (inpaint)
    for d, _, fs in os.walk(built):
        for f in fs:
            if f.startswith("opencv_videoio_ffmpeg"):
                os.remove(os.path.join(d, f))
    # раскладка, як у ўсталяваным лаўнчары: запускальнік, versions.json, app-<версія>/
    folder = os.path.join(work, "dist", "belloc-launcher")
    os.makedirs(folder)
    os.replace(built, os.path.join(folder, update.app_dir(VERSION)))
    shutil.copyfile(os.path.join(work, "stub", NAME + ".exe"), os.path.join(folder, update.STUB))
    update.write_versions(folder, {"current": VERSION, "good": VERSION})
    size = sum(os.path.getsize(os.path.join(d, f)) for d, _, fs in os.walk(folder) for f in fs)
    zpath = os.path.join(work, f"belloc-launcher_{VERSION}.zip")
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for d, dirs, fs in os.walk(folder):
            dirs.sort()
            for f in sorted(fs):
                p = os.path.join(d, f)
                z.write(p, update.TOP + "/" + os.path.relpath(p, folder).replace(os.sep, "/"))
    print(f"папка: {folder} ({size / 1e6:.0f} МБ)")
    print(f"zip: {zpath} ({os.path.getsize(zpath) / 1e6:.0f} МБ)")
    check(os.path.join(folder, update.app_dir(VERSION)))
    return zpath


def check(app: str):
    """Самаправерка сабранага лаўнчара, як у аўтаабнаўленні (update.selftest), з пустым
    LOCALAPPDATA і каталогам з сеткі; не прайшла — SystemExit (zip не выкладваць)."""
    from belloc import catalog
    print("самаправерка (чысты LOCALAPPDATA)…")
    old = os.environ.get("LOCALAPPDATA")
    with tempfile.TemporaryDirectory(prefix="belloc-clean-", ignore_cleanup_errors=True) as tmp:
        os.environ["LOCALAPPDATA"] = tmp
        try:
            ok, report = update.selftest(app, catalog.CATALOG_URL)
        finally:
            if old is None:
                os.environ.pop("LOCALAPPDATA", None)
            else:
                os.environ["LOCALAPPDATA"] = old
    print(report.rstrip())
    if not ok:
        raise SystemExit("самаправерка не прайшла — гэты zip не выкладваць")
    print("самаправерка: ok")


if __name__ == "__main__":
    build()
