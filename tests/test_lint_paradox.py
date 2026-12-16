"""Разметка Paradox у лінтэры (--paradox): Concept, Glossary, Select_CString.

    python -X utf8 -m unittest discover -s tests
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "core"))

from belloc.lint import pdx_body, pdx_tokens  # noqa: E402


class ParadoxTokensTest(unittest.TestCase):
    def test_concept_case_form_is_not_code(self):
        self.assertEqual(pdx_tokens("[liege|E]"), pdx_tokens("[Concept('liege', 'сюзерэну')|E]"))

    def test_glossary_visible_text_is_not_code(self):
        # Glossary('бачны тэкст', 'КЛЮЧ'): перакладаецца першы аргумент, ключ — другі
        self.assertEqual(pdx_tokens("[Glossary('rattan', 'RATTAN_GLOSS')]"),
                         pdx_tokens("[Glossary( 'ратангу', 'RATTAN_GLOSS' )]"))

    def test_glossary_key_must_match(self):
        self.assertNotEqual(pdx_tokens("[Glossary('rattan', 'RATTAN_GLOSS')]"),
                            pdx_tokens("[Glossary('ратангу', 'OTHER_GLOSS')]"))


class ParadoxBodyTest(unittest.TestCase):
    def test_glossary_text_is_visible(self):
        body = pdx_body("з [Glossary('ратангу', 'RATTAN_GLOSS')] і")
        self.assertIn("ратангу", body)
        self.assertNotIn("RATTAN_GLOSS", body)

    def test_concept_key_is_hidden(self):
        body = pdx_body("[Concept('liege', 'сюзерэну')|E]")
        self.assertIn("сюзерэну", body)
        self.assertNotIn("liege", body)


if __name__ == "__main__":
    unittest.main()
