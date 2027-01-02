# SPDX-License-Identifier: GPL-3.0-or-later
"""Унутраныя ключы месцаў. Парадак супадае з BuildLabels.cs."""

PLACES = [
    ("Ard Carraigh", "[Gray]", 320),
    ("Brokilon", "[Blue]", 250),
    ("Cintra", "[Yellow]", 208),
    ("Dol Blathanna", "[Violet]", 320),
    ("Duén Canell", "[Blue]", 298),
    ("Ellander", "[Violet]", 244),
    ("Jaruga", "[Yellow]", 208),
    ("Kaer Morhen", "[Gray]", 312),
    ("Mahakam", "[Green]", 256),
    ("Maribor", "[Yellow]", 234),
    ("Novigrad", "[Red]", 244),
    ("Oxenfurt", "[Red]", 244),
    ("Rivia", "[Green]", 176),
    ("Shaerrawedd", "[Violet]", 320),
    ("Tretogor", "[Gray]", 258),
    ("Vengerberg", "[Green]", 286),
    ("Wyzima", "[Red]", 212),
]


def sources(direction="{0}"):
    for i, (name, token, _) in enumerate(PLACES):
        yield f"TWAG_Place_{i:02d}", name
        yield f"TWAG_Direction_{i:02d}", direction.replace("{0}", name)
        yield f"TWAG_Banner_{i:02d}", token + name.upper() + token
