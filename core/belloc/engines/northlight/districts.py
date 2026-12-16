# SPDX-License-Identifier: GPL-3.0-or-later
"""Замена SVG-назваў раёнаў у рускіх запісах ui.ui Control Resonant."""
import hashlib
from pathlib import Path
import re
import struct
import xml.etree.ElementTree as ET

from ... import payload
from ...install import paths
from ...install.target import Target
from .generic import FormatError, GenericArchive

SCHEMA = 4
TOC = "base-generic.rmdtoc"
_PREFIX = b"uiresources/game/symbols/district_names/"
_TAG = b"\x3f\xb3\x4d\xd3"
_RECORD = b"\x20\x00\x00\x00\xd5\x72\xfc\x1b\x01\x00\x00\x00" + b"\xff" * 8 + _TAG
_SVG = "{http://www.w3.org/2000/svg}"
_ELEMENTS = {_SVG + name for name in "svg g path defs filter feFlood feColorMatrix feOffset feBlend".split()}
_ATTRIBUTES = set(
    "color-interpolation-filters d dx dy fill filter filterUnits flood-opacity height id in in2 "
    "mode result type values viewBox width x y".split()
)


def config(section):
    if "districts" not in section:
        return None
    value = section["districts"]
    if not isinstance(value, dict):
        raise SystemExit("Northlight: няправільны раздзел districts.")
    blob, digest, zones = (value.get(k) for k in ("blob", "ui_sha256", "zones"))
    if not isinstance(blob, str) or not re.fullmatch(r"base-generic-[0-9]{3}\.rmdblob", blob) \
            or not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest) \
            or not isinstance(zones, list) or not zones \
            or any(not isinstance(z, str) or not re.fullmatch(r"zone_[a-z0-9_]+", z) for z in zones) \
            or len(zones) != len(set(zones)):
        raise SystemExit("Northlight: няправільныя налады заставак раёнаў.")
    return value


def assets(settings):
    return [f"districts/{zone}_be.svg" for zone in settings["zones"]]


def targets(root, settings):
    return [Target(paths.inside(root, "data_pack2", "pc", name))
            for name in (TOC, settings["blob"])]


def _read_svg(p, relative, limit):
    try:
        with open(payload.asset(p, relative), "rb") as f:
            svg = f.read(limit + 1)
    except OSError as exc:
        raise SystemExit(f"Northlight: не ўдалося адкрыць заставку {relative}.") from exc
    if len(svg) > limit:
        raise FormatError(f"застаўка {relative} большая за сваё месца ў ui.ui")
    if not svg.startswith(b"<svg") or not svg.rstrip().endswith(b"</svg>") or b"<!" in svg:
        raise FormatError(f"нечаканы SVG: {relative}")
    try:
        root = ET.fromstring(svg)
    except ET.ParseError as exc:
        raise FormatError(f"не ўдалося прачытаць SVG {relative}") from exc
    if root.tag != _SVG + "svg":
        raise FormatError(f"нечаканы корань SVG: {relative}")
    for element in root.iter():
        if element.tag not in _ELEMENTS:
            raise FormatError(f"непадтрыманы элемент SVG: {relative}")
        for key, value in element.attrib.items():
            internal = re.fullmatch(r"url\(#[A-Za-z0-9_.-]+\)", value)
            if key not in _ATTRIBUTES or ("url" in value.lower() and not internal):
                raise FormatError(f"непадтрыманы атрыбут SVG: {relative}")
    return svg


def _replace(ui, settings, p):
    base = ui.find(b"<!doctype html>")
    if base < 0:
        raise FormatError("не знойдзены пачатак рэсурсаў ui.ui")
    for zone, relative in zip(settings["zones"], assets(settings), strict=True):
        name = _PREFIX + f"{zone}/{zone}_ru.svg".encode("ascii")
        signature = name + _TAG
        start = ui.find(signature)
        record = start + len(signature) + 4
        pos = record + len(_RECORD)
        if start < 0 or ui.find(signature, start + 1) != -1 or pos + 16 > len(ui) \
                or ui[record:pos] != _RECORD:
            raise FormatError(f"нечаканы запіс ui.ui для {zone}")
        offset, size = struct.unpack_from("<QQ", ui, pos)
        data_at = base + offset
        old = ui[data_at:data_at + size]
        if len(old) != size or not old.startswith(b"<svg") or not old.rstrip().endswith(b"</svg>"):
            raise FormatError(f"не знойдзены зыходны SVG для {zone}")
        svg = _read_svg(p, relative, size)
        ui[data_at:data_at + len(svg)] = svg
        struct.pack_into("<Q", ui, pos + 8, len(svg))


def stage(root, p, settings, output):
    toc, blob = targets(root, settings)
    name = f"../pc/{settings['blob']}"
    data_dir = Path(toc.path).parent.parent
    out_toc, out_blob = Path(output) / TOC, Path(output) / settings["blob"]
    archive = GenericArchive(data_dir, Path(toc.source()), {name: Path(blob.source())})
    ui, chunks, offset, meta = archive.read_ui()
    if hashlib.sha256(ui).hexdigest() != settings["ui_sha256"]:
        raise SystemExit("Northlight: ui.ui змяніўся. Патрэбна версія перакладу з застаўкамі для гэтай зборкі гульні.")
    _replace(ui, settings, p)
    archive.write_ui(ui, chunks, offset, meta, name, out_toc, out_blob)
    verified = GenericArchive(data_dir, out_toc, {name: out_blob})
    if verified.read_ui()[0] != ui:
        raise FormatError("кантрольнае чытанне ui.ui не супала")
