"""Лаўнчар — акно (PySide6): усе пераклады каталога адной сеткай і панэль выбранай гульні.

Уверсе — фільтры («Усе» / «На камп'ютары» / «Абнаўленні»), пошук і абнаўленне спісу; пад імі —
паласа «ёсць абнаўленні — Абнавіць усё» і «ёсць новы лаўнчар». Пасярэдзіне — сетка карткаў
(вокладка, назва, стан; падчас усталёўкі — паласа прагрэсу), справа — панэль выбранай гульні:
што перакладзена, версія, хто пераклаў (credits з каталога), якую мову замяняе, кнопкі.
Унізе — радок стану і журнал, які разгортваецца па кнопцы.

Пасля загрузкі каталога пастаўленыя пераклады абнаўляюцца самі (run_queue(auto=True)), а
лаўнчар у сталым месцы спампоўвае і правярае сваю новую версію (update.py) і прапануе
перазапуск; распакаваны абы-дзе — прапануе пераехаць.

Логіка — games.py (тая ж, што ў кансольным main.py); тут толькі інтэрфейс. Каталог і
сканаванне — у асобным патоку, усталёўка і выдаленне — у асобным працэсе (start_process).
Вокладкі — з лакальнага кэша Steam (steam.cover); калі гульні там няма — па адрасе cover з
каталога (CDN крамы Steam) у фоне, з уласным кэшам (catalog.fetch_cover). Іначай у сетку
лаўнчар ходзіць толькі па каталог, пакеты перакладаў і свае абнаўленні.

    python launcher/app.py [--catalog <url|файл>]
"""
from __future__ import annotations

import argparse
import multiprocessing
import os
import queue
import sys
import time
import traceback
import zlib

from PySide6.QtCore import QEvent, QObject, Qt, QThread, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices, QFont, QFontMetrics, QIcon, QPixmap
from PySide6.QtWidgets import (QApplication, QButtonGroup, QFileDialog, QFrame, QGridLayout, QHBoxLayout,
                               QLabel, QLineEdit, QMainWindow, QMessageBox, QPlainTextEdit, QProgressBar,
                               QPushButton, QScrollArea, QVBoxLayout, QWidget)

from belloc import catalog, steam

import games
import update

NAME = "belloc"                         # назва праграмы: шапка, загаловак акна, дыялогі
TITLE = "беларускія пераклады гульняў"
VERSION = games.VERSION                 # версія лаўнчара (у загалоўку акна; каталог: "launcher")
TILE_W = 212                            # шырыня карткі ў сетцы
COVER_H = 99                            # прапорцыі header.jpg Steam (460×215)
PANEL_W = 300                           # панэль выбранай гульні
GAP = 12
# іконка: побач з app.py, а ў зборцы — у _internal (build.py: --add-data); у exe яна ж праз --icon
ICON = os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__))), "icon.ico")

# фон — нейтральны цёмны; акцэнт — чырвоны брэнда (кнопка дзеяння, выбраная картка)
STYLE = """
QMainWindow, #page, QScrollArea, #panelBody { background: #14161a; }
QWidget { color: #d6d9de; font-family: "Segoe UI Variable Text", "Segoe UI", sans-serif; font-size: 13px; }
#topbar, #bottombar { background: #101215; }
#brand { color: #ffffff; font-size: 16px; font-weight: 700; }
#tagline { color: #8a919b; font-size: 12px; }
QPushButton#chip { background: #22262d; color: #9aa1ab; border: none; border-radius: 13px; padding: 5px 14px;
                   font-size: 12px; }
QPushButton#chip:hover { color: #ffffff; }
QPushButton#chip:checked { background: #e9ecef; color: #14161a; }
QLineEdit#search { background: #22262d; border: 1px solid #22262d; border-radius: 8px; color: #ffffff;
                   padding: 5px 10px; min-width: 190px; }
QLineEdit#search:focus { border: 1px solid #5a6270; }
QPushButton#icon { background: #22262d; border: none; border-radius: 8px; color: #ffffff; font-size: 15px;
                   min-width: 32px; min-height: 28px; padding: 0; }
QPushButton#icon:hover { background: #2f343d; }
#banner { background: #1a2433; }
#banner QLabel { color: #b9d3f3; }
#bannerLauncher { background: #2a1d10; }
#bannerLauncher QLabel { color: #f2cf7a; }
QPushButton#bannerBtn { background: #2f6fd0; color: #ffffff; border: none; border-radius: 6px; padding: 5px 14px;
                        font-weight: 600; }
QPushButton#bannerBtn:hover { background: #4682e0; }
#bannerLauncher QPushButton#bannerBtn { background: #b9831f; }
#bannerLauncher QPushButton#bannerBtn:hover { background: #d29a2c; }
#tile { background: #1c1f25; border: 1px solid #1c1f25; border-radius: 10px; }
#tile:hover { border: 1px solid #343a44; }
#tile[selected="true"] { border: 1px solid #c8102e; }
#tileName { color: #ffffff; font-size: 13px; font-weight: 600; }
#cover { background: #262a31; color: #ffffff; font-weight: 600; border-top-left-radius: 9px;
         border-top-right-radius: 9px; padding: 8px; }
#coverBig { background: #262a31; color: #ffffff; font-size: 15px; font-weight: 600; border-radius: 8px;
            padding: 10px; }
#pill { border-radius: 9px; padding: 2px 9px; font-size: 11px; font-weight: 600;
        background: #2a2f37; color: #9aa1ab; }
#pill[state="available"] { background: #22324a; color: #a9c8f0; }
#pill[state="installed"] { background: #20381f; color: #a7dba9; }
#pill[state="update"], #pill[state="busy"] { background: #3a2f12; color: #f2cf7a; }
#pill[state="wiped"], #pill[state="old"] { background: #44191d; color: #f3b4b8; }
QProgressBar#busy { background: #2a2f37; border: none; border-radius: 2px; max-height: 4px; min-height: 4px; }
QProgressBar#busy::chunk { background: #f2cf7a; border-radius: 2px; }
#detailName { color: #ffffff; font-size: 18px; font-weight: 600; }
#caption { color: #8a919b; font-size: 12px; }
#note { color: #f2cf7a; }
#hint { color: #a7dba9; }
#sub { color: #8a919b; }
#empty { color: #ffffff; font-size: 17px; font-weight: 600; margin-top: 30px; }
QPushButton { background: #2a2f37; color: #d6d9de; border: none; border-radius: 8px; padding: 8px 16px; }
QPushButton:hover { background: #343a44; }
QPushButton#primary { background: #c8102e; color: #ffffff; font-weight: 600; }
QPushButton#primary:hover { background: #e01a3a; }
QPushButton:disabled, QPushButton#primary:disabled { background: #1f2329; color: #59606a; }
QPushButton#link { background: transparent; color: #8fb8ea; text-align: left; padding: 4px 0; }
QPushButton#link:hover { color: #ffffff; }
QPushButton#ghost { background: transparent; color: #8a919b; padding: 6px 4px; text-align: left; }
QPushButton#ghost:hover, QPushButton#ghost:checked { color: #ffffff; }
#status { color: #8a919b; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 0; }
QScrollBar::handle:vertical { background: #2f343d; border-radius: 5px; min-height: 30px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
#log { background: #0b0c0e; color: #c7cdd4; font-family: Consolas, monospace; font-size: 12px; border: none; }
QMessageBox { background: #1c1f25; }
QMessageBox QLabel { color: #d6d9de; }
"""

