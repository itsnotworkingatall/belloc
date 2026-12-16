"""Назва з гласарыя, свядома пакінутая лацінкай, — не разыходжанне (праверка glossary).

    python -X utf8 -m unittest discover -s tests
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "core"))

from belloc.lint import (  # noqa: E402
    Allowlist, Segment, check_glossary, check_spell_and_ruwords, compile_glossary, load_glossary,
)
from belloc.tables import src_hash  # noqa: E402


def msgs(terms, src, dst):
    return list(check_glossary(Segment("f", "k", src, dst), compile_glossary(terms)))


class GlossaryLatinTest(unittest.TestCase):
    def test_translated_name(self):
        self.assertEqual(msgs([("Corodiz", "Кародзіз", [])], "Go to Corodiz.", "Ляці на Кародзіз."), [])

    def test_missing_name_is_a_finding(self):
        self.assertEqual(len(msgs([("Corodiz", "Кародзіз", [])], "Go to Corodiz.", "Ляці туды.")), 1)

    def test_name_kept_in_latin(self):
        self.assertEqual(msgs([("Corodiz", "Кародзіз", [])], "Go to Corodiz.", "Ляці на Corodiz."), [])

    def test_part_of_another_word_is_not_the_name(self):
        self.assertEqual(len(msgs([("Ash", "Эш", [])], "Ash is here.", "Тут Flash.")), 1)

    def test_placeholder_and_tag_are_not_the_name(self):
        terms = [("Player", "гулец", [])]
        self.assertEqual(len(msgs(terms, "Player {Player} wins.", "{Player} перамагае.")), 1)
        self.assertEqual(len(msgs(terms, "<Player>Player wins.", "<Player>Перамога.")), 1)
        self.assertEqual(msgs(terms, "<Player>{Player} wins.", "<Player>{Player} перамагае."), [])

    def test_glossary_override_applies_only_to_the_full_source(self):
        ship = 'Ship "Resolve"'
        data = {"terms": {"Resolve": {
            "bel": "Рашучасць",
            "lint_overrides": {ship: "Рашучы"},
        }}}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "glossary.json"
            path.write_text(json.dumps(data), encoding="utf-8", newline="\n")
            terms, _ = load_glossary(str(path))

        self.assertEqual(msgs(terms, ship, "Карабель «Рашучы»"), [])
        self.assertIn("чакаецца «Рашучы»", msgs(terms, ship, "Карабель «Рашучасць»")[0])
        self.assertEqual(msgs(terms, "Resolve", "Рашучасць"), [])
        self.assertIn("чакаецца «Рашучасць»", msgs(terms, "Resolve", "Рашучы")[0])

    def test_glossary_override_accepts_a_source_hash(self):
        source = "Flare at night."
        terms = [("Flare", "Ракета", [], {"hash:" + src_hash(source): "Успыхні"})]
        self.assertEqual(msgs(terms, source, "Успыхні ўначы."), [])
        self.assertIn("чакаецца «Ракета»", msgs(terms, "Flare at sea.", "Успыхні ў моры.")[0])

    def test_longer_place_name_covers_an_embedded_term(self):
        terms = [("Star", "Зорка", []), ("Star's Harbor", "Светлая гавань", [])]
        source = "Visit Star's Harbor."
        self.assertEqual(msgs(terms, source, "Наведайце Светлую гавань."), [])
        findings = msgs(terms, source, "Наведайце Зорку.")
        self.assertEqual(len(findings), 1)
        self.assertIn("чакаецца «Светлая гавань»", findings[0])

    def test_embedded_term_is_checked_when_the_longer_name_matches_partly(self):
        terms = [("Star", "Зорка", []), ("Star's Harbor", "Зорная гавань", [])]
        source = "Visit Star's Harbor."
        self.assertEqual(msgs(terms, source, "Наведайце Зорную гавань."), [])
        findings = msgs(terms, source, "Наведайце Вугальную гавань.")
        self.assertEqual(len(findings), 1)
        self.assertIn("чакаецца «Зорка»", findings[0])

    def test_visible_words_inside_placeholders_count_as_translation(self):
        terms = [("Coins", "манеты", [])]
        self.assertEqual(msgs(terms, "{0} Coins", "{0} {0:plural:манета|манеты|манет}"), [])
        self.assertEqual(len(msgs(terms, "{0} Coins", "{0} {0:plural:рубель|рублі|рублёў}")), 1)

    def test_shorter_term_is_checked_at_other_positions(self):
        terms = [("Star's Harbor", "Светлая гавань", []), ("Star", "Зорка", [])]
        for source in ("Star and Star's Harbor", "Star's Harbor and Star"):
            with self.subTest(source=source):
                findings = msgs(terms, source, "Светлая гавань")
                self.assertEqual(len(findings), 1)
                self.assertIn("чакаецца «Зорка»", findings[0])

    def test_spell_excerpt_includes_the_flagged_word(self):
        text = "Пачатак апісання. " * 8 + "Засыпце <i>кампостную</i> яму лісцем."
        with patch("belloc.lint.hunspell_unknown", return_value={"кампостную"}):
            findings = check_spell_and_ruwords([Segment("f", "k", None, text)],
                                               "be", None, Allowlist(), {"spell"})
        fragment = findings[0].msg.split(" — ", 1)[1]
        self.assertIn("кампостную яму", fragment)
        self.assertTrue(fragment.startswith("…"))
        self.assertLessEqual(len(fragment), 70)

    def test_spell_excerpt_includes_the_corresponding_source_sentence(self):
        source = "Read the instructions. " + "Background information " * 12 + "ends here. Fill the compost pit."
        text = "Прачытайце інструкцыі. Кароткае апісанне. Засыпце кампостную яму."
        segment = Segment("f", "k", source, text)
        with patch("belloc.lint.hunspell_unknown", return_value={"кампостную"}):
            findings = check_spell_and_ruwords([segment], "be", None, Allowlist(), {"spell"})

        self.assertIn("Fill the compost pit.", findings[0].source_excerpt)
        self.assertLessEqual(len(findings[0].source_excerpt), 96)


if __name__ == "__main__":
    unittest.main()
