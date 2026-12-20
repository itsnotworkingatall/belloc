"""Правілы правапісу па кавалку (pravapis.py).

    python -X utf8 -m unittest discover -s tests
"""
import contextlib
import io
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "core"))

from belloc import pravapis  # noqa: E402

# Прыклады — з тэксту саміх Правілаў: тое, што шаблон мусіць назваць, і тое, што не.
EXAMPLES = {
    "падвоеныя": (["Ганна", "Жанна", "Мекка", "Наталля"], ["Ала", "Ніца", "Адэса"]),
    "-е на канцы": (["Мерыме", "Душанбе", "Сетне Хамуас"],
                    ["Мерымэ", "Душанбэ", "Філе", "Піке", "Таўрыяне", "Гараджане", "Акрыянне",
                     "Залессе"]),
    # «іу/ыу» § 9 пп. 1, 5 не тлумачаць (Дарыус, Лондыніум): шаблон іх не называе
    # Анціас, Салардзіон, Сіа-Копа — з гласарыяў гульняў, § 9 пп. 5, 1
    "іа/іо": (["Адрыана", "Біолаг", "Анціас", "Салардзіон", "Гара Сіа-Копа"],
              ["Марыя", "Іосіф", "Іаан", "Дарыус", "Лондыніум"]),
    "й": (["Майер"], ["Драйзер", "Кландайк", "Маер"]),
    # § 19 п. 1: пасля л, с, ц, дз, н, з ь правільны — шаблон іх не называе
    "ь раздзяляльны": (["Бьорн", "Мурьета", "Дьюк", "Мьюр", "Каньон", "Шампіньон", "Бульон"],
                       ["Гарыбальдзі", "Мюлер", "Б’ёрн", "Тэнардзье", "Карбюзье", "Нью-Ёрк",
                        "Жульен", "Месье", "Мацьё", "Ільюшын", "Дзьюі", "Тэньер"]),
    "-дт": (["Гумбальдт"], ["Гумбальт", "Шміт"]),
    "Ў на пачатку": (["Ўрал", "Джо Ўайлд"], ["Урал", "Узда"]),
    "часціцы": (["Людвіг ван Бетховен", "Лопэ дэ Вега", "Ла-Манш"],
                ["Ванда", "Дарэмна", "Імунітэт да X", "Схільнасць да …"]),
    "аль-, эд-": (["Амад эд-Дзін", "Махамед эль-Куні"], ["Альбіна", "Эдуард"]),
    "Мак-, Ібн": (["Мак-Кінлі", "Ібн Сіна", "Д’Артаньян", "Д'Артаньян", "О’Генры"],
                  ["Макбет", "Санта", "Пад’ёмны Мост", "Д'ябал", "Д’ябальская Вежа",
                   "Нью-Авалон", "Сент-Айвз", "Сан-Францыска", "Санкт-Пецярбург", "Сен-Мішэль",
                   "Тэр-Петрасян"]),
}


def ids(word):
    return [tid for tid, _, _ in pravapis.check(word)]


class ExcerptTest(unittest.TestCase):
    def test_point_only(self):
        text = pravapis.excerpt("12.7")
        self.assertTrue(text.startswith("### § 12."))
        self.assertIn("7. Зычныя д, т або дз, ц", text)
        self.assertNotIn("6. ", text)
        self.assertLess(len(text.split("\n")), 10)

    def test_last_point_of_paragraph_stops_at_next_paragraph(self):
        text = pravapis.excerpt("17.3")
        self.assertIn("Наталля", text)
        self.assertNotIn("§ 18", text)

    def test_whole_paragraph_and_punctuation(self):
        self.assertIn("5. ", pravapis.excerpt("§12"))
        self.assertTrue(pravapis.excerpt("64.1").startswith("### § 64."))

    def test_no_chapter_headings_or_footnotes(self):
        text = pravapis.excerpt("41")
        self.assertNotIn("[^fn-", text)
        self.assertNotIn("## ГЛАВА", pravapis.excerpt("17"))

    def test_refs(self):
        for ref in ("12", "12.7", "§12.7", "§ 12.7"):
            self.assertTrue(pravapis.exists(ref), ref)
        for ref in ("12.9", "99", "12a", "", "§", "12.0", "0", "pravapis:§12.7"):
            self.assertFalse(pravapis.exists(ref), ref)
        self.assertEqual(pravapis.label("12"), "§ 12")
        self.assertEqual(pravapis.label("§12.7"), "§ 12 п. 7")
        with self.assertRaises(ValueError):
            pravapis.excerpt("12.9")
        with self.assertRaises(ValueError):
            pravapis.excerpt("99")

    def test_every_trigger_ref_exists(self):
        for tid, _, refs, _ in pravapis.TRIGGERS:
            for ref in refs:
                self.assertTrue(pravapis.exists(ref), f"{tid}: {ref}")


