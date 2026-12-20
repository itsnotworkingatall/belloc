#!/usr/bin/env python3
"""Лінтэр беларускіх перакладаў.

Моўныя праверкі (працуюць на любым беларускім тэксце):
  spell     — невядомыя слоўніку словы з малой літары (патрабуе --dict)
  names     — тое самае, але словы з вялікай літары: уласныя назвы, якіх
              слоўнік не ведае паводле азначэння (--skip names, калі не трэба)
  ruwords   — словы, якія ёсць у рускім слоўніку, але не ў беларускім (патрабуе --ru-dict)
  ruletters — рускія літары (и, щ, ъ)
  rusuffix  — рускія канчаткі (-ть, -тся, -ться)
  ushort    — кандыдаты на памылкі у/ў на стыку слоў
  ortho     — немагчымыя ў беларускім правапісе спалучэнні (ті, ді, рі,
              жі, ші, чі, де, те, ре…, й пасля зычнай, 3+ «о»)
  dash      — звычайны прабел перад працяжнікам «—» (мусіць быць неразрыўны,
              па STYLE.md)
  latin     — лацінскія словы ў перакладзе

Білінгвальныя праверкі (патрабуюць пары арыгінал → пераклад):
  tags         — разыходжанне тэгаў (<b>, <color=...>) паміж арыгіналам і перакладам
  placeholders — разыходжанне плэйсхолдэраў ({0}, %s); фарматары Smart Strings
                 Unity ({0:plural:…}, {0:choose(…):…}) — формы перакладу, не лічацца
  ws           — вядучыя/хвастовыя прабелы не супадаюць з арыгіналам
  endpunct     — канчатковая пунктуацыя не супадае з арыгіналам
  lenratio     — падазроныя суадносіны даўжыні пераклад/арыгінал
  dupes        — аднолькавы арыгінал перакладзены па-рознаму
  untranslated — пераклад супадае з арыгіналам або пусты (іншамоўныя рэплікі,
                 дзе няма ніводнага ангельскага службовага слова, прапускаюцца:
                 «Ah. Bon.» так і мусіць застацца)
  glossary     — тэрмін з гласарыя не знойдзены ў перакладзе (патрабуе --glossary;
                 правярае бачны тэкст; тэрмін унутры даўжэйшай назвы — толькі
                 калі сама назва перададзена не цалкам;
                 з --ink-prefix глядзіць толькі на цела радка, бо ва ўмовах
                 флагаў уласныя назвы наўмысна застаюцца англійскімі;
                 поле "alt" у гласарыі дадае іншыя законныя перадачы тэрміна)
  ui           — цэлы подпіс меню разыходзіцца з секцыяй menu гласарыя
  prefix       — службовая ink-умова ў пачатку радка зменена (патрабуе --ink-prefix)

--paradox (CK3 і іншыя гульні Paradox): placeholders параўноўвае разметку
  [Scope.Func('ключ', 'тэкст')|E], $KEY$, #T … #!, @icon!, \n — у [...]
  першы аргумент у двукоссі (ключ) мусіць супадаць, астатнія (бачны тэкст) — не
  (Glossary('тэкст', 'KEY') — наадварот: ключ — другі);
  слоўныя праверкі глядзяць толькі на бачны тэкст.

--marks CHARS: службовыя знакі, колькасць якіх мусіць супадаць з арыгіналам
  (праверка placeholders; Dispatch: «|^» — разрыў субцітра і вылучэнне).

--tag-re REGEX: што лічыць тэгам замест <…> (Pony Island: <START GAME> і
  <None> — бачны тэкст, тэгі — толькі <color=…>, <b> і пад.).

Фарматы ўваходу:
  --pairs FILE...  JSON {"strings": {арыгінал: пераклад}} або {арыгінал: пераклад}
  --mono FILE...   той жа JSON, але ключы — гэта ID: правяраюцца толькі значэнні
  --text FILE...   звычайны тэкст, правяраецца цалкам (толькі моўныя праверкі)
  --csv FILE...    CSV перакладу; правяраецца слупок --csv-column (па змаўчанні
                   bel), ключом у дакладзе служыць слупок en, калі ён ёсць

Прыклад:
  python -m belloc.lint --pairs local/<гульня>/build/pairs.json \
      --dict local/dicts/be_BY --ru-dict local/dicts/ru_RU --wordlist local/dicts/slovy.txt \
      --glossary games/<гульня>/glossary.json --allow games/<гульня>/lint_allow.txt --report lint_report.md

  python -m belloc.lint --csv local/<гульня>/build/review-*.csv --checks ortho
"""

from __future__ import annotations

import argparse
import csv
import gzip
import shutil
import json
import re
import subprocess
import sys
import unicodedata
from bisect import bisect_right
from collections import Counter, defaultdict
from dataclasses import dataclass

from ..ortho import word_problems
from ..tables import src_hash

CYR_VOWELS = "аеёіоуыэюя"
CYR_VOWELS_ALL = CYR_VOWELS + CYR_VOWELS.upper()
TAG_RE = re.compile(r"<[^<>]+>")
# унутрырадковыя тэгі: стаяць **унутры** слова або фразы, мяжой слова не з'яўляюцца
INLINE_RE = re.compile(r"<\s*/?\s*(?:shy|i|b|em|strong)\s*>", re.I)
# мяккі перанос: яго расстаноўка залежыць ад мовы (у беларускай словы іншай
# даўжыні), таму ў параўнанні тэгаў ён не ўдзельнічае — гэта фарматаванне
SHY_RE = re.compile(r"<\s*/?\s*shy\s*>", re.I)
PLACEHOLDER_RE = re.compile(r"\{[^{}]*\}|%[sdif]")
CYR_WORD_RE = re.compile(r"[А-Яа-яЁёІіЎў][А-Яа-яЁёІіЎў'’-]*")
# лацінскае слова разам з дыякрытыкай: без яе «Dâr» распадалася б
# на «D» і «r» і давала два ілжэспрацоўванні замест аднаго слова
LAT_WORD_RE = re.compile(r"[A-Za-zÀ-ɏ][A-Za-zÀ-ɏ'-]*")
RU_LETTERS_RE = re.compile(r"[иИщЩъЪ]")
RU_SUFFIX_RE = re.compile(r"[А-Яа-яЁёІіЎў]+(?:ть|тся|ться)\b")
SENTENCE_END_RE = re.compile(r"""[.!?…]+[»”"')\]]*(?=\s|$)\s*|\n+""")

MONO_CHECKS = ["spell", "names", "ruwords", "ruletters", "rusuffix", "ushort",
               "ortho", "latin", "dash"]
BI_CHECKS = ["tags", "placeholders", "ws", "endpunct", "lenratio", "dupes",
             "untranslated", "glossary", "ui", "prefix", "gender"]
ALL_CHECKS = MONO_CHECKS + BI_CHECKS


@dataclass
class Segment:
    file: str
    key: str          # ключ у JSON або нумар радка ў тэксце
    src: str | None   # арыгінал (None для монамоўных крыніц)
    dst: str          # беларускі тэкст
    dst_body: str = None  # dst без службовага прэфікса — для слоўных праверак
    src_body: str = None  # тое самае для арыгінала — для праверкі glossary

    def __post_init__(self):
        if self.dst_body is None:
            self.dst_body = self.dst
        if self.src_body is None:
            self.src_body = self.src


# службовы прэфікс ink-радка: умовы флагаў / кідкоў, якія не перакладаюцца
# (.QP3_Folio==1-, DC10 cha-, ROLL1 wis-, .LEVEL<=3-, .Simii's_Hole_Seen==1-).
# Дэфіс ідзе ўшчыльную да ўмовы: «DC10 - ТЭКСТ» з прабелам — гэта ўжо тэкст.
_COND = (r"(?:\.[A-Za-z_][\w.'’]*(?:\s*[=<>!]=?\s*-?[\w.]+)?"
         r"|[A-Z]{2,4}\d+(?:\s+\w+)?)")