ACTION_LABEL = {"install": "Усталяваць", "update": "Абнавіць да {v}", "reinstall": "Паставіць нанова"}
COVER_COLORS = ["#4a3b2a", "#2d4a3e", "#3b2d4a", "#4a2a2a", "#1f2f3f", "#4a3f22", "#2a3b4a", "#3f2a40"]
FILTERS = ("Усе", "На камп'ютары", "Абнаўленні")


def plain(text: str = "", name: str | None = None, wrap: bool = False) -> QLabel:
    """Надпіс для тэксту з каталога: толькі звычайны тэкст — HTML з сеткі не разбіраецца."""
    lb = QLabel(str(text))
    lb.setTextFormat(Qt.PlainText)
    if name:
        lb.setObjectName(name)
    lb.setWordWrap(wrap)
    return lb


def cover_path(item: dict) -> str | None:
    """Файл вокладкі без сеткі: лакальны кэш Steam, потым спампаваная раней з каталога."""
    return (steam.cover(item["appid"]) if item["appid"] else None) \
        or catalog.cached_cover(item["id"], item["entry"].get("cover"))


def set_cover(cover: QLabel, item: dict, w: int, h: int):
    """Вокладка (абрэзаная роўна да w×h) або назва на каляровай падкладцы — колер ад id
    гульні, каб у адной гульні ён быў заўсёды той самы."""
    gid = item["id"]
    cover.setFixedSize(w, h)
    cover.setAlignment(Qt.AlignLeft | Qt.AlignBottom)
    path = cover_path(item)
    pix = QPixmap(path) if path else QPixmap()
    if not pix.isNull():
        pix = pix.scaled(w, h, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
        cover.setText("")
        cover.setPixmap(pix.copy((pix.width() - w) // 2, (pix.height() - h) // 2, w, h))
        cover.setStyleSheet("padding: 0")
    else:
        cover.setPixmap(QPixmap())
        cover.setText(item["entry"]["name"])
        cover.setStyleSheet(f"background: {COVER_COLORS[zlib.crc32(gid.encode()) % len(COVER_COLORS)]}")


def repolish(w: QWidget, prop: str, value):
    """Змяніць уласцівасць для стыляў (#pill[state=…], #tile[selected=…]) і перамаляваць."""
    w.setProperty(prop, value)
    w.style().unpolish(w)
    w.style().polish(w)


def item_state(item: dict) -> tuple[str, str]:
    """(state, тэкст) пазнакі гульні: што з перакладам на гэтым камп'ютары."""
    row = item["row"]
    if item.get("busy"):
        return "busy", item["busy"]
    if row is None:
        return "absent", "Няма на камп'ютары"
    if not row["supported"]:
        return "old", "Патрэбны новы лаўнчар"
    if row["state"] == "installed":
        if games.update_available(row):
            return "update", f"Абнаўленне {row['entry']['version']}"
        v = games.installed_version(row)      # None — паставіў `belloc patch` (без нумара версіі)
        return "installed", f"Усталявана · {v}" if v else "Усталявана"
    if row["state"] == "unknown":
        return "installed", "Усталявана"
    if row["state"] == "wiped":
        return "wiped", "Зляцеў пасля абнаўлення гульні"
    return "available", "Можна паставіць"


def needs_update(item: dict) -> bool:
    return item["row"] is not None and games.action(item["row"]) in ("update", "reinstall")


class Job(QObject):
    """Справа ў асобным патоку: fn(log) → вынік; журнал — сігналам."""
    log = Signal(str)
    done = Signal(object)
    failed = Signal(str, bool)          # тэкст, ці гэта Busy (гульня запушчаная)

    def __init__(self, fn):
        super().__init__()
        self.fn = fn

    def run(self):
        try:
            self.done.emit(self.fn(self.log.emit))
        except games.Busy as e:
            self.failed.emit(str(e), True)
        except SystemExit as e:
            self.failed.emit(str(e), False)
        except Exception:
            self.failed.emit(traceback.format_exc(), False)


class Call(QObject):
    """Выклік fn у галоўным патоку. Сігнал Job, злучаны з простай функцыяй, выконвае яе ў
    патоку Job (злучэнне без атрымальніка — прамое), а віджэты і дыялогі з чужога патоку
    падаюць (access violation). Слот гэтага аб'екта — у галоўным патоку: выклік ставіцца ў чаргу."""

    def __init__(self, fn, parent: QObject):
        super().__init__(parent)
        self.fn = fn

    @Slot()
    def zero(self):
        self.fn()

    @Slot(object)
    def one(self, a):
        self.fn(a)

    @Slot(str, bool)
    def two(self, a, b):
        self.fn(a, b)


class Tile(QFrame):
    """Картка ў сетцы: вокладка, назва, стан; клік выбірае гульню."""

    def __init__(self, item: dict, window: "Window"):
        super().__init__()
        self.item, self.window = item, window
        self.gid = item["id"]
        self.setObjectName("tile")
        self.setAttribute(Qt.WA_Hover)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedWidth(TILE_W)
        v = QVBoxLayout(self)
        v.setContentsMargins(1, 1, 1, 1)
        v.setSpacing(0)
        e = item["entry"]
        self.cover = plain("", "cover", wrap=True)
        self.update_cover()
        v.addWidget(self.cover)
        body = QVBoxLayout()
        body.setContentsMargins(10, 8, 10, 10)
        body.setSpacing(6)
        self.name = plain(e["name"], "tileName")
        self.name.setToolTip(e["name"])
        body.addWidget(self.name)
        pill_row = QHBoxLayout()
        self.pill = plain("", "pill")
        pill_row.addWidget(self.pill)
        pill_row.addStretch()
        body.addLayout(pill_row)
        self.progress = QProgressBar()
        self.progress.setObjectName("busy")
        self.progress.setRange(0, 0)            # колькі засталося, рухавік не кажа — бягучая паласа
        self.progress.setTextVisible(False)
        body.addWidget(self.progress)
        v.addLayout(body)
        self.update_view()

    def update_cover(self):
        set_cover(self.cover, self.item, TILE_W - 2, COVER_H)

    def update_view(self):
        state, text = item_state(self.item)
        self.pill.setText(text)
        repolish(self.pill, "state", state)
        self.progress.setVisible(bool(self.item.get("busy")))
        # доўгая назва — у адзін радок з шматкроп'ем, поўная — у падказцы
        # шрыфт — як у #tileName са STYLE: да паказу акна стыль да карткі яшчэ не дайшоў
        font = QFont(self.name.font())
        font.setPixelSize(13)
        font.setWeight(QFont.DemiBold)
        fm = QFontMetrics(font)
        self.name.setText(fm.elidedText(self.item["entry"]["name"], Qt.ElideRight, TILE_W - 22))

    def set_selected(self, on: bool):
        repolish(self, "selected", "true" if on else "false")

    def mousePressEvent(self, event):
        self.window.select(self.gid)
        super().mousePressEvent(event)


class Panel(QScrollArea):
    """Панэль выбранай гульні: што перакладзена, хто пераклаў, кнопкі."""

    FIELDS = (("contents", "Перакладзена"), ("version", "Версія"), ("changes", "Што новага"),
              ("credits", "Нейрапераклад"), ("replaces", "Замяняе мову"))

    def __init__(self, window: "Window"):
        super().__init__()
        self.window = window
        self.item: dict | None = None
        self.setFixedWidth(PANEL_W)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFrameShape(QFrame.NoFrame)
        self.setStyleSheet("QScrollArea { border-left: 1px solid #22262d; }")
        body = QWidget()
        body.setObjectName("panelBody")
        self.lay = QVBoxLayout(body)
        self.lay.setContentsMargins(16, 14, 16, 16)
        self.lay.setSpacing(8)
        self.cover = plain("", "coverBig", wrap=True)
        self.lay.addWidget(self.cover)
        self.name = plain("", "detailName", wrap=True)
        self.lay.addWidget(self.name)
        pill_row = QHBoxLayout()
        self.pill = plain("", "pill")
        pill_row.addWidget(self.pill)
        pill_row.addStretch()
        self.lay.addLayout(pill_row)
        self.fields = {}
        for key, caption in self.FIELDS:
            box = QWidget()
            fl = QVBoxLayout(box)
            fl.setContentsMargins(0, 2, 0, 0)
            fl.setSpacing(1)
            fl.addWidget(plain(caption, "caption"))
            value = plain("", wrap=True)
            fl.addWidget(value)
            self.lay.addWidget(box)
            self.fields[key] = (box, value)
        self.note = plain("", "note", wrap=True)
        self.lay.addWidget(self.note)
        self.lay.addSpacing(4)
        self.primary = QPushButton()
        self.primary.setObjectName("primary")
        self.primary.setCursor(Qt.PointingHandCursor)
        self.primary.clicked.connect(self.on_primary)
        self.store = QPushButton("Старонка ў Steam")
        self.store.clicked.connect(self.open_store)
        self.remove = QPushButton("Выдаліць пераклад")
        self.remove.clicked.connect(lambda: self.item and window.run_action(self.item["id"], "remove"))
        for b in (self.primary, self.store, self.remove):
            self.lay.addWidget(b)
        self.hint = plain("", "hint", wrap=True)
        self.lay.addWidget(self.hint)
        self.page = QPushButton("Старонка перакладу")
        self.page.setObjectName("link")
        self.page.setCursor(Qt.PointingHandCursor)
        self.page.clicked.connect(lambda: self.item and self.item["entry"].get("page")
                                  and QDesktopServices.openUrl(QUrl(self.item["entry"]["page"])))
        self.lay.addWidget(self.page)
        # кнопка не пераносіць радкі — таму пытанне асобным надпісам, а на кнопцы кароткі тэкст
        self.folder_q = plain("Гульня ўсталявана ў іншае месца?", "sub", wrap=True)
        self.lay.addWidget(self.folder_q)
        self.folder = QPushButton("Пазначыць папку гульні")
        self.folder.setObjectName("link")
        self.folder.setCursor(Qt.PointingHandCursor)
        self.folder.clicked.connect(window.pick_folder)
        self.lay.addWidget(self.folder)
        self.lay.addStretch()
        self.setWidget(body)
        self.show_item(None)

    def show_item(self, item: dict | None):
        self.item = item
        self.widget().setVisible(item is not None)
        if item is None:
            return
        e, row = item["entry"], item["row"]
        # шырыня — з запасам на паласу пракруткі, інакш тэкст панэлі выходзіць за край
        set_cover(self.cover, item, PANEL_W - 44, 120)
        self.name.setText(e["name"])
        state, text = item_state(item)
        self.pill.setText(text)
        repolish(self.pill, "state", state)
        values = dict(e)
        values["version"] = e["version"] + (f" ад {catalog.show_date(e['date'])}" if e.get("date") else "")
        if row is not None and games.installed_version(row) and games.update_available(row):
            values["version"] += f" (у вас {games.installed_version(row)})"
        if not needs_update(item):
            values["changes"] = ""
        for key, (box, value) in self.fields.items():
            value.setText(str(values.get(key) or ""))
            box.setVisible(bool(values.get(key)))
        notes = games.notes(row) if row is not None else []
        self.note.setText("\n".join(n[:1].upper() + n[1:] for n in notes))
        self.note.setVisible(bool(notes))
        self.update_buttons()

    def update_buttons(self):
        item = self.item
        if item is None:
            return
        row, busy = item["row"], self.window.busy
        act = games.action(row) if row is not None else None
        installed = row is not None and row["state"] in ("installed", "unknown")
        if act:
            self.primary.setText(ACTION_LABEL[act].format(v=item["entry"]["version"]))
        elif installed and games.store_url(item["appid"]):
            self.primary.setText("Запусціць гульню")
        self.primary.setVisible(bool(act) or (installed and bool(games.store_url(item["appid"]))))
        self.store.setVisible(row is None and bool(games.store_url(item["appid"])))
        self.remove.setVisible(row is not None and row["state"] in ("installed", "unknown", "wiped"))
        self.folder.setVisible(row is None)
        self.folder_q.setVisible(row is None)
        self.page.setVisible(bool(item["entry"].get("page")))
        lang = item["entry"].get("language_name")
        self.hint.setText(f"У гульні выберыце мову «{lang}»." if installed and lang else "")
        self.hint.setVisible(installed and bool(lang))
        for b in (self.primary, self.remove):
            b.setEnabled(not busy)

    def on_primary(self):
        item = self.item
        if item is None or item["row"] is None:
            return
        if games.action(item["row"]):
            self.window.run_action(item["id"], "install")
        else:
            QDesktopServices.openUrl(QUrl(f"steam://rungameid/{int(item['appid'])}"))

    def open_store(self):
        url = games.store_url(self.item["appid"]) if self.item else None
        if url:
            QDesktopServices.openUrl(QUrl(url))


class Window(QMainWindow):
    def __init__(self, catalog_src: str = catalog.CATALOG_URL, apps: dict | None = None,
                 root: str | None = None):
        super().__init__()
        self.catalog_src, self.apps = catalog_src, apps
        self.items: list[dict] = []
        self.tiles: list[Tile] = []
        self.selected: str | None = None
        self.busy = False
        self.cols = 0
        self.threads: list[tuple[QThread, Job]] = []
        self.root = root                # раскладка з запускальнікам (update.root_of) або None
        self.preparing = False          # спампоўваецца новы лаўнчар
        self.covers_loading = False     # спампоўваюцца вокладкі з каталога
        self.closing = False            # акно зачыняецца: фонавыя справы не бяруцца за наступнае
        self.launcher_ready: str | None = None
        self.launcher_tried: set[str] = set()   # версіі, якія ўжо спрабавалі спампаваць у гэтым сеансе
        self.setWindowTitle(f"{NAME} {VERSION} — {TITLE}")
        self.resize(1000, 700)
        self.setMinimumSize(640, 480)
        self.setStyleSheet(STYLE)

        # --- верхняя панэль: брэнд, фільтры, пошук
        top = QFrame()
        top.setObjectName("topbar")
        bar = QHBoxLayout(top)
        bar.setContentsMargins(16, 10, 12, 10)
        bar.setSpacing(8)
        mark = QLabel()
        mark.setPixmap(QIcon(ICON).pixmap(22, 22))
        bar.addWidget(mark)
        brand = QLabel(NAME)
        brand.setObjectName("brand")
        bar.addWidget(brand)
        tagline = QLabel(TITLE)
        tagline.setObjectName("tagline")
        bar.addWidget(tagline)
        bar.addSpacing(14)
        self.filter_group = QButtonGroup(self)
        self.chips = []
        for i, text in enumerate(FILTERS):
            b = QPushButton(text)
            b.setObjectName("chip")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            self.filter_group.addButton(b, i)
            self.chips.append(b)
            bar.addWidget(b)
        self.chips[0].setChecked(True)
        self.filter_group.idClicked.connect(lambda _: self.relayout(force=True))
        bar.addStretch()
        self.search = QLineEdit()
        self.search.setObjectName("search")
        self.search.setPlaceholderText("Пошук гульні")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda _: self.relayout(force=True))
        bar.addWidget(self.search)
        self.refresh_btn = QPushButton("⟳")
        self.refresh_btn.setObjectName("icon")
        self.refresh_btn.setToolTip("Абнавіць спіс")
        self.refresh_btn.setCursor(Qt.PointingHandCursor)
        self.refresh_btn.clicked.connect(self.load)
        bar.addWidget(self.refresh_btn)

        # --- палосы: новы лаўнчар, пераезд у сталае месца і абнаўленні перакладаў
        self.launcher_bar, self.launcher_label, self.launcher_btn = self.banner(
            "bannerLauncher", "Спампаваць", self.on_launcher_btn)
        self.move_bar, self.move_label, self.move_btn = self.banner(
            "bannerLauncher", "Перанесці", self.move_launcher)
        self.update_bar, self.update_label, self.update_all_btn = self.banner(
            "banner", "Абнавіць усё", self.update_all)

        # --- сетка і панэль гульні
        grid_host = QWidget()
        grid_host.setObjectName("page")
        gv = QVBoxLayout(grid_host)
        gv.setContentsMargins(16, 14, 16, 16)
        gv.setSpacing(10)
        self.message = plain("", "empty", wrap=True)
        self.message.setAlignment(Qt.AlignCenter)
        self.message_sub = plain("", "sub", wrap=True)
        self.message_sub.setAlignment(Qt.AlignCenter)
        self.info = plain("", "sub", wrap=True)
        for w in (self.message, self.message_sub, self.info):
            w.setVisible(False)
            gv.addWidget(w)
        grid_row = QHBoxLayout()
        self.grid = QGridLayout()
        self.grid.setSpacing(GAP)
        grid_row.addLayout(self.grid)
        grid_row.addStretch()
        gv.addLayout(grid_row)
        self.folder_link = QPushButton("Гульня ўсталявана ў іншае месца? Пазначыць папку")
        self.folder_link.setObjectName("link")
        self.folder_link.setCursor(Qt.PointingHandCursor)
        self.folder_link.clicked.connect(self.pick_folder)
        self.folder_link.setVisible(False)
        gv.addWidget(self.folder_link)
        gv.addStretch()
        self.grid_scroll = QScrollArea()
        self.grid_scroll.setWidgetResizable(True)
        self.grid_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.grid_scroll.setFrameShape(QFrame.NoFrame)
        self.grid_scroll.setWidget(grid_host)
        self.grid_scroll.viewport().installEventFilter(self)
        self.panel = Panel(self)
        middle = QHBoxLayout()
        middle.setContentsMargins(0, 0, 0, 0)
        middle.setSpacing(0)
        middle.addWidget(self.grid_scroll, 1)
        middle.addWidget(self.panel)

        # --- журнал (згорнуты) і ніжняя панэль
        self.log_view = QPlainTextEdit()
        self.log_view.setObjectName("log")
        self.log_view.setReadOnly(True)
        self.log_view.setFixedHeight(150)
        self.log_view.setVisible(False)
        bottom = QFrame()
        bottom.setObjectName("bottombar")
        bl = QHBoxLayout(bottom)
        bl.setContentsMargins(12, 4, 14, 4)
        self.log_btn = QPushButton("▴ Журнал")
        self.log_btn.setObjectName("ghost")
        self.log_btn.setCheckable(True)
        self.log_btn.setCursor(Qt.PointingHandCursor)
        self.log_btn.toggled.connect(self.toggle_log)
        bl.addWidget(self.log_btn)
        bl.addSpacing(8)
        self.status = plain("", "status")
        bl.addWidget(self.status, 1)
        ask = QPushButton("Пытанні і памылкі — у Telegram")
        ask.setObjectName("ghost")
        ask.setCursor(Qt.PointingHandCursor)
        ask.setToolTip(catalog.FEEDBACK)
        ask.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(catalog.FEEDBACK)))
        bl.addWidget(ask)
        bl.addSpacing(8)
        bl.addWidget(plain(f"Лаўнчар {VERSION}", "status"))

        body = QWidget()
        v = QVBoxLayout(body)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        for w in (top, self.launcher_bar, self.move_bar, self.update_bar):
            v.addWidget(w)
        v.addLayout(middle, 1)
        v.addWidget(self.log_view)
        v.addWidget(bottom)
        self.setCentralWidget(body)

    def banner(self, name: str, button: str, slot):
        frame = QFrame()
        frame.setObjectName(name)
        lay = QHBoxLayout(frame)
        lay.setContentsMargins(16, 7, 12, 7)
        label = plain("")
        lay.addWidget(label, 1)
        btn = QPushButton(button)
        btn.setObjectName("bannerBtn")
        btn.setCursor(Qt.PointingHandCursor)
        btn.clicked.connect(slot)
        lay.addWidget(btn)
        frame.setVisible(False)
        return frame, label, btn

    def toggle_log(self, on: bool):
        self.log_view.setVisible(on)
        self.log_btn.setText(("▾" if on else "▴") + " Журнал")

    # ------------------------------------------------------------ сетка
    def eventFilter(self, obj, event):
        try:
            if event.type() == QEvent.Resize and obj is self.grid_scroll.viewport():
                self.relayout()
        except RuntimeError:                # акно ўжо разбураецца (выхад з праграмы)
            return False
        return super().eventFilter(obj, event)

    def matches(self, item: dict) -> bool:
        q = self.search.text().strip().casefold()
        if q and q not in item["entry"]["name"].casefold():
            return False
        f = self.filter_group.checkedId()
        return f == 0 or (f == 1 and item["row"] is not None) or (f == 2 and needs_update(item))

    def relayout(self, force: bool = False):
        """Карткі ў сетку па шырыні акна; пры змене фільтра — і што паказваць."""
        width = self.grid_scroll.viewport().width() - 32
        cols = max(1, (width + GAP) // (TILE_W + GAP))
        if cols == self.cols and not force:
            return
        self.cols = cols
        while self.grid.count():
            self.grid.takeAt(0)
        shown = [t for t in self.tiles if self.matches(t.item)]
        for t in self.tiles:
            t.setVisible(t in shown)
        for i, t in enumerate(shown):
            self.grid.addWidget(t, i // cols, i % cols, Qt.AlignTop | Qt.AlignLeft)
        if self.items and not shown:
            self.show_message("Нічога не знойдзена", "Змяніце пошук або фільтр.")
        elif self.items:
            self.show_message("", "")

    def show_message(self, title: str, sub: str):
        self.message.setText(title)
        self.message.setVisible(bool(title))
        self.message_sub.setText(sub)
        self.message_sub.setVisible(bool(sub))

    def tile(self, gid: str) -> Tile | None:
        return next((t for t in self.tiles if t.gid == gid), None)

    def select(self, gid: str | None):
        self.selected = gid
        for t in self.tiles:
            t.set_selected(t.gid == gid)
        item = next((i for i in self.items if i["id"] == gid), None)
        self.panel.show_item(item)
        t = self.tile(gid) if gid else None
        if t is not None:
            self.grid_scroll.ensureWidgetVisible(t)

    def update_counts(self):
        n_pc = sum(1 for i in self.items if i["row"] is not None)
        n_upd = sum(1 for i in self.items if needs_update(i))
        for chip, text, n in zip(self.chips, FILTERS, (len(self.items), n_pc, n_upd)):
            chip.setText(f"{text}  {n}" if n else text)
        self.update_bar.setVisible(n_upd > 0)
        if n_upd:
            self.update_label.setText(f"Абнаўленні перакладаў: {n_upd}" if n_upd > 1
                                      else "Ёсць абнаўленне перакладу")
        self.update_all_btn.setEnabled(not self.busy)

    def refresh_item(self, gid: str):
        t = self.tile(gid)
        if t:
            t.update_view()
        if gid == self.selected:
            self.panel.show_item(self.panel.item)
        self.update_counts()

    # ------------------------------------------------------------ фон
    def start(self, fn, on_done, on_failed=None):
        """fn(log) у асобным патоку; можа ісці некалькі адначасова (спіс і спампоўка лаўнчара)."""
        thread, job = QThread(), Job(fn)
        job.moveToThread(thread)
        thread.started.connect(job.run)
        job.log.connect(self.log)
        done, failed = Call(on_done, self), Call(on_failed or self.show_error, self)
        job.done.connect(done.one)                     # у галоўным патоку — гл. Call
        job.failed.connect(failed.two)
        for sig in (job.done, job.failed):
            sig.connect(thread.quit)
        pair = (thread, job)
        self.threads.append(pair)

        def finished():
            if pair in self.threads:
                self.threads.remove(pair)
            for c in (done, failed, end):
                c.deleteLater()
        end = Call(finished, self)
        thread.finished.connect(end.zero)
        thread.start()

    def wait_threads(self, timeout: float) -> bool:
        """Дачакацца фонавых спраў (start), апрацоўваючы падзеі; True — усе скончыліся."""
        end = time.monotonic() + timeout
        while self.threads and time.monotonic() < end:
            QApplication.processEvents()
            time.sleep(0.02)
        QApplication.processEvents()
        return not self.threads

    def closeEvent(self, event):
        self.closing = True
        super().closeEvent(event)

    def log(self, text: str):
        self.log_view.appendPlainText(text)
        last = text.strip().splitlines()[-1] if text.strip() else ""
        if last:
            self.status.setText(last)

    def show_error(self, text: str, busy: bool = False):
        self.log(text)
        (QMessageBox.warning if busy else QMessageBox.critical)(self, NAME, text.strip().splitlines()[-1])

    def set_busy(self, busy: bool):
        self.busy = busy
        self.refresh_btn.setEnabled(not busy)
        self.update_all_btn.setEnabled(not busy)
        self.launcher_btn.setEnabled(not busy)          # перазапуск — не пасярэдзіне ўсталёўкі
        self.move_btn.setEnabled(not busy)
        self.panel.update_buttons()

    # ------------------------------------------------------------ спіс
    def load(self):
        self.refresh_btn.setEnabled(False)
        self.status.setText("Загружаю каталог перакладаў і шукаю гульні Steam…")

        def work(log):
            cat = catalog.fetch(self.catalog_src)
            if cat is None:
                raise SystemExit("Не атрымалася загрузіць каталог перакладаў — праверце інтэрнэт.")
            # з падстаўленым спісам гульняў (тэсты) Steam не правяраем
            steam_ok = True if self.apps is not None else games.steam_found()
            if not self.preparing:
                update.cleanup(self.root, VERSION)      # старыя app-<версія>/
            return cat, games.scan(cat, self.apps), steam_ok

        def failed(text, busy):
            self.refresh_btn.setEnabled(True)
            self.status.setText("Каталог недаступны")
            self.show_error(text, busy)
        self.start(work, self.show_games, failed)

    # ------------------------------------------------------------ сам лаўнчар
    def on_launcher_btn(self):
        if self.launcher_ready:
            self.restart_launcher()
            return
        upd = catalog.launcher_update(getattr(self, "cat", None), VERSION)
        if upd:
            QDesktopServices.openUrl(QUrl(upd["page"]))

    def show_launcher(self, cat):
        """Палосы пра сам лаўнчар: «гатовы — перазапусціць», «ёсць новы — спампаваць»,
        «перанесці ў сталае месца»."""
        upd = catalog.launcher_update(cat, VERSION)
        auto = update.can_update(self.root)
        self.move_bar.setVisible(self.root is not None and not auto)
        self.move_label.setText("Лаўнчар запушчаны не са сталага месца і сам не абнаўляецца. "
                                "Перанясіце яго — з'явяцца ярлыкі на працоўным стале і ў «Пуску».")
        if upd and auto and upd.get("package") and not self.launcher_ready:
            if update.ready(self.root, upd["version"]):
                self.launcher_ready = upd["version"]
            elif not self.preparing and upd["version"] not in self.launcher_tried:
                self.prepare_launcher(upd)
        if self.launcher_ready:
            self.launcher_label.setText(f"Лаўнчар {self.launcher_ready} гатовы — "
                                        "ён запусціцца сам наступным разам або зараз пасля перазапуску")
            self.launcher_btn.setText("Перазапусціць")
            self.launcher_btn.setToolTip("")
            self.launcher_bar.setVisible(True)
        elif upd and not (auto and self.preparing):
            self.launcher_label.setText(f"Ёсць новы лаўнчар {upd['version']} (у вас {VERSION})"
                                        + (f": {upd['changes']}" if upd.get("changes") else ""))
            self.launcher_btn.setText("Спампаваць")
            self.launcher_btn.setToolTip(upd["page"])
            self.launcher_bar.setVisible(True)
        else:
            self.launcher_bar.setVisible(False)

    def prepare_launcher(self, upd: dict):
        """Новы лаўнчар — у фоне: спампоўка, самаправерка, пераключэнне (update.prepare)."""
        self.preparing = True
        self.launcher_tried.add(upd["version"])          # не атрымалася — да наступнага запуску не паўтараем

        def done(version):
            self.preparing = False
            self.launcher_ready = version
            self.show_launcher(getattr(self, "cat", None))

        def failed(text, busy):
            self.preparing = False
            self.log(text)                                  # без дыялогу: застаецца «Спампаваць»
            self.status.setText(f"Лаўнчар {upd['version']} не абноўлены — гл. журнал")
            self.show_launcher(getattr(self, "cat", None))
        self.start(lambda log: update.prepare(upd, self.root, self.catalog_src, log), done, failed)

    def restart_launcher(self):
        if self.busy:
            return
        update.restart(self.root)
        self.close()

    def move_launcher(self):
        """Пераезд у %LOCALAPPDATA% з ярлыкамі; потым — запуск адтуль, гэтае акно зачыняецца."""
        if self.busy or self.root is None:
            return
        self.set_busy(True)
        old = self.root

        def done(dst):
            self.set_busy(False)
            QMessageBox.information(self, NAME, f"Лаўнчар перанесены ў {dst}.\n"
                                    "Ярлыкі belloc — на працоўным стале і ў «Пуску»; цяпер ён "
                                    f"абнаўляецца сам.\n\nСтарую папку можна выдаліць:\n{old}")
            update.restart(dst)
            self.close()

        def failed(text, busy):
            self.set_busy(False)
            self.show_error(text, busy)
        self.start(lambda log: update.migrate(old, VERSION, log=log), done, failed)

    # ------------------------------------------------------------ спіс
    def show_games(self, result):
        cat, rows, steam_ok = result
        self.cat = cat
        self.show_launcher(cat)
        self.refresh_btn.setEnabled(True)
        for t in self.tiles:
            t.deleteLater()
        by_id = {r["id"]: r for r in rows}
        self.items = [{"id": gid, "entry": e, "row": by_id.get(gid), "appid": e.get("stores", {}).get("steam")}
                      for gid, e in cat.get("games", {}).items()]
        # спачатку тое, што трэба абнавіць, потым гульні на камп'ютары, потым астатнія
        self.items.sort(key=lambda i: (0 if needs_update(i) else 1 if i["row"] is not None else 2,
                                       i["entry"].get("name", i["id"]).casefold()))
        self.tiles = [Tile(i, self) for i in self.items]

        if not self.items:
            self.show_message("Каталог перакладаў пакуль пусты",
                              "Пераклады з'явяцца тут, як толькі выйдуць. Каб праверыць зноў — кнопка ⟳ уверсе.")
        self.info.setVisible(bool(self.items) and (not steam_ok or not rows))
        self.info.setText("Steam не знойдзены. Калі гульня ўсталявана іначай — выберыце яе і пазначце папку."
                          if not steam_ok else
                          "Ніводнай гульні з каталога няма на гэтым камп'ютары — гэта ўсе пераклады, якія ёсць.")
        self.folder_link.setVisible(bool(self.items))
        self.update_counts()
        self.relayout(force=True)
        keep = self.selected if any(i["id"] == self.selected for i in self.items) else None
        self.select(keep or (self.items[0]["id"] if self.items else None))
        n_pc = sum(1 for i in self.items if i["row"] is not None)
        self.status.setText(f"Перакладаў у каталогу: {len(self.items)} · на гэтым камп'ютары: {n_pc}"
                            if self.items else "")
        self.load_covers()
        # пастаўленыя пераклады абнаўляюцца самі: новая версія і «зляцеў пасля абнаўлення гульні»
        auto = [(i["id"], "install") for i in self.items if needs_update(i)]
        if auto and not self.busy:
            self.run_queue(auto, auto=True)

    def load_covers(self):
        """Вокладкі, якіх няма ў кэшы Steam і ў сваім кэшы, — з каталога ў фоне; па адной,
        не атрымалася — застаецца назва на падкладцы (без дыялогаў і журнала)."""
        want = [(i["id"], i["entry"]["cover"]) for i in self.items
                if i["entry"].get("cover") and not cover_path(i)]
        if not want or self.covers_loading:
            return
        self.covers_loading = True

        def work(log):
            got = []
            for gid, url in want:
                if self.closing:                            # акно зачынілі — выхад не чакае астатніх
                    break
                if catalog.fetch_cover(gid, url):
                    got.append(gid)
            return got

        def done(got):
            self.covers_loading = False
            for gid in got:
                t = self.tile(gid)
                if t:
                    t.update_cover()
            if self.selected in got:
                self.panel.show_item(self.panel.item)

        def failed(text, busy):
            self.covers_loading = False
        self.start(work, done, failed)

    def pick_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Папка гульні")
        if not folder:
            return
        found = games.match_folder(getattr(self, "cat", {}), folder)
        if not found:
            QMessageBox.warning(self, NAME, "У гэтай папцы не знайшлося гульні, для якой ёсць пераклад.\n"
                                "Пакажыце галоўную папку гульні — тую, дзе ляжыць яе exe.")
            return
        for gid in found:
            games.remember(gid, folder)
            self.log(f"Папка {folder} — {self.cat['games'][gid]['name']}")
        self.selected = found[0]
        self.load()

    # ------------------------------------------------------------ дзеянні
    def run_action(self, gid: str, what: str):
        item = next(i for i in self.items if i["id"] == gid)
        e, row = item["entry"], item["row"]
        if what == "remove":
            q = f"Выдаліць пераклад {e['name']} і вярнуць арыгінальныя файлы гульні?"
        elif games.action(row) == "install" and e.get("replaces"):
            q = (f"{e['name']} {e['version']}: пераклад ставіцца замест мовы «{e['replaces']}» — "
                 f"пакуль ён усталяваны, гэтай мовы ў гульні не будзе.\n\nУсталяваць?")
        else:
            q = None                     # абнаўленне і «паставіць нанова» — без пытання
        if q and QMessageBox.question(self, NAME, q) != QMessageBox.Yes:
            return
        self.run_queue([(gid, what)])

    def update_all(self):
        self.run_queue([(i["id"], "install") for i in self.items if needs_update(i)])

    def run_queue(self, jobs: list[tuple[str, str]], auto: bool = False):
        """Усталёўкі і выдаленні па чарзе; падчас — паласа на картцы, кнопкі выключаныя.
        auto — аўтаабнаўленне пры запуску: памылка (гульня запушчаная) не спыняе чаргу і не
        адкрывае дыялог, а пішацца ў журнал і радок стану."""
        if not jobs or self.busy:
            return
        self.set_busy(True)
        done_names, failed_names = [], []
        if auto:
            self.log(f"Аўтаабнаўленне перакладаў: {len(jobs)}")

        def next_job():
            if not jobs:
                self.set_busy(False)
                self.update_counts()
                if failed_names:
                    self.status.setText(f"Не абноўлена: {', '.join(failed_names)} — гл. журнал")
                elif done_names:
                    self.status.setText("Гатова: " + done_names[-1] if len(done_names) == 1
                                        else f"Гатова: абноўлена перакладаў — {len(done_names)}")
                return
            gid, what = jobs.pop(0)
            item = next(i for i in self.items if i["id"] == gid)
            e = item["entry"]
            item["busy"] = "Выдаляецца…" if what == "remove" else "Ставіцца…"
            self.refresh_item(gid)
            self.log(f"— {e['name']}: {'выдаленне' if what == 'remove' else 'усталёўка'}")

            def finish():
                item.pop("busy", None)
                self.refresh_item(gid)

            def done(_):
                finish()
                done_names.append(f"{e['name']} — пераклад выдалены." if what == "remove" else
                                  f"{e['name']} {e['version']}. У гульні выберыце мову «{e['language_name']}».")
                next_job()

            def failed(text, busy):
                finish()
                if auto:
                    self.log(text)
                    failed_names.append(e["name"])
                    next_job()
                    return
                jobs.clear()
                self.set_busy(False)
                self.update_counts()
                self.show_error(text, busy)
            self.start_process(what, item["row"], done, failed)
        next_job()

    def start_process(self, what: str, row: dict, on_done, on_failed):
        """Усталёўка і выдаленне — у асобным працэсе: UnityPy і сціск трымаюць GIL
        секундамі, і акно ў патоку таго ж працэсу «не адказвала» б; а падзенне рухавіка
        не кране лаўнчар. Журнал і вынік прыходзяць праз чаргу, акно правярае яе таймерам."""
        ctx = multiprocessing.get_context("spawn")
        q = ctx.Queue()
        proc = ctx.Process(target=work_process, args=(what, row, q), daemon=True)
        proc.start()
        timer = QTimer(self)

        def poll():
            while True:
                try:
                    kind, val = q.get_nowait()
                except queue.Empty:
                    break
                if kind == "log":
                    self.log(val)
                    continue
                timer.stop()
                proc.join(5)
                if kind == "done":
                    row.update(val)
                    on_done(val)
                else:
                    on_failed(val, kind == "busy")
                return
            if not proc.is_alive():
                timer.stop()
                on_failed(f"Працэс усталёўкі нечакана спыніўся (код {proc.exitcode}).", False)
        timer.timeout.connect(poll)
        timer.start(100)


def ping(q):
    from belloc import engines
    q.put(f"ok ({len(engines.ENGINES)} рухавікоў)")


def work_process(what: str, row: dict, q):
    """Цела асобнага працэсу: games.install / remove, журнал і вынік — у чаргу."""
    try:
        (games.install if what == "install" else games.remove)(row, lambda s: q.put(("log", s)))
        q.put(("done", {"state": row["state"], "mark": row["mark"]}))
    except games.Busy as e:
        q.put(("busy", str(e)))
    except SystemExit as e:
        q.put(("error", str(e)))
    except Exception:
        q.put(("error", traceback.format_exc()))


def leave(w: Window, code: int, timeout: float) -> int:
    """Код выхаду пасля таго, як акно адпрацавала. QThread, знішчаны падчас працы, спыняе
    ўвесь працэс (qFatal, 0xC0000409) — так лаўнчар 0.6 не праходзіў самаправерку, пакуль
    у фоне спампоўваліся вокладкі. Таму фонавыя справы дачакаць; не скончыліся за timeout
    (павольная сетка, спампоўка лаўнчара) — выйсці адразу, не знішчаючы аб'ектаў Qt."""
    w.closing = True
    if w.wait_threads(timeout):
        return code
    for f in (sys.stdout, sys.stderr):
        if f:
            f.flush()
    os._exit(code)
    return code                             # толькі калі os._exit падменены (тэсты)


def selftest(out: str, catalog_src: str, apps: dict | None = None) -> int:
    """Праверка сабранага exe: усе рухавікі імпартуюцца, акно будуецца, каталог чытаецца.
    Вынік — out.txt і здымак акна out.png (exe без кансолі — друкаваць няма куды)."""
    import importlib
    from belloc import engines
    lines = []
    # пакет рухавіка разам з усім, што ён імпартуе (раскладка файлаў у рухавіках розная:
    # apply.py, adapter.py…), і функцыі, якія кліча лаўнчар
    for name, mod in engines.ENGINES.items():
        try:
            pkg = importlib.import_module(f"belloc.engines.{mod}")
            missing = [f for f in ("payload", "check_path", "apply", "restore", "installed")
                       if not callable(getattr(pkg, f, None))]
            lines.append(f"{name}: ПАМЫЛКА няма {', '.join(missing)}" if missing else f"{name}: ok")
        except Exception as e:
            lines.append(f"{name}: ПАМЫЛКА {type(e).__name__}: {e}")
    # бібліятэкі, якія рухавікі грузяць толькі падчас усталёўкі
    for lib in ("UnityPy", "cv2", "ooz", "Crypto.Cipher.AES", "Crypto.Signature.eddsa", "lz4.block", "numpy", "PIL.Image",
                "fontTools.ttLib", "etcpak", "texture2ddecoder"):
        try:
            importlib.import_module(lib)
            lines.append(f"{lib}: ok")
        except Exception as e:
            lines.append(f"{lib}: ПАМЫЛКА {type(e).__name__}: {e}")
    # дачынны працэс (усталёўка ідзе ў ім): у exe яго запускае сам exe праз freeze_support
    ctx = multiprocessing.get_context("spawn")
    q = ctx.Queue()
    proc = ctx.Process(target=ping, args=(q,), daemon=True)
    proc.start()
    try:
        lines.append(f"працэс усталёўкі: {q.get(timeout=60)}")
    except queue.Empty:
        lines.append("працэс усталёўкі: ПАМЫЛКА — не адказаў")
    proc.join(10)
    # каталог па кроках: fetch памылкі глытае, а тут трэба ведаць, чаму не загрузіўся
    try:
        data = catalog._get(catalog_src, 10, catalog.MAX_CATALOG)
        sig = catalog._get(catalog_src + catalog.SIG, 10, catalog.MAX_SIG)
        lines.append("подпіс каталога: " + ("ok" if catalog.verify(data, sig) else "ПАМЫЛКА — не сапраўдны"))
    except Exception as e:
        lines.append(f"подпіс каталога: ПАМЫЛКА {type(e).__name__}: {e}")
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setStyle("Fusion")
    icon = QIcon(ICON)
    app.setWindowIcon(icon)
    lines.append("іконка: " + ("ok" if not icon.isNull() and icon.availableSizes() else f"ПАМЫЛКА — няма {ICON}"))
    w = Window(catalog_src, {} if apps is None else apps)
    w.show_error = lambda text, busy=False: w.log(text)     # без мадальных акон: самаправерка не чакае клікаў
    w.resize(1000, 680)
    w.show()
    w.load()
    end = time.time() + 30
    while time.time() < end and not hasattr(w, "cat"):
        app.processEvents()
        time.sleep(0.05)
    app.processEvents()
    lines.append(f"каталог: {len(getattr(w, 'cat', {}).get('games', {}))} гульняў" if hasattr(w, "cat")
                 else "каталог: не загрузіўся")
    # вокладкі і інш. у фоне: не скончыліся — не памылка (сетка), выхад усё роўна чысты (leave)
    lines.append("фонавыя справы: " + ("ok" if w.wait_threads(60) else "не скончыліся за 60 с"))
    w.grab().save(out + ".png")
    with open(out + ".txt", "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return leave(w, 0 if all("ПАМЫЛКА" not in x for x in lines) and hasattr(w, "cat") else 1, 0)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=f"{NAME} — {TITLE}")
    ap.add_argument("--catalog", default=catalog.CATALOG_URL)
    ap.add_argument("--selftest", metavar="OUT", help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    if args.selftest:
        return selftest(args.selftest, args.catalog)
    app = QApplication(sys.argv[:1])
    app.setStyle("Fusion")
    app.setWindowIcon(QIcon(ICON))
    root = update.root_of()
    w = Window(args.catalog, root=root)
    w.show()
    w.load()
    QTimer.singleShot(1500, lambda: update.mark_good(root, VERSION))   # акно паднялося — версія жывая
    return leave(w, app.exec(), 15)


if __name__ == "__main__":
    multiprocessing.freeze_support()        # exe: дачынны працэс усталёўкі запускае гэты ж exe
    sys.exit(main())
