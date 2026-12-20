"""Правілы правапісу па кавалку: пункт параграфа замест усяго дакумента, і шаблоны, што на яго вядуць.

docs/pravapis/ — увесь тэкст Правілаў (каля 3800 радкоў). Цалкам яго не чытае ні чалавек,
ні агент: трэба адзін пункт, і трэба ведаць, які. Таму:

  * `excerpt("12.7")` — толькі пункт 7 § 12 (5–20 радкоў), `excerpt("12")` — увесь § 12;
  * `find("мова")` — у якіх пунктах слова, хоць у тэксце яно з націскам (мо́ва): націскі
    (U+0301, пабочны U+0300), рэгістр, ё/е і ’/' не ўлічваюцца, як у antykalka;
  * `TRIGGERS` — тыповыя месцы, дзе памыляюцца ў замежных імёнах і назвах (падвоеныя
    зычныя, -э на канцы, «й» паміж галоснымі, ь замест апострафа, часціцы дэ/фон/аль-…),
    кожнае з пунктамі Правілаў; `check(слова)` — якія спрацавалі. Шаблоны глядзяць толькі
    на беларускую форму: яны не кажуць, што слова напісана няправільна, а толькі — які
    пункт прачытаць. Рашэнне — за тым, хто чытае; яго запісваюць у гласарый.

Шаблона д/т (дэ/дзе, тэ/це) няма: § 12 п. 7 сам кажа «па слоўніку», і на гульнях ён
даваў сотні спрацаванняў без ніводнай памылкі. Такія назвы правярае `belloc wiki`.

Літарныя шаблоны не глядзяць на звычайныя словы ў назве (Ацаленне, Бяссонечныя Скалы):
слова, якое ведае слоўнік (local/dicts: GrammarDB slovy.txt, потым hunspell be_BY), ужо
правільнае. Без слоўнікаў шаблоны глядзяць на ўсё.

Парадак для новай назвы: гласарый → `belloc wiki` (беларускі артыкул) → `belloc pravapis`.
Пункты кшталту § 17 п. 2 самі кажуць «вызначаецца па слоўніку»: тут спачатку Вікіпедыя,
а калі нічога няма — аналогія з прыкладамі ў самім пункце.

    python -m belloc pravapis 12.7            # пункт 7 § 12
    python -m belloc pravapis §25             # увесь § 25
    python -m belloc pravapis Аль-Ды Майер    # якія пункты датычаць гэтых назваў, з тэкстам пунктаў
    python -m belloc pravapis Аль-Ды --short  # толькі спасылкі, без тэксту
    python -m belloc pravapis --list          # усе шаблоны
    python -m belloc pravapis --find Жэнева   # дзе слова ў Правілах; --part — і частка слова,
                                              # --exact-match — 1:1, з націскамі
"""
from __future__ import annotations

import os
import re
import unicodedata
from functools import lru_cache

DOCS = os.path.join(os.path.dirname(__file__), "..", "..", "docs", "pravapis")
FILES = ("arfahrafija.md", "punktuacyja.md")

REF = re.compile(r"^§?\s*([1-9]\d*)(?:\.([1-9]\d*))?$")
_ANCHOR = re.compile(r'<a id="p(\d+)"></a>')
_POINT = re.compile(r"(\d+)\. ")

V = "аеёіоуыэюя"

