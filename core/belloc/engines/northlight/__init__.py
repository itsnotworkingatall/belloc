# SPDX-License-Identifier: GPL-3.0-or-later
"""Northlight: тэкставыя RMD-пакеты Control Resonant (COTR v3).

Секцыя northlight:
  dir               data_pack2/pc — шлях адносна каталога гульні
  target            ru — моўны слот, які замяняецца
  source            en — крыніца для праверкі адбіткаў арыгінала
  keep_source_keys  ключы, для якіх патрэбны арыгінальны EN замест RU

Патрэбныя пары base-en і base-ru: .rmdtoc + -000.rmdblob.
extract абмяжоўвае табліцы ключамі рускага слота; арыгіналы піша толькі ў local/.
apply замяняе радкі па ключах толькі пры супадзенні src_hash з бягучым EN.
EULA_TEXT і keep_source_keys бяруцца з гульні пры ўсталёўцы, не з пакета.
Target захоўвае арыгіналы як .orig і хэшы выніку як .bel.
Паўторная ўсталёўка выкарыстоўвае сапраўдныя арыгіналы; Steam можа абнавіць іх.
Звычайны збой запісу адкочваецца для абодвух файлаў і іх метак.
Рэжым out піша ў іншую папку і не мяняе гульню. Шрыфты не патчацца.
Залежнасці модуля — толькі стандартная бібліятэка Python.
Графіка і іншыя гульні Northlight пакуль не падтрымліваюцца.
"""
from .adapter import NAME, SECTION, payload, check_path, extract, apply, restore, installed

# Усталёўшчык выкарыстоўвае толькі стандартную бібліятэку.
PYINSTALLER = [
    "--exclude-module", "UnityPy", "--exclude-module", "cv2", "--exclude-module", "spylls",
    "--exclude-module", "fontTools", "--exclude-module", "PIL", "--exclude-module", "numpy",
]
