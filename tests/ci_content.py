"""Выбар тэстаў для PR. Невядомы шлях ці няпэўны спіс змен — поўная матрыца."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys


def changed_files(base, head):
    # Параўноўваем вынік зліцця з базай PR. Без ліміту API на колькасць файлаў,
    # перайменаванне дае абодва шляхі, перанос радка ў імені не дзеліць яго на два.
    parents = subprocess.check_output(["git", "rev-parse", "HEAD^1", "HEAD^2"])
    if parents.decode("ascii").splitlines() != [base, head]:
        return []
    diff = subprocess.check_output(["git", "diff", "--name-only", "--no-renames",
                                    "-z", "HEAD^1", "HEAD", "--"])
    if not diff.endswith(b"\0"):
        return []
    return diff.decode("utf-8").split("\0")[:-1]


def select_checks(files, root=Path(".")):
    """У вынік ідуць толькі вядомыя назвы тэстаў і правераныя id гульняў."""
    checks = set()
    games = {"csv": set(), "glossary": set(), "paths": set()}
    for path in files:
        if path in ("catalog/catalog.json", "catalog/catalog.json.sig"):
            checks.add("test_published_catalog")
            continue
        if path == "README.md" or path.endswith("/README.md"):
            checks.add("test_readme")
            continue

        match = re.fullmatch(r"games/([a-z0-9][a-z0-9._-]*)/(.+)", path)
        if not match:
            return {"checks": "full"}
        gid, rel = match.groups()
        config = root / "games" / gid / "game.json"
        if not config.is_file():
            return {"checks": "full"}
        if rel.startswith("translation/") and rel.endswith(".csv"):
            games["csv"].add(gid)
            games["glossary"].add(gid)  # спасылкі на ключы CSV
        elif rel == "glossary.json":
            games["glossary"].add(gid)
            games["paths"].add(gid)
        elif rel in ("STYLE.md", "CHANGELOG.md", "lint_allow.txt"):
            games["paths"].add(gid)
        else:
            return {"checks": "full"}

    if games["csv"]:
        checks.update(("test_games.GamesTest.test_config_and_payload", "test_games.GamesTest.test_translation_csv"))
    if games["glossary"]:
        checks.add("test_games.GamesTest.test_glossary")
    if games["paths"]:
        checks.add("test_games.GamesTest.test_no_local_paths")
    glacier = any(json.loads((root / "games" / gid / "game.json").read_bytes())["engine"] == "glacier"
                  for gid in games["csv"])
    return {"checks": " ".join(sorted(checks)) or "full",
            "games": json.dumps({k: sorted(v) for k, v in games.items()}),
            "glacier": str(glacier).lower()}


if __name__ == "__main__":
    try:
        result = select_checks(changed_files(os.environ["BASE_SHA"], os.environ["HEAD_SHA"]))
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        print(f"Не ўдалося вызначыць змены, запускаем усе тэсты: {error}", file=sys.stderr)
        result = {"checks": "full"}
    for key, value in result.items():
        print(f"{key}={value}")
