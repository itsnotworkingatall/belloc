"""belloc — агульныя інструменты беларускіх лакалізацый гульняў.

    python -X utf8 -m belloc <каманда> <гульня> [опцыі]

<гульня> — імя папкі ў games/ (silver-pines) або шлях да яе. Тэкст гульні,
працоўныя файлы і даклады — у local/<гульня>/, у рэпазіторыі — толькі наш пераклад.

Пераклад (любы рухавік):
  sync       local/<гульня>/source/ → games/<гульня>/translation/*.csv + прагрэс
  stats      прагрэс перакладу па табліцах (працуе і без тэксту гульні)
  pairs      {арыгінал: bel} у build/pairs.json
  lint       pairs + лінтэр з гласарыем, белымі спісамі і слоўнікамі → build/lint_report.md
             (опцыі ідуць у лінтэр: --checks, --skip, --max-print …)
             --checks ui працуе і без extract па хэшах подпісаў
  glossary   праверыць glossary.json і сабраць build/glossary.md (--check)
  idioms     выразы «Антыкалькі» ў рускім слупку → build/idioms.md (для вычыткі; --only-idioms)
  fantasy-report  тэрміны «Дапаможніка для перакладчыкаў фэнтэзі» ў гульні → build/fantasy.md
  batch      пачкі для паралельнай працы: batch status|export|lint|apply <гульня> [пачкі…]

Гульня (рухавік — "engine" у game.json, belloc/engines/):
  extract    файлы гульні → local/<гульня>/source/
  patch      пераклад у файлы гульні (арыгіналы — .orig побач); --out ПАПКА — вынік
             туды, гульня не чапаецца; --restore — вярнуць арыгіналы
  fonts      якія літары ёсць у шрыфтах гульні (--text: ці хапае для перакладу)
  textures   прэв'ю надпісаў textures.json (да / пасля) → build/textures/ (--out ПАПКА)
  package    рэліз: усталёўшчык .exe + ЧЫТАЙ.txt → build/release/ (release.py)
  catalog    пакет перакладу для лаўнчара + запіс у catalog/catalog.json і подпіс (catalog.py)

Без гульні:
  list                  спіс гульняў
  dicts [--force] [імёны…]  спампаваць слоўнікі ў local/dicts/
  antykalka СЛОВЫ… [--exact|--reverse]  рус.→бел. слоўнік без калек
  fantasy СЛОВЫ… [--exact|--reverse|--all]  англ.→бел. тэрміны фэнтэзі і D&D
  wiki НАЗВЫ|QID… [--from en|--reverse|--refresh|--note|--alias]  рэальныя назвы: артыкул
                        Вікіпедыі → беларускі + Вікіданыя: тып, пол, метка be (dicts/wikipedia.json)
  pravapis 12.7|НАЗВЫ… [--short|--list]  пункт Правілаў правапісу (не ўвесь дакумент) або
                        пункты, што датычаць назвы (pravapis.py)
  pravapis --find СЛОВА… [--word|--part|--exact-match] [--limit N]  дзе слова ў Правілах
                        (без уліку націскаў і рэгістра)
  ttf-glyphs ПАПКА [--apply]  дапісаць І/і ў cmap TTF/OTF без падпапак (fonts/ttf_glyphs.py)
  font-coverage ШРЫФТ|ПАПКА … [--game ГУЛЬНЯ] [--text ФАЙЛ] [--script he]  ці хапае знакаў
                        для беларускага тэксту: літары, двукоссі, працяжнікі, №; --game —
                        і знакаў перакладу гульні (bel), папкі — з падпапкамі (fonts/coverage.py)
  catalog-key           новы ключ подпісу каталога (local/keys/, раз)
  catalog-sign [ФАЙЛ]   падпісаць каталог нанова (пасля праўкі рукамі)
  catalog-launcher ZIP [--changes ТЭКСТ]  новы лаўнчар (launcher/build.py) у каталог
  catalog-covers [--refresh]  вокладкі гульняў каталога са Steam (--refresh — і ўжо запоўненыя)
"""
from __future__ import annotations

