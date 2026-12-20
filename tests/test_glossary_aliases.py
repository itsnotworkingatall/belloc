"""Праверка гласарыя: склонавыя формы ў alt, aliases, назвы КАПСАМ, lint_overrides.

    python -X utf8 -m unittest discover -s tests
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "core"))

from belloc import glossary  # noqa: E402
from belloc.lint import Segment, check_glossary, compile_glossary, load_glossary  # noqa: E402
from belloc.tables import src_hash  # noqa: E402


def msgs(entry, src, dst):
    d = tempfile.mkdtemp()
    try:
        path = os.path.join(d, "glossary.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"characters": entry}, f, ensure_ascii=False)
        terms, _ = load_glossary(path)
    finally:
        shutil.rmtree(d)
    return terms_msgs(terms, src, dst)


def terms_msgs(terms, src, dst):
    return list(check_glossary(Segment("f", "k", src, dst), compile_glossary(terms)))


class CaseFormsTest(unittest.TestCase):
    """Склонавыя формы, якіх не ловіць аснова, ідуць у «alt»."""

    def test_stem_misses_vowel_alternation(self):
        entry = {"Peter": {"bel": "Пётр"}}
        self.assertEqual(len(msgs(entry, "Ask Peter.", "Спытай Пятра.")), 1)

    def test_case_endings_in_alt_count_as_a_match(self):
        entry = {"Peter": {"bel": "Пётр", "alt": ["Пятра", "Пятру"]}}
        self.assertEqual(msgs(entry, "Ask Peter.", "Спытай Пятра."), [])

    def test_fleeting_vowel(self):
        entry = {"Slutsk": {"bel": "Слуцак", "alt": ["Слуцка"]}}
        self.assertEqual(msgs(entry, "Back to Slutsk.", "Назад да Слуцка."), [])
        self.assertEqual(len(msgs(entry, "Back to Slutsk.", "Назад дадому.")), 1)

    def test_old_three_field_terms_still_compile(self):
        compiled = compile_glossary([("Corodiz", "Кародзіз", [])])
        seg = Segment("f", "k", "Go to Corodiz.", "Ляці туды.")
        self.assertEqual(len(list(check_glossary(seg, compiled))), 1)


class AliasesTest(unittest.TestCase):
    entry = {"Motele": {"bel": "Моталь", "aliases": ["Motol", "Motal"]}}

    def test_alias_in_source_requires_the_term(self):
        self.assertEqual(len(msgs(self.entry, "Life in Motol.", "Жыццё ў горадзе.")), 1)
        self.assertEqual(msgs(self.entry, "Life in Motol.", "Жыццё ў Моталі."), [])

    def test_alias_is_a_whole_word(self):
        self.assertEqual(msgs(self.entry, "Motals and more.", "І гэтак далей."), [])

    def test_message_names_the_alias_found(self):
        found = msgs(self.entry, "Life in Motol.", "Жыццё ў горадзе.")
        self.assertIn("Motol (Motele)", found[0])

    def test_caseless_script_alias(self):
        entry = {"Motele": {"bel": "Моталь", "aliases": ["מוטילי"]}}
        self.assertEqual(len(msgs(entry, "עירתי מוטילי", "Маё мястэчка.")), 1)


class CapsTest(unittest.TestCase):
    """Назва КАПСАМ правяраецца як і звычайная."""

    def test_caps_name_requires_the_term(self):
        entry = {"Anna": {"bel": "Ганна"}}
        self.assertEqual(len(msgs(entry, "ASK ANNA.", "СПЫТАЙ ЯЕ.")), 1)
        self.assertEqual(msgs(entry, "ASK ANNA.", "СПЫТАЙ ГАННУ."), [])

    def test_caps_alias(self):
        entry = {"Motele": {"bel": "Моталь", "aliases": ["Motol"]}}
        found = msgs(entry, "LIFE IN MOTOL.", "ЖЫЦЦЁ Ў ГОРАДЗЕ.")
        self.assertEqual(len(found), 1)
        self.assertIn("MOTOL (Motele)", found[0])

    def test_caps_name_kept_in_latin(self):
        entry = {"Pony Island": {"bel": "Поні-Айлэнд"}}
        self.assertEqual(msgs(entry, "WELCOME TO PONY ISLAND", "ВІТАЕМ У PONY ISLAND"), [])

    def test_mixed_case_is_not_matched(self):
        entry = {"Peter": {"bel": "Пётр"}}
        self.assertEqual(msgs(entry, "Ask PEter.", "Спытай яго."), [])


class AliasesWithOverridesTest(unittest.TestCase):
    """Адзін запіс з «aliases» і «lint_overrides»: выключэнне дзейнічае і для іншага напісання."""

    line = "The Workers Council is gone."
    entry = {"Workers' Council": {"bel": "Рада рабочых", "aliases": ["Workers Council"],
                                  "lint_overrides": {line: "Прафсаюз"}}}

    def test_alias_with_the_override_text(self):
        self.assertEqual(msgs(self.entry, self.line, "Прафсаюз знік."), [])

    def test_alias_with_wrong_text_names_the_alias(self):
        found = msgs(self.entry, self.line, "Саюз знік.")
        self.assertEqual(len(found), 1)
        self.assertIn("«Workers Council (Workers' Council)» → чакаецца «Прафсаюз»", found[0])

    def test_override_stays_with_its_line(self):
        found = msgs(self.entry, "The Workers Council meets.", "Прафсаюз збіраецца.")
        self.assertEqual(len(found), 1)
        self.assertIn("чакаецца «Рада рабочых»", found[0])


class CapsWithOverridesTest(unittest.TestCase):
    """Назва КАПСАМ праходзіць праз тыя ж lint_overrides, што і звычайная."""

    # Як запіс «Freezing» у Frostpunk: выключэнні па хэшы радка; радкі выдуманыя
    entry = {"Freezing": {"bel": "Мароз", "lint_overrides": {
        "hash:" + src_hash("Freezing fog"): "Ледзяная смуга",
        "hash:" + src_hash("FREEZING FOG"): "Ледзяная смуга",
    }}}

    def test_line_with_its_override(self):
        self.assertEqual(msgs(self.entry, "Freezing fog", "Ледзяная смуга"), [])

    def test_caps_line_with_its_override(self):
        self.assertEqual(msgs(self.entry, "FREEZING FOG", "ЛЕДЗЯНАЯ СМУГА"), [])
        found = msgs(self.entry, "FREEZING FOG", "СМУГА")
        self.assertEqual(len(found), 1)
        self.assertIn("«FREEZING (Freezing)» → чакаецца «Ледзяная смуга»", found[0])

    def test_caps_line_without_override_wants_the_term(self):
        found = msgs(self.entry, "FREEZING NIGHT", "ЛЮТАЯ НОЧ")
        self.assertEqual(len(found), 1)
        self.assertIn("чакаецца «Мароз»", found[0])
        self.assertEqual(msgs(self.entry, "FREEZING NIGHT", "МАРОЗНАЯ НОЧ"), [])


class CapsNestedTest(unittest.TestCase):
    """Назва КАПСАМ унутры даўжэйшай назвы КАПСАМ — як укладзеныя назвы на main."""

    def test_longer_caps_name_covers_the_embedded_term(self):
        terms = [("Star", "Зорка", []), ("Star's Harbor", "Светлая гавань", [])]
        self.assertEqual(terms_msgs(terms, "VISIT STAR'S HARBOR.", "НАВЕДАЙЦЕ СВЕТЛУЮ ГАВАНЬ."), [])
        found = terms_msgs(terms, "VISIT STAR'S HARBOR.", "НАВЕДАЙЦЕ ЗОРКУ.")
        self.assertEqual(len(found), 1)
        self.assertIn("чакаецца «Светлая гавань»", found[0])

    def test_embedded_caps_term_is_checked_when_the_longer_name_matches_partly(self):
        terms = [("Star", "Зорка", []), ("Star's Harbor", "Зорная гавань", [])]
        self.assertEqual(terms_msgs(terms, "VISIT STAR'S HARBOR.", "НАВЕДАЙЦЕ ЗОРНУЮ ГАВАНЬ."), [])
        found = terms_msgs(terms, "VISIT STAR'S HARBOR.", "НАВЕДАЙЦЕ ВУГАЛЬНУЮ ГАВАНЬ.")
        self.assertEqual(len(found), 1)
        self.assertIn("«STAR (Star)» → чакаецца «Зорка»", found[0])

    def test_caps_alias_nested_in_a_longer_name(self):
        entries = {"Ono": {"bel": "Она"}, "Ono-Puncho": {"bel": "Она-Пунча", "aliases": ["Ono Puncho"]}}
        self.assertEqual(msgs(entries, "MEET ONO PUNCHO", "СУСТРЭНЦЕ ОНА-ПУНЧА"), [])
        found = msgs(entries, "MEET ONO PUNCHO", "СУСТРЭНЦЕ ЯГО")
        self.assertEqual(len(found), 1)
        self.assertIn("«ONO PUNCHO (Ono-Puncho)»", found[0])


class MalformedFieldsTest(unittest.TestCase):
    """Лінтэр не выклікае validate: зламанае поле не мусіць ламаць праверку."""

    def test_alt_as_a_string_is_ignored(self):
        entry = {"Peter": {"bel": "Пётр", "alt": "Пятра"}}
        self.assertEqual(len(msgs(entry, "Ask Peter.", "Спытай яго.")), 1)

    def test_null_alt(self):
        entry = {"Peter": {"bel": "Пётр", "alt": None}}
        self.assertEqual(len(msgs(entry, "Ask Peter.", "Спытай яго.")), 1)

    def test_aliases_as_a_string_is_ignored(self):
        entry = {"Motele": {"bel": "Моталь", "aliases": "Motol"}}
        self.assertEqual(msgs(entry, "I want o and M.", "Хачу."), [])

    def test_empty_alias_matches_nothing(self):
        entry = {"Motele": {"bel": "Моталь", "aliases": [""]}}
        self.assertEqual(msgs(entry, "Any line at all.", "Любы радок."), [])

    def test_lowercase_alias_is_not_a_name(self):
        entry = {"Motele": {"bel": "Моталь", "aliases": ["motel"]}}
        self.assertEqual(msgs(entry, "A motel by the road.", "Матэль ля дарогі."), [])


class ValidateTest(unittest.TestCase):
    def errors(self, info):
        return glossary.validate({"places": {"Motele": {"bel": "Моталь", **info}}})

    def test_new_fields_are_optional(self):
        self.assertEqual(self.errors({}), [])

    def test_valid_fields(self):
        self.assertEqual(self.errors({"alt": ["Моталі"], "aliases": ["Motol"]}), [])

    def test_alt_must_be_a_list(self):
        self.assertEqual(len(self.errors({"alt": "Моталі"})), 1)

    def test_lowercase_alias(self):
        self.assertEqual(len(self.errors({"aliases": ["motel"]})), 1)


if __name__ == "__main__":
    unittest.main()
