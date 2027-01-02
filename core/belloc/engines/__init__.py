"""Рухавікі гульняў: імя з game.json → модуль (інтэрфейс — engines/base.py)."""
from __future__ import annotations

import importlib

ENGINES = {
    "northlight": "northlight",
    "unity-localization": "unity_localization",
    "glacier": "glacier",
    "unity-twag": "twag",
    "unity-textasset-csv": "unity_textasset_csv",
    "csv-folder": "csv_folder",
    "seven-days-csv": "seven_days_csv",
    "unreal-locres": "unreal_locres",
    "unreal-iostore": "unreal_iostore",
    "paradox": "paradox",
    "telltale": "telltale",
    "idtech": "idtech",
    "battletech-csv": "battletech_csv",
    "liquid": "liquid",
}


def get(name: str):
    if name not in ENGINES:
        raise SystemExit(f"рухавік «{name}» яшчэ не перанесены; ёсць: {', '.join(ENGINES)}")
    return importlib.import_module(f"{__name__}.{ENGINES[name]}")
