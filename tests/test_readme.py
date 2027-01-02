"""Лакальныя спасылкі і прыватныя шляхі ў README рэпазіторыя. Без сеткі."""
import re
import unittest
from pathlib import Path
from urllib.parse import unquote, urlsplit

from test_games import LOCAL_PATH

ROOT = Path(__file__).resolve().parents[1]
# Спасылкі і выявы Markdown, азначэнні спасылак, а таксама href і src у HTML.
LINK = re.compile(r'''(?:\]\(|^\s{0,3}\[[^\]\n]+\]:)[ \t]*(?:<([^>\n]+)>|([^\s)]+))'''
                  r'''|(?:href|src)=["']([^"']+)["']''', re.MULTILINE | re.IGNORECASE)


def broken_links(root, readme, text):
    for match in LINK.finditer(text):
        url = next(value for value in match.groups() if value)
        parts = urlsplit(url)
        if parts.scheme == "file":
            yield url
            continue
        if parts.scheme or parts.netloc or not parts.path:
            continue
        # Правяраем файл або папку. Якар унутры старонкі і параметры не частка шляху.
        path = unquote(parts.path)
        if "\\" in path or ":" in path or "\0" in path:
            yield url
            continue
        base = root if path.startswith("/") else readme.parent
        target = (base / path.lstrip("/")).resolve()
        if not target.is_relative_to(root) or not target.exists():
            yield url


def readmes(root):
    # Не заходзім у лакальныя працоўныя дрэвы, зборкі і ўсталяваныя бібліятэкі.
    for folder, dirs, files in root.walk():
        dirs[:] = [d for d in dirs if d not in {".git", ".venv", "local", "build", "dist", "__pycache__"}]
        if folder == root / ".claude" and "worktrees" in dirs:
            dirs.remove("worktrees")
        if "README.md" in files:
            yield folder / "README.md"


class ReadmeTest(unittest.TestCase):
    def test_readmes(self):
        self.assertTrue((ROOT / "README.md").is_file())
        for readme in readmes(ROOT):
            with self.subTest(path=readme.relative_to(ROOT)):
                self.assertFalse(readme.is_symlink())
                text = readme.read_text(encoding="utf-8")
                self.assertIsNone(LOCAL_PATH.search(text), "Лакальны шлях у README")
                self.assertEqual(list(broken_links(ROOT, readme, text)), [])