# (id, шаблон па беларускай форме, пункты, падказка). Ключ — найменшы пункт, які трэба прачытаць.
TRIGGERS: list[tuple[str, re.Pattern, tuple[str, ...], str]] = [
    ("падвоеныя", re.compile(r"([бвгджзклмнпрстфхцчш])\1", re.I), ("17.2", "17.3"),
     "у запазычаных імёнах падвоеныя звычайна не пішуцца (Ала, Ніца; але Ганна, Жанна — па "
     "слоўніку); у беларускіх — падоўжаныя (Наталля, Залессе)"),
    # § 3.2 — пра нязменныя запазычанні; беларускія скланяльныя формы на -е не глядзім:
    # множны лік на -ане/-яне (Таўрыяне, гараджане) і падоўжаныя на -нне, -ссе… (Акрыянне)
    ("-е на канцы", re.compile(r"(?<=[бвгджзмнпрстфхцчш])(?<![ая]н)"
                               r"(?<!нн)(?<!сс)(?<!зз)(?<!цц)(?<!жж)(?<!шш)(?<!чч)е\b", re.I),
     ("3.2",),
     "на канцы нязменных запазычаных імёнаў і назваў пасля зычных, акрамя л, к, — э "
     "(Мерымэ, Душанбэ; але філе, піке)"),
    # «іу/ыу» (Дарыус, Лондыніум) § 9 пп. 1, 5 не тлумачаць — у шаблоне толькі а, о
    ("іа/іо", re.compile(rf"(?<=[^\s\-{V}])[іы][ао]", re.I), ("9.1", "9.5"),
     "спалучэнне іа ў запазычаных словах — ія (ыя), іо — іё/ія па націску (Іосіф, біёлаг)"),
    ("й", re.compile(rf"[{V}]й[{V}]", re.I), ("16.3",),
     "у сярэдзіне запазычаных слоў й — толькі перад зычнай; паміж галоснымі — ётаваная "
     "галосная (Маер, не Майер)"),
    # толькі ь там, дзе павінен быць апостраф (Бьорн, Мурьета); пасля л, с, ц, дз, н, з ь
    # правільны (Жульен, Месье, Мацьё, Тэнардзье) — шаблон на іх не глядзіць. «ьо» — заўсёды
    # з рускай (Каньон → Каньён)
    ("ь раздзяляльны", re.compile(r"(?<![лсцзн])ь[еёіюя]|ьо", re.I), ("19.1", "19.4"),
     "раздзяляльны ь — толькі пасля л, с, ц, дз, н, з (Тэнардзье, Нью-Ёрк); пасля б, в, м, п, "
     "ф, г, к, х, д, т, р — апостраф (Б’ёрн, Мар’іна Горка)"),
    ("-дт", re.compile(r"дт\b", re.I), ("13.3",),
     "дт на канцы запазычаных слоў — т (Гумбальт, Шміт)"),
    ("Ў на пачатку", re.compile(r"(?:^|[\s\-])Ў"), ("15.4",),
     "на пачатку ўласнай назвы — У без значка"),
    # толькі перад назвай з вялікай літары: «да Вінчы», «Ла-Манш», але не «імунітэт да X»
    ("часціцы", re.compile(r"(?:^|[\s\-])(?i:ван|да|дзі|дзю|дон|дэ|дэр|ла|ле|ля|фон)[\s\-][А-ЯЁІЎ]"),
     ("25.2", "35.5", "27.1"),
     "ван, да, дэ, ла, ле, фон… у імёнах — з малой літары і асобна (Леанарда да Вінчы); "
     "у геаграфічных назвах — праз злучок (Ла-Манш)"),
    ("аль-, эд-", re.compile(r"(?:^|[\s\-])(?:аль|эль|ад|ал|ас|ар|аш|эд|уль|зуль)-", re.I), ("25.2",),
     "аль-, эд-, уль-… у іншамоўных імёнах — з малой літары праз злучок (Амад эд-Дзін)"),
    # Нью-, Сан-, Сен-, Сент-, Санкт-, Тэр- амаль заўсёды пішуць правільна (Нью-Авалон,
    # Сент-Айвз) — іх не глядзім
    ("Мак-, Ібн", re.compile(r"(?:^|\s)(?i:ібн|бен|шах|мак)[\s\-]"
                             r"|(?<!\w)[ОД]['’ʼ](?=[А-ЯЁІЎ])"),
     ("25.1", "35.3"),
     "Ібн, Бен, Шах, Мак-, О’, Д’ — з вялікай літары, асобна, праз злучок або апостраф "
     "(Мак-Кінлі, Ібн Сіна, Д’Артаньян)"),
]


@lru_cache(maxsize=1)
def _paragraphs() -> dict[int, list[str]]:
    """{нумар §: радкі ад загалоўка да наступнага §}, без загалоўкаў глаў і зносак."""
    out: dict[int, list[str]] = {}
    for name in FILES:
        cur = None
        with open(os.path.join(DOCS, name), encoding="utf-8") as f:
            for line in f.read().split("\n"):
                m = _ANCHOR.match(line)
                if m:
                    cur = int(m.group(1))
                    out[cur] = []
                    continue
                if cur is None or line.startswith(("# ", "## ", "[^fn-")):
                    continue
                out[cur].append(line)
    for lines in out.values():
        while lines and not lines[-1].strip():
            lines.pop()
    return out


def _points(lines: list[str]) -> dict[int, tuple[int, int]]:
    """{нумар пункта: (першы радок, канец)}. Пункт — абзац «N. » з нумарам па парадку."""
    starts, want = [], 1
    for i, line in enumerate(lines):
        m = _POINT.match(line)
        if m and int(m.group(1)) == want:
            starts.append((want, i))
            want += 1
    return {n: (i, starts[k + 1][1] if k + 1 < len(starts) else len(lines))
            for k, (n, i) in enumerate(starts)}


def parse(ref: str) -> tuple[int, int | None]:
    m = REF.match(ref.strip())
    if not m:
        raise ValueError(f"не спасылка на правілы: {ref!r} (трэба 12, 12.7 або §12.7)")
    return int(m.group(1)), int(m.group(2)) if m.group(2) else None


