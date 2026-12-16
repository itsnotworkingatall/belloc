"""Аўтаабнаўленне лаўнчара (launcher/update.py) і запускальнік (launcher/stub.py) — без
сапраўдных exe: zip рэліза выдуманы, самаправерка і запуск падстаўляюцца.

    python -X utf8 -m unittest discover -s tests
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
import zipfile

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, "..", "core"))
sys.path.insert(0, os.path.join(HERE, "..", "launcher"))

from belloc import catalog  # noqa: E402
import stub  # noqa: E402
import update  # noqa: E402


def layout(root: str, current: str, good: str | None = None, versions=(), stub_data=b"stub-1"):
    """Раскладка лаўнчара: запускальнік, versions.json і app-<версія>/belloc.exe."""
    os.makedirs(root, exist_ok=True)
    with open(os.path.join(root, update.STUB), "wb") as f:
        f.write(stub_data)
    for v in versions or (current,):
        d = os.path.join(root, f"app-{v}")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, update.APP_EXE), "wb") as f:
            f.write(f"app {v}".encode())
    update.write_versions(root, {"current": current, "good": good or current})


class UpdateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.old_appdata = os.environ.get("LOCALAPPDATA")
        os.environ["LOCALAPPDATA"] = os.path.join(self.tmp, "appdata")
        self.root = update.home()
        layout(self.root, "0.5")
        self.logs = []

    def tearDown(self):
        if self.old_appdata is None:
            os.environ.pop("LOCALAPPDATA", None)
        else:
            os.environ["LOCALAPPDATA"] = self.old_appdata
        shutil.rmtree(self.tmp, ignore_errors=True)

    def release_zip(self, version="0.6", extra=None, stub_data=b"stub-2") -> dict:
        """zip як з launcher/build.py і запіс "launcher" каталога для яго."""
        path = os.path.join(self.tmp, f"belloc-launcher_{version}.zip")
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("belloc-launcher/belloc.exe", stub_data)
            z.writestr("belloc-launcher/versions.json", json.dumps({"current": version, "good": version}))
            z.writestr(f"belloc-launcher/app-{version}/belloc.exe", f"app {version}")
            z.writestr(f"belloc-launcher/app-{version}/_internal/lib.dll", "dll")
            for name, data in (extra or {}).items():
                z.writestr(name, data)
        return {"version": version, "page": "https://github.com/x",
                "package": {"url": path, "sha256": catalog.sha256(path), "size": os.path.getsize(path)}}

    def prepare(self, info, ok=True):
        seen = []

        def check(folder, src):
            seen.append(folder)
            self.assertTrue(folder.endswith(".tmp"))                     # правяраецца да пераключэння
            self.assertTrue(os.path.isfile(os.path.join(folder, "belloc.exe")))
            return ok, "справаздача"
        return update.prepare(info, self.root, "catalog.json", self.logs.append, check), seen

    def test_layout_detection(self):
        exe = os.path.join(self.root, "app-0.5", "belloc.exe")
        self.assertTrue(update.same(update.root_of(exe), self.root))
        self.assertTrue(update.can_update(self.root))
        self.assertIsNone(update.root_of(os.path.join(self.tmp, "belloc", "belloc.exe")))   # старая раскладка
        other = os.path.join(self.tmp, "Downloads", "belloc-launcher")
        layout(other, "0.5")
        self.assertFalse(update.can_update(update.root_of(os.path.join(other, "app-0.5", "belloc.exe"))))
        self.assertIsNone(update.root_of())                 # з зыходнікаў — не абнаўляецца

    def test_prepare_switches_after_selftest(self):
        version, seen = self.prepare(self.release_zip())
        self.assertEqual(version, "0.6")
        self.assertEqual(len(seen), 1)
        self.assertTrue(os.path.isfile(os.path.join(self.root, "app-0.6", "_internal", "lib.dll")))
        self.assertFalse(os.path.exists(os.path.join(self.root, "app-0.6.tmp")))
        self.assertEqual(update.read_versions(self.root), {"current": "0.6", "good": "0.5"})
        with open(os.path.join(self.root, "belloc.exe"), "rb") as f:
            self.assertEqual(f.read(), b"stub-2")                       # запускальнік абноўлены
        self.assertTrue(update.ready(self.root, "0.6"))
        self.assertEqual(self.prepare(self.release_zip())[1], [])      # другі раз — нічога не робіць

    def test_failed_selftest_keeps_old(self):
        with self.assertRaises(SystemExit) as cm:
            self.prepare(self.release_zip(), ok=False)
        self.assertIn("самаправерку", str(cm.exception))
        self.assertFalse(os.path.exists(os.path.join(self.root, "app-0.6")))
        self.assertFalse(os.path.exists(os.path.join(self.root, "app-0.6.tmp")))
        self.assertEqual(update.read_versions(self.root), {"current": "0.5", "good": "0.5"})
        with open(os.path.join(self.root, "belloc.exe"), "rb") as f:
            self.assertEqual(f.read(), b"stub-1")

    def test_bad_zip_refused(self):
        info = self.release_zip()
        info["package"]["sha256"] = "0" * 64
        with self.assertRaises(SystemExit):                  # sha256 не супадае з каталогам
            self.prepare(info)
        for extra in ({"belloc-launcher/app-0.6/../../evil.exe": "x"}, {"evil.txt": "x"},
                      {"belloc-launcher/app-0.7/belloc.exe": "x"}):
            with self.subTest(extra=list(extra)), self.assertRaises(SystemExit):
                self.prepare(self.release_zip(extra=extra))
        self.assertEqual(update.read_versions(self.root)["current"], "0.5")
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "evil.exe")))

    def test_mark_good_and_cleanup(self):
        layout(self.root, "0.7", good="0.6", versions=("0.4", "0.5", "0.6", "0.7"))
        os.makedirs(os.path.join(self.root, "app-0.8.tmp"))
        update.cleanup(self.root, running="0.5")
        self.assertEqual(sorted(n for n in os.listdir(self.root) if n.startswith("app-")),
                         ["app-0.5", "app-0.6", "app-0.7"])
        update.mark_good(self.root, "0.7")
        self.assertEqual(update.read_versions(self.root), {"current": "0.7", "good": "0.7"})
        update.cleanup(self.root, running="0.7")
        self.assertEqual(sorted(n for n in os.listdir(self.root) if n.startswith("app-")), ["app-0.7"])

    def test_migrate(self):
        src = os.path.join(self.tmp, "Downloads", "belloc-launcher")
        shutil.rmtree(self.root)
        layout(src, "0.5", stub_data=b"stub-src")
        made = []
        dst = update.migrate(src, "0.5", log=self.logs.append, shortcut=lambda t, log: made.append(t))
        self.assertTrue(update.same(dst, update.home()))
        self.assertEqual(update.read_versions(dst), {"current": "0.5", "good": "0.5"})
        self.assertTrue(os.path.isfile(os.path.join(dst, "app-0.5", "belloc.exe")))
        self.assertEqual(made, [os.path.join(dst, "belloc.exe")])
        self.assertTrue(os.path.isdir(src))                  # старая папка застаецца — выдаляе гулец
        # у сталым месцы ўжо навейшы: ён і застаецца current
        layout(dst, "0.9", versions=("0.5", "0.9"), stub_data=b"stub-new")
        update.migrate(src, "0.5", log=self.logs.append, shortcut=lambda t, log: None)
        self.assertEqual(update.read_versions(dst)["current"], "0.9")
        with open(os.path.join(dst, "belloc.exe"), "rb") as f:
            self.assertEqual(f.read(), b"stub-new")


    @unittest.skipUnless(sys.platform == "win32", "ярлыкі — толькі Windows")
    def test_shortcut_unicode(self):
        target = os.path.join(self.tmp, "Андрэй", "belloc.exe")       # кірылічнае імя карыстальніка
        os.makedirs(os.path.dirname(target))
        open(target, "wb").close()
        folder = os.path.join(self.tmp, "Працоўны стол")
        os.makedirs(folder)
        update.make_shortcuts(target, self.logs.append, folders=[folder])
        self.assertEqual(self.logs, [])
        with open(os.path.join(folder, "belloc.lnk"), "rb") as f:
            data = f.read()
        self.assertIn("Андрэй".encode("utf-16-le"), data)            # шлях не ператвораны ў «??????»
        self.assertIn(stub.APP_ID.encode("utf-16-le"), data)

    @unittest.skipUnless(sys.platform == "win32", "ярлыкі — толькі Windows")
    def test_shortcut_path_alias(self):
        import ctypes
        from unittest.mock import patch
        target = os.path.join(self.root, update.STUB)
        short = ctypes.create_unicode_buffer(32768)
        self.assertTrue(ctypes.windll.kernel32.GetShortPathNameW(target, short, len(short)))
        with patch.dict(os.environ, {"BELLOC_TEST_ROOT": os.path.dirname(short.value)}):
            self.assertTrue(update._shortcut_matches(os.path.join("%BELLOC_TEST_ROOT%", update.STUB), target))
            self.assertFalse(update._shortcut_matches(os.path.join("%BELLOC_TEST_ROOT%", "app-0.5",
                                                                   update.APP_EXE), target))

    @unittest.skipUnless(sys.platform == "win32", "ярлыкі — толькі Windows")
    def test_repair_shortcuts(self):
        from pathlib import Path
        from unittest.mock import patch
        target = os.path.join(self.root, update.STUB)
        old, other, missing = [Path(self.tmp, d) for d in ("Пуск", "Іншы", "Стол")]
        for d in (old, other, missing):
            d.mkdir()
        link, foreign = old / "belloc.lnk", other / "belloc.lnk"
        with patch.object(stub, "APP_ID", "Belloc.Test"):
            update.write_shortcut(str(link), target, "Мая назва")
            update.write_shortcut(str(foreign), os.path.join(self.root, "app-0.5", update.APP_EXE), "Іншы")
        before = foreign.read_bytes()

        def repair():
            update.make_shortcuts(target, self.logs.append, [old, other, missing], repair=True)
            self.assertEqual(self.logs, [])

        repair()
        self.assertIn(stub.APP_ID.encode("utf-16-le"), link.read_bytes())
        self.assertIn("Мая назва".encode("utf-16-le"), link.read_bytes())
        self.assertEqual(foreign.read_bytes(), before)
        self.assertFalse((missing / "belloc.lnk").exists())
        os.utime(link, (1000000000, 1000000000))
        repair()                                              # не перапісвае на кожным старце
        self.assertEqual(link.stat().st_mtime, 1000000000)


class StubTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)

    def test_candidates(self):
        layout(self.root, "0.6", good="0.5", versions=("0.4", "0.5", "0.6", "0.10"))
        self.assertEqual(stub.candidates(self.root), ["0.6", "0.5", "0.10", "0.4"])
        os.remove(os.path.join(self.root, "versions.json"))           # бітая раскладка — навейшая
        self.assertEqual(stub.candidates(self.root)[0], "0.10")
        os.makedirs(os.path.join(self.root, "app-0.11"))              # без exe — не лічыцца
        self.assertNotIn("0.11", stub.candidates(self.root))

    def test_fallback_to_good(self):
        layout(self.root, "0.6", good="0.5", versions=("0.5", "0.6"))
        tried = []
        real = stub.launch
        stub.launch = lambda root, v, args: tried.append(v) or v == "0.5"
        try:
            self.assertEqual(stub.main([], self.root), 0)
        finally:
            stub.launch = real
        self.assertEqual(tried, ["0.6", "0.5"])
        self.assertEqual(stub.read(self.root), {"current": "0.5", "good": "0.5"})   # 0.6 больш не спрабуем

    def test_nothing_starts(self):
        layout(self.root, "0.6")
        msgs = []
        real_launch, real_msg = stub.launch, stub.message
        stub.launch, stub.message = (lambda *a: False), msgs.append
        try:
            self.assertEqual(stub.main([], self.root), 1)
        finally:
            stub.launch, stub.message = real_launch, real_msg
        self.assertIn("releases/latest", msgs[0])


if __name__ == "__main__":
    unittest.main()
