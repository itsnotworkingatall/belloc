"""Лаўнчар — акно (PySide6): усе пераклады каталога адной сеткай і панэль выбранай гульні.

Уверсе — ўкладкі («Усе гульні» / «На камп’ютары» / «Абнаўленні»), пошук і абнаўленне спісу; пад імі —
паласа «ёсць абнаўленні — Абнавіць усё» і «ёсць новы лаўнчар». Пасярэдзіне — сетка карткаў
(вокладка, назва, стан; падчас усталёўкі — паласа прагрэсу), справа — панэль выбранай гульні:
што перакладзена, версія, хто пераклаў (credits з каталога), якую мову замяняе, кнопкі.
Унізе — выбар папкі гульні, журнал, радок стану і сувязь з камандай.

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
import html
import multiprocessing
import os
import queue
import sys
import time
import traceback
import zlib

from PySide6.QtCore import QEvent, QObject, QSize, Qt, QThread, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices, QIcon, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (QApplication, QBoxLayout, QButtonGroup, QFileDialog, QFrame, QGridLayout, QHBoxLayout,
                               QLabel, QLineEdit, QMainWindow, QMessageBox, QPlainTextEdit, QProgressBar,
                               QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget)

from belloc import catalog, steam

from appearance import STYLE, icon
import games
import stub
import update

NAME = "belloc"                         # назва праграмы: шапка, загаловак акна, дыялогі
TITLE = "беларускія пераклады гульняў"
VERSION = games.VERSION                 # версія лаўнчара (у загалоўку акна; каталог: "launcher")
GRID_MARGIN = 19                        # да рамкі карткі; да вокладкі яшчэ 4 px
GAP = 8
ICON = os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__))), "icon.ico")

ACTION_LABEL = {"install": "Усталяваць", "update": "Абнавіць да {v}", "reinstall": "Паставіць нанова"}
COVER_COLORS = ["#4a3b2a", "#2d4a3e", "#3b2d4a", "#4a2a2a", "#1f2f3f", "#4a3f22", "#2a3b4a", "#3f2a40"]
FILTERS = ("Усе гульні", "На камп’ютары", "Абнаўленні")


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


def set_cover(cover: QLabel, item: dict, w: int):
    """Вокладка ў прапорцыях Steam (460×215). Пры змене шырыні бяром зыходны памер."""
    gid = item["id"]
    h = round(w * 215 / 460)
    cover.setFixedSize(w, h)
    cover.setAlignment(Qt.AlignLeft | Qt.AlignBottom)
    # Пры расцягванні акна не абыходзім папкі Steam для кожнага пікселя.
    if "cover_path" not in item:
        item["cover_path"] = cover_path(item)
    path = item["cover_path"]
    pix = QPixmap(path) if path else QPixmap()
    if not pix.isNull():
        # Стыль QLabel закругляе фон, але не выяву. У карткі ніжнія куты прамыя.
        tile = cover.objectName() == "cover"
        # Малюем у цэлых фізічных пікселях: пры 125–150 % край не становіцца паўпразрыстым.
        ratio = cover.devicePixelRatioF()
        size = QSize(w, h) * ratio
        radius = (10 if tile else 8) * ratio
        clip = QPainterPath()
        clip.addRoundedRect(0, 0, size.width(), size.height() + (radius if tile else 0), radius, radius)
        rounded = QPixmap(size)
        rounded.fill(Qt.transparent)
        src = pix.rect()
        src.setSize(size.scaled(pix.size(), Qt.KeepAspectRatio))
        src.moveCenter(pix.rect().center())
        with QPainter(rounded) as painter:
            painter.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
            painter.setClipPath(clip)
            painter.drawPixmap(rounded.rect(), pix, src)
        rounded.setDevicePixelRatio(ratio)
        cover.setText("")
        cover.setPixmap(rounded)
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
    w.update()


def item_state(item: dict) -> tuple[str, str]:
    """(state, тэкст) пазнакі гульні: што з перакладам на гэтым камп'ютары."""
    row = item["row"]
    if item.get("busy"):
        return "busy", item["busy"]
    if row is None:
        return "absent", "Гульня не знойдзена"
    if not row["supported"]:
        return "old", "Патрэбны новы лаўнчар"
    if games.update_available(row):
        return "update", f"Абнаўленне {row['entry']['version']}"
    if row["state"] in ("installed", "unknown"):
        return "installed", "Пераклад усталяваны"
    if row["state"] == "wiped":
        return "wiped", "Зляцеў пасля абнаўлення гульні"
    return "available", "Пераклад даступны"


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