def available() -> bool:
    """Ці ёсць тэкст Правілаў (у ўсталёўцы без рэпазіторыя docs/ можа не быць)."""
    return all(os.path.exists(os.path.join(DOCS, name)) for name in FILES)


def exists(ref: str) -> bool:
    try:
        par, point = parse(ref)
    except ValueError:
        return False
    paras = _paragraphs()
    return par in paras and (point is None or point in _points(paras[par]))


def excerpt(ref: str) -> str:
    """Тэкст § (з загалоўкам) або аднаго пункта (загаловак § + пункт)."""
    par, point = parse(ref)
    paras = _paragraphs()
    if par not in paras:
        raise ValueError(f"§ {par} няма: у Правілах § 1–{max(paras)}")
    lines = paras[par]
    if point is None:
        return "\n".join(lines)
    pts = _points(lines)
    if point not in pts:
        have = f"пункты 1–{max(pts)}" if pts else "пунктаў няма — глядзіце ўвесь §"
        raise ValueError(f"§ {par} п. {point} няма: {have}")
    head = next((x for x in lines if x.startswith("### ")), f"### § {par}")
    a, b = pts[point]
    body = lines[a:b]
    while body and not body[-1].strip():
        body.pop()
    return "\n".join([head, ""] + body)


def label(ref: str) -> str:
    par, point = parse(ref)
    return f"§ {par}" + (f" п. {point}" if point is not None else "")


def link(ref: str) -> str:
    par, _ = parse(ref)
    name = FILES[0] if par <= 41 else FILES[1]
    return f"docs/pravapis/{name}#p{par}"


_EDGE = r"[\w’'ʼ\-̀́]"   # мяжа слова, як у `antykalka --reverse`: аб’ява, Нью-Ёрк,
                                   # мо́ва (націск у --exact-match) — адно слова


def _fold(line: str) -> tuple[str, list[int]]:
    """Радок для пошуку (antykalka.plain: без націскаў, ніжні рэгістр, ё=е, ’=') і для кожнай
    яго літары — месца ў арыгінале, каб кавалак для вываду браць з націскамі."""
    from .antykalka import plain
    out, pos = [], []
    for i, c in enumerate(line):
        p = plain(c)
        out.append(p)
        pos += [i] * len(p)
    return "".join(out), pos


def find(query: str, mode: str = "word") -> list[tuple[str, str]]:
    """Дзе query ў Правілах: [(пункт "2.1" або § "2", кавалак радка з націскамі)].

    mode: "word" — цэлае слова або фраза, "part" — частка слова; абодва без уліку націскаў
    (U+0301, U+0300), рэгістра, ё/е і ’/'. "exact" — 1:1, як набрана.
    """
    from .antykalka import plain
    q = plain(query).strip() if mode != "exact" else unicodedata.normalize("NFC", query.strip())
    rx = re.compile(re.escape(q) if mode == "part" else rf"(?<!{_EDGE}){re.escape(q)}(?!{_EDGE})")
    hits = []
    for par, lines in _paragraphs().items():
        pts = _points(lines)
        for i, line in enumerate(lines):
            if mode == "exact":
                text, pos = unicodedata.normalize("NFC", line), None
            else:
                text, pos = _fold(line)
            m = rx.search(text)
            if not m:
                continue
            a, b = (m.start(), m.end()) if pos is None else (pos[m.start()], pos[m.end() - 1] + 1)
            src = text if pos is None else line
            # ±40 знакаў, па межах слоў: не «…ціскам» і не націск без сваёй літары
            lo = src.rfind(" ", 0, a - 40) + 1 if a > 40 else 0
            hi = src.find(" ", b + 40) if b + 40 < len(src) else -1
            hi = len(src) if hi < 0 else hi
            snippet = ("…" if lo else "") + src[lo:hi].strip() + ("…" if hi < len(src) else "")
            point = next((n for n, (s, e) in pts.items() if s <= i < e), None)
            hits.append((f"{par}.{point}" if point else str(par), snippet))
    return hits


PHRASE = {"Ў на пачатку", "часціцы", "аль-, эд-", "Мак-, Ібн"}   # глядзяць на ўсю назву
_PART = re.compile(r"[^\W\d_]+(?:['’ʼ\-][^\W\d_]+)*")      # Аль-Ды — адно слова


def parts(text: str) -> list[str]:
    """Часткі назвы з вялікай літары: Грандыс-баец → [Грандыс]."""
    return [p for p in _PART.findall(text) if p[:1].isupper()]


