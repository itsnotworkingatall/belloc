"""Дадатковыя ключы лакалізацыі і кароткія надпісы ў сцэнах."""
import unittest
from unittest import mock

from belloc import catalog, payload
from belloc.engines import unity_textasset_csv as engine
from belloc.engines.unity_textasset_csv import scene_text, textasset_csv as csv


class ExtraKeysTest(unittest.TestCase):
    def scan(self, keys, existing=(), found=None):
        config = {"scenes": {"extra_keys": keys}}
        rows = [(0, "t", t, {"en": t}, "") for t in existing]
        with mock.patch.object(scene_text, "scan", return_value=dict(found or {})):
            return csv.scan_scenes(config, "en", rows, "unused")

    def test_exact_case_and_punctuation(self):
        found = self.scan(["word", "WORD", "Example...", "Example."], ["WORD", "Example."])
        self.assertEqual(set(found), {"word", "Example..."})

    def test_no_duplicates_or_replaced_context(self):
        found = self.scan(["word", "word", "sign"], found={"sign": ["object"]})
        self.assertEqual(set(found), {"word", "sign"})
        self.assertEqual(found["sign"], ["object"])
        self.assertEqual(len(found["word"]), 1)

    def test_no_extra_keys(self):
        self.assertEqual(self.scan([], ["word"]), {})

    def test_scenes_require_schema_8(self):
        loc = mock.Mock(source_lang="en")
        for scenes in ({}, {"ignore": ["word"]}, {"extra_keys": [], "include_hashes": []},
                       {"extra_keys": ["word"]}, {"include_hashes": [csv.key_hash("word")]}):
            with self.subTest(scenes=scenes):
                loc.section.return_value = {"scenes": scenes}
                result = engine.payload(loc)
                self.assertEqual(result["textasset_csv"]["scenes"], scenes)
                self.assertEqual(result["schema"], 8)
                entry = {"engine": engine.NAME, "payload_schema": result["schema"]}
                self.assertTrue(catalog.supported(entry))
                with mock.patch.object(payload, "SCHEMA", 7):
                    self.assertFalse(catalog.supported(entry))

    def test_without_scenes_keeps_base_schema(self):
        loc = mock.Mock(source_lang="en")
        loc.section.return_value = {}
        self.assertNotIn("schema", engine.payload(loc))


class SceneInputsTest(unittest.TestCase):
    def test_short_fragment_by_hash(self):
        config = {"scenes": {"include_hashes": [csv.key_hash("X---")]}}
        env = mock.Mock()
        env.objects = []
        for t in ["X---", "Y---", "A8B", "C__D", "00101", "X_1", "12\n34"]:
            obj = mock.Mock()
            obj.type.name = "TextMesh"
            obj.read.return_value.m_Text = t
            obj.read.return_value.m_GameObject.read.return_value.m_Name = "obj"
            env.objects.append(obj)
        with mock.patch.object(scene_text, "scene_files", return_value=["level1"]), \
                mock.patch.object(scene_text.UnityPy, "load", return_value=env):
            result = csv.scan_scenes(config, "en", [], "test")
        self.assertEqual(set(result), {"X---", "A8B", "C__D"})

    def test_input_in_table(self):
        text = "note,id,ENGLISH,RUSSIAN\n"
        out = scene_text.append_rows(text, ["note", "id", "ENGLISH", "RUSSIAN"],
                                     {"en": 2, "target": 3}, [("word", "слова")], csv.escape)
        self.assertEqual(out, text + ",,word,слова\n")