import argparse
import os
import sys

from . import batch, config, dicts, glossary, tables

# lint_args з game.json — толькі гэтыя: --report, --dict, --wordlist і пад. з PR пісалі б
# і чыталі б файлы машыны мейнтейнера
LINT_FLAGS = {"--ink-prefix", "--paradox"}
LINT_VALUES = {"--tag-re", "--marks", "--checks", "--skip", "--max-print"}


def game_lint_args(args) -> list[str]:
    out, it = [], iter(args if isinstance(args, list) else [args])
    for a in it:
        opt = str(a).split("=", 1)[0]
        if opt in LINT_FLAGS and "=" not in str(a):
            out.append(a)
        elif opt in LINT_VALUES:
            out += [a] if "=" in str(a) else [a, next(it, "")]
        else:
            raise SystemExit(f"lint_args у game.json: «{a}» нельга; можна {', '.join(sorted(LINT_FLAGS | LINT_VALUES))}")
    for i, a in enumerate(out):
        if a == "--tag-re" or str(a).startswith("--tag-re="):
            tables.regex(str(a).split("=", 1)[1] if "=" in str(a) else out[i + 1], "lint_args --tag-re")
    return out


def run_lint(loc, pairs, report, extra, hint=None, *, locations=None):
    """Лінтэр з гласарыем, белымі спісамі і слоўнікамі гэтай гульні."""
    from . import lint
    argv = ["belloc.lint", "--report", report, *dicts.lint_args()]
    if pairs is not None:
        argv += ["--pairs", pairs]
    if hint and os.path.exists(hint):
        argv += ["--hint", hint]
    for path in loc.glossaries:
        argv += ["--glossary", path]
    if loc.lint_allow:
        argv += ["--allow", *loc.lint_allow]
    argv += game_lint_args(loc.raw.get("lint_args", [])) + extra
    if not dicts.lint_args():
        print("(слоўнікаў няма — spell/names/ruwords выключаныя; `python -m belloc dicts`)")
    sys.argv = argv
    return lint.main(locations=locations, ui_repo=loc if pairs is None else None)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m belloc", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def with_loc(name, help_):
        p = sub.add_parser(name, help=help_)
        p.add_argument("loc", help="імя ў games/ або шлях")
        return p

    sub.add_parser("list", help="спіс гульняў")
    p = sub.add_parser("dicts", help="спампаваць слоўнікі")
    p.add_argument("names", nargs="*", help=f"толькі гэтыя: {', '.join(dicts.NAMES)}")
    p.add_argument("--force", action="store_true")
    p = sub.add_parser("antykalka", help="слоўнік «Антыкалька»: рус. → бел.")
    p.add_argument("words", nargs="+", help="рускае слова/выраз (пачатак) або, з --reverse, беларускае")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--exact", action="store_true", help="толькі дакладны загаловак")
    g.add_argument("--reverse", action="store_true", help="шукаць сярод беларускіх адпаведнікаў")
    p.add_argument("--limit", type=int, default=30)
    p.add_argument("--no-stress", action="store_true", help="не паказваць націскі")
    p = sub.add_parser("fantasy", help="«Дапаможнік для перакладчыкаў фэнтэзі»: англ. → бел.")
    p.add_argument("words", nargs="+", help="англійскі тэрмін (пачатак) або, з --reverse, беларускае слова")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--exact", action="store_true", help="толькі дакладны тэрмін")
    g.add_argument("--reverse", action="store_true", help="шукаць сярод беларускіх адпаведнікаў")
    p.add_argument("--all", action="store_true", help="паказаць усе мовы слоўніка")
    p.add_argument("--limit", type=int, default=30)
    p = sub.add_parser("wiki", help="назвы з Вікіпедыі і Вікіданых: артыкул арыгінала → беларускі")
    p.add_argument("words", nargs="*", help="загаловак артыкула, псеўданім або QID Вікіданых; з --reverse — "
                   "беларуская/руская назва")
    p.add_argument("--from", dest="src", default="en", help="мова Вікіпедыі арыгінала (en, it, de…)")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--reverse", action="store_true", help="шукаць па be/ru назвах у слоўніку")
    g.add_argument("--list", action="store_true", help="увесь слоўнік")
    g.add_argument("--refresh", action="store_true", help="спытаць нанова (без назваў — увесь слоўнік)")
    g.add_argument("--offline", action="store_true", help="толькі слоўнік, без сеткі")
    p.add_argument("--note", help="наша заўвага да запісу (рашэнне, калі пішам інакш)")
    p.add_argument("--alias", action="append", default=[], help="іншае напісанне → гэты артыкул (можна некалькі)")
    p = sub.add_parser("pravapis", help="пункт Правілаў правапісу або пункты для назвы")
    p.add_argument("words", nargs="*", help="12, 12.7, §12.7 — пункт; іначай — беларуская назва; "
                   "з --find — слова або фраза")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--short", action="store_true", help="для назваў — толькі спасылкі, без тэксту")
    g.add_argument("--list", action="store_true", help="усе шаблоны")
    g.add_argument("--find", action="store_true",
                   help="дзе слова ў Правілах: без уліку націскаў, рэгістра, ё/е, ’/'")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--word", dest="mode", action="store_const", const="word",
                   help="з --find: цэлае слова або фраза (так і без сцяга)")
    g.add_argument("--part", dest="mode", action="store_const", const="part",
                   help="з --find: і частка слова (мова → мовазнаўства, размова)")
    g.add_argument("--exact-match", dest="mode", action="store_const", const="exact",
                   help="з --find: 1:1, як набрана, з націскамі і рэгістрам")
    p.add_argument("--limit", type=int, help="з --find: колькі радкоў паказваць (30)")
    p = sub.add_parser("font-coverage", help="ці пакрывае шрыфт беларускі тэкст")
    p.add_argument("paths", nargs="+", help="файлы TTF/OTF або папкі з імі (з падпапкамі)")
    p.add_argument("--text", action="append", default=[], metavar="ФАЙЛ",
                   help="таксама ўсе знакі гэтага тэксту (можна некалькі)")
    p.add_argument("--game", metavar="ГУЛЬНЯ",
                   help="таксама ўсе знакі перакладу гульні (слупок bel, без ключоў і заўваг)")
    p.add_argument("--script", action="append", default=[], help="таксама пісьменства: he, pl, lacinka…")
    p = sub.add_parser("ttf-glyphs", help="дапісаць І/і ў TTF")
    p.add_argument("dir", help="папка са шрыфтамі, без падпапак")
    p.add_argument("--apply", action="store_true")
    sub.add_parser("catalog-key", help="новы ключ подпісу каталога")
    p = sub.add_parser("catalog-sign", help="падпісаць каталог нанова")
    p.add_argument("file", nargs="?", help="файл каталога (па змаўчанні catalog/catalog.json)")
    p = sub.add_parser("catalog-launcher", help="новы лаўнчар у каталог")
    p.add_argument("zip", help="belloc-launcher_<версія>.zip з launcher/build.py")
    p.add_argument("--changes", default="", help="што новага ў лаўнчары (кароткі радок)")
    p.add_argument("--catalog", help="файл каталога (па змаўчанні catalog/catalog.json)")
    p = sub.add_parser("catalog-covers", help="вокладкі гульняў каталога са Steam")
    p.add_argument("--refresh", action="store_true", help="абнавіць і ўжо запоўненыя")
    p.add_argument("--catalog", help="файл каталога (па змаўчанні catalog/catalog.json)")

    with_loc("sync", "абнавіць CSV")
    with_loc("stats", "прагрэс")
    p = with_loc("pairs", "пары для лінтэра")
    p.add_argument("--out")
    with_loc("lint", "лінтэр")
    p = with_loc("glossary", "гласарый")
    p.add_argument("--check", action="store_true")
    p = with_loc("idioms", "устойлівыя выразы ў RU → даклад")
    p.add_argument("--only-idioms", action="store_true", help="толькі выразы з паметай перан./разм.")
    p.add_argument("--out", help="іншы файл даклада")
    p = with_loc("fantasy-report", "тэрміны фэнтэзі ў гульні → даклад")
    p.add_argument("--out", help="іншы файл даклада")
    p.add_argument("--examples", type=int, default=5, help="колькі радкоў паказваць на тэрмін")
    p = with_loc("extract", "файлы гульні → source/")
    p.add_argument("--out", help="іншая папка (для праверак)")
    # --restore чапае гульню, --out — не: разам іх не даём
    p = with_loc("patch", "пераклад у файлы гульні")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--restore", action="store_true", help="вярнуць арыгіналы ў гульню")
    g.add_argument("--out", help="запісаць вынік у гэтую папку, не чапаючы гульню")
    p = with_loc("fonts", "літары ў шрыфтах гульні")
    p.add_argument("--text", action="store_true", help="ці пакрываюць шрыфты ўсе літары перакладу")
    with_loc("package", "рэліз: усталёўшчык .exe")
    p = with_loc("catalog", "пакет перакладу і запіс у каталог")
    p.add_argument("--catalog", help="файл каталога (па змаўчанні catalog/catalog.json)")
    p = with_loc("textures", "прэв'ю надпісаў на тэкстурах")
    p.add_argument("--out", help="іншая папка")
    p = sub.add_parser("batch", help="пачкі для паралельнай працы")
    p.add_argument("action", choices=["status", "export", "lint", "apply"])
    p.add_argument("loc")
    p.add_argument("names", nargs="*", help="пачкі (або ўсе пачкі хвалі --wave)")
    p.add_argument("--wave", type=int, help="усе пачкі гэтай хвалі")
    p.add_argument("--force", action="store_true", help="export: перазапісаць work/")
    p.add_argument("--dry-run", action="store_true", help="apply: толькі паказаць")

    args, extra = ap.parse_known_args(argv)
    if extra and args.cmd not in ("lint", "batch"):
        ap.error(f"невядомыя аргументы: {' '.join(extra)}")

    if args.cmd == "list":
        for name in config.known_games():
            loc = config.load(name)
            private = "" if loc.dir.startswith(config.GAMES + os.sep) else "  [прыватная]"
            print(f"  {name:20} {loc.name} ({loc.engine}){private}")
        return 0
    if args.cmd == "dicts":
        dicts.fetch(args.force, args.names)
        return 0
    if args.cmd == "antykalka":
        from . import antykalka
        antykalka.search(args.words, args.exact, args.reverse, args.limit, args.no_stress)
        return 0
    if args.cmd == "fantasy":
        from . import fantasy
        fantasy.search(args.words, args.exact, args.reverse, args.all, args.limit)
        return 0
    if args.cmd == "wiki":
        from . import wiki
        if not args.words and not (args.list or args.refresh):
            ap.error("wiki: дайце назву (або --list, --refresh)")
        return wiki.run(args.words, args.src, args.refresh, args.offline, args.note, args.alias,
                        args.reverse, args.list)
    if args.cmd == "pravapis":
        from . import pravapis
        if not args.find and (args.mode or args.limit is not None):
            ap.error("pravapis: --word, --part, --exact-match і --limit — толькі з --find")
        if not args.words and not args.list:
            ap.error("pravapis: дайце пункт (12.7), назву або, з --find, слова (або --list)")
        return pravapis.run(args.words, args.short, args.list, args.find, args.mode or "word",
                            30 if args.limit is None else args.limit)
    if args.cmd == "font-coverage":
        from .fonts import coverage
        # знакі гульні — толькі слупок bel (ключы, хэшы і заўвагі не лічацца)
        game = "".join(map(chr, tables.used_chars(config.load(args.game)))) if args.game else ""
        return coverage.run(args.paths, args.script, args.text, game)
    if args.cmd == "ttf-glyphs":
        from .fonts import ttf_glyphs
        return ttf_glyphs.run(args.dir, args.apply)
    if args.cmd == "catalog-key":
        from . import catalog
        print(f"ключ: {catalog.key_path()}\nPUBLIC_KEY = \"{catalog.keygen()}\"  — у core/belloc/catalog.py")
        return 0
    if args.cmd == "catalog-sign":
        from . import catalog
        catalog.sign_file(args.file or catalog.CATALOG_FILE)
        return 0
    if args.cmd == "catalog-launcher":
        from . import catalog
        catalog.publish_launcher(args.zip, args.changes, args.catalog)
        return 0
    if args.cmd == "catalog-covers":
        from . import catalog
        catalog.fill_covers(args.catalog, args.refresh)
        return 0

    loc = config.load(args.loc)
    if args.cmd == "sync":
        tables.sync(loc)
    elif args.cmd == "stats":
        tables.stats(loc)
    elif args.cmd == "pairs":
        tables.pairs(loc, args.out or os.path.join(loc.build, "pairs.json"))
    elif args.cmd == "lint":
        if not tables.has_source(loc):
            os.makedirs(loc.build, exist_ok=True)
            return run_lint(loc, None, os.path.join(loc.build, "lint-ui.md"), extra)
        pairs = os.path.join(loc.build, "pairs.json")
        hints = os.path.join(loc.build, "pairs_hint.json")
        locations = {}
        tables.pairs(loc, pairs, hints, locations=locations)
        return run_lint(loc, pairs, os.path.join(loc.build, "lint_report.md"), extra, hints,
                        locations=locations)
    elif args.cmd == "idioms":
        from . import antykalka
        return antykalka.idioms_report(loc, args.out or os.path.join(loc.build, "idioms.md"),
                                       args.only_idioms)
    elif args.cmd == "fantasy-report":
        from . import fantasy
        return fantasy.report(loc, args.out or os.path.join(loc.build, "fantasy.md"), args.examples)
    elif args.cmd == "batch":
        names = args.names
        if args.wave is not None:
            names += [n for n, b in batch.spec(loc).items() if b.get("wave") == args.wave]
        if args.action != "status" and not names:
            ap.error("пазначце пачкі або --wave N")
        if extra and args.action != "lint":
            ap.error(f"невядомыя аргументы: {' '.join(extra)}")
        if args.action == "status":
            batch.status(loc)
        elif args.action == "export":
            batch.export(loc, names, args.force)
        elif args.action == "apply":
            batch.apply(loc, names, args.dry_run)
        else:
            code = 0
            for n in names:
                locations = {}
                pairs = batch.pairs(loc, n, locations=locations)
                code |= run_lint(loc, pairs, os.path.join(loc.build, f"lint-{n}.md"), extra,
                                 locations=locations) or 0
            return code
    elif args.cmd == "glossary":
        return glossary.run(loc.glossaries, os.path.join(loc.build, "glossary.md"),
                            loc.name, args.check)
    elif args.cmd == "catalog":
        from . import catalog
        catalog.publish(loc, args.catalog)
    elif args.cmd == "package":
        from . import release
        release.build(loc)
    elif args.cmd in ("extract", "patch", "fonts", "textures"):
        from . import engines
        from .engines import base
        engine = engines.get(loc.engine)
        if args.cmd == "extract":
            engine.extract(loc, args.out)
        elif args.cmd == "patch" and args.restore:
            base.restore(loc, engine)
        elif args.cmd == "patch":
            base.patch(loc, engine, args.out)
        elif args.cmd == "textures":
            if not hasattr(engine, "textures_preview"):
                raise SystemExit(f"{loc.engine}: надпісаў на тэкстурах няма")
            engine.textures_preview(loc, args.out)
        elif not hasattr(engine, "fonts_report"):
            raise SystemExit(f"{loc.engine}: справаздачы па шрыфтах няма")
        else:
            engine.fonts_report(loc, tables.used_chars(loc) if args.text else None)
    return 0


if __name__ == "__main__":
    sys.exit(main())