def divider(vertical=False):
    line = QFrame()
    line.setObjectName("divider")
    if vertical:
        line.setFixedSize(1, 24)
    else:
        line.setFixedHeight(1)
    return line


class FilterTab(QPushButton):
    """Уся ўкладка разам з лічыльнікам — адна кнопка для мышы і клавіятуры."""

    def __init__(self, title: str):
        super().__init__()
        self.setObjectName("tab")
        self.setCheckable(True)
        self.setFocusPolicy(Qt.TabFocus)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName(title)
        line = QHBoxLayout(self)
        line.setSpacing(8)
        line.setContentsMargins(2, 3, 2, 0)
        self.title = plain(title, "tabText")
        self.count = plain("", "count")
        self.count.setAlignment(Qt.AlignCenter)
        self.count.setFixedHeight(22)
        self.count.hide()
        for label in (self.title, self.count):
            label.setAttribute(Qt.WA_TransparentForMouseEvents)
            line.addWidget(label, 0, Qt.AlignVCenter)
        self.toggled.connect(self.update_style)

    def update_style(self, checked: bool):
        self.setProperty("active", checked)
        for label in (self.title, self.count):
            label.style().unpolish(label)
            label.style().polish(label)
            label.update()

    def set_count(self, n: int):
        self.count.setText(str(n))
        self.count.setVisible(n > 0)
        self.setAccessibleName(f"{self.title.text()} {n}")
        self.updateGeometry()

    def sizeHint(self):
        return self.layout().sizeHint()


class Header(QFrame):
    """На вузкім экране ўкладкі пераходзяць у асобны радок пад пошукам."""

    def __init__(self):
        super().__init__()
        self.setObjectName("topbar")
        self.bar = QGridLayout(self)
        self.bar.setVerticalSpacing(0)
        self.bar.setHorizontalSpacing(34)
        brand = QHBoxLayout()
        brand.setSpacing(7)
        mark = QLabel()
        mark.setPixmap(QIcon(ICON).pixmap(36, 36))
        brand.addWidget(mark)
        brand.addWidget(plain(NAME, "brand"))
        self.rule = divider(True)
        brand.addSpacing(15)
        brand.addWidget(self.rule)
        self.bar.addLayout(brand, 0, 0)

        self.tabs = QHBoxLayout()
        self.tabs.setSpacing(30)
        self.group = QButtonGroup(self)
        self.buttons = []
        for i, title in enumerate(FILTERS):
            tab = FilterTab(title)
            self.group.addButton(tab, i)
            self.buttons.append(tab)
            self.tabs.addWidget(tab)
        self.buttons[0].setChecked(True)
        self.tabs.addStretch()
        self.tools = QHBoxLayout()
        self.tools.setSpacing(11)
        self.tools.addStretch()
        self.search = QLineEdit()
        self.search.setObjectName("search")
        self.search.setPlaceholderText("Пошук гульні")
        self.search.setAccessibleName("Пошук гульні")
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(128)
        self.search.setMaximumWidth(268)
        self.search.setFixedHeight(37)
        self.search.addAction(icon("search"), QLineEdit.LeadingPosition).triggered.connect(lambda: self.search.setFocus())
        self.tools.addWidget(self.search, 1)
        self.refresh = QPushButton()
        self.refresh.setIcon(icon("sync", "#f6f7fa"))
        self.refresh.setIconSize(QSize(20, 20))
        self.refresh.setFixedSize(40, 37)
        self.refresh.setObjectName("icon")
        self.refresh.setToolTip("Абнавіць спіс")
        self.refresh.setAccessibleName("Абнавіць спіс")
        self.refresh.setCursor(Qt.PointingHandCursor)
        self.tools.addWidget(self.refresh)
        self.narrow = None
        self.arrange(False)

    def arrange(self, narrow: bool):
        if narrow == self.narrow:
            return
        if self.narrow is not None:
            self.bar.removeItem(self.tabs)
            self.bar.removeItem(self.tools)
        self.narrow = narrow
        self.rule.setVisible(not narrow)
        self.bar.setContentsMargins(22, 0, 24, 0)
        self.bar.setRowMinimumHeight(0, 54 if narrow else 70)
        for tab in self.buttons:
            tab.setFixedHeight(41 if narrow else 69)
        if narrow:
            self.bar.addLayout(self.tabs, 1, 0, 1, 3)
            self.bar.addLayout(self.tools, 0, 1, 1, 2)
        else:
            self.bar.addLayout(self.tabs, 0, 1)
            self.bar.addLayout(self.tools, 0, 2)
        self.bar.setColumnStretch(1, 1)
        self.bar.setColumnStretch(2, 0 if narrow else 1)