class TriggerTest(unittest.TestCase):
    def test_every_trigger_has_examples(self):
        self.assertEqual(set(EXAMPLES), {tid for tid, *_ in pravapis.TRIGGERS})

    def test_de_te_is_not_a_trigger(self):
        # § 12 п. 7 — «па слоўніку»; на гульнях 115 спрацаванняў, 0 памылак
        for word in ("Дэвід", "Тэрэза", "Дэфо", "Сюжэт", "Кратэр", "Аль-Ды"):
            self.assertNotIn("12.7", [r for _, refs, _ in pravapis.check(word) for r in refs], word)

    def test_examples(self):
        for tid, (yes, no) in EXAMPLES.items():
            for word in yes:
                self.assertIn(tid, ids(word), f"{tid} мусіць спрацаваць на «{word}»")
            for word in no:
                self.assertNotIn(tid, ids(word), f"{tid} не мусіць спрацаваць на «{word}»")

    def test_run(self):
        out = io.StringIO()
        with mock.patch.object(pravapis, "known_words", return_value=set()), \
                contextlib.redirect_stdout(out):
            self.assertEqual(pravapis.run(["Аль-Ды"], short=True), 0)
            self.assertEqual(pravapis.run(["12.9"]), 1)
        text = out.getvalue()
        self.assertIn("§ 25 п. 2", text)
        self.assertNotIn("З малой літары пішуцца", text)   # --short: без тэксту пункта

    def test_run_skips_known_words(self):
        out = io.StringIO()
        with mock.patch.object(pravapis, "known_words", return_value={"ацаленне"}), \
                contextlib.redirect_stdout(out):
            pravapis.run(["Ацаленне"], short=True)
        self.assertIn("шаблоны не спрацавалі", out.getvalue())

    def test_run_without_docs(self):
        # пакет без docs/: паведамленне і спасылка, без FileNotFoundError
        pravapis._paragraphs.cache_clear()
        self.addCleanup(pravapis._paragraphs.cache_clear)
        out = io.StringIO()
        with mock.patch.object(pravapis, "DOCS", os.path.join(tempfile.gettempdir(), "няма-docs")), \
                mock.patch.object(pravapis, "known_words", return_value=set()), \
                contextlib.redirect_stdout(out):
            self.assertEqual(pravapis.run(["12.7"]), 1)
            self.assertEqual(pravapis.run(["Майер"]), 0)
        text = out.getvalue()
        self.assertIn("Тэксту Правілаў няма", text)
        self.assertIn("docs/pravapis/arfahrafija.md#p12", text)
        self.assertIn("§ 16 п. 3", text)


def found(query, mode="word"):
    return [pravapis.label(ref) for ref, _ in pravapis.find(query, mode)]


