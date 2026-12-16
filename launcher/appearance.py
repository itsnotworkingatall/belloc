"""Выгляд лаўнчара і вектарныя значкі для светлага тэксту на цёмным фоне."""
from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap, QPolygonF

STYLE = """
QMainWindow, #page, QScrollArea { background: #101115; }
QWidget { color: #d6d9de; font-family: "Segoe UI", sans-serif; font-size: 13px; }
#topbar, #bottombar { background: #16171c; }
#topbar { border-bottom: 1px solid #292b33; }
#bottombar { border-top: 1px solid #292b33; }
#divider { background: #363742; }
#brand { color: #f6f7fa; font-size: 24px; font-weight: 700; }
QPushButton#tab { outline: none; background: transparent; padding: 0; border-radius: 0;
                  border-bottom: 3px solid transparent; }
QPushButton#tab:checked { border-bottom-color: #ec2749; }
#tabText { font-size: 15px; font-weight: 600; color: #a1a7b3; }
#count { font-size: 12px; font-weight: 600; color: #b6bcc8; background: #2a2d36;
         border-radius: 7px; padding: 2px 6px; min-width: 11px; }
#tab[active="true"] #tabText, #tab:hover #tabText { color: #f6f7fa; }
#tab[active="true"] #count { background: #41212c; color: #ff738b; }
QLineEdit#search, QPushButton#icon { background: #22242c; border: 1px solid #30333d; border-radius: 9px;
                                    color: #ffffff; font-size: 14px; padding: 0 6px; }
QLineEdit#search { selection-background-color: #a61c38; placeholder-text-color: #a1a7b3; }
QLineEdit#search:focus { border-color: #71798a; }
QPushButton#icon:hover { background: #353947; }
#banner { background: #1a2433; }
#banner QLabel { color: #b9d3f3; }
#bannerLauncher { background: #2a1d10; }
#bannerLauncher QLabel { color: #f2cf7a; }
QPushButton#bannerBtn { background: #2f6fd0; color: #ffffff; border: none; border-radius: 6px; padding: 5px 14px;
                        font-weight: 600; }
QPushButton#bannerBtn:hover { background: #4682e0; }
#bannerLauncher QPushButton#bannerBtn { background: #b9831f; }
#bannerLauncher QPushButton#bannerBtn:hover { background: #d29a2c; }
#tile { border: 2px solid transparent; padding: 2px; border-radius: 14px; }
#tile:hover { border-color: #464c59; }
#tile[selected="true"] { border-color: #fb3354; }
#tileBody { background: #202229; border-bottom-left-radius: 10px; border-bottom-right-radius: 10px; }
#tileName { color: #f6f7fa; font-size: 15px; font-weight: 600; }
#cover { background: #262a31; color: #ffffff; font-weight: 600; border-top-left-radius: 10px;
         border-top-right-radius: 10px; padding: 8px; }
#coverBig { background: #262a31; color: #ffffff; font-size: 15px; font-weight: 600;
            border-radius: 8px; padding: 10px; }
#dot { border-radius: 3px; background: #828997; }
#dot[state="available"] { background: #8cbaff; }
#dot[state="installed"] { background: #6ad6a4; }
#dot[state="update"], #dot[state="busy"] { background: #f2cf7a; }
#dot[state="wiped"], #dot[state="old"] { background: #ff8798; }
#pill, #version, #sub, #status { color: #a1a7b3; }
#pill[state="available"] { color: #8cbaff; }
#pill[state="installed"] { color: #6ad6a4; }
#pill[state="update"], #pill[state="busy"], #note { color: #f2cf7a; }
#pill[state="wiped"], #pill[state="old"] { color: #ff9aab; }
QProgressBar#busy { background: #2a2f37; border: none; border-radius: 2px; max-height: 4px; min-height: 4px; }
QProgressBar#busy::chunk { background: #f2cf7a; border-radius: 2px; }
#panel, #panelBody { background: #191b21; }
#panel { border-left: 1px solid #292b33; }
#detailName { color: #f6f7fa; font-size: 21px; font-weight: 600; }
#detailVersion { color: #a1a7b3; font-size: 14px; }
#caption { color: #f6f7fa; font-size: 15px; font-weight: 600; }
#value { color: #c2c7d2; font-size: 14px; }
#hint { color: #c7cbd4; }
#empty { color: #ffffff; font-size: 17px; font-weight: 600; margin-top: 30px; }
QPushButton { background: #2a2f37; color: #d6d9de; border: none; border-radius: 8px; padding: 8px 16px; }
QPushButton:hover { background: #343a44; }
QPushButton#primary { background: #db163b; color: #ffffff; font-weight: 600; font-size: 15px; }
QPushButton#primary:hover { background: #ee2047; }
QPushButton#primary:pressed { background: #b50e2d; }
QPushButton:disabled, QPushButton#primary:disabled { background: #262831; color: #888e9a; }
QPushButton#link, QPushButton#ghost, QPushButton#remove {
    background: transparent; color: #a1a7b3; padding: 6px 0; text-align: left; }
QPushButton#link { color: #8cbaff; font-weight: 600; }
QPushButton#link:hover, QPushButton#ghost:hover, QPushButton#ghost:checked { color: #ffffff; }
QPushButton#remove:hover { color: #ff8798; }
QPushButton#remove:disabled { color: #606674; }
QPushButton#tab:focus:!checked { border-bottom-color: #828997; }
QPushButton#tab:focus:checked { border-bottom-color: #ff415f; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 0; }
QScrollBar::handle:vertical { background: #363a44; border-radius: 5px; min-height: 30px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
#log { background: #0b0c0e; color: #c7cdd4; font-family: Consolas, monospace; font-size: 12px; border: none; }
QMessageBox { background: #1c1f25; }
QMessageBox QLabel { color: #d6d9de; }
"""


@lru_cache
def icon(name: str, color: str = "#a1a7b3") -> QIcon:
    """Значкі на сетцы 20×20 з падвойнай шчыльнасцю для экранаў з маштабаваннем."""
    pix = QPixmap(40, 40)
    pix.setDevicePixelRatio(2)
    pix.fill(Qt.transparent)
    with QPainter(pix) as p:
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(color), 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        if name == "search":
            p.drawEllipse(QRectF(2.5, 2.5, 11, 11))
            p.drawLine(12, 12, 17, 17)
        elif name == "sync":
            p.drawArc(QRectF(3, 3, 14, 14), 32 * 16, 292 * 16)
            p.drawPolyline(QPolygonF([QPointF(11, 7), QPointF(16.5, 7), QPointF(16.5, 2)]))
        elif name == "play":
            p.setBrush(QColor(color))
            p.drawPolygon(QPolygonF([QPointF(5.5, 3.8), QPointF(15.7, 10), QPointF(5.5, 16.2)]))
        elif name == "out":
            p.drawLine(5, 15, 15, 5)
            p.drawLine(6, 5, 15, 5)
            p.drawLine(15, 5, 15, 14)
        elif name == "download":
            p.drawLine(10, 3, 10, 12)
            p.drawLine(6, 9, 10, 13)
            p.drawLine(14, 9, 10, 13)
            p.drawLine(4, 17, 16, 17)
        elif name == "folder":
            points = [(2, 5), (8, 5), (10, 7), (18, 7), (18, 16), (2, 16)]
            p.drawPolygon(QPolygonF([QPointF(x, y) for x, y in points]))
        elif name == "log":
            for y in (5, 10, 15):
                p.drawLine(4, y, 16 if y != 15 else 12, y)
    return QIcon(pix)