class ElidedLabel(QLabel):
    """Адзін радок без уплыву на шырыню сеткі. У падказцы — увесь тэкст."""

    def __init__(self, name: str):
        super().__init__()
        self.setObjectName(name)
        self.setTextFormat(Qt.PlainText)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)

    def setText(self, text):
        super().setText(text)
        self.setToolTip("<qt>" + html.escape(text) + "</qt>")

    def paintEvent(self, event):
        short = self.fontMetrics().elidedText(self.text(), Qt.ElideRight, self.width())
        with QPainter(self) as painter:
            painter.setPen(self.palette().windowText().color())
            painter.drawText(self.rect(), Qt.AlignLeft | Qt.AlignVCenter, short)


class Tile(QFrame):
    """Рамка з водступам вакол карткі. Выбар не мяняе памер вокладкі і становішча сеткі."""

    def __init__(self, item: dict, window: "Window"):
        super().__init__(window.grid_scroll.widget())
        self.item, self.window = item, window
        self.gid = item["id"]
        self.setObjectName("tile")
        self.setAttribute(Qt.WA_Hover)
        self.setCursor(Qt.PointingHandCursor)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.cover = plain("", "cover", wrap=True)
        v.addWidget(self.cover)
        base = QFrame()
        base.setObjectName("tileBody")
        self.compact = None
        self.body = QVBoxLayout(base)
        self.name = ElidedLabel("tileName")
        self.name.setText(item["entry"]["name"])
        self.body.addWidget(self.name)
        status = QHBoxLayout()
        status.setSpacing(5)
        self.dot = QFrame()
        self.dot.setObjectName("dot")
        self.dot.setFixedSize(7, 7)
        status.addWidget(self.dot)
        self.pill = ElidedLabel("pill")
        status.addWidget(self.pill, 1)
        self.version = plain("", "version")
        status.addWidget(self.version)
        self.body.addLayout(status)
        self.progress = QProgressBar()
        self.progress.setObjectName("busy")
        self.progress.setRange(0, 0)
        self.progress.setTextVisible(False)
        self.body.addWidget(self.progress)
        v.addWidget(base)
        self.update_view()

    def set_width(self, width: int):
        if self.minimumWidth() != width:
            self.setFixedWidth(width)
            compact = width < 240
            if compact != self.compact:
                self.compact = compact
                self.name.setStyleSheet("font-size: 14px" if compact else "")
                side = 10 if compact else 14
                self.body.setContentsMargins(side, 11 if compact else 13, side, 13 if compact else 17)
                self.body.setSpacing(7 if compact else 11)
            self.update_cover()
        elif "cover_path" not in self.item:
            self.update_cover()

    def update_cover(self):
        # Шырыня рамкі і водступу зададзеныя ў #tile. Да паказу акна стыль яшчэ не ўжыты.
        self.ensurePolished()
        set_cover(self.cover, self.item, self.contentsRect().width())

    def update_view(self):
        state, text = item_state(self.item)
        self.pill.setText(text)
        for label in (self.dot, self.pill):
            repolish(label, "state", state)
        version = games.installed_version(self.item["row"]) if state == "installed" else None
        self.version.setText(version or "")
        self.version.setVisible(bool(version))
        self.progress.setVisible(bool(self.item.get("busy")))

    def set_selected(self, on: bool):
        if self.property("selected") != on:
            repolish(self, "selected", on)

    def mousePressEvent(self, event):
        self.window.select(self.gid)
        super().mousePressEvent(event)


