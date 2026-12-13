"""Лакалізацыя гульняў Liquid Engine, 11 bit studios (engine = "liquid": Frostpunk).

Секцыя "liquid" у game.json:

  pack       "localizations"              — архіў табліц моў <pack>.idx + <pack>.dat у корані гульні
  common     "common"                     — архіў з project.configbin і шрыфтамі (.binfont)
  langs      {"en": "english", …}         — імя табліцы кожнай мовы (<імя>.lang у pack):
                                            source_lang і падказкі (hint_lang, extra_hints)
  slot       {"lang": "Portuguese",       — схаваная мова гульні, якую займае беларуская
              "native": "Беларуская",       (унутранае імя ў project.configbin; табліца
              "name_key": "UI/…/Portuguese",  <lang>.lang), назва ў меню і ключ гэтай назвы
              "fonts_like": "Russian"}      (ва ЎСІХ табліцах), мова-ўзор для правілаў шрыфтоў
  letters    {"і": "i", "ў": "ŭ", …}      — замена літар нашага тэксту ў табліцы гульні:
                                            літар, якіх няма ў шрыфтах (І, Ў), — на падобныя
  fonts      ["fonts/_system.ttf.binfont", …] — шрыфты, у якіх малююцца glyphs
  glyphs     {"ŭ": "уй", "Ŭ": "УЙ"}       — на месца літары-ключа: аснова + дужка ад другой
                                            (binfont.py); так ŭ выглядае як ў
  spare      "þÞŴŵ…"                      — літары, якіх няма ні ў адной мове гульні: іх месца
                                            ў атласе (і запіс, калі няма самой ŭ) можна заняць
  skip       "^\\[NOT USED"             — рэгулярка па тэксце арыгінала: такія радкі
                                            (службовыя, нябачныя) у табліцы не трапляюць
  skip_keys  "^TEST_"                     — тое ж па ключы гульні

Фарматы: archive.py (.idx/.dat, id файла — MurmurHash2 імені, gzip без канца),
langpack.py (табліца мовы: ключ-байты, тэкст UTF-16LE), projectcfg.py (спіс моў і
правілы шрыфтоў), binfont.py (шрыфт: MSDF-атлас і табліца гліфаў). Адна табліца на мову,
~23 тыс. радкоў.

Ключы гульні — шляхі (`UI/Menu/…`, `Generated/DilemmasConfig/Dilemmas/<дылема>/
Entries/<запіс>/Choices/<выбар>/Text`), у якіх ёсць кавалкі англійскага тэксту. Таму ў
CSV ключ — key_hash (16 hex SHA-256 байтаў ключа), а сам ключ гульні — лакальна ў
context.json (`ctx:`): па ім маршрутызуюцца пачкі. Табліцы — па пачатку ключа
(common.table_of): generated/dilemmas, ui/menu, oneliners/…, buildings, technologies…
Пустыя ў арыгінале радкі ў табліцы не трапляюць.

Разметка ўнутры тэксту — захоўваць: `|#color=…|…|#defaultcolor|`, `|#if…|…|#else|…|#endif|`,
`|Point|` і іншыя `|…|` (значкі), `{siteName}` і іншыя `{…}`, `<BR>`, `<HEADER>`, `<NAME>`.

apply (apply.py): табліца slot ← усе ключы арыгінала з нашым тэкстам (дзе яго няма —
арыгінал), назва мовы — ва ўсіх табліцах; project.configbin — slot у спіс моў і правілы
шрыфтоў fonts_like; літары — па letters; у шрыфтах fonts — glyphs. Новыя сціснутыя
файлы дапісваюцца ў канец .dat, у .idx мяняюцца іх запісы: .idx — з .orig і .bel
(Target), .dat — без копіі, у .bel памер арыгінала (AppendTarget, install/target.py).
Шрыфты так нельга (перанесены або з іншай колькасцю гліфаў — гульня вісне): яны
пішуцца на сваё месца ў .dat, таго ж сціснутага памеру (archive.refit), а іх
арыгінальныя байты — у .dat.parts. З out — усе чатыры файлы ў папку, гульня не
чапаецца. Чаму не свае пакеты моў (custom_localizations) —
games/frostpunk/RESEARCH.md.
"""
from .common import NAME, SECTION  # noqa: F401
from .extract import extract  # noqa: F401
from .apply import payload, check_path, apply, restore, installed  # noqa: F401

# усталёўшчык (release.py): толькі стандартная бібліятэка
PYINSTALLER = ["--exclude-module", "UnityPy", "--exclude-module", "cv2", "--exclude-module", "spylls",
               "--exclude-module", "fontTools", "--exclude-module", "PIL", "--exclude-module", "numpy"]