def known_words(words: set[str]) -> set[str]:
    """Тыя з words, што ведае беларускі слоўнік, — у ніжнім рэгістры.

    Спачатку GrammarDB (local/dicts/slovy.txt: усе формы, Ацаленне, Бяссонечныя), потым
    hunspell be_BY. Слоўніка няма (не спампаваны, `belloc dicts`) — пусты набор: шаблоны
    тады глядзяць на ўсё.
    """
    from . import dicts
    want: dict[str, set[str]] = {}            # Пад’ём і Пад'ём — адно слова
    for w in words:
        want.setdefault(w.lower().replace("’", "'"), set()).add(w.lower())
    found: set[str] = set()
    if want and os.path.exists(dicts.path("slovy.txt")):
        with open(dicts.path("slovy.txt"), encoding="utf-8") as f:
            for line in f:
                found |= want.get(line.strip().lower().replace("’", "'"), set())
    rest = {w for ws in want.values() for w in ws} - found
    if rest and os.path.exists(dicts.path("be_BY.dic")):
        # праграма hunspell дзеліць Сетне-Хамуас, Б’ёрн на часткі і друкуе толькі іх: слова
        # вядомае, калі невядомых няма ні сярод яго, ні сярод яго частак
        pieces = {w: [p for p in re.split(r"[-'’ʼ]", w) if p] for w in rest}
        try:
            from .lint import hunspell_unknown
            unknown = hunspell_unknown(rest | {p for ps in pieces.values() for p in ps},
                                       dicts.path("be_BY"))
        except (SystemExit, Exception):       # няма праграмы, бітыя файлы — без фільтра
            unknown = None
        if unknown is not None:
            found |= {w for w in rest if w not in unknown and not any(p in unknown for p in pieces[w])}
    return found


def check(text: str, common: set[str] = frozenset()) -> list[tuple[str, tuple[str, ...], str]]:
    """Шаблоны, што спрацавалі на назве: [(id, пункты, падказка)].

    Літарныя шаблоны (падвоеныя, -е, ь…) глядзяць толькі на часткі з вялікай літары
    (Грандыс-баец → Грандыс; Здзіўлены грандыс → Здзіўлены) і без звычайных слоў
    `common` (у ніжнім рэгістры, known_words: Ацаленне, Тэатр) — іх правярае spell.
    Часціцы і пачатак назвы — па ўсёй назве (аль-Кіндзі, ван Бетховен).
    """
    caps = " ".join(p for p in parts(text) if p.lower() not in common)
    return [(tid, refs, hint) for tid, rx, refs, hint in TRIGGERS
            if rx.search(text if tid in PHRASE else caps)]


def _run_find(queries: list[str], mode: str, limit: int) -> int:
    for q in queries:
        hits = find(q, mode)
        print(f"── {q}: {len(hits)}" + (f" (паказана {limit})" if len(hits) > limit else ""))
        for ref, snippet in hits[:limit]:
            print(f"   {label(ref)}  {snippet}  [{link(ref)}]")
    return 0


def run(args: list[str], short: bool = False, list_all: bool = False, search: bool = False,
        mode: str = "word", limit: int = 30) -> int:
    if search:
        from .antykalka import plain
        if any(not plain(q).strip() for q in args):
            print("pravapis --find: пусты запыт — дайце слова або фразу.")
            return 2
        if not available():
            print(f"Тэксту Правілаў няма ({os.path.normpath(DOCS)}): ён ляжыць у рэпазіторыі belloc, "
                  f"docs/pravapis/.")
            return 1
        return _run_find(args, mode, limit)
    if list_all:
        for tid, rx, refs, hint in TRIGGERS:
            print(f"{tid}: {', '.join(label(r) for r in refs)} — {hint}")
        return 0
    rc = 0
    common = known_words({p for arg in args if not REF.match(arg.strip()) for p in parts(arg)})
    # пакет без рэпазіторыя (pip install) можа быць без docs/: шаблоны працуюць, тэксту пунктаў няма
    docs = available()
    if not docs:
        print(f"Тэксту Правілаў няма ({os.path.normpath(DOCS)}): ён ляжыць у рэпазіторыі belloc, "
              f"docs/pravapis/. Ніжэй — толькі спасылкі.\n")
    for arg in args:
        if REF.match(arg.strip()):
            if not docs:
                print(f"{label(arg)}: {link(arg)}\n")
                rc = 1
                continue
            try:
                print(excerpt(arg))
                print(f"\n[{link(arg)}]\n")
            except ValueError as e:
                print(e)
                rc = 1
            continue
        hits = check(arg, common)
        if not hits:
            print(f"{arg}: шаблоны не спрацавалі (гэта не значыць, што слова правільнае)\n")
            continue
        for tid, refs, hint in hits:
            print(f"{arg}: {', '.join(label(r) for r in refs)} — {hint}")
        if not short and docs:
            seen: set[str] = set()
            for _, refs, _ in hits:
                for r in refs:
                    if r not in seen:
                        seen.add(r)
                        print("\n" + excerpt(r) + f"\n\n[{link(r)}]")
        print()
    return rc