class Panel(QScrollArea):
    """Вокладка, версія і дзеянне заўсёды перад падрабязнасцямі перакладу."""

    FIELDS = (("changes", "Што новага"), ("contents", "Што перакладзена"),
              ("credits", "Хто пераклаў"), ("replaces", "Замяняе мову"))

    def __init__(self, window: "Window"):
        super().__init__()
        self.window = window
        self.item: dict | None = None
        self.setObjectName("panel")
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFrameShape(QFrame.NoFrame)
        body = QWidget()
        body.setObjectName("panelBody")
        self.lay = QVBoxLayout(body)
        self.lay.setSpacing(10)
        self.cover = plain("", "coverBig", wrap=True)
        self.lay.addWidget(self.cover)
        self.name = plain("", "detailName", wrap=True)
        self.version = plain("", "detailVersion", wrap=True)
        self.lay.addWidget(self.name)
        self.lay.addWidget(self.version)
        self.pill = plain("", "pill", wrap=True)
        self.lay.addWidget(self.pill)
        self.note = plain("", "note", wrap=True)
        self.lay.addWidget(self.note)
        self.lay.addSpacing(3)
        self.primary = QPushButton()
        self.primary.setObjectName("primary")
        self.primary.setFixedHeight(46)
        self.primary.setIconSize(QSize(20, 20))
        self.primary.clicked.connect(self.on_primary)
        self.store = QPushButton(icon("out"), "Старонка ў Steam")
        self.store.setFixedHeight(42)
        self.store.clicked.connect(self.open_store)
        self.lay.addWidget(self.primary)
        self.lay.addWidget(self.store)
        self.hint = plain("", "hint", wrap=True)
        self.lay.addWidget(self.hint)
        self.folder_q = plain("Гульня ўсталявана ў іншае месца?", "sub", wrap=True)
        self.lay.addWidget(self.folder_q)
        self.folder = QPushButton(icon("folder", "#8cbaff"), "Пазначыць папку гульні")
        self.folder.setObjectName("link")
        self.folder.clicked.connect(window.pick_folder)
        self.lay.addWidget(self.folder)

        self.lay.addSpacing(6)
        self.lay.addWidget(divider())
        self.fields = {}
        for key, caption in self.FIELDS:
            box = QWidget()
            fl = QVBoxLayout(box)
            fl.setContentsMargins(0, 6, 0, 0)
            fl.setSpacing(7)
            fl.addWidget(plain(caption, "caption"))
            value = plain("", "value", wrap=True)
            fl.addWidget(value)
            self.lay.addWidget(box)
            self.fields[key] = (box, value)
        self.lay.addStretch()
        self.page = QPushButton(icon("out", "#8cbaff"), "Старонка перакладу")
        self.page.setObjectName("link")
        self.page.clicked.connect(lambda: self.item and self.item["entry"].get("page")
                                  and QDesktopServices.openUrl(QUrl(self.item["entry"]["page"])))
        self.remove = QPushButton("Выдаліць пераклад")
        self.remove.setObjectName("remove")
        self.remove.clicked.connect(lambda: self.item and window.run_action(self.item["id"], "remove"))
        self.links = QBoxLayout(QBoxLayout.LeftToRight)
        self.links.setSpacing(0)
        self.links.addWidget(self.page, 0, Qt.AlignLeft)
        self.links.addStretch()
        self.links.addWidget(self.remove, 0, Qt.AlignRight)
        self.lay.addLayout(self.links)
        for b in (self.primary, self.store, self.remove, self.page, self.folder):
            b.setCursor(Qt.PointingHandCursor)
        self.setWidget(body)
        self.set_compact(False)
        self.show_item(None)

    def set_compact(self, compact: bool):
        width, margin = (300, 16) if compact else (359, 23)
        if self.minimumWidth() == width:
            return
        self.setFixedWidth(width)
        self.lay.setContentsMargins(margin, margin, margin, margin)
        self.lay.setSpacing(5 if compact else 11)
        self.name.setStyleSheet("font-size: 18px" if compact else "")
        self.links.setDirection(QBoxLayout.TopToBottom if compact else QBoxLayout.LeftToRight)
        self.links.setAlignment(self.remove, Qt.AlignLeft if compact else Qt.AlignRight)
        self.page.setLayoutDirection(Qt.LeftToRight if compact else Qt.RightToLeft)
        if self.item:
            self.update_cover()

    def update_cover(self):
        # Рэзерв пад пракрутку патрэбны толькі тады, калі яна сапраўды ёсць.
        w = min(self.width() - 1, self.viewport().width()) - 2 * self.lay.contentsMargins().left()
        if w > 0:
            set_cover(self.cover, self.item, w)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.item:
            self.update_cover()

    def show_item(self, item: dict | None):
        if item is not self.item:
            self.verticalScrollBar().setValue(0)
        self.item = item
        self.setVisible(item is not None)
        if item is None:
            return
        e, row = item["entry"], item["row"]
        self.update_cover()
        self.name.setText(e["name"])
        state, text = item_state(item)
        self.pill.setText(text)
        repolish(self.pill, "state", state)
        self.pill.setVisible(state not in ("installed", "available"))
        version = f"Версія {e['version']}"
        if e.get("date"):
            version += f"    ·    {catalog.show_date(e['date'])}"
        if row is not None and games.update_available(row):
            version += f" (у вас {games.installed_version(row)})"
        self.version.setText(version)
        values = dict(e)
        if not needs_update(item):
            values["changes"] = ""
        if state == "installed" and e.get("language_name") == e.get("replaces"):
            values["replaces"] = ""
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
            self.primary.setIcon(icon("download", "#ffffff"))
            self.primary.setText(ACTION_LABEL[act].format(v=item["entry"]["version"]))
        elif installed and games.store_url(item["appid"]):
            self.primary.setIcon(icon("play", "#ffffff"))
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
        for b in (self.primary, self.remove, self.folder):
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
        self.setMinimumSize(640, 480)
        screen = self.screen().availableGeometry()
        self.resize(min(1216, screen.width() - 48), min(796, screen.height() - 72))
        self.setStyleSheet(STYLE)
        self.header = Header()
        self.filter_group = self.header.group
        self.chips = self.header.buttons
        self.search = self.header.search
        self.refresh_btn = self.header.refresh
        self.filter_group.idClicked.connect(lambda _: self.relayout(force=True))
        self.search.textChanged.connect(lambda _: self.relayout(force=True))
        self.refresh_btn.clicked.connect(self.load)
        self.tile_width = 0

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
        gv.setContentsMargins(GRID_MARGIN, GRID_MARGIN, GRID_MARGIN, GRID_MARGIN)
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
        gv.addStretch()
        self.grid_scroll = QScrollArea()
        self.grid_scroll.setWidgetResizable(True)
        self.grid_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.grid_scroll.setFrameShape(QFrame.NoFrame)
        self.grid_scroll.setWidget(grid_host)
        self.panel = Panel(self)
        self.grid_scroll.viewport().installEventFilter(self)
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
        bl.setContentsMargins(20, 8, 22, 8)
        bl.setSpacing(18)
        self.folder_link = QPushButton(icon("folder"), "Пазначыць папку гульні")
        self.folder_link.clicked.connect(self.pick_folder)
        self.folder_link.hide()
        self.log_btn = QPushButton(icon("log"), "Журнал")
        self.log_btn.setCheckable(True)
        self.log_btn.toggled.connect(self.log_view.setVisible)
        self.status = ElidedLabel("status")
        self.ask = QPushButton(icon("out"), "Пытанні і памылкі ў Telegram")
        self.ask.setLayoutDirection(Qt.RightToLeft)
        self.ask.setToolTip(catalog.FEEDBACK)
        self.ask.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(catalog.FEEDBACK)))
        for b in (self.folder_link, self.log_btn, self.ask):
            b.setObjectName("ghost")
            b.setIconSize(QSize(20, 20))
            b.setCursor(Qt.PointingHandCursor)
        bl.addWidget(self.folder_link)
        bl.addWidget(self.log_btn)
        bl.addWidget(self.status, 1)
        bl.addWidget(self.ask)
        bl.addWidget(divider(True))
        bl.addWidget(plain(f"belloc  {VERSION}", "version"))

        body = QWidget()
        v = QVBoxLayout(body)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        for w in (self.header, self.launcher_bar, self.move_bar, self.update_bar):
            v.addWidget(w)
        v.addLayout(middle, 1)
        v.addWidget(self.log_view)
        v.addWidget(bottom)
        self.setCentralWidget(body)
        self.grid_scroll.setFocus()

    def banner(self, name: str, button: str, slot):
        frame = QFrame()
        frame.setObjectName(name)
        lay = QHBoxLayout(frame)
        lay.setContentsMargins(16, 7, 12, 7)
        label = plain("", wrap=True)
        lay.addWidget(label, 1)
        btn = QPushButton(button)
        btn.setObjectName("bannerBtn")
        btn.setCursor(Qt.PointingHandCursor)
        btn.clicked.connect(slot)
        lay.addWidget(btn)
        frame.setVisible(False)
        return frame, label, btn

    def resizeEvent(self, event):
        super().resizeEvent(event)
        narrow = self.width() < 880
        self.header.arrange(narrow)
        self.panel.set_compact(self.width() < 1120)
        self.ask.setText("Telegram" if narrow else "Пытанні і памылкі ў Telegram")
        self.folder_link.setText("Папка гульні" if narrow else "Пазначыць папку гульні")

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
        # Колькасць слупкоў не залежыць ад з'яўлення паласы пракруткі.
        width = self.grid_scroll.viewport().width() - 2 * GRID_MARGIN
        available = self.grid_scroll.width() - 2 * GRID_MARGIN
        minimum = 212 if self.width() < 1120 else 235
        cols = max(1, (available + GAP) // (minimum + GAP))
        tile_width = max(180, min(320, (width + GAP) // cols - GAP))
        if not force and cols == self.cols and tile_width == self.tile_width:
            return
        self.cols, self.tile_width = cols, tile_width
        while self.grid.count():
            self.grid.takeAt(0)
        shown = [t for t in self.tiles if self.matches(t.item)]
        for t in self.tiles:
            t.setVisible(t in shown)
        for i, t in enumerate(shown):
            t.set_width(tile_width)
            self.grid.addWidget(t, i // cols, i % cols, Qt.AlignTop | Qt.AlignLeft)
        if self.items and not shown:
            self.show_message("Нічога не знойдзена", "Змяніце пошук або фільтр.")
        elif self.items:
            self.show_message("", "")
        if force:
            target = next((t for t in shown if t.gid == self.selected), shown[0] if shown else None)
            if target is None or self.panel.item is not target.item:
                self.select(target.gid if target else None)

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
            self.grid_scroll.ensureWidgetVisible(t, 0, 8)

    def update_counts(self):
        n_pc = sum(1 for i in self.items if i["row"] is not None)
        n_upd = sum(1 for i in self.items if needs_update(i))
        for chip, n in zip(self.chips, (len(self.items), n_pc, n_upd)):
            chip.set_count(n)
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
        if self.filter_group.checkedId() == 2:
            self.relayout(force=True)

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
        self.folder_link.setEnabled(not busy)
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
            QDesktopServices.openUrl(QUrl(catalog.LINUX_DOCS if self.from_source() else upd["page"]))

    def from_source(self) -> bool:
        """Лаўнчар з зыходнікаў на Linux (git, Nix, пакет): zip рэліза — для Windows, абнаўляюцца іначай."""
        return self.root is None and sys.platform != "win32"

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
            self.launcher_btn.setText("Як абнавіць" if self.from_source() else "Спампаваць")
            self.launcher_btn.setToolTip(catalog.LINUX_DOCS if self.from_source() else upd["page"])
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
        self.status.setText("")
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
                    t.item.pop("cover_path", None)
                    if not t.isHidden():
                        t.update_cover()
            if self.selected in got:
                self.panel.update_cover()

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
    stub.set_app_id()
    app = QApplication(sys.argv[:1])
    app.setStyle("Fusion")
    app.setWindowIcon(QIcon(ICON))
    root = update.root_of()
    w = Window(args.catalog, root=root)
    if update.can_update(root) and sys.platform == "win32":
        update.make_shortcuts(os.path.join(root, update.STUB), w.log, repair=True)
    w.show()
    w.load()
    QTimer.singleShot(1500, lambda: update.mark_good(root, VERSION))   # акно паднялося — версія жывая
    return leave(w, app.exec(), 15)


if __name__ == "__main__":
    multiprocessing.freeze_support()        # exe: дачынны працэс усталёўкі запускае гэты ж exe
    sys.exit(main())