INK_PREFIX_RE = re.compile(rf"^{_COND}(?:\s*[&|]{{1,2}}\s*{_COND})*-")

# службовыя токены ў сярэдзіне і ў канцы ink-радка: усталёўка флагаў
# (.NATIONALIST+=1), умовы (.CB_RatGiven==0) і каманды рухавіка
# (PCTrigger Squatting, AddItem Speak_with_Dead, FadeToClear, ADV).
# Флаг з нагрузкай (.SnurreInfo-Інфармацыя_Снурэ) абразаецца да дэфіса:
# нагрузка — гэта тэкст, які перакладаецца і мусіць правярацца.
#
# Ідэнтыфікатары ў радках-апавяшчэннях («Unlock QP6_Ebb» → «Разблакаваць
# QP6_Эб») перакладзены наўмысна — гульня іх не разбірае, гэтак жа робіць
# і рускі мод. Таму правіла ідэнтыфікатара прымае і кірыліцу: такі радок
# не мусіць даваць ніводнай знаходкі. Умовы ў пачатку радка — іншая справа,
# іх правярае check_prefix.
INK_TOKEN_RE = re.compile(r"""
    \.[A-Za-z_][\w.'’]*(?:\s*[-+]?[=<>!]=?\s*-?[\w.]+)?  # .Flag, .Flag+=1, .Flag==0
  | \b[A-Za-z][A-Za-z0-9]*_[\w'’]+                       # QP1_Man, QP6_Эб (гл. ніжэй)
  | (?:\b[A-Z][a-z0-9]+(?:[A-Z][a-z0-9]*)+               # AddItem, FadeToClear
      |\b[A-Z]{2,}[a-z0-9]+\w*                           # PCTrigger, ASIncrease
      |\b[A-Z]{2,}\d*\b                                  # ADV, DIS, SPELL, VOTE
      |\bUnlock(?:ing)?\b)                               # Unlock QP1_Man
    (?:\s+[A-Za-z0-9_'’]+)?                              # аргумент каманды: PCTrigger Praying
  | \b[A-Z]\b                                            # адзіночныя маркеры: Q, R
  | \b\d*[dD]\d+\b                                       # кубікі: 1d6, d20
  | :[A-Za-z]\.?$                                        # хвастовы маркер «:y.»
""", re.X | re.M)


# Paradox (CK3): [Scope.Func(..)|E] — код, акрамя радкоў у '…', што не
# першы аргумент (Concept('key', 'бачны тэкст'), Select_CString(c, 'а', 'б'))
PDX_BRACKET_RE = re.compile(r"\[[^\[\]]*\]")
PDX_QUOTED_RE = re.compile(r"(\(\s*)?'([^']*)'")
PDX_TOKEN_RE = re.compile(r"\$[^$\s]+\$|@[\w-]+!|#[A-Za-z_]+\b|#!|\\n")
PARADOX = False


PDX_CONCEPT_RE = re.compile(r"Concept\(\s*'([^']*)'\s*,\s*'[^']*'\s*\)")
# Glossary('бачны тэкст', 'KEY_GLOSS'): наадварот — бачны першы аргумент, ключ — другі
PDX_GLOSSARY_RE = re.compile(r"Glossary\(\s*'([^']*)'\s*,\s*'([^']*)'\s*\)")
PDX_MOD_RE = re.compile(r"\|[A-Za-z0-9=+%-]*(?=\])")


def pdx_skeleton(block: str) -> str:
    """[..] без бачнага тэксту і без таго, што пераклад мяняе законна:
    [liege|E] ≡ [Concept('liege', 'сюзерэну')|E] (склон паняцця),
    мадыфікатары |E |U |l (рэгістр), прабелы."""
    block = PDX_CONCEPT_RE.sub(r"\1", block)
    block = PDX_GLOSSARY_RE.sub(r"Glossary(\2)", block)
    block = PDX_QUOTED_RE.sub(lambda m: m.group(0) if m.group(1) else "''", block)
    return PDX_MOD_RE.sub("", re.sub(r"\s+", "", block))


def pdx_tokens(text: str) -> list[str]:
    return ([pdx_skeleton(b) for b in PDX_BRACKET_RE.findall(text)]
            + PDX_TOKEN_RE.findall(PDX_BRACKET_RE.sub(" ", text)))


def pdx_body(text: str) -> str:
    def visible(m):
        block = PDX_GLOSSARY_RE.sub(lambda g: f"Glossary(_, '{g.group(1)}')", m.group(0))
        return " ".join(q.group(2) for q in PDX_QUOTED_RE.finditer(block) if not q.group(1))
    return PDX_TOKEN_RE.sub(" ", PDX_BRACKET_RE.sub(lambda m: f" {visible(m)} ", text))


@dataclass
class Finding:
    check: str
    file: str
    key: str
    msg: str
    source_excerpt: str | None = None


def clean_markup(text: str) -> str:
    # Унутрырадковыя тэгі (<shy>, <i>, <b>) выдаляем цалкам, а не прабелам:
    # «Утрымлі<shy>вайце» і «<i>пера</i>прызначыць» — адно слова, і калі паставіць
    # прабел, арфаграфія бачыць два невядомыя «словы» («вайце», «пера»).
    # Блочныя тэгі (<br>, <sprite …>) прабелам замяняем — яны раздзяляюць.
    cleaned = PLACEHOLDER_RE.sub(" ", TAG_RE.sub(" ", INLINE_RE.sub("", text)))
    # Камбайнавыя дыякрытыкі (глітч-тэкст: сапсаваны друк, эфекты) — не літары:
    # для слоўных праверак і падліку даўжыні іх трэба зняць, інакш тэкст
    # разрываецца на кавалкі. Спачатку NFC — каб «й»/«ё», запісаныя асобнымі
    # знакамі, зноў сталі літарамі. Націск (U+0301) пакідаем: гэта нашая
    # свядомая паметка ў тэксце.
    cleaned = unicodedata.normalize("NFC", cleaned)
    return "".join(ch for ch in cleaned
                   if unicodedata.category(ch) != "Mn" or ch == "\u0301")


