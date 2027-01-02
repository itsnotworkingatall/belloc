"""Выбар праверак CI і лакальныя спасылкі без даных гульняў."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ci_content import changed_files, select_checks
from test_readme import broken_links, readmes


class ContentTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        for game, engine in (("one", "csv-folder"), ("two", "glacier")):
            path = self.root / "games" / game
            path.mkdir(parents=True)
            (path / "game.json").write_text(json.dumps({"engine": engine}), encoding="utf-8")

    def test_mixed_content(self):
        plan = select_checks(["games/one/translation/a/b.csv", "games/two/glossary.json",
                              "catalog/catalog.json.sig", "README.md"], self.root)
        self.assertEqual(json.loads(plan["games"]), {
            "csv": ["one"], "glossary": ["one", "two"], "paths": ["two"]})
        self.assertEqual(plan["glacier"], "false")
        self.assertCountEqual(plan["checks"].split(), [
            "test_games.GamesTest.test_config_and_payload", "test_games.GamesTest.test_translation_csv",
            "test_games.GamesTest.test_glossary", "test_games.GamesTest.test_no_local_paths",
            "test_published_catalog", "test_readme"])
        self.assertEqual(select_checks(["games/two/translation/a.csv"], self.root)["glacier"], "true")

    def test_single_groups(self):
        self.assertEqual(select_checks(["docs/test/README.md"])["checks"], "test_readme")
        self.assertEqual(select_checks(["catalog/catalog.json"])["checks"], "test_published_catalog")
        for name in ("lint_allow.txt", "STYLE.md", "CHANGELOG.md"):
            self.assertEqual(select_checks(["games/one/" + name], self.root)["checks"],
                             "test_games.GamesTest.test_no_local_paths")

    def test_full(self):
        self.assertEqual(select_checks([])["checks"], "full")
        for path in ("games/one/game.json", "games/one/translation/a.py", "games/unknown/glossary.json",
                     "tests/test_games.py", "core/belloc/config.py", ".github/workflows/ci.yml",
                     "pyproject.toml", "catalog/other.json"):
            with self.subTest(path=path):
                self.assertEqual(select_checks(["README.md", path], self.root)["checks"], "full")

    @patch("ci_content.subprocess.check_output")
    def test_merge_and_rename(self, git):
        git.side_effect = [b"base\nhead\n", b"core/old\nfile.py\0README.md\0"]
        paths = changed_files("base", "head")
        self.assertEqual(paths, ["core/old\nfile.py", "README.md"])
        self.assertIn("--no-renames", git.call_args.args[0])
        self.assertEqual(select_checks(paths)["checks"], "full")
        git.side_effect = [b"other\nhead\n"]
        self.assertEqual(changed_files("base", "head"), [])

    def test_readme_scope(self):
        for folder in ("games/one", "docs", "local/other", ".venv/pkg", "build", ".claude/worktrees/demo"):
            path = self.root / folder
            path.mkdir(parents=True, exist_ok=True)
            (path / "README.md").touch()
        self.assertCountEqual(readmes(self.root), [self.root / "games/one/README.md", self.root / "docs/README.md"])

    def test_local_links(self):
        readme = self.root / "games/README.md"
        (self.root / "some file.md").touch()
        text = ('[a](../some%20file.md#abc) [b](one/) [c](#abc) [d](https://example.org/) '
                '![e](missing.png) <a href="../../outside">x</a>\n[f]: bad.md\n')
        self.assertEqual(list(broken_links(self.root, readme, text)), ["missing.png", "../../outside", "bad.md"])