class FindTest(unittest.TestCase):
    """`belloc pravapis --find`: дзе слова ў Правілах, хоць у тэксце яно з націскам (мо́ва)."""

    def test_word_with_stress_in_text(self):
        self.assertIn("§ 2 п. 1", found("мова"))
        self.assertIn("§ 4 п. 1", found("мова"))

    def test_case_and_stress_in_query_do_not_matter(self):
        self.assertEqual(found("МОВА"), found("мова"))
        self.assertEqual(found("мо́ва"), found("мова"))

    def test_secondary_stress(self):
        self.assertEqual(found("вогнетрывалы"), ["§ 5 п. 2"])        # во̀гнетрыва́лы, U+0300

    def test_snippet_keeps_stress_marks(self):
        snippet = dict(pravapis.find("мова"))["2.1"]
        self.assertIn("ко́лас, мо́ва, до́ўга", snippet)

    def test_snippet_cut_at_word_edges(self):
        # не «…ціскам» і не «…́чны»: націск не адрываецца ад сваёй літары
        for query in ("мова", "возера"):
            for _, snippet in pravapis.find(query):
                words = snippet.strip("…").split()
                self.assertNotIn(words[0][0], "̀́", snippet)
        snippet = dict(pravapis.find("мова"))["2.1"]
        self.assertTrue(snippet.startswith("…") and snippet[1:].split()[0] in pravapis.excerpt("2.1").split(),
                        snippet)

    def test_yo_and_apostrophe_fold_like_antykalka(self):
        self.assertIn("§ 1 п. 2", found("цвердых"))                  # цвёрдых
        self.assertIn("§ 19 п. 4", found("аб'ява"))                  # аб’я́ва
        self.assertEqual(found("цвердых", "exact"), [])
        self.assertEqual(found("аб'ява", "exact"), [])

    def test_word_is_whole_part_is_any(self):
        self.assertNotIn("§ 5 п. 2", found("мова"))                  # мо̀вазна́ўства
        self.assertIn("§ 5 п. 2", found("мова", "part"))
        self.assertEqual(found("мовазна"), [])

    def test_exact_is_as_typed(self):
        self.assertEqual(found("мо́ва", "exact"), ["§ 2 п. 1", "§ 4 п. 1"])
        self.assertNotIn("§ 2 п. 1", found("мова", "exact"))
        self.assertIn("§ 44 п. 1", found("мова", "exact"))           # «родная мова!» без націску
        self.assertEqual(found("Мова", "exact"), [])

    def test_exact_stress_is_inside_the_word(self):
        # «мо» не цэлае слова ў «мо́ва»: націск — частка слова, не мяжа
        self.assertNotIn("§ 2 п. 1", found("мо", "exact"))
        self.assertNotIn("§ 2 п. 1", found("ва", "exact"))

    def run_find(self, *args, **kw):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = pravapis.run(list(args), search=True, **kw)
        return rc, out.getvalue()

    def test_run_empty_query(self):
        for q in ("", " ", "́"):
            for mode in ("word", "part", "exact"):
                with self.subTest(q=q, mode=mode):
                    rc, text = self.run_find(q, mode=mode)
                    self.assertEqual(rc, 2)
                    self.assertIn("пусты запыт", text)

    def test_run(self):
        rc, text = self.run_find("Жэнева", "ксілафон")
        self.assertEqual(rc, 0)
        self.assertIn("── Жэнева: 1\n", text)
        self.assertIn("§ 4 п. 4", text)
        self.assertIn("Жэне́ва", text)
        self.assertIn("[docs/pravapis/arfahrafija.md#p4]", text)
        self.assertIn("── ксілафон: 0\n", text)                     # як antykalka, fantasy: rc 0

    def test_run_limit(self):
        rc, text = self.run_find("мова", limit=3)
        self.assertIn("── мова: 11 (паказана 3)", text)
        self.assertEqual(text.count("[docs/pravapis/"), 3)

    def test_run_without_docs(self):
        pravapis._paragraphs.cache_clear()
        self.addCleanup(pravapis._paragraphs.cache_clear)
        with mock.patch.object(pravapis, "DOCS", os.path.join(tempfile.gettempdir(), "няма-docs")):
            rc, text = self.run_find("мова")
        self.assertEqual(rc, 1)
        self.assertIn("Тэксту Правілаў няма", text)


class VitalExamplesTest(unittest.TestCase):
    """Назвы з замеру на 8 гульнях (#27): што шаблоны мусяць назваць, а што — не."""
    COMMON = {"ацаленне", "узгаранне", "бяссонечныя", "скалы"}   # іх ведае GrammarDB

    def refs(self, name):
        return [r for _, refs, _ in pravapis.check(name, self.COMMON) for r in refs]

    def test_real_errors_name_a_point(self):
        for name in ("Майер", "Джо Ўайлд", "Сетне", "Ёппа", "Саннівуд"):
            self.assertTrue(self.refs(name), name)

    def test_correct_names_name_none(self):
        for name in ("Дэвід", "Жульен", "Месье", "Мацьё", "Нью-Авалон", "Сент-Айвз", "Ацаленне",
                     "Узгаранне", "Бяссонечныя Скалы", "Таўрыяне"):
            self.assertEqual(self.refs(name), [], name)


class KnownWordsTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        env = mock.patch.dict(os.environ, {"BELLOC_LOCAL": self.dir})
        env.start()
        self.addCleanup(env.stop)

    def test_without_dictionaries(self):
        self.assertEqual(pravapis.known_words({"Ацаленне"}), set())

    def test_grammardb_word_forms(self):
        os.makedirs(os.path.join(self.dir, "dicts"))
        with open(os.path.join(self.dir, "dicts", "slovy.txt"), "w", encoding="utf-8") as f:
            f.write("ацаленне\nскалы\nпад'ём\n")
        self.assertEqual(pravapis.known_words({"Ацаленне", "Скалы", "Пад’ём", "Пад'ём", "Саннівуд"}),
                         {"ацаленне", "скалы", "пад’ём", "пад'ём"})

    def hunspell(self, unknown):
        os.makedirs(os.path.join(self.dir, "dicts"))
        open(os.path.join(self.dir, "dicts", "be_BY.dic"), "w").close()
        return mock.patch("belloc.lint.hunspell_unknown", return_value=unknown)

    def test_hunspell_prints_only_pieces(self):
        # праграма hunspell дзеліць слова па злучку і друкуе толькі невядомыя часткі
        with self.hunspell({"сетне", "хамуас"}):
            self.assertEqual(pravapis.known_words({"Сетне-Хамуас", "Тэатр"}), {"тэатр"})

    def test_broken_dictionary(self):
        with self.hunspell(set()) as h:
            h.side_effect = UnicodeDecodeError("utf-8", b"", 0, 1, "бітыя")
            self.assertEqual(pravapis.known_words({"Тэатр"}), set())


if __name__ == "__main__":
    unittest.main()
