"""Аўтаабнаўленне лаўнчара і пераезд у сталае месца — без інтэрфейсу (акно — app.py).

Раскладка — і ў zip рэліза (пад belloc-launcher/), і ўсталяванага лаўнчара:

    belloc.exe        запускальнік (stub.py): запускае app-<версія>/belloc.exe з versions.json
    versions.json     {"current": "0.5", "good": "0.5"} — што запускаць і што ўжо запускалася
    app-0.5/          сам лаўнчар (PyInstaller --onedir)

Працуючы exe і яго DLL Windows не дае ні перапісаць, ні выдаліць — таму кожная версія ў
сваёй папцы, а пераключэнне — гэта радок у versions.json. Абнаўленне (prepare):

1. zip з каталога (url, sha256, памер — у падпісаным catalog.json; catalog.download правярае sha256);
2. app-<версія>/ з zip — у app-<версія>.tmp, `belloc.exe --selftest` новай версіі;
3. толькі калі самаправерка прайшла — перайменаванне ў app-<версія>, current = новая версія.

good — версія, якая хоць раз запусцілася (mark_good, з акна): калі current не запусціцца,
запускальнік вяртаецца да good. Захоўваюцца current, good і тая, што працуе зараз (cleanup).

Абнаўляецца сам толькі лаўнчар у сталым месцы — home() у %LOCALAPPDATA% (запіс без правоў
адміністратара); распакаваны абы-дзе прапануе пераехаць (migrate) і робіць ярлыкі.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

from belloc import catalog
from belloc.install import paths

import stub

VERSIONS = "versions.json"
STUB = "belloc.exe"                     # запускальнік у корані
APP_EXE = "belloc.exe"                  # лаўнчар у app-<версія>/
TOP = "belloc-launcher"                 # верхняя папка ў zip рэліза
APP_DIR = re.compile(r"app-(\d+(?:\.\d+)*)")
MAX_UNPACKED = 1 << 30                  # лаўнчар распакаваны (~270 МБ) — з запасам
MAX_FILES = 20000
SELFTEST_TIMEOUT = 240


def app_dir(version: str) -> str:
    if not catalog.VERSION_RE.fullmatch(version):
        raise SystemExit(f"дзіўная версія лаўнчара: {version}")
    return f"app-{version}"


def home() -> str:
    """Сталае месца лаўнчара: %LOCALAPPDATA%/belloc/launcher (побач з launcher.json і packages/)."""
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/.local/share")
    return os.path.join(base, "belloc", "launcher")


def same(a: str, b: str) -> bool:
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def root_of(exe: str | None = None) -> str | None:
    """Корань раскладкі, з якой запушчаны exe (…/app-<версія>/belloc.exe), або None:
    запуск з зыходнікаў або старая раскладка без запускальніка."""
    if exe is None:
        if not getattr(sys, "frozen", False):
            return None
        exe = sys.executable
    folder = os.path.dirname(os.path.abspath(exe))
    root = os.path.dirname(folder)
    if not APP_DIR.fullmatch(os.path.basename(folder)) or not os.path.isfile(os.path.join(root, VERSIONS)):
        return None
    return root


def read_versions(root: str) -> dict:
    try:
        with open(os.path.join(root, VERSIONS), encoding="utf-8") as f:
            d = json.load(f)
        return {k: v for k, v in d.items() if k in ("current", "good")
                and isinstance(v, str) and catalog.VERSION_RE.fullmatch(v)}
    except (OSError, ValueError, AttributeError):
        return {}


def write_versions(root: str, d: dict):
    path = os.path.join(root, VERSIONS)
    with open(path + ".tmp", "w", encoding="utf-8", newline="\n") as f:
        json.dump(d, f)
    os.replace(path + ".tmp", path)


def mark_good(root: str | None, version: str):
    """Гэтая версія запусцілася: запускальнік больш не адкочваецца ад яе."""
    if root is None:
        return
    v = read_versions(root)
    if v.get("good") != version:
        v["good"] = version
        v.setdefault("current", version)
        write_versions(root, v)


def can_update(root: str | None) -> bool:
    """Сам абнаўляецца толькі лаўнчар у сталым месцы."""
    return root is not None and same(root, home())


def ready(root: str | None, version: str) -> bool:
    """Ці гатовая ўжо гэтая версія (спампаваная і правераная раней)."""
    return root is not None and read_versions(root).get("current") == version \
        and os.path.isfile(os.path.join(root, app_dir(version), APP_EXE))


# ---------------------------------------------------------------- zip рэліза

def _members(z: zipfile.ZipFile, version: str) -> tuple[list[zipfile.ZipInfo], zipfile.ZipInfo | None]:
    """Файлы app-<версія>/ і запускальнік з zip; усё астатняе, абсалютныя шляхі, `..`,
    сімвальныя спасылкі і завялікі памер — SystemExit."""
    infos = z.infolist()
    if len(infos) > MAX_FILES or sum(i.file_size for i in infos) > MAX_UNPACKED:
        raise SystemExit("Лаўнчар у zip завялікі пасля распакоўкі.")
    app, stub, prefix = [], None, f"{TOP}/{app_dir(version)}/"
    for i in infos:
        n = i.filename
        if (i.external_attr >> 16) & 0o170000 == 0o120000:
            raise SystemExit(f"дзіўны файл у zip лаўнчара: {n}")
        if n == f"{TOP}/{STUB}":
            stub = i
        elif n.startswith(prefix) and not n.endswith("/"):
            paths.inside("x", *n[len(prefix):].split("/"))          # без `..` і абсалютных шляхоў
            app.append(i)
        elif n not in (f"{TOP}/", f"{TOP}/{VERSIONS}", prefix):
            raise SystemExit(f"дзіўны файл у zip лаўнчара: {n}")
    if not any(i.filename == prefix + APP_EXE for i in app):
        raise SystemExit(f"у zip лаўнчара няма {app_dir(version)}/{APP_EXE}")
    return app, stub


def selftest(folder: str, catalog_src: str) -> tuple[bool, str]:
    """`belloc.exe --selftest` новай версіі: (ці прайшла, яе справаздача)."""
    out = os.path.join(tempfile.mkdtemp(prefix="belloc-selftest-"), "selftest")
    try:
        code = subprocess.run([os.path.join(folder, APP_EXE), "--selftest", out, "--catalog", catalog_src],
                              cwd=folder, timeout=SELFTEST_TIMEOUT,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).returncode
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, f"{type(e).__name__}: {e}"
    try:
        with open(out + ".txt", encoding="utf-8") as f:
            report = f.read()
    except OSError:
        report = "(справаздачы няма)"
    finally:
        shutil.rmtree(os.path.dirname(out), ignore_errors=True)
    return code == 0, report


def prepare(info: dict, root: str, catalog_src: str, log=print, check=selftest) -> str:
    """Спампаваць і праверыць лаўнчар info["version"] (запіс "launcher" каталога) у root;
    вынік — новая версія ў current (запусціцца пры наступным старце або перазапуску)."""
    version = info["version"]
    if ready(root, version):
        return version
    if "package" not in info:
        raise SystemExit("У каталогу няма пакета лаўнчара — толькі старонка рэліза.")
    log(f"Спампоўваю лаўнчар {version}…")
    pkg = catalog.download(info, catalog.cache_dir())
    final = os.path.join(root, app_dir(version))
    tmp = final + ".tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    try:
        with zipfile.ZipFile(pkg) as z:
            app, stub = _members(z, version)
            prefix = f"{TOP}/{app_dir(version)}/"
            for i in app:
                dst = paths.inside(tmp, *i.filename[len(prefix):].split("/"))
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                with z.open(i) as src, open(dst, "wb") as f:
                    shutil.copyfileobj(src, f, 1 << 20)
            stub_data = z.read(stub) if stub is not None else None
        log(f"Правяраю лаўнчар {version}…")
        ok, report = check(tmp, catalog_src)
        if not ok:
            raise SystemExit(f"Новы лаўнчар {version} не прайшоў самаправерку — застаецца гэты.\n{report}")
        shutil.rmtree(final, ignore_errors=True)
        os.replace(tmp, final)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if stub_data is not None:
        _replace_stub(root, stub_data, log)
    v = read_versions(root)
    v["current"] = version
    write_versions(root, v)
    os.remove(pkg)                          # 100 МБ у кэшы больш не патрэбныя
    log(f"Лаўнчар {version} гатовы.")
    return version


def _replace_stub(root: str, data: bytes, log):
    """Новы запускальнік: ён ужо не працуе (выходзіць, як толькі запусціў лаўнчар)."""
    path = os.path.join(root, STUB)
    try:
        with open(path, "rb") as f:
            if f.read() == data:
                return
    except OSError:
        pass
    try:
        with open(path + ".new", "wb") as f:
            f.write(data)
        os.replace(path + ".new", path)
    except OSError as e:
        log(f"  запускальнік не абноўлены ({e}) — працуе стары")


def cleanup(root: str | None, running: str):
    """Выдаліць старыя версіі: застаюцца current, good і тая, што працуе."""
    if root is None:
        return
    v = read_versions(root)
    keep = {app_dir(x) for x in (v.get("current"), v.get("good"), running) if x}
    for n in os.listdir(root):
        p = os.path.join(root, n)
        if os.path.isdir(p) and n not in keep and (APP_DIR.fullmatch(n) or n.endswith(".tmp")):
            shutil.rmtree(p, ignore_errors=True)


def restart(root: str):
    """Запусціць лаўнчар нанова праз запускальнік (ён выбера current); акно потым зачыняецца."""
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen([os.path.join(root, STUB)], cwd=root, creationflags=flags, close_fds=True)


# ---------------------------------------------------------------- пераезд

def migrate(root: str, version: str, dst: str | None = None, log=print, shortcut=None) -> str:
    """Скапіраваць лаўнчар з root (распакаваны zip) у сталае месца і зрабіць ярлыкі.
    Калі там ужо ёсць навейшы — ён і застаецца current. Вынік — папка ў сталым месцы."""
    dst = dst or home()
    if same(root, dst):
        return dst
    os.makedirs(dst, exist_ok=True)
    log(f"Капірую лаўнчар у {dst}…")
    src_app = os.path.join(root, app_dir(version))
    final = os.path.join(dst, app_dir(version))
    if not os.path.isfile(os.path.join(final, APP_EXE)):
        tmp = final + ".tmp"
        shutil.rmtree(tmp, ignore_errors=True)
        shutil.copytree(src_app, tmp)
        shutil.rmtree(final, ignore_errors=True)
        os.replace(tmp, final)
    with open(os.path.join(root, STUB), "rb") as f:
        stub = f.read()
    v = read_versions(dst)
    if not v.get("current") or not catalog.newer(v["current"], version) \
            or not os.path.isfile(os.path.join(dst, app_dir(v["current"]), APP_EXE)):
        v = {"current": version, "good": version}
        _replace_stub(dst, stub, log)
    elif not os.path.exists(os.path.join(dst, STUB)):
        _replace_stub(dst, stub, log)
    write_versions(dst, v)
    (shortcut or make_shortcuts)(os.path.join(dst, STUB), log)
    return dst


def known_folder(guid: str) -> str | None:
    """Папка Windows па FOLDERID (працоўны стол, «Пуск» → Праграмы) — з улікам OneDrive і г.д."""
    import ctypes
    from ctypes import wintypes
    g = _guid(guid)
    out = ctypes.c_wchar_p()
    if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(g), 0, None, ctypes.byref(out)):
        return None
    try:
        return out.value
    finally:
        ctypes.windll.ole32.CoTaskMemFree(out)


DESKTOP = "{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}"
PROGRAMS = "{A77F5D77-2E2B-44C3-A6A2-ABA601054A51}"


def _guid(text: str):
    import ctypes

    class GUID(ctypes.Structure):
        _fields_ = [("a", ctypes.c_ulong), ("b", ctypes.c_ushort), ("c", ctypes.c_ushort),
                    ("d", ctypes.c_ubyte * 8)]
    g = GUID()
    ctypes.oledll.ole32.CLSIDFromString(text, ctypes.byref(g))
    return g


def _shortcut_matches(path: str, target: str) -> bool:
    """GetPath можа вярнуць %SystemDrive% і кароткія імёны 8.3 замест поўнага шляху."""
    if not path:
        return False
    path = os.path.expandvars(path)
    if same(path, target):
        return True
    # Не звяртаемся да сеткавых рэсурсаў з чужога ярлыка.
    drive = os.path.splitdrive(path)[0]
    if len(drive) != 2 or drive.lower() != os.path.splitdrive(target)[0].lower():
        return False
    return same(os.path.realpath(path), os.path.realpath(target))


def write_shortcut(lnk: str, target: str, description: str, *, repair=False):
    """Ярлык .lnk праз IShellLinkW: Юнікод, таму шлях з кірылічным імем карыстальніка не
    губляецца (WScript.Shell запісвае такія шляхі пытальнікамі)."""
    import ctypes
    from ctypes import HRESULT, POINTER, c_void_p, c_wchar_p, wintypes
    from contextlib import contextmanager

    ole32 = ctypes.oledll.ole32

    def call(obj, index, argtypes, *args):
        vtbl = ctypes.cast(obj, POINTER(POINTER(c_void_p))).contents
        return ctypes.WINFUNCTYPE(HRESULT, c_void_p, *argtypes)(vtbl[index])(obj, *args)

    @contextmanager
    def interface(iid, source=None):
        obj = c_void_p()
        if source is None:
            clsid = _guid("{00021401-0000-0000-C000-000000000046}")
            ole32.CoCreateInstance(ctypes.byref(clsid), None, 1, ctypes.byref(_guid(iid)), ctypes.byref(obj))
        else:
            call(source, 0, [c_void_p, POINTER(c_void_p)], ctypes.byref(_guid(iid)), ctypes.byref(obj))
        try:
            yield obj
        finally:
            call(obj, 2, [])                              # Release

    # PROPVARIANT для VT_LPWSTR. Аб'яднанне ўмяшчае два ўказальнікі і на x86, і на x64.
    class PropVariant(ctypes.Structure):
        _fields_ = [("vt", ctypes.c_ushort), ("reserved", ctypes.c_ushort * 3),
                    ("text", c_wchar_p), ("padding", c_void_p)]

    initialized = ctypes.windll.ole32.CoInitializeEx(None, 2) >= 0
    try:
        with interface("{000214F9-0000-0000-C000-000000000046}") as link, \
                interface("{0000010B-0000-0000-C000-000000000046}", link) as pf:
            if repair:
                # IPersistFile.Load без Resolve: не запускаем пошук зніклых файлаў.
                call(pf, 5, [c_wchar_p, wintypes.DWORD], lnk, 2)   # STGM_READWRITE
                path = ctypes.create_unicode_buffer(32768)
                call(link, 3, [c_wchar_p, ctypes.c_int, c_void_p, wintypes.DWORD],
                     path, len(path), None, 4)             # GetPath(SLGP_RAWPATH)
                if not _shortcut_matches(path.value, target):
                    return
            else:
                call(link, 20, [c_wchar_p], target)                              # SetPath
                call(link, 9, [c_wchar_p], os.path.dirname(target))              # SetWorkingDirectory
                call(link, 7, [c_wchar_p], description)                          # SetDescription
                call(link, 17, [c_wchar_p, ctypes.c_int], target, 0)             # SetIconLocation
            with interface("{886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99}", link) as store:  # IPropertyStore
                key = (wintypes.DWORD * 5)()           # PROPERTYKEY = GUID + DWORD
                ctypes.oledll.propsys.PSGetPropertyKeyFromName("System.AppUserModel.ID", ctypes.byref(key))
                if repair:
                    prev = PropVariant()
                    call(store, 5, [c_void_p, c_void_p], ctypes.byref(key), ctypes.byref(prev))
                    try:
                        if prev.vt == 31 and prev.text == stub.APP_ID:
                            return
                    finally:
                        ole32.PropVariantClear(ctypes.byref(prev))
                value = PropVariant(vt=31, text=stub.APP_ID)
                call(store, 6, [c_void_p, c_void_p], ctypes.byref(key), ctypes.byref(value))
                call(store, 7, [])                        # Commit
            call(pf, 6, [c_wchar_p, wintypes.BOOL], lnk, True)
    finally:
        if initialized:
            ctypes.windll.ole32.CoUninitialize()


def make_shortcuts(target: str, log=print, folders: list[str] | None = None, *, repair=False):
    """Пры пераездзе ствараем ярлыкі. Пасля абнаўлення дапаўняем толькі свае, калі яны засталіся."""
    try:
        if folders is None:
            folders = [known_folder(DESKTOP), known_folder(PROGRAMS)]
            if repair and os.environ.get("APPDATA"):
                # Толькі наяўная копія ярлыка. Не замацоўваем і не адмацоўваем нічога за гульца.
                folders.append(os.path.join(os.environ["APPDATA"], "Microsoft", "Internet Explorer",
                                            "Quick Launch", "User Pinned", "TaskBar"))
    except Exception as e:
        log(f"  ярлыкі не зробленыя: {e}")
        return
    for d in folders:
        if not d:
            continue
        try:
            lnk = os.path.join(d, "belloc.lnk")
            if repair and (not os.path.isfile(lnk) or os.path.islink(lnk)):
                continue
            write_shortcut(lnk, target, "belloc — беларускія пераклады гульняў", repair=repair)
        except Exception as e:
            log(f"  ярлык у {d} не зроблены: {e}")
