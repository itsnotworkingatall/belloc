# SPDX-License-Identifier: GPL-3.0-or-later
"""Назвы месцаў і навучальныя субтытры TWAG. Зборка з уласнага C# на Windows.

python -m belloc.twag_tools рыхтуе залежнасць для распрацоўшчыка.
Усталёўшчык і лаўнчар утрымліваюць свой інструмент. Ад перакладу прыходзіць
толькі тэкст і шрыфты. Файлы з пакета гульні як праграмы не запускаюцца.
"""

import hashlib
import io
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile

from .config import local_root
from .install.target import sha256

BASE = Path(__file__).parent / "engines/twag"
URL = "https://api.nuget.org/v3-flatcontainer/mono.cecil/0.10.4/mono.cecil.0.10.4.nupkg"
PACKAGE = "3451a4a112a81be0bf76b8dc2bca396acdf0455d80c8961e7903ce1fb35c2a9a"
LIB = "Mono.Cecil.dll"
LIB_HASH = "2c91802e6e95afc1d113f486df8c9c03792cb4898da219f0eb212bdd04fb3478"
ORIGINAL = "24c2222556be105e634d8bff6f75c910df07b9f2271f38a9d33e94bc416deb6e"
RESULT = "372e7df474ac3693ac73b08586148fe414cb5bbf3d9b19706031a8151e266ad4"


def _lib(download=False):
    path = Path(local_root(), "tools", "twag", LIB).resolve()
    if path.is_file() and sha256(path) == LIB_HASH:
        return path
    if not download:
        raise ValueError("выканайце python -m belloc.twag_tools для падрыхтоўкі Mono.Cecil")
    with urlopen(URL, timeout=45) as response:
        data = response.read(8 << 20)
    if hashlib.sha256(data).hexdigest() != PACKAGE:
        raise ValueError("не супаў адбітак пакета Mono.Cecil")
    with ZipFile(io.BytesIO(data)) as z:
        dll = z.read("lib/net40/" + LIB)
    if hashlib.sha256(dll).hexdigest() != LIB_HASH:
        raise ValueError("не супаў адбітак Mono.Cecil")
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        new = Path(tmp, LIB)
        new.write_bytes(dll)
        os.replace(new, path)
    return path


def _run(args, cwd):
    try:
        proc = subprocess.run(
            args,
            cwd=cwd,
            capture_output=True,
            check=False,
            timeout=60,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.SubprocessError as exc:
        raise ValueError("не ўдалося апрацаваць назвы месцаў") from exc
    if proc.returncode:
        raise ValueError(f"памылка {Path(args[0]).name}, код {proc.returncode}")


def _compile(folder, dll):
    if sys.platform != "win32":
        raise ValueError("зборка TWAG патрабуе Windows")
    compiler = Path(os.environ["SystemRoot"], "Microsoft.NET/Framework/v4.0.30319/csc.exe")
    helper = folder / "Labels.exe"
    _run(
        [
            compiler,
            "/nologo",
            "/noconfig",
            "/codepage:65001",
            "/optimize+",
            "/r:System.dll",
            "/r:System.Core.dll",
            f"/r:{dll}",
            f"/out:{helper}",
            BASE / "BuildLabels.cs",
        ],
        folder,
    )
    return helper


def bundle_args():
    dll = _lib(download=True)
    helper = _compile(dll.parent, dll)
    manifest = helper.with_suffix(".sha256")
    manifest.write_bytes(sha256(helper).encode("ascii"))
    return [
        arg
        for path in (helper, dll, manifest, BASE / "CECIL-LICENSE.txt")
        for arg in ("--add-data", f"{path}{os.pathsep}tools/twag")
    ]


def labels(source, output):
    """Строга адна пара ўваходнага і выходнага файлаў. Аргументаў з сеткі няма."""
    if sys.platform != "win32":
        raise ValueError("усталёўка TWAG пакуль працуе толькі на Windows")
    if sha256(source) != ORIGINAL:
        raise ValueError("патрэбная арыгінальная бібліятэка Steam 1202166")
    with tempfile.TemporaryDirectory(prefix="belloc-twag-labels-") as tmp:
        folder = Path(tmp)
        if getattr(sys, "frozen", False):
            tools = Path(sys._MEIPASS, "tools", "twag")
            helper = tools / "Labels.exe"
            if sha256(tools / LIB) != LIB_HASH or sha256(helper) != helper.with_suffix(".sha256").read_text(
                encoding="ascii"
            ):
                raise ValueError("пашкоджаны інструмент TWAG. Пераўсталюйце belloc")
        else:
            dll = folder / LIB
            dll.write_bytes(_lib().read_bytes())
            helper = _compile(folder, dll)
        _run([helper, Path(source).resolve(), Path(output).resolve()], folder)
    if sha256(output) != RESULT:
        raise ValueError("праверка назваў і субтытраў не прайшла")


if __name__ == "__main__":
    print(_lib(download=True))
