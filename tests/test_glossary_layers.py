"""Агульны гласарый інтэрфейсу, гласарый гульні і лакальны слой.

    python -X utf8 -m unittest discover -s tests
"""
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "core"))

from belloc import batch, cli, config, glossary, tables  # noqa: E402

PUBLIC = {"_about": "…", "characters": {"Gustave": {"bel": "Густаў", "gender": "м"}},
          "places": {"Lumière": {"bel": "Люм’ер"}}}
LOCAL = {"story": {"Tomorrow comes": {"bel": "Заўтра настане"}},
         "places": {"Lumière": {"bel": "Люм’ер", "note": "лакальная заўвага"}}}


def dump(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)


class GlossaryLayersTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        game = os.path.join(self.tmp, "games", "demo")
        dump(os.path.join(game, "game.json"), {"name": "Demo", "engine": "csv-folder", "hint_lang": None})
        dump(os.path.join(game, "glossary.json"), PUBLIC)
        os.environ["BELLOC_LOCAL"] = os.path.join(self.tmp, "local")
        self.local = os.path.join(self.tmp, "local", "demo")
        os.makedirs(self.local)
        self.loc = config.load(game)

    def tearDown(self):
        os.environ.pop("BELLOC_LOCAL", None)
        shutil.rmtree(self.tmp)

    def test_without_local_layer(self):
        ui = os.path.join(config.ROOT, "dicts", "ui.json")
        self.assertEqual(self.loc.glossaries, [ui, self.loc.glossary])
        data = glossary.load(ui)
        self.assertEqual(glossary.validate(data), [])
        self.assertEqual(data["menu"]["Credits"]["bel"], "Аўтары")

    def test_merge(self):
        dump(os.path.join(self.local, "glossary.local.json"), LOCAL)
        data = glossary.load_layers(self.loc.glossaries)
        self.assertEqual(set(data), {"_about", "menu", "characters", "places", "story"})
        self.assertEqual(data["places"]["Lumière"]["note"], "лакальная заўвага")   # лакальны перамагае
        self.assertEqual(glossary.validate(data), [])

    def test_lint_sees_local_layer(self):
        # тэрмін толькі ў лакальным слоі: без яго лінтэр яго не ведае, з ім — бачыць, што яго няма
        pairs = os.path.join(self.tmp, "pairs.json")
        dump(pairs, {"Tomorrow comes, Gustave.": "Наступіць ранак, Густаў."})
        report = os.path.join(self.tmp, "report.md")

        def findings():
            with redirect_stdout(io.StringIO()):
                cli.run_lint(self.loc, pairs, report, ["--checks", "glossary"])
            with open(report, encoding="utf-8") as f:
                return f.read()

        self.assertNotIn("Tomorrow comes", findings())
        dump(os.path.join(self.local, "glossary.local.json"), LOCAL)
        self.assertIn("Tomorrow comes", findings())

    def test_menu_layers(self):
        dump(self.loc.glossary, {"menu": {"Credits": {"bel": "Каманда"}}})
        data = glossary.load_layers(self.loc.glossaries)
        self.assertEqual(data["menu"]["Credits"]["bel"], "Каманда")
        dump(self.loc.local_path("glossary.local.json"), {"menu": {"Credits": {"bel": "Група"}}})
        data = glossary.load_layers(self.loc.glossaries)
        self.assertIn("New Game", data["menu"])
        self.assertEqual(data["menu"]["Credits"]["bel"], "Група")
        self.assertIn("Група", glossary.render(data, self.loc.name))
        self.assertNotIn("чакаецца", self.lint_pairs({"CREDITS": "Група"}))

    def lint_pairs(self, data, checks="ui"):
        pairs = os.path.join(self.tmp, "pairs.json")
        dump(pairs, data)
        with redirect_stdout(io.StringIO()) as out:
            cli.run_lint(self.loc, pairs, os.path.join(self.tmp, "lint.md"), ["--checks", checks])
        return out.getvalue()

    def test_menu_and_aliases_with_overrides(self):
        """Выключэнне для назвы не замінае праверцы кнопкі з такім жа подпісам."""
        dump(self.loc.glossary, {
            "menu": {"Harbor": {"bel": "Гавань"}},
            "places": {"Port": {"bel": "Порт", "aliases": ["Harbor"],
                                "lint_overrides": {"Old HARBOR": "Прыстань"}}},
        })
        result = self.lint_pairs({"HARBOR": "Гавань", "Old HARBOR": "Прыстань",
                                  "Visit HARBOR": "Наведайце горад"}, "ui,glossary")
        self.assertIn("Знаходак: 1", result)
        self.assertIn("HARBOR (Port)", result)
        self.assertIn("чакаецца «Порт»", result)

    def test_only_complete_labels(self):
        result = self.lint_pairs({"<b>NEW\n   GAME</b>": "НОВАЯ ГУЛЬНЯ",
                                  "Show Credits later": "Пазней",
                                  "{0} Credits": "{0} Кр.", "Credits": "Тытры",
                                  " credits ": "Цітры", "CREDITS": "Аўтары кнігі"})
        self.assertEqual(result.count("чакаецца «Аўтары»"), 3)
        self.assertIn("Знаходак: 3", result)
        self.assertNotIn("чакаецца", self.lint_pairs({"Credits": "Тытры"}, "glossary"))

    def test_grammar_labels(self):
        for label in ("м", "ж", "н", "мн", ""):
            data = {"terms": {"Demo": {"bel": "Узор", "gender": label}}}
            self.assertEqual(glossary.validate(data), [])
            self.assertIn(glossary.row("Demo", "Узор", label, ""), glossary.render(data, "Demo"))
        for section in ("terms", "menu"):
            data = {section: {"Demo": {"bel": "Узор", "gender": "невядома"}}}
            self.assertTrue(glossary.validate(data))
            self.assertNotIn("невядома", glossary.render(data, "Demo"))

    def test_menu_validation(self):
        for bad in ({"bel": ""}, {"bel": "А", "alt": "Б"}, {"bel": "А", "by_key": {"x": "Б"}},
                    {"bel": "А", "by_key": {"t/k": 5}}):
            with self.subTest(bad=bad):
                self.assertTrue(glossary.validate({"menu": {"Label": bad}}))

    def test_ui_without_source(self):
        dump(self.loc.path("game.json"), {"name": "Demo", "engine": "csv-folder",
                                         "from_original": r"(?s)\A.+\Z"})
        dump(self.loc.glossary, {"menu": {"Pause": {"bel": "Паўза", "by_key": {"nav/key": "PAUSE"}}}})
        rows = [{"key": k, "src_hash": tables.src_hash(en), "bel": "Тытры", "note": ""}
                for k, en in (("bad", "CREDITS"), ("other", "More Credits"))]
        rows.append({"key": "key", "src_hash": tables.src_hash("PAUSE"), "bel": "[]", "note": ""})
        tables.write_csv(tables.table_path(self.loc, "nav"), rows, tables.REPO_COLS)
        with redirect_stdout(io.StringIO()) as out:
            cli.main(["lint", self.loc.dir, "--checks", "ui"])
            self.assertIn("Знаходак: 1", out.getvalue())
            self.assertIn("['bad']", out.getvalue())
            with self.assertRaisesRegex(SystemExit, "extract"):
                cli.main(["lint", self.loc.dir])

    def test_menu_homonyms_in_game_and_batch(self):
        dump(self.loc.glossary, {"terms": {"Tokens": {"bel": "жэтоны"}},
                                 "menu": {"Tokens": {"bel": "Знакі", "alt": ["Сімвалы"],
                                                     "by_key": {"shop/cost": "Жэтоны"}}}})
        dump(self.loc.local_path("source", "en.json"),
             {"nav": {"title": "Tokens", "bad": "Tokens"}, "shop": {"cost": "Tokens"}})
        dump(self.loc.path("batches.json"), {"buttons": {"rows": [{"table": "shop"}, {"table": "nav"}]}})
        with redirect_stdout(io.StringIO()):
            tables.sync(self.loc)
            for table, rows in tables.load_all(self.loc).items():
                for r in rows:
                    r["bel"] = "Сімвалы" if r["key"] == "title" else "Жэтоны"
                tables.save(self.loc, table, rows)
            batch.export(self.loc, ["buttons"])
        for cmd in (["lint", self.loc.dir], ["batch", "lint", self.loc.dir, "buttons"]):
            with self.subTest(cmd=cmd), redirect_stdout(io.StringIO()) as out:
                cli.main(cmd + ["--checks", "ui,glossary"])
                self.assertIn("Знаходак: 1", out.getvalue())
                self.assertIn("['bad']", out.getvalue())
                self.assertIn("чакаецца «Знакі»", out.getvalue())
        self.assertIn("жэтоны", self.lint_pairs({"Collect Tokens": "Збірай знакі"}, "ui,glossary"))


if __name__ == "__main__":
    unittest.main()
