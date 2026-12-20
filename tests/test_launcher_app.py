"""Акно лаўнчара (PySide6) без экрана: сетка з каталога, панэль гульні, усталёўка і выдаленне.

    python -X utf8 -m unittest discover -s tests
"""
import io
import os
import sys
import time
import unittest
from contextlib import redirect_stdout

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, "..", "launcher"))

try:
    from PySide6.QtWidgets import QApplication, QMessageBox
except ImportError:                      # PySide6 — толькі для лаўнчара (extra "launcher")
    QApplication = None

from belloc.install import state  # noqa: E402
from belloc import catalog, release, steam  # noqa: E402
from belloc.engines import paradox  # noqa: E402
from test_launcher import Fixture, write_catalog_file  # noqa: E402


def wait(cond, timeout=30):
    end = time.time() + timeout
    while time.time() < end:
        QApplication.processEvents()
        if cond():
            return True
        time.sleep(0.02)
    return False


@unittest.skipIf(QApplication is None, "няма PySide6")
class AppTest(Fixture):
    def setUp(self):
        super().setUp()
        steam.cover = lambda appid: None        # вокладкі — з кэша Steam; у тэсце Steam не чытаем
        import app
        self.app = app
        self.qapp = QApplication.instance() or QApplication([])
        self.answers = []
        self.opened = []
        QMessageBox.question = staticmethod(lambda *a, **k: self.answers.append(a[2]) or QMessageBox.Yes)
        QMessageBox.information = staticmethod(lambda *a, **k: self.answers.append(a[2]))
        QMessageBox.critical = QMessageBox.warning = staticmethod(lambda *a, **k: self.answers.append(a[2]))
        app.QDesktopServices.openUrl = staticmethod(lambda u: self.opened.append(u.toString()))
        self.w = self.window(self.apps)
        self.assertTrue(wait(lambda: self.w.tiles))

    def tearDown(self):
        self.w.close()
        super().tearDown()

    def window(self, apps):
        w = self.app.Window(self.cat, apps)
        w.resize(1000, 700)
        w.load()
        self.assertTrue(wait(lambda: w.refresh_btn.isEnabled() and hasattr(w, "cat")))
        return w

    def idle(self, w=None):
        w = w or self.w
        return wait(lambda: not w.busy)

    def test_callbacks_on_main_thread(self):
        """Вынік фонавай справы — у галоўным патоку: з патоку Job дыялог (перанос лаўнчара)
        вісеў з белым акном і падаў з access violation."""
        from PySide6.QtCore import QThread
        main, seen = QThread.currentThread(), []
        self.w.start(lambda log: "ok", lambda r: seen.append(("done", QThread.currentThread() == main)))
        self.w.start(lambda log: (_ for _ in ()).throw(SystemExit("не")),
                     lambda r: None, lambda t, b: seen.append(("failed", QThread.currentThread() == main)))
        self.assertTrue(wait(lambda: len(seen) == 2 and not self.w.threads))
        self.assertEqual(sorted(seen), [("done", True), ("failed", True)])

    def test_install_and_remove(self):
        w, p = self.w, self.w.panel
        self.assertEqual(w.selected, "demo")                        # адзіная гульня выбрана адразу
        self.assertEqual(p.primary.text(), "Усталяваць")
        self.assertFalse(p.remove.isVisibleTo(p))
        self.assertEqual(w.tiles[0].pill.text(), "Пераклад даступны")
        with redirect_stdout(io.StringIO()):
            p.primary.click()
            self.assertTrue(self.idle())
        self.assertEqual(state.read(self.gamedir)["version"], "1.0")
        self.assertEqual(w.tiles[0].pill.text(), "Пераклад усталяваны")
        self.assertEqual(w.tiles[0].version.text(), "1.0")
        self.assertEqual(w.tiles[0].dot.property("state"), "installed")
        self.assertEqual(p.primary.text(), "Запусціць гульню")      # усё стаіць — можна гуляць
        self.assertTrue(p.remove.isVisibleTo(p))
        self.assertIn("Беларуская", p.hint.text())
        self.assertIn("Беларуская", w.status.text())
        p.primary.click()
        self.assertEqual(self.opened, ["steam://rungameid/7"])
        with redirect_stdout(io.StringIO()):
            p.remove.click()
            self.assertTrue(self.idle())
        self.assertIsNone(state.read(self.gamedir))
        self.assertEqual(p.primary.text(), "Усталяваць")
        self.assertEqual(w.tiles[0].pill.text(), "Пераклад даступны")

    def test_cover_from_catalog(self):
        """Гульні няма ў кэшы Steam — вокладка спампоўваецца па cover з каталога і трапляе ў кэш."""
        from PySide6.QtCore import QBuffer
        from PySide6.QtGui import QImage
        img, buf = QImage(460, 215, QImage.Format_RGB32), QBuffer()
        img.fill(0x336699)
        buf.open(QBuffer.WriteOnly)
        img.save(buf, "PNG")
        png = bytes(buf.data())
        url = "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/7/h/header.png?t=1"
        e = self.entry()
        e["cover"] = url
        self.write_catalog(e)
        real, asked = catalog._get, []

        def get(src, timeout, limit, cover=False):
            if cover:
                asked.append(src)
                return png
            return real(src, timeout, limit)
        catalog._get = get
        self.addCleanup(setattr, catalog, "_get", real)
        w = self.window(self.apps)
        self.addCleanup(w.close)
        self.assertTrue(wait(lambda: not w.tiles[0].cover.pixmap().isNull()))
        self.assertTrue(wait(lambda: not w.panel.cover.pixmap().isNull()))
        # Рамку QFrame ужо ўлічыў: вокладка не закрывае правы край і верхнія куты.
        tile = w.tiles[0]
        tile.ensurePolished()
        tile.layout().activate()
        self.assertEqual(tile.cover.geometry().topLeft(), tile.contentsRect().topLeft())
        self.assertEqual(tile.cover.geometry().right(), tile.contentsRect().right())
        cover = tile.cover.pixmap().toImage()
        for x in (0, cover.width() - 1):
            self.assertEqual(cover.pixelColor(x, 0).alpha(), 0)
            self.assertEqual(cover.pixelColor(x, cover.height() - 1).alpha(), 255)
        self.assertEqual(asked, [url])
        self.assertTrue(catalog.cached_cover("demo", url))
        w2 = self.window(self.apps)                     # другі запуск — з кэша, без сеткі
        self.addCleanup(w2.close)
        self.assertFalse(w2.tiles[0].cover.pixmap().isNull())
        self.assertEqual(asked, [url])

    def test_leave_waits_for_background(self):
        """Выхад, пакуль у фоне спампоўваецца вокладка: QThread, знішчаны падчас працы, спыняе
        працэс (так лаўнчар 0.6 не праходзіў самаправерку). leave чакае паток; не дачакаўся —
        os._exit без знішчэння аб'ектаў Qt."""
        import threading
        e = self.entry()
        e["cover"] = "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/7/h/header.png"
        self.write_catalog(e)
        real, started, release = catalog._get, threading.Event(), threading.Event()

        def get(src, timeout, limit, cover=False):
            if cover:
                started.set()
                release.wait(10)
                raise OSError("няма сеткі")
            return real(src, timeout, limit)
        catalog._get = get
        self.addCleanup(setattr, catalog, "_get", real)
        self.addCleanup(release.set)
        exits = []
        real_exit = self.app.os._exit
        self.app.os._exit = exits.append
        self.addCleanup(setattr, self.app.os, "_exit", real_exit)
        w = self.window(self.apps)
        self.addCleanup(w.close)
        self.assertTrue(started.wait(10))
        self.assertTrue(w.threads)
        self.assertEqual(self.app.leave(w, 3, 0.2), 3)       # паток яшчэ працуе — os._exit(3)
        self.assertEqual(exits, [3])
        self.assertTrue(w.closing)
        release.set()
        self.assertEqual(self.app.leave(w, 0, 10), 0)        # скончыўся — звычайны выхад
        self.assertEqual(exits, [3])
        self.assertFalse(w.threads)

    def test_panel_fields(self):
        p = self.w.panel
        self.assertEqual(p.name.text(), "Demo")
        box, value = p.fields["credits"]
        self.assertTrue(box.isVisibleTo(p))
        self.assertEqual(value.text(), "Нейрапераклад.")
        self.assertFalse(p.fields["changes"][0].isVisibleTo(p))   # «што новага» — толькі для абнаўлення
        self.assertFalse(p.folder.isVisibleTo(p))                  # гульня знойдзена — папка не патрэбна

    def test_filters_and_search(self):
        w = self.w
        self.assertEqual([c.accessibleName() for c in w.chips], ["Усе гульні 1", "На камп’ютары 1", "Абнаўленні 0"])
        self.assertTrue(w.chips[2].count.isHidden())
        w.chips[2].click()                                          # абнаўленняў няма
        self.assertFalse(w.tiles[0].isVisibleTo(w))
        self.assertEqual(w.message.text(), "Нічога не знойдзена")
        self.assertIsNone(w.selected)
        self.assertTrue(w.panel.isHidden())
        w.chips[1].click()
        self.assertTrue(w.tiles[0].isVisibleTo(w))
        w.search.setText("няма такой")
        self.assertFalse(w.tiles[0].isVisibleTo(w))
        w.search.setText("dem")
        self.assertTrue(w.tiles[0].isVisibleTo(w))
        self.assertIs(w.panel.item, w.tiles[0].item)
        self.assertFalse(w.panel.isHidden())

    def test_responsive_grid(self):
        """Сетка, рамка і ўкладкі пры змене памеру ўжо адкрытага акна."""
        w = self.w
        tile = w.tiles[0]
        w.show()
        for width, height, cols in [(1216, 796, 3), (640, 480, 1), (1000, 700, 3), (1120, 700, 3), (1600, 900, 4)]:
            with self.subTest(width=width):
                w.resize(width, height)
                for _ in range(4):
                    self.qapp.processEvents()
                self.assertEqual(w.cols, cols)
                self.assertEqual(w.header.narrow, width == 640)
                self.assertLess(w.chips[0].count.height(), w.chips[0].height())
                self.assertGreaterEqual(tile.cover.x(), 4)
                self.assertEqual(tile.cover.width(), tile.width() - 8)
                self.assertLessEqual(tile.width() * cols + (cols - 1) * self.app.GAP,
                                     w.grid_scroll.viewport().width())
                self.assertTrue(tile.property("selected"))
                self.assertLess(w.panel.primary.y(), w.panel.fields["credits"][0].y())
                self.assertTrue(w.panel.primary.isVisible())

    def test_update_tab_tracks_state(self):
        w = self.w
        tile = w.tiles[0]
        row = tile.item["row"]
        row.update(state="installed", mark={"version": "0.9"})
        w.refresh_item(tile.gid)
        w.chips[2].click()
        self.assertEqual(tile.dot.property("state"), "update")
        self.assertEqual(w.chips[2].count.text(), "1")
        self.assertIn("0.9", w.panel.version.text())
        tile.item["busy"] = "Ставіцца…"
        w.refresh_item(tile.gid)
        self.assertFalse(tile.progress.isHidden())
        self.assertEqual(tile.dot.property("state"), "busy")
        tile.item.pop("busy")
        row["mark"]["version"] = row["entry"]["version"]
        w.refresh_item(tile.gid)
        self.assertTrue(tile.progress.isHidden())
        self.assertTrue(tile.isHidden())
        self.assertIsNone(w.panel.item)
        self.assertTrue(w.chips[2].count.isHidden())

    def new_version(self, version="1.1"):
        """У каталогу — навейшая версія перакладу з уласным пакетам."""
        self.loc.raw["release"] = {**self.loc.raw["release"], "version": version, "changes": "выпраўленні"}
        pl = release.release_payload(self.loc, paradox)
        pkg = os.path.join(self.tmp, f"demo-{version}.zip")
        catalog.build_package(pl, pkg)
        self.write_catalog(catalog.entry(self.loc, pl, pkg, pkg))

    def test_auto_update(self):
        w, p = self.w, self.w.panel
        with redirect_stdout(io.StringIO()):
            p.primary.click()
            self.assertTrue(self.idle())
        self.new_version()
        n = len(self.answers)
        with redirect_stdout(io.StringIO()):
            w.load()                                                # як пры запуску лаўнчара
            self.assertTrue(wait(lambda: w.busy))
            self.assertTrue(self.idle())
        self.assertEqual(len(self.answers), n)                      # сам і без пытанняў
        self.assertEqual(state.read(self.gamedir)["version"], "1.1")
        self.assertFalse(w.update_bar.isVisibleTo(w))
        self.assertEqual(w.tiles[0].pill.text(), "Пераклад усталяваны")
        self.assertEqual(w.tiles[0].version.text(), "1.1")
        self.assertIn("Аўтаабнаўленне перакладаў: 1", w.log_view.toPlainText())

    def test_not_installed_stays(self):
        w = self.w
        self.new_version()
        w.load()
        self.assertTrue(wait(lambda: w.cat["games"]["demo"]["version"] == "1.1"))
        self.assertFalse(w.busy)                                    # не пастаўлены — сам не ставіцца
        self.assertIsNone(state.read(self.gamedir))

    def test_no_games_and_manual_folder(self):
        from PySide6.QtWidgets import QFileDialog
        w = self.window({})                                         # у Steam гульні няма
        p = w.panel
        self.assertEqual([t.gid for t in w.tiles], ["demo"])       # каталог бачны ўсё роўна
        self.assertEqual(w.tiles[0].pill.text(), "Гульня не знойдзена")
        self.assertTrue(p.store.isVisibleTo(p))
        self.assertFalse(p.primary.isVisibleTo(p))
        self.assertTrue(p.folder.isVisibleTo(p))
        self.assertTrue(w.info.isVisibleTo(w))
        # гулец паказвае папку — гульня становіцца «на камп'ютары» і застаецца пасля перазапуску
        QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: self.gamedir)
        w.pick_folder()
        self.assertTrue(wait(lambda: w.items and w.items[0]["row"] is not None))
        self.assertEqual(w.items[0]["row"]["dir"], self.gamedir)
        self.assertEqual(p.primary.text(), "Усталяваць")
        w2 = self.window({})
        self.assertIsNotNone(w2.items[0]["row"])
        w.close()
        w2.close()

    def test_empty_catalog(self):
        write_catalog_file(self.cat, {"schema": 1, "games": {}})
        w = self.window({})
        self.assertEqual(w.message.text(), "Каталог перакладаў пакуль пусты")
        self.assertEqual(w.tiles, [])
        self.assertFalse(w.panel.widget().isVisibleTo(w))
        w.close()

    def launcher_catalog(self, version="9.9"):
        page = f"https://github.com/stopthatnoise/belloc/releases/tag/launcher-v{version}"
        url = f"https://github.com/stopthatnoise/belloc/releases/download/launcher-v{version}/x.zip"
        write_catalog_file(self.cat, {"schema": 1, "games": {"demo": self.entry()}, "launcher": {
            "version": version, "page": page, "changes": "новае",
            "package": {"url": url, "sha256": "a" * 64, "size": 1}}})
        return page

    def test_new_launcher_banner(self):
        w = self.w                                                  # не з раскладкі — толькі спасылка
        self.assertFalse(w.launcher_bar.isVisibleTo(w))
        self.assertFalse(w.move_bar.isVisibleTo(w))
        page = self.launcher_catalog()
        w.load()
        self.assertTrue(wait(lambda: w.launcher_bar.isVisibleTo(w)))
        self.assertIn("Ёсць новы лаўнчар 9.9", w.launcher_label.text())
        linux = sys.platform != "win32"                             # з зыходнікаў: на Linux — дакументацыя
        self.assertEqual(w.launcher_btn.text(), "Як абнавіць" if linux else "Спампаваць")
        w.launcher_btn.click()
        self.assertEqual(self.opened, [catalog.LINUX_DOCS if linux else page])

    def test_launcher_auto_update(self):
        import update
        from test_launcher_update import layout
        root = update.home()                                        # сталае месца (LOCALAPPDATA тэста)
        layout(root, self.app.VERSION)
        calls, restarts = [], []
        real = update.prepare, update.restart
        update.prepare = lambda upd, r, src, log: calls.append((upd["version"], r)) or upd["version"]
        update.restart = restarts.append
        try:
            self.launcher_catalog()
            w = self.app.Window(self.cat, self.apps, root=root)
            w.load()
            self.assertTrue(wait(lambda: w.launcher_ready == "9.9"))
            self.assertEqual(calls, [("9.9", root)])
            self.assertTrue(w.launcher_bar.isVisibleTo(w))
            self.assertIn("Лаўнчар 9.9 гатовы", w.launcher_label.text())
            self.assertEqual(w.launcher_btn.text(), "Перазапусціць")
            self.assertFalse(w.move_bar.isVisibleTo(w))
            w.launcher_btn.click()
            self.assertEqual(restarts, [root])
        finally:
            update.prepare, update.restart = real

    def test_launcher_prepare_fails(self):
        import update
        from test_launcher_update import layout
        root = update.home()
        layout(root, self.app.VERSION)
        calls = []

        def boom(upd, r, src, log):
            calls.append(upd["version"])
            raise SystemExit("Новы лаўнчар 9.9 не прайшоў самаправерку — застаецца гэты.")
        real, update.prepare = update.prepare, boom
        try:
            self.launcher_catalog()
            w = self.app.Window(self.cat, self.apps, root=root)
            w.load()
            self.assertTrue(wait(lambda: w.launcher_btn.text() == "Спампаваць" and w.launcher_bar.isVisibleTo(w)))
            self.assertIn("не прайшоў самаправерку", w.log_view.toPlainText())
            self.assertEqual(len(self.answers), 0)                  # без дыялогу
            w.load()                                                # ⟳ — тую ж версію не паўтараем
            self.assertTrue(wait(lambda: not w.refresh_btn.isEnabled()))
            self.assertTrue(wait(lambda: w.refresh_btn.isEnabled()))
            self.assertEqual(calls, ["9.9"])
        finally:
            update.prepare = real

    def test_launcher_failed_update_and_move(self):
        import update
        from test_launcher_update import layout
        other = os.path.join(self.tmp, "Downloads", "belloc-launcher")
        layout(other, self.app.VERSION)
        moved, restarts = [], []
        real = update.prepare, update.migrate, update.restart
        update.prepare = lambda *a: self.fail("не са сталага месца — не абнаўляецца сам")
        update.migrate = lambda root, v, log: moved.append(root) or update.home()
        update.restart = restarts.append
        try:
            self.launcher_catalog()
            w = self.app.Window(self.cat, self.apps, root=other)
            w.load()
            self.assertTrue(wait(lambda: hasattr(w, "cat")))
            self.assertTrue(w.move_bar.isVisibleTo(w))
            self.assertEqual(w.launcher_btn.text(), "Спампаваць")
            w.move_btn.click()
            self.assertTrue(wait(lambda: restarts))
            self.assertEqual(moved, [other])
            self.assertEqual(restarts, [update.home()])
            self.assertIn("Старую папку можна выдаліць", self.answers[-1])
        finally:
            update.prepare, update.migrate, update.restart = real


if __name__ == "__main__":
    unittest.main()
