"""Праверка падпісанага каталога з рэпазіторыя без сеткі і запуску акна."""
import json
import unittest
from pathlib import Path

from belloc import catalog
from belloc.install import external


class PublishedCatalogTest(unittest.TestCase):
    def test_signed_catalog(self):
        cat = catalog.fetch(catalog.CATALOG_FILE)
        self.assertIsNotNone(cat, "Не ўдалося прачытаць каталог або праверыць яго подпіс")
        self.assertEqual(cat["schema"], catalog.SCHEMA)
        self.assertTrue(cat["launcher"] and cat["launcher"].get("package"), "Няма пакета лаўнчара")
        self.assertTrue(cat["games"], "Каталог пусты")

        # fetch моўчкі адкідае памылковыя запісы. У рэпазіторыі мусіць прайсці кожны.
        raw = json.loads(Path(catalog.CATALOG_FILE).read_bytes())
        self.assertSetEqual(set(cat["games"]), set(raw["games"]))
        for gid, entry in cat["games"].items():
            with self.subTest(game=gid):
                self.assertTrue(catalog.supported(entry), "Лаўнчар не падтрымлівае пераклад")
                self.assertTrue(entry["version"])
                package = entry["package"]
                # Для лакальнага файла fetch дапускае і шляхі, а гульцам патрэбныя URL.
                check = catalog.external_url if entry["engine"] == external.NAME else catalog.safe_url
                self.assertTrue(check(package["url"]))
                self.assertRegex(package["sha256"], catalog.SHA_RE)
                self.assertIs(type(package["size"]), int)
                self.assertTrue(0 < package["size"] <= catalog.MAX_PACKAGE)