def excerpt(s: str, limit: int = 70, *, span: tuple[int, int] | None = None) -> str:
    s = s.replace("\n", "⏎")
    if len(s) <= limit:
        return s
    if span and span[1] >= limit:
        focus_start, focus_end = span
        width = max(limit - 2, focus_end - focus_start)
        start = max(0, min((focus_start + focus_end - width) // 2, len(s) - width))
        end = start + width
        return ("…" if start else "") + s[start:end] + ("…" if end < len(s) else "")
    return s[: limit - 1] + "…"


def corresponding_position(source: str, translation: str, position: int) -> int:
    """Прыблізная пазіцыя ў арыгінале паводле сказа або долі ўсяго радка."""
    def boundaries(text):
        return [0, *(m.end() for m in SENTENCE_END_RE.finditer(text) if m.end() < len(text)), len(text)]

    src_bounds = boundaries(source)
    dst_bounds = boundaries(translation)
    if len(src_bounds) != len(dst_bounds):
        return position * len(source) // len(translation)
    index = bisect_right(dst_bounds, position) - 1
    src_start, src_end = src_bounds[index:index + 2]
    dst_start, dst_end = dst_bounds[index:index + 2]
    return src_start + (position - dst_start) * (src_end - src_start) // (dst_end - dst_start)


def word_excerpts(seg: Segment, word: str) -> tuple[str, str | None]:
    translation = clean_markup(seg.dst_body)
    pattern = r"(?<!\w)" + re.escape(word.replace("’", "'")) + r"(?!\w)"
    match = re.search(pattern, translation.replace("’", "'"))
    if not match:
        return excerpt(translation), None
    source_excerpt = None
    if seg.src_body:
        source = clean_markup(seg.src_body)
        position = corresponding_position(source, translation, (match.start() + match.end()) // 2)
        source_excerpt = excerpt(source, 96, span=(position, position + 1))
    return excerpt(translation, span=match.span()), source_excerpt


# ---------------------------------------------------------------- уваход

def load_kv_json(path: str, mono: bool) -> list[Segment]:
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    strings = data.get("strings", data) if isinstance(data, dict) else data
    if not isinstance(strings, dict):
        sys.exit(f"{path}: чакаўся JSON-аб'ект з парамі ключ→значэнне")
    segs = []
    for k, v in strings.items():
        if not isinstance(v, str):
            continue
        segs.append(Segment(path, k, None if mono else k, v))
    return segs


def load_text(path: str) -> list[Segment]:
    segs = []
    with open(path, encoding="utf-8") as f:
        for i, line in enumerate(f, 1):
            if line.strip():
                segs.append(Segment(path, f"радок {i}", None, line.rstrip("\n")))
    return segs


def load_csv(path: str, column: str) -> list[Segment]:
    """CSV перакладу: беларускі слупок — адзін, астатнія (ru, de) не чапаем.

    Ключ для даклада — са слупка `key`, інакш `en`, інакш нумар радка.
    """
    segs = []
    with open(path, encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        if column not in (reader.fieldnames or []):
            sys.exit(f"{path}: няма слупка «{column}» "
                     f"(ёсць: {', '.join(reader.fieldnames or [])})")
        for i, row in enumerate(reader, 2):
            dst = row.get(column) or ""
            if dst.strip():
                key = ((row.get("key") or row.get("en") or "").strip()
                       or f"радок {i}")
                segs.append(Segment(path, key, None, dst))
    return segs


# ---------------------------------------------------------------- hunspell

_SPYLLS: dict[str, object] = {}


def hunspell_unknown(words: set[str], dict_path: str) -> set[str]:
    """Вяртае словы, якіх няма ў слоўніку.

    Праграма hunspell, калі яна ёсць у PATH (Linux), інакш — spylls, порт
    hunspell на чыстым Python (Windows, ставіцца ў .venv з requirements.txt).
    """
    if not words:
        return set()
    if not shutil.which("hunspell"):
        try:
            from spylls.hunspell import Dictionary
        except ImportError:
            sys.exit("няма ні hunspell у PATH, ні spylls (pip install spylls)")
        if dict_path not in _SPYLLS:
            _SPYLLS[dict_path] = Dictionary.from_files(dict_path)
        d = _SPYLLS[dict_path]
        return {w for w in words if not d.lookup(w)}
    proc = subprocess.run(
        ["hunspell", "-l", "-d", dict_path, "-i", "UTF-8"],
        input="\n".join(sorted(words)), capture_output=True, text=True)
    if proc.returncode not in (0, 1):
        sys.exit(f"hunspell -d {dict_path}: {proc.stderr.strip()}")
    return set(proc.stdout.split())


def load_wordlist(path: str) -> set[str]:
    """Дадатковы спіс вядомых словаў: адна форма на радок (можна .gz)."""
    opener = gzip.open if path.endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8") as f:
        return {w.strip().lower().replace("’", "'") for w in f if w.strip()}


def wordlist_knows(word: str, wordlist: set[str]) -> bool:
    """Ці ёсць слова ў спісе — з ростанню на дзве законныя разыходнасці.

    ў → у: гэта пазіцыйны варыянт адной літары, а правільнасць пазіцыі
    правярае асобная праверка ushort, дубляваць яе тут няма сэнсу.
    -аў/-яў: родны склон множнага ліку клясычнага правапісу (мэтаў,
    жыццяў), якога няма ў наркамаўскіх парадыгмах GrammarDB.
    """
    w = word.lower()
    cands = {w, w.replace("ў", "у")}
    for c in list(cands):
        if c.endswith("аў"):
            cands.add(c[:-2] + "а")
        elif c.endswith("яў"):
            cands |= {c[:-2] + "я", c[:-2] + "ё"}
    return any(c in wordlist for c in cands)


class Allowlist:
    def __init__(self):
        self.exact: set[str] = set()
        self.prefixes: set[str] = set()
        self.glossary_stems: set[str] = set()

    def load_file(self, path: str):
        with open(path, encoding="utf-8") as f:
            for line in f:
                w = line.strip().lower().replace("’", "'")
                if not w or w.startswith("#"):
                    continue
                if w.endswith("*"):
                    self.prefixes.add(w[:-1])
                else:
                    self.exact.add(w)

    def add_glossary_stem(self, word: str):
        stem = word.lower().replace("’", "'").rstrip(CYR_VOWELS + "ьй")
        if len(stem) >= 3:
            self.glossary_stems.add(stem)

    def allows(self, word: str, *, include_glossary: bool = True) -> bool:
        w = word.lower().replace("’", "'")
        if w in self.exact or any(w.startswith(p) for p in self.prefixes):
            return True
        return include_glossary and any(w.startswith(p) for p in self.glossary_stems)


# ---------------------------------------------------------------- моўныя праверкі

def check_spell_and_ruwords(segs, be_dict, ru_dict, allow, enabled, wordlist=()):
    """Адзін праход hunspell на ўнікальных словах для spell, names і ruwords."""
    word_locs: dict[str, list[Segment]] = defaultdict(list)
    parts: dict[str, set[str]] = defaultdict(set)  # частка дэфіснага слова → цэлыя словы
    for seg in segs:
        for w in set(CYR_WORD_RE.findall(clean_markup(seg.dst_body))):
            w = w.replace("’", "'").strip("'-")
            if w:
                word_locs[w].append(seg)
    for w in word_locs:
        for part in w.split("-"):
            if part and part != w:
                parts[part].add(w)

    unknown = hunspell_unknown(set(word_locs), be_dict)
    # hunspell разбівае дэфісныя словы (BREAK -) і вяртае іх часткі —
    # прыпісваем такія часткі назад цэлым словам
    for w in list(unknown):
        if w not in word_locs:
            unknown.discard(w)
            unknown.update(parts.get(w, ()))
    unknown = {w for w in unknown if not allow.allows(w)}
    if wordlist:
        unknown = {w for w in unknown if not wordlist_knows(w, wordlist)}

    russian = set()
    if "ruwords" in enabled and ru_dict:
        known_ru = set(unknown) - hunspell_unknown(unknown, ru_dict)
        russian = {w for w in known_ru if not RU_LETTERS_RE.search(w)}

    findings = []
    def emit(check, words):
        # зліваем варыянты рэгістру («АЛЕЕНАЎ»/«Алеенаў») у адзін запіс
        merged: dict[str, list[str]] = defaultdict(list)
        for w in words:
            # кароткае слова, якое сустракаецца ТОЛЬКІ капсам, — гэта
            # абрэвіятура (КС, ПЭ, ГБШ), а не памылка правапісу
            if len(w) <= 4 and w.isupper() \
                    and all(v.isupper() for v in merged_variants[w.lower()]):
                continue
            merged[w.lower()].append(w)
        def freq(lw):
            return sum(len(word_locs[v]) for v in merged[lw])
        for lw in sorted(merged, key=lambda x: (-freq(x), x)):
            variants = sorted(merged[lw], key=lambda v: -len(word_locs[v]))
            ex = word_locs[variants[0]][0]
            context, source_excerpt = word_excerpts(ex, variants[0])
            findings.append(Finding(
                check, ex.file, ex.key,
                f"«{'/'.join(variants)}» ×{freq(lw)} — {context}", source_excerpt))

    def looks_like_name(lw):
        """Слова з вялікай літары, якое ніводнага разу не бачылі з малой.

        Крык капсам («ПОГЛЯДЗІ») не лічыцца: уласная назва мусіць мець
        хоць адно звычайнае напісанне з вялікай літары.
        """
        variants = merged_variants[lw]
        return (any(v[:1].isupper() and not v.isupper() for v in variants)
                and not any(v[:1].islower() for v in variants))

    merged_variants: dict[str, list[str]] = defaultdict(list)
    for w in unknown:
        merged_variants[w.lower()].append(w)

    if "ruwords" in enabled:
        emit("ruwords", russian)
    rest = unknown - russian
    names = {w for w in rest if looks_like_name(w.lower())}
    if "spell" in enabled:
        emit("spell", rest - names)
    if "names" in enabled:
        emit("names", names)
    return findings


def check_ruletters(seg):
    m = RU_LETTERS_RE.search(seg.dst_body)
    if m:
        yield f"літара «{m.group()}» — {excerpt(seg.dst_body[max(0, m.start()-25):m.start()+25])}"


def check_rusuffix(seg, allow):
    for m in RU_SUFFIX_RE.finditer(clean_markup(seg.dst_body)):
        if not allow.allows(m.group()):
            yield f"«{m.group()}» — {excerpt(seg.dst)}"


def check_ushort(seg):
    text = clean_markup(seg.dst_body)
    # «у» пасля слова на галосную (праз прабелы, без знакаў прыпынку) → мусіць быць «ў»
    for m in re.finditer(r"[" + CYR_VOWELS_ALL + r"]\s+(у[а-яёіў'’-]*)\b", text):
        yield f"галосная + «{m.group(1)}» (можа, «ў»?) — {excerpt(text[max(0,m.start()-25):m.end()+15])}"
    # «ў» у пачатку слова не пасля галоснай → мусіць быць «у»
    for m in re.finditer(r"(?<![А-Яа-яЁёІіЎў'’-])[ўЎ][а-яёіў'’-]*", text):
        k = m.start() - 1
        while k >= 0 and text[k].isspace():
            k -= 1
        if k < 0 or text[k] not in CYR_VOWELS_ALL:
            yield f"«{m.group()}» не пасля галоснай (можа, «у»?) — {excerpt(text[max(0,m.start()-25):m.end()+15])}"


def check_ortho(seg, allow):
    text = clean_markup(seg.dst_body)
    for w in CYR_WORD_RE.findall(text):
        if allow.allows(w, include_glossary=False):
            continue
        for msg in word_problems(w):
            yield f"{msg} — {excerpt(seg.dst)}"


def check_latin(segs, allow):
    word_locs: dict[str, list[Segment]] = defaultdict(list)
    for seg in segs:
        # радкі, пакінутыя як ёсць (іншамоўныя рэплікі, назвы), — гэта
        # клопат праверкі untranslated, тут яны далі б сотні дублікатаў
        if seg.src is not None and seg.dst.strip() == seg.src.strip():
            continue
        for w in set(LAT_WORD_RE.findall(clean_markup(seg.dst_body))):
            word_locs[w].append(seg)
    findings = []
    for w in sorted(word_locs, key=lambda w: (-len(word_locs[w]), w)):
        if allow.allows(w):
            continue
        locs = word_locs[w]
        context, source_excerpt = word_excerpts(locs[0], w)
        findings.append(Finding("latin", locs[0].file, locs[0].key,
                                f"«{w}» ×{len(locs)} — {context}", source_excerpt))
    return findings


# ---------------------------------------------------------------- білінгвальныя праверкі

def check_tags(seg):
    # <shy> — мяккі перанос: яго месцы залежаць ад мовы, таму не параўноўваем
    src_tags = Counter(t for t in TAG_RE.findall(seg.src) if not SHY_RE.fullmatch(t))
    dst_tags = Counter(t for t in TAG_RE.findall(seg.dst) if not SHY_RE.fullmatch(t))
    if src_tags != dst_tags:
        missing = list((src_tags - dst_tags).elements())
        extra = list((dst_tags - src_tags).elements())
        parts = []
        if missing:
            parts.append("няма: " + " ".join(missing[:5]))
        if extra:
            parts.append("лішнія: " + " ".join(extra[:5]))
        yield "; ".join(parts)


# працяжнік у сказе пішам з неразрыўным прабелам перад ім (STYLE.md). Звычайны
# прабел з'яўляецца, калі «-» памянялі на «—» ўжо пасля набору, калі радок
# уставілі з іншай крыніцы або калі прабел не з той раскладкі. Нябачны, таму
# лінтэр — адзінае месца, дзе гэта ловіцца. Праверка дзейнічае ўнутры радка:
# працяжнік на пачатку радка (рэпліка дыялогу) не правяраецца — перад ім няма
# тэксту, і неразрыўны прабел там не патрэбны.
DASH_SPACE_RE = re.compile(r"[ \t]\u2014")


def check_dash(seg):
    n = len(DASH_SPACE_RE.findall(seg.dst))
    if n:
        yield (f"{n}× звычайны прабел перад «—» "
               f"(трэба неразрыўны) — {excerpt(seg.dst)}")


# ---------------------------------------------------------------- род (2-я асоба)
# У беларускай, як і ў рускай, прошлы час дзеяслова не мае асобы, толькі род:
# «ты сказаў» (м) / «ты сказала» (ж). Калі галоўная гераіня — жанчына, а ў
# перакладзе стаіць мужчынская форма, гэта памылка, якую не бачыць ні spell,
# ні glossary. Аракул — радок-падказка (звычайна руская): там род заўсёды
# пазначаны. Праверка ўключаецца толькі калі ёсць --hint.
HINT: dict[str, str] = {}
# усе словы перакладу: па іх пазнаём дзеяслоў па пары «-ў» / «-ла»
DST_WORDS: set[str] = set()
# усе словы падказак (ё → е): тое ж для рускага боку, па пары «-л» / «-ла»
HINT_WORDS: set[str] = set()
TY_RE = re.compile(r"(?<![\w-])[Тт]ы(?![\w-])")
# іншыя дзейнікі: калі пасля «ты» бліжэй стаіць «ён», «яна», «я» — гэта не 2-я асоба.
# Рускія формы — для радка-падказкі: без іх «Ты знаешь, она ушла» лічылася б за «ты ушла».
OTHER_SUBJ_RE = re.compile(r"(?<![\w-])(ён|яна|я|яны|яго|ёй|іх|он|она|они|его|ей|их)(?![\w-])",
                           re.I)
# аснова ад дзвюх літар: «была» / «быў», «дала» / «даў» — самыя частыя формы;
# шум (назоўнікі, прыслоўі) адсяваюць _is_past_verb і _hint_verb
HINT_FEM_RE = re.compile(r"(?<![\w-])([А-Яа-яЁё]{2,}(?:ла|лась))(?![\w-])")
HINT_WORD_RE = re.compile(r"(?<![\w-])([А-Яа-яЁё]{3,})(?![\w-])")
DST_MASC_RE = re.compile(r"(?<![\w-])([А-Яа-яЁёіў]{2,}(?:ў|ўся))(?![\w-])")
DST_FEM_RE = re.compile(r"(?<![\w-])([А-Яа-яЁёіў]{2,}(?:ла|лася))(?![\w-])")
# склонавыя канчаткі назоўніка на «-л» / «-ла» (стол, школа): у дзеяслова іх няма
_RU_NOUN_ENDS = ("лу", "лом", "лы", "лой", "лам", "лах", "лами")


def _near_ty(text: str, pos: int, span: int = 70) -> bool:
    """Ці стаіць «ты» побач і ці застаецца яно дзейнікам гэтага дзеяслова.

    Дзеяслоў можа стаяць і да «ты» («Замечала ли ты…»), таму глядзім абодва бакі;
    калі ж «ты» стаіць раней, паміж ім і дзеясловам не павінна быць іншага
    дзейніка («ён», «яна», «я»…).
    """
    lo = max(0, pos - span)
    win = text[lo:pos + span]
    tys = list(TY_RE.finditer(win))
    if not tys:
        return False
    nearest = min(tys, key=lambda m: min(abs(lo + m.start() - pos), abs(lo + m.end() - pos)))
    if lo + nearest.end() <= pos:
        tail = text[lo + nearest.end():pos]
        if OTHER_SUBJ_RE.search(tail):
            return False
    return True


def _is_past_verb(word: str) -> bool:
    """Дзеяслоў прошлага часу пазнаём па пары «-ў» / «-ла» у тэксце перакладу.

    Так адсяваюцца назоўнікі («доказаў», «перагаворшчыкаў»), прыслоўі («зноў»)
    і загадны лад («пастаў»): для іх пары з «-ла» у корпусе няма.
    """
    w = word.lower()
    if w.endswith("ўся"):
        base = w[:-3]
        return (base + "лася") in DST_WORDS
    if w.endswith("ў"):
        base = w[:-1]
        return (base + "ла") in DST_WORDS or (base + "лася") in DST_WORDS
    return False


def _ru(word: str) -> str:
    return word.lower().replace("ё", "е")


def _hint_verb(word: str) -> str:
    """Род рускага дзеяслова прошлага часу ў падказцы: «ж», «м» або «» (не дзеяслоў).

    Як і ў _is_past_verb, дзеяслоў пазнаём па пары ў корпусе падказак: «сказала» —
    калі ёсць «сказал», «смогла» — калі ёсць «смог», «пришла» — калі ёсць «пришел».
    Так адсяваюцца прыслоўі («сначала») і назоўнікі без пары; назоўнік з парай
    («стол» / «стола», «школ» / «школа») выдаюць склонавыя формы («столу», «школы»).
    """
    w = _ru(word)
    if w.endswith("лась"):
        return "ж" if w[:-4] + "лся" in HINT_WORDS else ""
    if w.endswith("лся"):
        return "м" if w[:-3] + "лась" in HINT_WORDS else ""
    if w.endswith("ла"):
        base = w[:-2]
        pair = (base + "л", base, base + "ел")            # сказал, смог, пришел
        sex = "ж"
    elif w.endswith("ел") and w[:-2] + "ла" in HINT_WORDS:  # пришел — пришла
        base, pair, sex = w[:-2], (w[:-2] + "ла",), "м"
    elif w.endswith("л"):
        base, pair, sex = w[:-1], (w + "а",), "м"
    else:                                                 # смог — смогла, умер — умерла
        base, pair, sex = w, (w + "ла",), "м"
    if not any(p in HINT_WORDS for p in pair):
        return ""
    if any(base + end in HINT_WORDS for end in _RU_NOUN_ENDS):
        return ""
    return sex


def check_gender(seg):
    """Кандыдат на памылку роду: у падказцы «ты …-ла», у нас «ты …-ў»."""
    hint = HINT.get(seg.src or "")
    if not hint:
        return
    hint_fem = [m.group(1) for m in HINT_FEM_RE.finditer(hint)
                if _hint_verb(m.group(1)) == "ж" and _near_ty(hint, m.start())]
    hint_masc = [m.group(1) for m in HINT_WORD_RE.finditer(hint)
                 if _hint_verb(m.group(1)) == "м" and _near_ty(hint, m.start())]
    if not hint_fem or hint_masc:
        return
    dst_masc = [m.group(1) for m in DST_MASC_RE.finditer(seg.dst)
                if _near_ty(seg.dst, m.start()) and _is_past_verb(m.group(1))]
    if not dst_masc:
        return
    dst_fem = [m.group(1) for m in DST_FEM_RE.finditer(seg.dst) if _near_ty(seg.dst, m.start())]
    if dst_fem:
        return
    yield (f"род: у падказцы «{hint_fem[0]}» (ж), у нас «{dst_masc[0]}» (м) — "
           f"{excerpt(seg.dst)}")


# Unity {ManualInput:ClimbUp/Display:Up}: подпіс пасля Display: бачыць гулец,
# яго перакладаюць (так зроблена і ў афіцыйным RU) — параўноўваем без яго
DISPLAY_RE = re.compile(r"/Display:[^{}]*(?=\})")
# Smart Strings: {0:plural:крэдыт|крэдыты|крэдытаў} — словы пад лік, сам лік — асобны {0}
SMART_RE = re.compile(r"^\{\w+:(?:plural|choose\([^()]*\)):")
MARKS = ""


def check_placeholders(seg):
    if PARADOX:
        src_ph, dst_ph = Counter(pdx_tokens(seg.src)), Counter(pdx_tokens(seg.dst))
        missing = sorted((src_ph - dst_ph).elements())
        # Select_CString пераклад дадае сам — дзеля роду/склону; не памылка
        extra = [t for t in sorted((dst_ph - src_ph).elements())
                 if not t.startswith("[Select_C")]
        if missing or extra:
            yield f"няма: {missing} | лішняе: {extra}"
        return
    src_ph = Counter(DISPLAY_RE.sub("", p) for p in PLACEHOLDER_RE.findall(seg.src)
                     if not SMART_RE.match(p))
    dst_ph = Counter(DISPLAY_RE.sub("", p) for p in PLACEHOLDER_RE.findall(seg.dst)
                     if not SMART_RE.match(p))
    if src_ph != dst_ph:
        yield (f"арыгінал: {sorted(src_ph.elements())} ≠ "
               f"пераклад: {sorted(dst_ph.elements())}")
    for c in MARKS:
        if seg.src.count(c) != seg.dst.count(c):
            yield f"«{c}»: арыгінал {seg.src.count(c)}, пераклад {seg.dst.count(c)}"


def ws_signature(s: str) -> tuple[str, str]:
    stripped = s.strip()
    if not stripped:
        return ("", "")
    i = s.index(stripped[0])
    return (s[:i], s[i + len(stripped):])


def check_ws(seg):
    src_lead, src_trail = ws_signature(seg.src)
    dst_lead, dst_trail = ws_signature(seg.dst)
    if (src_lead, src_trail) != (dst_lead, dst_trail):
        yield (f"прабелы: арыгінал {src_lead!r}…{src_trail!r}, "
               f"пераклад {dst_lead!r}…{dst_trail!r}")


END_PUNCT_RE = re.compile(r"[.!?…:;,]+$")

def end_punct(s: str) -> str:
    s = TAG_RE.sub("", s).strip().rstrip("«»\"'”“)]")
    s = s.replace("...", "…")
    m = END_PUNCT_RE.search(s)
    return m.group() if m else ""


def check_endpunct(seg):
    sp, dp = end_punct(seg.src), end_punct(seg.dst)
    if sp != dp:
        yield f"{sp or '∅'} → {dp or '∅'} — {excerpt(seg.dst)}"


def check_lenratio(seg):
    src_len = len(clean_markup(seg.src).strip())
    dst_len = len(clean_markup(seg.dst).strip())
    if src_len >= 25 and dst_len:
        ratio = dst_len / src_len
        if ratio < 0.4 or ratio > 2.5:
            yield f"×{ratio:.2f} ({src_len}→{dst_len}) — {excerpt(seg.dst)}"


# скарачэнне стата пасля DC11/ROLL15 дазволена перакладаць (int → інт):
# так робіць і арыгінальны русіфікатар, гульня гэта пераварвае
STAT_WORD_RE = re.compile(r"([A-Z]{2,4}\d+)\s+\w+")


def check_prefix(seg):
    """Службовы ink-прэфікс (умовы флагаў) мусіць застацца без зменаў."""
    m = INK_PREFIX_RE.match(seg.src)
    if not m:
        return
    dm = INK_PREFIX_RE.match(seg.dst)
    src_norm = STAT_WORD_RE.sub(r"\1", m.group())
    dst_norm = STAT_WORD_RE.sub(r"\1", dm.group()) if dm else None
    if src_norm != dst_norm:
        got = dm.group() if dm else excerpt(seg.dst, 40)
        yield f"умова зменена: {m.group()!r} → {got!r}"


# службовыя словы, без якіх ангельскага сказа практычна не бывае: іх
# адсутнасць азначае, што радок і ў арыгінале не ангельскі («Ah. Bon.»,
# «Quis es tu?») і мусіць застацца як ёсць
ENGLISH_FUNC = set("""a an the and or but if is are was were be been am do does did
have has had can could will would shall should may might must not no of to in on at
by for with from into about over you your yours i me my mine we our us he him his
she her hers it its they them their this that these those what who whom which when
where why how all any some more most just like get got go going gone know think
want need let make made take took see saw come came say said tell told there here
""".split())


def check_untranslated(seg):
    if not seg.dst.strip():
        yield "пусты пераклад"
    # у радку без цела перакладаць няма чаго: «SPELL Speak_with_Dead-» —
    # гэта адны службовыя токены (гл. INK_TOKEN_RE)
    elif seg.dst.strip() == seg.src.strip() and CYR_WORD_RE.search(seg.src) is None \
            and LAT_WORD_RE.search(clean_markup(seg.src_body or "")) \
            and LAT_WORD_RE.search(clean_markup(seg.src)):
        words = {w.lower() for w in LAT_WORD_RE.findall(clean_markup(seg.src))}
        if words & ENGLISH_FUNC:
            yield f"пераклад ідэнтычны арыгіналу — {excerpt(seg.dst)}"


def check_dupes(segs):
    groups: dict[str, dict[str, Segment]] = defaultdict(dict)
    for seg in segs:
        if seg.src is None:
            continue
        norm = " ".join(seg.src.split())
        # прабелы і пераносы, як і ў арыгінале, не лічацца: субцітры
        # пераносяць радок там, дзе дыялог яго не пераносіць
        groups[norm].setdefault(" ".join(seg.dst.split()), seg)
    findings = []
    for norm, variants in groups.items():
        if len(variants) > 1:
            ex = next(iter(variants.values()))
            vlist = " ⇄ ".join(f"«{excerpt(v, 50)}»" for v in list(variants)[:4])
            findings.append(Finding("dupes", ex.file, ex.key,
                                    f"«{excerpt(norm, 50)}»: {vlist}"))
    return findings


def ui_label(text: str) -> str:
    """Увесь подпіс без разметкі, незалежна ад рэгістра і пераносаў."""
    # Сума з назвай валюты пасля выдалення колькасці выглядала б як пункт меню.
    if PLACEHOLDER_RE.search(text):
        return ""
    return " ".join(clean_markup(text).split()).casefold()


def ui_from_hashes(loc, labels):
    """Без extract пазнаём толькі дакладныя хэшы вядомых варыянтаў подпісу."""
    from ..tables import expand, from_original, load_repo

    known = {src_hash(s): s for label in labels
             for s in (label, label.lower(), label.upper(), label.title(), label.capitalize())}
    pat = from_original(loc.raw.get("from_original"))
    for table, rows in load_repo(loc).items():
        for r in rows:
            src = known.get(r["src_hash"])
            if src and r["bel"].strip():
                yield Segment(table, r["key"], src, expand(r["bel"], src, pat))


def check_ui(seg, info, locations):
    """Адзін арыгінал можа мець розныя значэнні нават у адной пачцы."""
    rows = locations.get(seg.src) if locations else None
    for table, key, bel in rows or [(seg.file, seg.key, seg.dst)]:
        override = info.get("by_key", {}).get(f"{table}/{key}")
        expected = [override] if override else [info["bel"], *info.get("alt", [])]
        if ui_label(bel) not in map(ui_label, expected):
            msg = f"«{excerpt(seg.src)}» → чакаецца «{expected[0]}» — {excerpt(bel)}"
            yield Finding("ui", table, key, msg)


def _strings(value) -> list[str]:
    """Спіс непустых радкоў з поля гласарыя; іншае (радок, null) — пусты спіс.

    Радок замест спісу інакш разабраўся б на асобныя літары, і кожная стала б
    «асновай» (праверка заўсёды праходзіла б) ці «назвай» (спрацоўвала б усюды).
    """
    return [v for v in value if isinstance(v, str) and v.strip()] if isinstance(value, list) else []


def load_glossary(path: str, *, menu=None) -> tuple[list[tuple[str, str, list[str], dict[str, str], list[str]]], list[str]]:
    """Вяртае (тэрміны для праверкі glossary, усе беларускія значэнні).

    Правяраюцца толькі адназначныя ўласныя назвы. У белы спіс ідуць
    асновы з усіх артыкулаў. Праверка ortho ўлічвае толькі ручныя
    выключэнні, бо памылка можа быць і ў канчатку знаёмай назвы.
    """
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    terms, all_bel = [], []
    for cat, entries in data.items():
        if cat.startswith("_") or not isinstance(entries, dict):
            continue
        # Подпісы кнопак не шукаем у сказах і не дадаём у белы спіс арфаграфіі.
        if cat == "menu":
            if menu is not None:
                menu.update(entries)
            continue
        for en, info in entries.items():
            bel = info.get("bel") if isinstance(info, dict) else info
            if not isinstance(bel, str) or not bel:
                continue
            all_bel.append(bel)
            # «alt» — іншыя законныя перадачы тэрміна (Coast War →
            # Берагавая вайна): іх асновы таксама лічацца за трапленне
            info = info if isinstance(info, dict) else {}
            alt = _strings(info.get("alt"))
            # «aliases» — іншыя напісанні назвы ў арыгінале (Motele, Motol):
            # любое з іх у арыгінале патрабуе тэрміна ў перакладзе. Як і ключ,
            # з малой літары — агульнае слова (motel), а не назва; пісьменствы
            # без рэгістру (іўрыт) праходзяць
            aliases = [a for a in _strings(info.get("aliases")) if not a[:1].islower()]
            all_bel += alt
            # крыжаваныя спасылкі («гл. …»), агульныя словы (з малой літары)
            # і запісы з некалькімі варыянтамі перакладу не правяраюцца
            if not en[:1].isupper() or bel.startswith("гл.") or "1)" in bel:
                continue
            overrides = info.get("lint_overrides", {})
            terms.append((en, bel, alt, overrides if isinstance(overrides, dict) else {}, aliases))
    return terms, all_bel


def strip_stress(s: str) -> str:
    """Здымае знак націску, не чапаючы й/ў/ё.

    Поўны NFD раскладаў бы і іх (й → и + брэве, ё → е + дыярэзіс), таму
    прыбіраем толькі камбінавальныя акут і гравіс.
    """
    return unicodedata.normalize("NFC", s.replace("́", "").replace("̀", ""))


def fold(s: str) -> str:
    """Форма для пошуку асновы ў тэксце: без націску і з ў → у.

    «ў» — пазіцыйны варыянт «у» (Узбярэжжа → на Ўзбярэжжы), таму пры
    супастаўленні асноў літары трэба лічыць за адну.
    """
    return strip_stress(s).replace("ў", "у").replace("Ў", "У")


def glossary_stem(word: str) -> str:
    """Аснова для пошуку ў тэксце — з запасам на чаргаванні зычных.

    Апошняя зычная адкідаецца (азгаліст → азгаліс), бо ў вытворных яна
    чаргуецца: азгалі[сц]кі, Норві[ч]ак. Кароткія словы застаюцца цэлымі.
    """
    stem = word.rstrip(CYR_VOWELS + CYR_VOWELS.upper() + "ьй")
    if len(stem) < 3:
        return word.lower()
    return (stem[:-1] if len(stem) > 5 else stem).lower()


def compile_glossary(terms):
    compiled = []
    for en, bel, alt, *rest in terms:
        overrides = rest[0] if rest else {}
        # en_re — адзінае месца, дзе вырашаецца, якія напісанні ў арыгінале
        # азначаюць тэрмін: ключ, «aliases» і тое ж КАПСАМ (загалоўкі, крыкі,
        # інтэрфейс). Таму ўкладзеныя назвы і lint_overrides працуюць для іх
        # без асобных правілаў. Пісьменствы без рэгістру не мяняюцца.
        names = [n for n in (en, *(rest[1] if len(rest) > 1 else [])) if n]
        names += [n.upper() for n in names if n.upper() != n]
        # Даўжэйшае напісанне першым: інакш «Ono» перахапіла б «Ono Puncho»
        # і назва накрыла б менш тэксту.
        names = sorted(dict.fromkeys(names), key=len, reverse=True)
        en_re = re.compile(r"\b(?:" + "|".join(map(re.escape, names)) + r")\b")
        variants = [stems for variant in [bel, *alt]
                    if (stems := [glossary_stem(w) for w in CYR_WORD_RE.findall(fold(variant))])]
        compiled_overrides = {
            source: (variant, re.compile(r"(?<!\w)" + re.escape(fold(variant).lower()) + r"(?!\w)"))
            for source, variant in overrides.items()
            if isinstance(variant, str) and variant.strip()
        }
        compiled.append((en, bel, en_re, variants, compiled_overrides))
    return compiled


def matching_glossary_terms(source, compiled):
    """Тэрміны арыгінала: ([самастойныя], {укладзены: назвы, што яго накрываюць}) — індэксы.

    Тэрмін, які сустрэўся і ўнутры назвы, і асобна, лічыцца самастойным.
    """
    spans = [
        (match.start(), match.end(), index)
        for index, (_, _, pattern, _, _) in enumerate(compiled)
        for match in pattern.finditer(source)
    ]
    # Пры аднолькавым пачатку даўжэйшая назва ідзе першай.
    spans.sort(key=lambda span: (span[0], -span[1]))
    matched, nested = set(), defaultdict(set)
    covered_until, cover = 0, None
    for _, end, index in spans:
        if end > covered_until:
            matched.add(index)
            covered_until, cover = end, index
        else:
            nested[index].add(cover)
    return sorted(matched), {i: covers for i, covers in sorted(nested.items()) if i not in matched}


def check_glossary(seg, compiled):
    # радок, наўмысна пакінуты па-ангельску, — гэта знаходка untranslated,
    # а не разыходжанне з гласарыем
    if seg.dst.strip() == seg.src.strip():
        return
    # службовыя ink-умовы (.Snell==0-) змяшчаюць уласныя назвы, якія
    # наўмысна НЕ перакладаюцца — правяраем толькі цела радка
    src_text = clean_markup(seg.src_body)
    dst_text = clean_markup(seg.dst_body)
    # Асновы шукаем і ў тэксце з разметкай: у падстаноўках бываюць бачныя словы
    # ({0:plural:крэдыт|крэдыты|крэдытаў}), якія clean_markup выкідае.
    dst_low = fold(f"{dst_text}\n{seg.dst_body}").lower()
    source_id = None

    def check(index):
        """(чаканы выраз або None, ці перададзены тэрмін цалкам)."""
        nonlocal source_id
        en, bel, en_re, variants, overrides = compiled[index]
        if overrides:
            if source_id is None:
                source_id = "hash:" + src_hash(seg.src)
            override = overrides.get(seg.src_body) or overrides.get(source_id)
            if override is not None:
                bel, variant_re = override
                if variant_re.search(dst_low):
                    return None, True
                return (None, True) if en_re.search(dst_text) else (bel, False)
        # Назву, пакінутую лацінкай, шукаем цэлым словам па-за разметкай.
        if not variants or en_re.search(dst_text):
            return None, True
        if any(all(st in dst_low for st in stems) for stems in variants):
            return None, True
        # Частка асноў не знаходзіцца і ў правільным перакладзе (шахта → шахце),
        # таму для самой назвы хапае аднаго слова.
        return (None if any(st in dst_low for stems in variants for st in stems) else bel), False

    def finding(index, bel):
        # Называем напісанне, знойдзенае ў арыгінале: «Motol (Motele)», «ANNA (Anna)».
        en = compiled[index][0]
        found = compiled[index][2].search(src_text)
        name = en if found is None or found.group() == en else f"{found.group()} ({en})"
        return f"«{name}» → чакаецца «{bel}» — {excerpt(seg.dst)}"

    matched, nested = matching_glossary_terms(src_text, compiled)
    partial = set()
    for index in matched:
        bel, whole = check(index)
        if bel is not None:
            yield finding(index, bel)
        elif not whole:
            partial.add(index)
    # Назва супала толькі часткова («Children's Mine» → «вугальная шахта») —
    # укладзены ў яе тэрмін правяраем асобна.
    for index, covers in nested.items():
        if covers & partial:
            bel, _ = check(index)
            if bel is not None:
                yield finding(index, bel)


# ---------------------------------------------------------------- запуск

def main(*, locations=None, ui_repo=None):
    ap = argparse.ArgumentParser(
        description="Лінтэр беларускіх перакладаў",
        formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    ap.add_argument("--pairs", nargs="*", default=[], metavar="FILE",
                    help="JSON: ключ = арыгінал, значэнне = пераклад")
    ap.add_argument("--mono", nargs="*", default=[], metavar="FILE",
                    help="JSON: ключ = ID, правяраюцца толькі значэнні")
    ap.add_argument("--text", nargs="*", default=[], metavar="FILE",
                    help="звычайны тэкставы файл")
    ap.add_argument("--csv", nargs="*", default=[], metavar="FILE",
                    help="CSV перакладу: правяраецца слупок --csv-column")
    ap.add_argument("--csv-column", default="bel", metavar="NAME",
                    help="слупок CSV з беларускім тэкстам (па змаўчанні bel)")
    ap.add_argument("--dict", dest="be_dict", metavar="PATH",
                    help="шлях да беларускага hunspell-слоўніка (без пашырэння)")
    ap.add_argument("--ru-dict", metavar="PATH",
                    help="шлях да рускага hunspell-слоўніка (для ruwords)")
    ap.add_argument("--wordlist", metavar="FILE",
                    help="дадатковы спіс вядомых беларускіх формаў "
                         "(адна на радок, можна .gz) — да hunspell-слоўніка")
    ap.add_argument("--glossary", action="append", default=[], metavar="FILE",
                    help="гласарый JSON (можна некалькі: ад агульнага да лакальнага)")
    ap.add_argument("--allow", nargs="*", default=[], metavar="FILE",
                    help="белы спіс словаў (адзін на радок, * у канцы = прэфікс)")
    ap.add_argument("--ink-prefix", action="store_true",
                    help="радкі ink змяшчаюць службовыя токены (.Flag==1-, "
                         "DC10 cha-, PCTrigger Praying, ADV, 1d6): выкідаць іх "
                         "перад слоўнымі праверкамі і праверкай glossary, "
                         "а ўмову ў пачатку радка яшчэ і правяраць (prefix)")
    ap.add_argument("--paradox", action="store_true",
                    help="разметка Paradox (CK3): [..], $..$, #..#!, @..! — "
                         "параўноўваць як плэйсхолдары і не лічыць словамі")
    ap.add_argument("--tag-re", metavar="REGEX",
                    help="рэгулярны выраз тэга (па змаўчанні <[^<>]+>); "
                         "астатняе ў <…> — бачны тэкст")
    ap.add_argument("--marks", default="", metavar="CHARS",
                    help="знакі, колькасць якіх мусіць супадаць з арыгіналам "
                         "(праверка placeholders; Dispatch: «|^»)")
    ap.add_argument("--hint", metavar="FILE",
                    help="JSON {\"strings\": {арыгінал: падказка}} — радкі іншай "
                         "мовы (звычайна рускай) для праверкі gender")
    ap.add_argument("--checks", metavar="LIST",
                    help="запусціць толькі гэтыя праверкі (праз коску)")
    ap.add_argument("--skip", metavar="LIST", default="",
                    help="прапусціць гэтыя праверкі (праз коску)")
    ap.add_argument("--report", metavar="FILE", help="запісаць поўны markdown-даклад")
    ap.add_argument("--max-print", type=int, default=15,
                    help="колькі знаходак кожнай праверкі паказваць у кансолі")
    args = ap.parse_args()

    if ui_repo is not None:
        if args.checks != "ui":
            sys.exit(f"{ui_repo.id}: спачатку extract. Без тэксту даступна толькі --checks ui")
        print("Без extract: толькі дакладныя хэшы подпісаў меню ў асноўных варыянтах рэгістра.")
    elif not (args.pairs or args.mono or args.text or args.csv):
        ap.error("трэба хаця б адзін уваходны файл "
                 "(--pairs / --mono / --text / --csv)")

    if args.tag_re:
        global TAG_RE
        TAG_RE = re.compile(args.tag_re)

    global MARKS
    MARKS = args.marks
    enabled = set(args.checks.split(",")) if args.checks else set(ALL_CHECKS)
    enabled -= set(filter(None, args.skip.split(",")))
    if not args.be_dict:
        enabled -= {"spell", "names", "ruwords"}
    if not args.ru_dict:
        enabled -= {"ruwords"}
    if not args.glossary:
        enabled -= {"glossary", "ui"}
    if not args.ink_prefix:
        enabled -= {"prefix"}
    if args.hint:
        try:
            with open(args.hint, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError) as e:
            sys.exit(f"{args.hint}: не чытаецца JSON ({e})")
        strings = data.get("strings", data) if isinstance(data, dict) else {}
        HINT.update({k: v for k, v in strings.items() if isinstance(v, str) and v.strip()})
    if not HINT:
        enabled -= {"gender"}

    segs: list[Segment] = []
    for p in args.pairs:
        segs += load_kv_json(p, mono=False)
    for p in args.mono:
        segs += load_kv_json(p, mono=True)
    for p in args.text:
        segs += load_text(p)
    for p in args.csv:
        segs += load_csv(p, args.csv_column)
    if args.ink_prefix:
        def strip_service(text: str) -> str:
            return INK_TOKEN_RE.sub(" ", INK_PREFIX_RE.sub("", text, count=1))
        for seg in segs:
            seg.dst_body = strip_service(seg.dst)
            if seg.src is not None:
                seg.src_body = strip_service(seg.src)
    if args.paradox:
        global PARADOX
        PARADOX = True
        for seg in segs:
            seg.dst_body = pdx_body(seg.dst_body)
            if seg.src is not None:
                seg.src_body = pdx_body(seg.src_body)

    allow = Allowlist()
    for path in args.allow:
        allow.load_file(path)
    glossary = []
    menu = {}
    if args.glossary:
        by_en, all_bel = {}, []
        for path in args.glossary:          # аднолькавы тэрмін у наступным слоі перамагае
            t, b = load_glossary(path, menu=menu)
            by_en.update((term[0], term) for term in t)
            all_bel += b
        if "glossary" in enabled:
            glossary = compile_glossary(list(by_en.values()))
        for bel in all_bel:
            # націск разрэзаў бы слова напалам, таму спачатку strip_stress
            for w in CYR_WORD_RE.findall(strip_stress(bel)):
                allow.add_glossary_stem(w)

    if ui_repo is not None:
        segs.extend(ui_from_hashes(ui_repo, menu))
    bi_segs = [s for s in segs if s.src is not None]
    menu = {ui_label(k): v for k, v in menu.items()} if "ui" in enabled else {}
    findings: list[Finding] = []

    if "gender" in enabled:
        # слоўнік усіх формаў перакладу — каб адрозніць дзеяслоў ад назоўніка
        for seg in segs:
            DST_WORDS.update(w.lower() for w in CYR_WORD_RE.findall(clean_markup(seg.dst)))
        # і слоўнік формаў падказак — тое ж для рускага боку
        for text in HINT.values():
            HINT_WORDS.update(_ru(w) for w in CYR_WORD_RE.findall(clean_markup(text)))

    if enabled & {"spell", "names", "ruwords"}:
        wordlist = load_wordlist(args.wordlist) if args.wordlist else set()
        findings += check_spell_and_ruwords(
            segs, args.be_dict, args.ru_dict, allow, enabled, wordlist)
    if "latin" in enabled:
        findings += check_latin(segs, allow)
    if "dupes" in enabled:
        findings += check_dupes(bi_segs)

    per_seg_mono = {"ruletters": check_ruletters,
                    "rusuffix": lambda s: check_rusuffix(s, allow),
                    "ushort": check_ushort,
                    "ortho": lambda s: check_ortho(s, allow),
                    "dash": check_dash}
    per_seg_bi = {"tags": check_tags, "placeholders": check_placeholders,
                  "ws": check_ws, "endpunct": check_endpunct,
                  "lenratio": check_lenratio, "untranslated": check_untranslated,
                  "prefix": check_prefix, "gender": check_gender}

    for seg in segs:
        for name, fn in per_seg_mono.items():
            if name in enabled:
                for msg in fn(seg):
                    findings.append(Finding(name, seg.file, seg.key, msg))
    for seg in bi_segs:
        # Для цэлага подпісу дзейнічае рашэнне меню, нават калі ў гульні
        # ёсць аднайменны тэрмін (напрыклад, назва валюты).
        info = menu.get(ui_label(seg.src)) if menu else None
        if info:
            findings.extend(check_ui(seg, info, locations))
        elif "glossary" in enabled:
            for msg in check_glossary(seg, glossary):
                findings.append(Finding("glossary", seg.file, seg.key, msg))
        for name, fn in per_seg_bi.items():
            if name in enabled:
                for msg in fn(seg):
                    findings.append(Finding(name, seg.file, seg.key, msg))

    # ---- вывад
    by_check: dict[str, list[Finding]] = defaultdict(list)
    for f in findings:
        by_check[f.check].append(f)

    order = [c for c in ALL_CHECKS if c in by_check]
    print(f"Сегментаў: {len(segs)} ({len(bi_segs)} з арыгіналам). "
          f"Знаходак: {len(findings)}\n")
    for check in order:
        items = by_check[check]
        print(f"── {check}: {len(items)}")
        for f in items[: args.max_print]:
            source = f.source_excerpt or f.key[:50]
            print(f"   [{source!r}] {f.msg}")
        if len(items) > args.max_print:
            print(f"   … і яшчэ {len(items) - args.max_print} (гл. --report)")
        print()

    if args.report:
        with open(args.report, "w", encoding="utf-8") as out:
            out.write("# Даклад лінтэра\n\n")
            out.write(f"Сегментаў: {len(segs)}. Знаходак: {len(findings)}\n\n")
            for check in order:
                items = by_check[check]
                out.write(f"## {check} ({len(items)})\n\n")
                for f in items:
                    source = f.source_excerpt or f.key[:80]
                    out.write(f"- `{f.file}` `{source!r}`\n  {f.msg}\n")
                out.write("\n")
        print(f"Поўны даклад: {args.report}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
