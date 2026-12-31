"""Das Menü: ein Overlay über dem ganzen Bildschirm oder ein normales Fenster.

Die Reiter bleiben immer an derselben Stelle in der Mitte. Einstellungen sind schmal, damit die Maus auch auf breiten
Bildschirmen kurze Wege hat, Videos, Screenshots und das Schneiden gehen in die Breite.
"""
import ctypes
import re
from ctypes import byref, wintypes
from html import escape
from pathlib import Path

import numpy as np
from PySide6.QtCore import QDateTime, QEasingCurve, QEvent, QPointF, QRectF, QSize, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import (QColor, QCursor, QFont, QGuiApplication, QImage, QKeySequence, QLinearGradient, QPainter, QPainterPath, QPen,
                           QPixmap, QPolygonF, QRadialGradient, QShortcut)
from PySide6.QtWidgets import (QAbstractButton, QButtonGroup, QComboBox, QGridLayout, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QProgressBar,
                               QPushButton, QScrollArea, QStackedWidget, QStyledItemDelegate, QVBoxLayout, QWidget)

import audio
import capture
import ui
from bugs import BugPage
from cards import KeyPicture, MenuPicker, SpotPicker, Tile
from hotkeys import label, labels
from settings import FOLDER, project_of, window_name
from videoeditor import VideoEditor

RECORD, VIDEOS, CUT, PICTURES, TASKS, SETTINGS, BUG = range(7)
PAGES = [("\ue714", "Aufnahme"), ("\ue8b2", "Videos"), ("\ue8c6", "Schneiden"), ("\ue722", "Screenshots"), ("\ue73a", "Aufgaben"), ("\ue713", "Einstellungen")]
CENTER = Qt.AlignmentFlag.AlignCenter
NO_BAR = "QScrollBar::handle { background: transparent; }"
HOT, WARM, BLUE, CYAN = QColor("#ff2f55"), QColor("#ff7a3d"), QColor("#2b7bff"), QColor("#19c2ff")

STYLE = ui.STYLE + """
QLabel#caption { font-family: 'Segoe UI Variable Display', 'Segoe UI'; font-size: 15px; font-weight: 600; }
QPushButton { background: rgba(255, 255, 255, 14); border: 1px solid rgba(255, 255, 255, 22); }
QPushButton:hover { background: rgba(255, 255, 255, 28); border-color: rgba(255, 255, 255, 50); }
QPushButton:checked, QPushButton#primary { background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #2b7bff, stop:1 #1aa5ff);
    border-color: transparent; font-weight: 600; }
QPushButton#primary:hover { background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #4a8eff, stop:1 #3bb4ff); }
QPushButton#flat { background: transparent; border: none; }
QPushButton#bug { font-family: 'Segoe UI Variable Text', 'Segoe Fluent Icons'; font-size: 12px; color: #ffc46b; padding: 0; border-radius: 15px;
    background: rgba(255, 170, 60, 26); border: 1px solid rgba(255, 180, 80, 90); }
QPushButton#bug:hover { color: white; background: rgba(255, 170, 60, 70); }
QComboBox { background: rgba(255, 255, 255, 14); border: 1px solid rgba(255, 255, 255, 22); padding: 9px 12px; }
Choice::drop-down { border: none; width: 30px; }
Choice::down-arrow { image: none; }
"""


def _font(size, weight=QFont.Weight.Normal, family="Segoe UI Variable Text"):
    font = QFont(family)
    font.setPixelSize(size)
    font.setWeight(weight)
    return font


def _slope(r, *colors):
    """Farbverlauf von links nach rechts."""
    g = QLinearGradient(r.topLeft(), r.topRight())
    for i, color in enumerate(colors):
        g.setColorAt(i / (len(colors) - 1), color)
    return g


def _backdrop(shot, w, h, dpr):
    """Der Bildschirm von eben, unscharf und dunkel, mit zwei farbigen Lichtern."""
    small = shot.scaled(256, max(1, 256 * h // w), Qt.AspectRatioMode.IgnoreAspectRatio,
                        Qt.TransformationMode.SmoothTransformation).convertToFormat(QImage.Format.Format_RGB32)
    sh, sw = small.height(), small.width()
    a = np.frombuffer(small.constBits(), np.uint8).reshape(sh, sw, 4).astype(np.float32)
    for _ in range(3):  # dreimal gemittelt sieht aus wie Milchglas
        for axis, r in ((0, 3), (1, 3)):
            pad = [(r + 1, r) if i == axis else (0, 0) for i in range(3)]
            sums = np.cumsum(np.pad(a, pad, "edge"), axis)
            a = (np.take(sums, range(2 * r + 1, sums.shape[axis]), axis) - np.take(sums, range(0, sums.shape[axis] - 2 * r - 1), axis)) / (2 * r + 1)
    data = np.ascontiguousarray(a.clip(0, 255).astype(np.uint8))
    blurred = QImage(data.data, sw, sh, sw * 4, QImage.Format.Format_RGB32)
    pm = QPixmap(round(w * dpr), round(h * dpr))
    pm.setDevicePixelRatio(dpr)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    p.drawImage(QRectF(0, 0, w, h), blurred)
    p.fillRect(QRectF(0, 0, w, h), QColor(6, 8, 13, 178))
    reach = min(w, h) * 0.95
    for x, color in ((w / 2 - reach * 0.75, BLUE), (w / 2 + reach * 0.75, HOT)):
        g = QRadialGradient(QPointF(x, h * 0.42), reach)
        for stop, alpha in ((0, 62), (0.5, 20), (1, 0)):
            g.setColorAt(stop, QColor(color.red(), color.green(), color.blue(), alpha))
        p.fillRect(QRectF(0, 0, w, h), g)
    p.end()
    return pm


# ---------------------------------------------------------------- Bausteine

class _Tab(QAbstractButton):
    def __init__(self, icon, text):
        super().__init__(checkable=True, cursor=Qt.CursorShape.PointingHandCursor)
        self.icon_text = icon
        self.setText(text)
        self.setAccessibleName(text)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setFixedSize(138, 42)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setPen(QColor("white" if self.isChecked() or self.underMouse() else "#98a1b3"))
        font = _font(13, QFont.Weight.DemiBold)
        p.setFont(font)
        wide = p.fontMetrics().horizontalAdvance(self.text())
        x = (self.width() - wide - 25) / 2
        p.drawText(QRectF(x + 25, 0, wide + 4, self.height()), Qt.AlignmentFlag.AlignVCenter, self.text())
        p.setFont(_font(16, family=ui.ICON_FONT))
        p.drawText(QRectF(x - 2, 0, 22, self.height()), CENTER, self.icon_text)

    def enterEvent(self, _):
        self.update()

    def leaveEvent(self, _):
        self.update()


class Tabs(QWidget):
    """Reiter mit leuchtender Markierung, die zum gewählten gleitet."""

    changed = Signal(int)

    def __init__(self):
        super().__init__()
        row = QHBoxLayout(self)
        row.setContentsMargins(5, 5, 5, 5)
        row.setSpacing(2)
        self.group = QButtonGroup(self)
        self.at = 0.0
        for i, page in enumerate(PAGES):
            b = _Tab(*page)
            self.group.addButton(b, i)
            row.addWidget(b)
        self.group.button(0).setChecked(True)
        self.group.idClicked.connect(self.changed)
        self.slide = QVariantAnimation(self, duration=260, easingCurve=QEasingCurve.Type.OutCubic)
        self.slide.valueChanged.connect(self._move)
        self.setFixedSize(self.sizeHint())

    def _move(self, value):
        self.at = value
        self.update()

    def choose(self, index, animated):
        """index ohne Reiter: Seite, die nicht in der Leiste steht."""
        self.slide.stop()
        self.group.setExclusive(False)
        for i, b in enumerate(self.group.buttons()):
            b.setChecked(i == index)
        self.group.setExclusive(True)
        if index >= len(PAGES):
            self.update()
            return
        if animated:
            self.slide.setStartValue(self.at)
            self.slide.setEndValue(float(index))
            self.slide.start()
        else:
            self._move(float(index))

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(QColor(255, 255, 255, 26), 1))
        p.setBrush(QColor(0, 0, 0, 90))
        p.drawRoundedRect(r, 26, 26)
        if self.group.checkedId() < 0:
            return
        pill = QRectF(5 + self.at * 140, 5, 138, 42)
        p.setPen(Qt.PenStyle.NoPen)
        for grow, alpha in ((4, 26), (2, 40)):
            p.setBrush(QColor(43, 123, 255, alpha))
            p.drawRoundedRect(pill.adjusted(-grow, -grow, grow, grow), 21 + grow, 21 + grow)
        p.setBrush(_slope(pill, BLUE, CYAN))
        p.drawRoundedRect(pill, 21, 21)


class RecordButton(QPushButton):
    """Der große Knopf. Beim Aufnehmen zeigt er die Laufzeit."""

    def __init__(self):
        super().__init__(cursor=Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(72)
        self.running, self.key = False, ""

    def show_state(self, text, running, key):
        if (text, running, key) != (self.text(), self.running, self.key):
            self.running, self.key = running, key
            self.setText(text)
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setOpacity(1 if self.isEnabled() else 0.5)
        r = QRectF(self.rect()).adjusted(5, 5, -5, -5)
        p.setPen(Qt.PenStyle.NoPen)
        for grow, alpha in ((5, 22), (3, 34), (1.5, 50)):
            p.setBrush(QColor(255, 60, 80, alpha * (2 if self.underMouse() else 1)))
            p.drawRoundedRect(r.adjusted(-grow, -grow, grow, grow), 20 + grow, 20 + grow)
        if self.running:
            p.setBrush(QColor("#2a0f17"))
            p.setPen(QPen(HOT, 2))
        else:
            p.setBrush(_slope(r, HOT, WARM))
        p.drawRoundedRect(r, 20, 20)
        p.setFont(_font(20, QFont.Weight.Bold, "Segoe UI Variable Display"))
        wide = p.fontMetrics().horizontalAdvance(self.text())
        x, y = (self.width() - wide - 34) / 2, self.height() / 2
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("white") if not self.running else HOT)
        if self.running:
            p.drawRoundedRect(QRectF(x, y - 9, 18, 18), 4, 4)
        else:
            p.drawEllipse(QPointF(x + 10, y), 10, 10)
        p.setPen(QColor("white"))
        p.drawText(QRectF(x + 34, 0, wide + 8, self.height()), Qt.AlignmentFlag.AlignVCenter, self.text())
        p.setFont(_font(12, QFont.Weight.DemiBold))
        p.setPen(QColor(255, 255, 255, 210))
        p.drawText(QRectF(0, 0, self.width() - 26, self.height()), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, self.key)


class Quick(QPushButton):
    """Kachel mit Symbol, Name und Taste. Mit Schalter: an ist blau, aus ist durchgestrichen."""

    def __init__(self, icon, text, clicked, off=""):
        super().__init__(checkable=bool(off), cursor=Qt.CursorShape.PointingHandCursor)
        self.icons, self.name, self.key = (icon, off), text, ""
        self.setAccessibleName(text)
        self.setFixedHeight(92)
        self.clicked.connect(lambda _=False: clicked())

    def show_key(self, key):
        if key != self.key:
            self.key = key
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        off = self.isCheckable() and not self.isChecked()
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(QColor(255, 255, 255, 70 if self.underMouse() else 24), 1))
        p.setBrush(QColor(255, 255, 255, 24 if self.underMouse() else 12))
        if self.isChecked():
            p.setPen(QPen(QColor(43, 140, 255, 190), 1.2))
            p.setBrush(QColor(43, 123, 255, 62 if self.underMouse() else 44))
        p.drawRoundedRect(r, 16, 16)
        p.setFont(_font(21, family=ui.ICON_FONT))
        p.setPen(QColor("#ff5a72" if off else "white"))
        p.drawText(QRectF(0, 14, self.width(), 26), CENTER, self.icons[1] if off else self.icons[0])
        p.setFont(_font(13, QFont.Weight.DemiBold))
        p.setPen(QColor("#ff8d9d" if off else "white"))
        p.drawText(QRectF(0, 43, self.width(), 20), CENTER, self.name + (" aus" if off else ""))
        p.setFont(_font(11))
        p.setPen(QColor("#8d97aa"))
        p.drawText(QRectF(4, 63, self.width() - 8, 18), CENTER, self.key)


class Choice(QComboBox):
    """Auswahlliste mit schlichtem Pfeil."""

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self)
        p.setFont(_font(11, family=ui.ICON_FONT))
        p.setPen(QColor("#98a1b3"))
        p.drawText(self.rect().adjusted(0, 0, -14, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, "\ue70d")

    def wheelEvent(self, e):  # sonst verstellt Scrollen versehentlich die Auswahl
        e.ignore()


class _ThumbProps(ctypes.Structure):
    _pack_ = 1
    _fields_ = [("flags", wintypes.DWORD), ("target", wintypes.RECT), ("source", wintypes.RECT), ("opacity", ctypes.c_ubyte),
                ("visible", wintypes.BOOL), ("client", wintypes.BOOL)]


class LiveView(QWidget):
    """Sucher: zeigt live, was gleich aufgenommen wird. Das Bild eines Fensters zeichnet Windows selbst hinein."""

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(326)
        self.window_shown, self.mode, self.still = None, "alles", None
        self.thumbs, self.parts, self.running = [], [], False

    def show_window(self, window, mode):
        """window None: der ganze Bildschirm, dann ist das Standbild von eben zu sehen."""
        self.clear()
        self.window_shown, self.mode = window, mode
        if window:
            box = wintypes.RECT()
            ctypes.windll.user32.GetClientRect(wintypes.HWND(window.hwnd), byref(box))
            whole = (0, 0, box.right, box.bottom)
            if not box.right or ctypes.windll.user32.IsIconic(wintypes.HWND(window.hwnd)):
                self.parts = []
            else:
                self.parts = window.is_chrome and capture.chrome_regions(window.hwnd, mode) or [whole]
            for _ in self.parts:
                handle = ctypes.c_void_p()
                if not ctypes.windll.dwmapi.DwmRegisterThumbnail(wintypes.HWND(int(self.window().winId())), wintypes.HWND(window.hwnd), byref(handle)):
                    self.thumbs.append(handle)
        self.place()
        self.update()

    def clear(self):
        for handle in self.thumbs:
            ctypes.windll.dwmapi.DwmUnregisterThumbnail(handle)
        self.thumbs, self.parts = [], []

    def _size(self):
        if self.window_shown:
            return (max(w for _, _, w, _ in self.parts), sum(h for *_, h in self.parts)) if self.parts else None
        return (self.still.width(), self.still.height()) if self.still else None

    def _spot(self):
        """Wo das Bild liegt, mittig und mit Platz für die Ecken."""
        size = self._size()
        if not size:
            return QRectF(12, 12, self.width() - 24, self.height() - 24), 1
        scale = min((self.width() - 24) / size[0], (self.height() - 24) / size[1])
        w, h = size[0] * scale, size[1] * scale
        return QRectF((self.width() - w) / 2, (self.height() - h) / 2, w, h), scale

    def place(self):
        """Legt die Live-Bilder an ihren Platz im Overlay."""
        if not self.thumbs or not self.isVisible():
            return
        spot, scale = self._spot()
        dpr = self.devicePixelRatioF()
        corner = self.mapTo(self.window(), self.rect().topLeft())
        x, y = corner.x() + spot.x(), corner.y() + spot.y()
        for handle, (px, py, pw, ph) in zip(self.thumbs, self.parts):
            props = _ThumbProps(0x1F, wintypes.RECT(*(round(v * dpr) for v in (x, y, x + pw * scale, y + ph * scale))),
                                wintypes.RECT(px, py, px + pw, py + ph), 255, True, True)
            ctypes.windll.dwmapi.DwmUpdateThumbnailProperties(handle, byref(props))
            y += ph * scale

    def resizeEvent(self, _):
        self.place()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        spot, _scale = self._spot()
        p.fillRect(spot, QColor(0, 0, 0, 120))
        if self.still and not self.window_shown:
            p.drawImage(spot, self.still)
        elif not self.thumbs:
            p.setFont(_font(13))
            p.setPen(QColor("#8d97aa"))
            p.drawText(spot, CENTER, "Öffne dein Spiel oder Programm,\ndann siehst du es hier live.")
        r, n = spot.adjusted(-6, -6, 6, 6), 26
        p.setPen(QPen(HOT, 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.setBrush(Qt.BrushStyle.NoBrush)
        for corner, dx, dy in ((r.topLeft(), 1, 1), (r.topRight(), -1, 1), (r.bottomLeft(), 1, -1), (r.bottomRight(), -1, -1)):
            p.drawPolyline(QPolygonF([corner + QPointF(n * dx, 0), corner, corner + QPointF(0, n * dy)]))


# ---------------------------------------------------------------- Videos und Screenshots

PATH, IMAGE, NOTE, SECONDS = (Qt.ItemDataRole.UserRole + i for i in range(4))


class _Card(QStyledItemDelegate):
    def paint(self, p, option, index):
        g = self.parent()
        hover, hot = g.hover == index.row(), g.hot
        card = QRectF(option.rect).adjusted(7, 7, -7, -7)
        view = g.view_rect(option.rect)
        p.save()
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        marked = hover or g.by_key and g.currentRow() == index.row() or g.shown == index.data(PATH)
        p.setPen(QPen(QColor(43, 140, 255) if marked else QColor(255, 255, 255, 20), 1.6 if marked else 1))
        p.setBrush(QColor(43, 123, 255, 40) if hover else QColor(255, 255, 255, 10))
        p.drawRoundedRect(card, 16, 16)
        image = index.data(IMAGE)
        p.drawPixmap(view.topLeft(), ui.rounded(image if image is not None else QImage(), int(view.width()), int(view.height()),
                                                g.devicePixelRatioF(), 11, g.whole))
        seconds = index.data(SECONDS)
        if hover:
            clip = QPainterPath()
            clip.addRoundedRect(QRectF(view.toRect()), 11, 11)
            p.fillPath(clip, QColor(6, 9, 16, 165))
            p.setPen(QColor("white"))
            p.setFont(_font(24, family=ui.ICON_FONT))
            middle = view.adjusted(0, 0, 0, -44)
            p.drawText(middle.adjusted(0, 0, 0, -22), CENTER, g.actions[max(0, hot)][1])
            p.setFont(_font(13, QFont.Weight.DemiBold))
            p.drawText(middle.adjusted(0, 34, 0, 0), CENTER, g.actions[max(0, hot)][2])
            p.setFont(_font(15, family=ui.ICON_FONT))
            for i, r in enumerate(g.icon_rects(option.rect), 1):
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(BLUE if i == hot else QColor(255, 255, 255, 38))
                p.drawRoundedRect(r, 9, 9)
                p.setPen(QColor("white"))
                p.drawText(r, CENTER, g.actions[i][1])
        elif seconds:
            p.setFont(_font(11, QFont.Weight.DemiBold))
            text = ui.clock(seconds)
            wide = p.fontMetrics().horizontalAdvance(text) + 12
            r = QRectF(view.right() - wide - 6, view.bottom() - 25, wide, 19)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(0, 0, 0, 190))
            p.drawRoundedRect(r, 5, 5)
            p.setPen(QColor("white"))
            p.drawText(r, CENTER, text)
        words = QRectF(view.left() + 4, view.bottom() + 7, view.width() - 8, 19)
        p.setFont(_font(13, QFont.Weight.DemiBold))
        p.setPen(QColor("white"))
        p.drawText(words, Qt.AlignmentFlag.AlignVCenter, p.fontMetrics().elidedText(index.data(), Qt.TextElideMode.ElideRight, int(words.width())))
        p.setFont(_font(11))
        p.setPen(QColor("#8d97aa"))
        p.drawText(words.translated(0, 19), Qt.AlignmentFlag.AlignVCenter, index.data(NOTE))
        p.restore()

    def sizeHint(self, _option, _index):
        return self.parent().gridSize()


class Gallery(QListWidget):
    """Bilderwand. Ein Klick öffnet, die übrigen Aktionen erscheinen auf dem Bild unter der Maus."""

    action = Signal(str, str)  # Aktion, Pfad

    def __init__(self, actions, empty, cache, whole):
        """actions: [(Name, Symbol, Beschriftung)], die erste gilt für den Klick aufs Bild. whole: Bilder nicht zuschneiden."""
        super().__init__()
        self.actions, self.empty, self.cache, self.whole = actions, empty, FOLDER / cache, whole
        self.hover, self.hot = -1, 0  # Karte unter der Maus, Aktion darauf
        self.by_key = False  # mit den Pfeiltasten unterwegs: gewählte Karte zeigen
        self.shown = None    # Pfad, der gerade offen ist
        self.rows, self.previews = {}, None
        self.setViewMode(QListWidget.ViewMode.IconMode)
        self.setMovement(QListWidget.Movement.Static)
        self.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)  # sonst ändert sich beim Füllen die Breite
        self.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.verticalScrollBar().setSingleStep(40)
        bar = self.verticalScrollBar()
        bar.rangeChanged.connect(lambda _, end: bar.setStyleSheet("" if end else NO_BAR))
        bar.setStyleSheet(NO_BAR)
        self.setItemDelegate(_Card(self))
        self.setMouseTracking(True)
        self.verticalScrollBar().valueChanged.connect(lambda _: self._look(self.viewport().mapFromGlobal(QCursor.pos())))

    def resizeEvent(self, e):
        wide = self.viewport().width() - 2
        w = wide // max(1, round(wide / 316))
        self.setGridSize(QSize(w, round((w - 30) * 9 / 16) + 72))
        super().resizeEvent(e)

    def view_rect(self, cell):
        w = cell.width() - 30
        return QRectF(cell.left() + 15, cell.top() + 15, w, round(w * 9 / 16))

    def icon_rects(self, cell):
        view, n = self.view_rect(cell), len(self.actions) - 1
        left = view.center().x() - (n * 40 - 6) / 2
        return [QRectF(left + i * 40, view.bottom() - 42, 34, 32) for i in range(n)]

    def _look(self, pos):
        """Merkt sich, worauf die Maus zeigt."""
        item = self.itemAt(pos)
        cell = item and self.visualItemRect(item)
        hover = self.row(item) if item and QRectF(cell).adjusted(7, 7, -7, -7).contains(pos) else -1
        hot = next((i for i, r in enumerate(self.icon_rects(cell), 1) if r.contains(pos)), 0) if hover >= 0 else 0
        if (hover, hot) != (self.hover, self.hot):
            self.hover, self.hot = hover, hot
            self.viewport().setCursor(Qt.CursorShape.PointingHandCursor if hover >= 0 else Qt.CursorShape.ArrowCursor)
            self.viewport().update()

    def mouseMoveEvent(self, e):
        self.by_key = False
        self._look(e.position().toPoint())

    def mousePressEvent(self, e):
        self._look(e.position().toPoint())
        if self.hover >= 0:
            self.setCurrentRow(self.hover)

    def mouseReleaseEvent(self, e):
        before = self.hover, self.hot
        self._look(e.position().toPoint())
        if e.button() == Qt.MouseButton.LeftButton and self.hover >= 0 and (self.hover, self.hot) == before:
            self.act(self.actions[self.hot][0])

    def mouseDoubleClickEvent(self, _):
        pass  # der erste Klick hat schon geöffnet

    def leaveEvent(self, _):
        self.hover = -1
        self.viewport().update()

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.act(self.actions[0][0])
        elif e.key() == Qt.Key.Key_Delete and any(a[0] == "delete" for a in self.actions):
            self.act("delete")
        else:
            self.by_key, self.hover = True, -1
            super().keyPressEvent(e)
            self.viewport().update()

    def act(self, action):
        if self.currentItem():
            self.action.emit(action, self.currentItem().data(PATH))

    def fill(self, files):
        """files: Pfade, die neuesten kommen nach vorn."""
        found = []
        for f in files:
            try:
                st = f.stat()
                found.append((st.st_mtime, st.st_size, f))
            except OSError:
                pass  # gerade gelöscht oder verschoben
        found = sorted(found, reverse=True)[:200]
        old, row, place = self.currentItem(), self.currentRow(), self.verticalScrollBar().value()
        chosen = old and old.data(PATH)
        known = {path: item.data(IMAGE) for path, item in self.rows.items()}  # sonst flackern sie beim Auffrischen
        self.clear()
        self.rows, self.hover = {}, -1
        for when, size, f in found:
            name = re.sub(r" \d{4}\.\d\d\.\d\d - \d\d\.\d\d\.\d\d", "", f.stem)  # der Zeitpunkt steht darunter
            item = QListWidgetItem(name)
            item.setData(PATH, str(f))
            item.setData(IMAGE, known.get(str(f)))
            item.setData(NOTE, f"{QDateTime.fromSecsSinceEpoch(int(when)).toString('dd.MM.yyyy  HH:mm')}  ·  {ui.human_size(size)}")
            self.addItem(item)
            self.rows[str(f)] = item
        self.setCurrentItem(self.rows.get(chosen) or self.item(min(max(0, row), len(found) - 1)))  # nach dem Löschen: der nächste
        self.doItemsLayout()
        self.verticalScrollBar().setValue(place)
        self.previews = ui.load_previews(self.previews, [(str(f), when) for when, _, f in found], self.cache, self._preview)

    def _preview(self, path, image, seconds):
        if path in self.rows:
            self.rows[path].setData(IMAGE, image)
            self.rows[path].setData(SECONDS, seconds)

    def paintEvent(self, e):
        super().paintEvent(e)
        if not self.count():
            p = QPainter(self.viewport())
            p.setPen(QColor("#8d97aa"))
            p.setFont(_font(15))
            p.drawText(self.viewport().rect(), CENTER, self.empty)


# ---------------------------------------------------------------- Videos schneiden

class CutPage(QWidget):
    """Links die Videos, rechts der Editor."""

    action = Signal(str, str)  # Aktion, Pfad
    edited = Signal(str, object, bool)  # Pfad, Bearbeitung, Original ersetzen
    back = Signal()  # über den Knopf zurück zur Übersicht

    def __init__(self):
        super().__init__()
        self.editor, self.closing = None, False
        self.busy = set()  # werden gerade ersetzt, dürfen also nicht offen sein
        self.wanted = self.newest = None  # zuletzt gewähltes Video und das neueste beim letzten Besuch
        self.strip = Gallery([("edit", "\ue8c6", "Schneiden")], "", "vorschau", False)
        self.strip.setFixedWidth(252)
        self.strip.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # Leertaste und Pfeile gehören dem Editor
        self.strip.action.connect(self.action)
        self.hint = QLabel(alignment=CENTER, styleSheet="font-size: 15px; color: #8d97aa")
        self.box = QHBoxLayout(self)
        self.box.setContentsMargins(0, 0, 0, 0)
        self.box.setSpacing(16)
        self.box.addWidget(self.strip)
        self.box.addWidget(self.hint, 1)

    def fill(self, files):
        self.strip.fill(files)
        self._say("Klick links ein Video an." if self.strip.count() else "Noch keine Videos. Starte eine Aufnahme, dann erscheint sie hier.")

    def _say(self, text):
        self.hint.setText(text)
        self.hint.setVisible(not self.editor)

    def start(self):
        """Nichts offen? Dann das zuletzt gewählte Video, nach einer neuen Aufnahme das neueste."""
        if self.editor or not self.isVisible() or not self.strip.count():
            return
        newest = self.strip.item(0).data(PATH)
        path = self.wanted if newest == self.newest and self.wanted in self.strip.rows else newest
        try:
            self.open(path)
        except (RuntimeError, KeyError, ValueError) as e:
            self._say(f"{Path(path).name}\n{e}")

    def open(self, path, short=False):
        """Öffnet das Video. False, wenn eine andere Bearbeitung noch offen bleiben soll."""
        path = str(path)
        if self.editor and self.strip.shown == path:
            if short:
                self.editor.set_short(True)
            return True
        if path in self.busy:
            raise RuntimeError("Das Video wird gerade ersetzt. Gleich geht es wieder.")
        if self.editor:
            self.closing = True  # es kommt gleich das nächste, also nicht zurück zur Übersicht
            self.editor.leave()  # fragt bei ungespeicherten Änderungen
            self.closing = False
            if self.editor:
                return False
        self.editor = VideoEditor(path)
        self.editor.back.connect(self._left)
        self.editor.action.connect(lambda action: self.action.emit(action, path))
        self.editor.save_requested.connect(lambda project, replace: (self._drop(), self.edited.emit(path, project, replace)))
        self.strip.shown = self.wanted = path
        if path in self.strip.rows:
            self.strip.scrollToItem(self.strip.rows[path])
        self.hint.hide()
        self.box.addWidget(self.editor, 1)
        self.editor.set_short(short)
        self.editor.setFocus()
        self.strip.viewport().update()
        return True

    def unsaved(self):
        return bool(self.editor and self.editor.undo_steps)

    def _drop(self):
        editor, self.editor = self.editor, None
        self.strip.shown = None
        self.strip.viewport().update()
        self.box.removeWidget(editor)
        editor.hide()
        editor.deleteLater()
        self._say("Klick links ein Video an.")

    def _left(self):
        self._drop()
        if not self.closing:
            self.back.emit()

    def focusInEvent(self, _):
        if self.editor:
            self.editor.setFocus()

    def hideEvent(self, e):
        """Unverändertes schließen und die Datei freigeben. Angefangenes bleibt, bis man wiederkommt."""
        super().hideEvent(e)
        self.newest = self.strip.item(0).data(PATH) if self.strip.count() else None
        if self.editor and not self.editor.undo_steps and not self.editor.project.short:
            self.editor.close_video()
            self._drop()


# ---------------------------------------------------------------- Overlay

class Deck(QWidget):
    """Die Glasplatte in der Mitte. An den Rändern lässt sie sich größer und kleiner ziehen."""

    pulled = Signal(QPointF, int, int)  # Maus im Overlay, waagerecht und senkrecht gezogener Rand (-1, 0, 1)
    done = Signal()
    reset = Signal()
    EDGE = 12

    def __init__(self, parent):
        super().__init__(parent, mouseTracking=True)
        self.framed = False  # füllt ein normales Fenster aus
        self.edge = self.hold = (0, 0)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect())
        if self.framed:
            p.fillRect(r, QColor("#0e1118"))
            for x, color in ((0.0, QColor(43, 123, 255, 46)), (1.0, QColor(255, 47, 85, 34))):
                light = QRadialGradient(r.left() + x * r.width(), r.top() + x * r.height(), r.width() * 0.6)
                light.setColorAt(0, color)
                light.setColorAt(1, QColor(0, 0, 0, 0))
                p.fillRect(r, light)
            return
        r.adjust(0.75, 0.75, -0.75, -0.75)
        edge = _slope(r, QColor(70, 150, 255, 150), QColor(255, 255, 255, 34), QColor(255, 80, 100, 150))
        p.setPen(QPen(edge, 3 if any(self.edge) else 1.5))
        p.setBrush(QColor(12, 15, 23, 214))
        p.drawRoundedRect(r, 30, 30)
        p.setPen(QPen(QColor(255, 255, 255, 200 if any(self.edge) else 90), 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        for d in (0, 5, 10):  # Griff in der Ecke
            p.drawLine(QPointF(r.right() - 12 - d, r.bottom() - 9), QPointF(r.right() - 9, r.bottom() - 12 - d))

    def _find(self, pos):
        if self.framed:
            return 0, 0
        near = lambda v, size, reach: -1 if v < reach else 1 if v > size - reach else 0
        dx, dy = near(pos.x(), self.width(), self.EDGE), near(pos.y(), self.height(), self.EDGE)
        if dx or dy:  # in der Nähe einer Ecke gleich beide Richtungen
            dx, dy = dx or near(pos.x(), self.width(), 30), dy or near(pos.y(), self.height(), 30)
        return dx, dy

    def _show(self, edge):
        if edge != self.edge:
            self.edge = edge
            dx, dy = edge
            shape = Qt.CursorShape
            self.setCursor(shape.ArrowCursor if not dx and not dy else shape.SizeHorCursor if not dy else shape.SizeVerCursor if not dx
                           else shape.SizeFDiagCursor if dx == dy else shape.SizeBDiagCursor)
            self.setToolTip("Ziehen: Größe ändern\nDoppelklick: wieder wie vorher" if dx or dy else "")
            self.update()

    def mouseMoveEvent(self, e):
        if any(self.hold):
            self.pulled.emit(self.mapToParent(e.position()), *self.hold)
        else:
            self._show(self._find(e.position()))

    def mousePressEvent(self, e):  # hier endet der Klick, nur daneben schließt
        if e.button() == Qt.MouseButton.LeftButton:
            self.hold = self._find(e.position())

    def mouseReleaseEvent(self, _):
        if any(self.hold):
            self.hold = (0, 0)
            self.done.emit()

    def mouseDoubleClickEvent(self, e):
        if any(self._find(e.position())):
            self.reset.emit()

    def leaveEvent(self, _):
        if not any(self.hold):
            self._show((0, 0))


class Overlay(QWidget):
    record_clicked = Signal()
    snip_clicked = Signal()
    note_clicked = Signal()
    issue_clicked = Signal()
    github_clicked = Signal()
    settings_changed = Signal()
    video_action = Signal(str, str)  # Aktion, Pfad
    picture_action = Signal(str, str)
    youtube_clicked = Signal()
    preview = Signal(str)  # Einstellung, deren Wirkung gezeigt werden soll
    quit_requested = Signal()

    TOP = 22      # Reiter ab Oberkante der Platte
    PAD = 30
    OVER = Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool | Qt.WindowType.WindowStaysOnTopHint

    def __init__(self, settings, keys, account, hub, tasks):
        super().__init__(None, self.OVER)
        self.framed = False     # gerade ein normales Fenster statt des Overlays
        self.settings, self.keys, self.account, self.hub, self.tasks = settings, keys, account, hub, tasks
        self.setWindowTitle("Aufnahmetool")
        self.setStyleSheet(STYLE)
        self.back = None        # unscharfer Hintergrund
        self.before = 0         # Fenster, das vorher vorn war
        self.target = None      # Fenster, das gerade aufgenommen würde
        self.page = RECORD
        self.deck = Deck(self)
        self.deck.pulled.connect(self._pull)
        self.deck.done.connect(self.settings_changed)
        self.deck.reset.connect(self._reset_size)
        self.tabs = Tabs()
        self.tabs.setParent(self.deck)
        self.tabs.changed.connect(self.show_page)
        self.shut = QPushButton("\ue711", self.deck, objectName="flat", toolTip="Schließen (Esc)", clicked=self.leave)
        self.shut.setStyleSheet("QPushButton{font-family:'Segoe Fluent Icons';font-size:13px;color:#98a1b3} QPushButton:hover{color:white}")
        self.shut.setFixedSize(36, 36)
        self.bug = QPushButton("\uebe8   Fehler melden", self, objectName="bug", toolTip="Etwas geht nicht? Sag Bescheid.", clicked=lambda: self.show_page(BUG))
        self.bug.setCursor(Qt.CursorShape.PointingHandCursor)
        self.bug.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.bug.setFixedSize(136, 30)
        self.body = QStackedWidget(self.deck)
        self.videos = Gallery([("edit", "\ue70f", "Öffnen und bearbeiten"), ("note", "\ue73a", "Aufgabe schreiben"),
                               ("issue", "\ueccb", "Als GitHub-Issue senden"), ("youtube", "\ue898", "Auf YouTube hochladen"), ("short", "\ue8ea", "Short erstellen"),
                               ("compress", "\ue73f", "Verkleinern"), ("folder", "\ue8b7", "Im Ordner zeigen")],
                              "Noch keine Videos. Starte eine Aufnahme, dann erscheint sie hier.", "vorschau", False)
        self.cut = CutPage()
        self.cut.action.connect(self.video_action)
        self.cut.back.connect(lambda: self.show_page(VIDEOS))
        self.pictures = Gallery([("edit", "\ue70f", "Öffnen und bearbeiten"), ("copy", "\ue8c8", "Kopieren"), ("note", "\ue73a", "Aufgabe schreiben"),
                                 ("issue", "\ueccb", "Als GitHub-Issue senden"), ("folder", "\ue8b7", "Im Ordner zeigen"), ("delete", "\ue74d", "In den Papierkorb")],
                                "Noch keine Screenshots. Mach einen, dann erscheint er hier.", "vorschau_bilder", True)
        self.videos.action.connect(self.video_action)
        self.pictures.action.connect(self.picture_action)
        bugs = BugPage()
        bugs.sent.connect(self.step_aside)
        for page in (self._record_page(), self.videos, self.cut, self.pictures, tasks, self._settings_page(), bugs):
            self.body.addWidget(page)
        self._show_keys()
        self.work = QWidget(self.deck)
        self.jobs = QVBoxLayout(self.work)
        self.jobs.setContentsMargins(0, 0, 0, 0)
        self.jobs.setSpacing(6)
        self.grow = QVariantAnimation(self, duration=260, easingCurve=QEasingCurve.Type.OutCubic)
        self.grow.valueChanged.connect(self._stretch)
        self.fade = QVariantAnimation(self, duration=150, easingCurve=QEasingCurve.Type.OutCubic)
        self.fade.valueChanged.connect(self.setWindowOpacity)
        self.fade.finished.connect(lambda: self.leaving and self.hide())
        self.leaving = False
        QShortcut(QKeySequence("Esc"), self, lambda: self.framed or self.leave())
        QGuiApplication.instance().applicationStateChanged.connect(self._app_state)

    # --- Öffnen und Schließen

    def _dress(self, framed):
        """Wechselt zwischen Overlay und Fenster. Der Inhalt bleibt derselbe."""
        if framed == self.framed:
            return
        self._keep_size()
        self.hide()
        self.framed = self.deck.framed = framed
        self.setMinimumSize(1100, 700) if framed else self.setMinimumSize(0, 0)
        self.setWindowFlags(Qt.WindowType.Window if framed else self.OVER)
        self.shut.setVisible(not framed)
        self.bug.setParent(self.deck if framed else self)
        self.bug.show()
        if framed:
            area = (QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()).availableGeometry()
            size = self._window_size(area)
            self.resize(size)
            self.move(area.center().x() - size.width() // 2, area.center().y() - size.height() // 2 - 14)
            ui.dark_title(self)
            # Ohne Animation, sonst wäre das verschwindende Fenster noch mit auf dem Bild.
            ctypes.windll.dwmapi.DwmSetWindowAttribute(wintypes.HWND(int(self.winId())), 3, byref(ctypes.c_int(1)), 4)

    def _window_size(self, area):
        return QSize(*self.settings["window_size"]).boundedTo(QSize(area.width() - 20, area.height() - 50))

    def _keep_size(self):
        if self.framed and self.isVisible() and not self.isMaximized() and not self.isMinimized():
            self.settings["window_size"] = [self.width(), self.height()]
            self.settings_changed.emit()

    def in_front(self):
        """Ist das Menü gerade das, was der Nutzer vor sich hat?"""
        return self.isVisible() and not self.leaving and not self.isMinimized() and (not self.framed or self.isActiveWindow())

    def step_aside(self):
        """Macht Platz für ein anderes Fenster. Ein normales Fenster stört dabei nicht."""
        if not self.framed:
            self.hide()

    def _change_kind(self, kind):
        self._set("menu_kind", kind)
        framed = kind == "fenster"
        if kind != "beides" and framed != self.framed:  # gleich zeigen, wie es aussieht
            self._dress(framed)
            QTimer.singleShot(80, lambda: self.open(self.target, framed=framed))

    def open(self, window, page=None, recording=False, framed=False):
        """window: Fenster, das zuletzt aktiv war. framed: als normales Fenster statt als Overlay."""
        if page is not None:
            self.page = page
        self.target = window
        self._dress(framed)
        if self.isVisible() and not self.leaving:
            self.show_page(self.page)
            if framed:
                self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
                ui.bring_front(self)
            return
        self.leaving = False
        ctypes.windll.user32.GetForegroundWindow.restype = wintypes.HWND
        self.before = ctypes.windll.user32.GetForegroundWindow()
        if not self.isVisible():
            screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
            area = screen.geometry()
            shot = screen.grabWindow(0).toImage()
            if shot.isNull():
                shot = QImage(16, 9, QImage.Format.Format_RGB32)
                shot.fill(QColor("#1a2233"))
            shot.setDevicePixelRatio(1)
            self.live.still = shot.scaled(800, 800, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            self.back = None
            if not framed:
                self.back = _backdrop(shot, area.width(), area.height(), screen.devicePixelRatio())
                self.setGeometry(area)
        if framed:
            self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
            self.setWindowOpacity(1.0)
            if not self.isMaximized():
                self.resize(self._window_size(self.screen().availableGeometry()))  # Windows zieht beim Wechsel sonst den Rahmen ab
            self.show_page(self.page, animated=False)
            ui.bring_front(self)
            self.refresh_mics()
            return
        self.setWindowOpacity(0.0)
        self.show_page(self.page, animated=False)
        ui.bring_front(self)
        # Während einer Aufnahme soll das Menü nicht im Video landen. Sonst darf man es fotografieren.
        ctypes.windll.user32.SetWindowDisplayAffinity(wintypes.HWND(int(self.winId())), 0x11 if recording else 0)
        self._fade(0.0, 0.99)  # knapp unter 1: Ein ganz deckendes Fenster darüber lässt Chrome nicht weiterzeichnen
        self.refresh_mics()

    def leave(self):
        """Ausblenden und das vorige Fenster wieder nach vorn holen."""
        if self.leaving or not self.isVisible():
            return
        if self.framed:
            self._keep_size()
            self.hide()
            return
        self.leaving = True
        self.live.clear()
        self._return_focus()
        self._fade(self.windowOpacity(), 0.0)

    def vanish(self):
        """Sofort weg, damit es nicht im Bild ist."""
        if self.framed:
            self.showMinimized()
            return
        self._return_focus()
        self.fade.stop()
        self.hide()

    def _return_focus(self):
        if self.before and self.isActiveWindow():
            ctypes.windll.user32.SetForegroundWindow(wintypes.HWND(self.before))

    def _fade(self, start, end):
        self.fade.stop()
        self.fade.setStartValue(start)
        self.fade.setEndValue(end)
        self.fade.start()

    def _app_state(self, state):
        """Wechselt der Nutzer zu einem anderen Programm, macht das Menü Platz."""
        if state == Qt.ApplicationState.ApplicationInactive:
            QTimer.singleShot(150, lambda: self.isVisible() and not self.framed and capture.foreground_window() and self.leave())

    def hideEvent(self, e):
        super().hideEvent(e)
        self.live.clear()
        self.mic_timer.stop()
        if self.page == BUG:
            self.page = RECORD

    def closeEvent(self, e):
        e.ignore()  # das Programm läuft neben der Uhr weiter
        self.leave()

    def changeEvent(self, e):
        super().changeEvent(e)
        if e.type() == QEvent.Type.ActivationChange and self.framed and self.isActiveWindow():
            QTimer.singleShot(0, self._look)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.framed:
            self._fit(self.width(), self.height())
            self._stretch(self.size())
            QTimer.singleShot(0, self.live.place)

    def showEvent(self, e):
        super().showEvent(e)
        self.mic_timer.start()

    def mousePressEvent(self, _):
        if not self.framed:
            self.leave()

    def paintEvent(self, _):
        if self.back:
            QPainter(self).drawPixmap(0, 0, self.back)

    # --- Seiten

    def _room(self):
        """Größte Platte, die auf den Bildschirm passt. Unten bleibt Platz für „Fehler melden“."""
        return self.width() - 60, self.height() - 88

    def _wanted(self, page):
        """Größe der Platte für eine Seite: selbst gezogen, sonst die übliche."""
        w, h = self._room()
        if str(page) in self.settings["deck_sizes"]:
            wide, high = self.settings["deck_sizes"][str(page)]
        elif page == CUT:  # zum Schneiden zählt jeder Zentimeter
            wide, high = max(1100, round(h * 1.85)), h
        elif page in (VIDEOS, PICTURES):
            wide, high = max(1100, min(1860, round(self.width() * 0.72))), 900
        else:
            wide, high = {RECORD: (1110, 676), TASKS: (1080, 900), SETTINGS: (1180, 900), BUG: (1080, 676)}[page]
        return min(w, wide), min(h, high)

    def _pull(self, mouse, dx, dy):
        """Rand gezogen: Die Platte wächst nach beiden Seiten und bleibt in der Mitte."""
        page = self.body.currentWidget()
        hint = (page.widget() if isinstance(page, QScrollArea) else page).minimumSizeHint()
        w, h = self.deck.width(), self.deck.height()
        if dx:
            w = 2 * abs(mouse.x() - self.width() / 2)
        if dy:
            top = self._top(0)  # bis hierher wächst sie nur nach unten, danach in beide Richtungen
            y = mouse.y() if dy > 0 else self.height() - mouse.y()
            h = y - top if dy > 0 and y < self.height() - top else 2 * y - self.height()
        least = max(980, hint.width() + 2 * self.PAD + 12), 560 if isinstance(page, QScrollArea) else max(560, hint.height() + self._above() + self.PAD)
        size = [round(min(room, max(low, v))) for room, low, v in zip(self._room(), least, (w, h))]
        self.settings["deck_sizes"][str(self.page)] = size
        self.grow.stop()
        self._fit(*size)
        self._stretch(QSize(*size))
        QTimer.singleShot(0, self.live.place)

    def _reset_size(self):
        self.settings["deck_sizes"].pop(str(self.page), None)
        self.settings_changed.emit()
        self.show_page(self.page)

    def _above(self):
        return self.TOP + self.tabs.height() + 22

    def _fit(self, w, h):
        """Inhalt an die Platte anpassen. Ein großes Fenster zieht Knöpfe und Kacheln nicht endlos auseinander."""
        wide = w - 2 * self.PAD
        if self.framed:
            wide = min(wide, {RECORD: 1300, TASKS: 1400, SETTINGS: 1240, BUG: 1100}.get(self.page, wide))
        self.body.setFixedSize(wide, h - self._above() - self.PAD)

    def show_page(self, page, animated=True):
        self.page = page
        self.tabs.choose(page, animated)
        self.live.clear()
        animated = animated and not self.framed
        w, h = (self.width(), self.height()) if self.framed else self._wanted(page)
        self.body.setCurrentIndex(page)
        self._fit(w, h)
        self.grow.stop()
        if animated:
            self.grow.setStartValue(QSize(self.deck.size()))
            self.grow.setEndValue(QSize(w, h))
            self.grow.start()
        else:
            self._stretch(QSize(w, h))
        if page == RECORD:
            QTimer.singleShot(280 if animated else 0, self._look)
        else:
            self._fill()
        if page == CUT:
            QTimer.singleShot(280 if animated else 0, self.cut.start)
        self.body.currentWidget().setFocus()

    def _top(self, height):
        """Oberkante. Übliche Größen beginnen alle gleich hoch, damit die Reiter beim Wechseln stehen bleiben."""
        return max(0 if self.framed else 44, (self.height() - max(height, 900)) // 2)

    def _stretch(self, size):
        """Platte auf Zwischengröße, immer in der Mitte."""
        self.deck.setGeometry((self.width() - size.width()) // 2, 0 if self.framed else self._top(size.height()), size.width(), size.height())
        if self.framed:
            self.bug.move(size.width() - self.bug.width() - self.PAD, self.TOP + 11)
        else:
            self.bug.move(self.width() - self.bug.width() - 14, self.height() - self.bug.height() - 7)
        middle = (size.width() - self.tabs.width()) // 2
        self.tabs.move(min(middle, max(self.PAD, self.bug.x() - self.tabs.width() - 20)) if self.framed else middle, self.TOP)
        self.shut.move(self.tabs.x() + self.tabs.width() + 10, self.TOP + 8)
        self.body.move((size.width() - self.body.width()) // 2, self._above())
        self._place_work()

    def _place_work(self):
        h = self.work.sizeHint().height()
        self.work.setGeometry(self.deck.width() // 2 - 260, self.deck.height() - h - 8, 520, h)
        self.work.raise_()

    def refresh_videos(self):
        if self.isVisible() and self.page in (VIDEOS, CUT):
            self._fill()

    def refresh_pictures(self):
        if self.isVisible() and self.page == PICTURES:
            self._fill()

    def _fill(self):
        if self.page == PICTURES:
            self.pictures.fill(Path(self.settings["picture_dir"]).glob("*.png"))
        elif self.page == SETTINGS and not self.hub.known:
            self.hub.refresh()
        elif self.page in (VIDEOS, CUT):
            (self.videos if self.page == VIDEOS else self.cut).fill(
                f for f in Path(self.settings["video_dir"]).rglob("*.mp4") if not f.name.startswith("."))

    # --- Seite Aufnahme

    def _record_page(self):
        page = QWidget()
        both = QHBoxLayout(page)
        both.setContentsMargins(0, 0, 0, 0)
        both.setSpacing(34)
        left = QVBoxLayout()
        left.setSpacing(12)
        self.live = LiveView()
        left.addWidget(self.live, 1)
        self.active = QLabel(objectName="dim", alignment=CENTER)
        left.addWidget(self.active)
        self.record = RecordButton()
        self.record.clicked.connect(lambda: self.record_clicked.emit())
        left.addWidget(self.record)
        row = QHBoxLayout()
        row.setSpacing(10)
        self.snip = Quick("\ue722", "Screenshot", self.snip_clicked.emit)
        self.write = Quick("\ue73a", "Aufgabe", self.note_clicked.emit)
        self.issue = Quick("\ueccb", "GitHub-Issue", self.issue_clicked.emit)
        self.sound = Quick(ui.SPEAKER, "Ton", lambda: self._set("sound", self.sound.isChecked()), ui.SPEAKER_OFF)
        self.mic = Quick(ui.MIC, "Mikro", lambda: self._set("mic_on", self.mic.isChecked()), ui.MIC_OFF)
        for b in (self.snip, self.write, self.issue, self.sound, self.mic):
            row.addWidget(b)
        left.addLayout(row)
        left.addStretch()
        both.addLayout(left, 3)

        right = QVBoxLayout()
        right.setSpacing(9)
        self.sources, self.source_note = self._pictures(right, "Was aufnehmen?", ui.SOURCES, "source")
        right.addSpacing(12)
        self.chrome, _ = self._pictures(right, "In Chrome aufnehmen", ui.CHROME_MODES, "chrome")
        right.addSpacing(12)
        right.addWidget(QLabel("Bilder pro Sekunde", objectName="caption"))
        grid = QGridLayout()
        grid.setSpacing(6)
        group = QButtonGroup(self)
        for i, (text, value) in enumerate(ui.FPS):
            chip = QPushButton("max" if value == 0 else text, objectName="chip", checkable=True, checked=self.settings["fps"] == value,
                               toolTip="Unbegrenzt" if value == 0 else "")
            chip.clicked.connect(lambda _=False, v=value: self._set("fps", v))
            group.addButton(chip)
            grid.addWidget(chip, i // 5, i % 5)
        right.addLayout(grid)
        right.addSpacing(12)
        right.addWidget(QLabel("Mikrofon", objectName="caption"))
        self.mics = Choice()
        self.mics.activated.connect(lambda _: self._set("mic", self.mics.currentData()))
        self.mics.activated.connect(self._mic_hint)
        self._devices = None
        self.mic_timer = QTimer(self, interval=1000, timeout=self.refresh_mics)  # läuft nur bei offenem Overlay
        right.addWidget(self.mics)
        self.mic_note = QLabel(objectName="dim", wordWrap=True)
        right.addWidget(self.mic_note)
        right.addStretch()
        both.addLayout(right, 2)
        return page

    def _pictures(self, box, title, choices, key):
        """Überschrift, Bilder zum Anklicken und ein Satz, der die Auswahl erklärt."""
        box.addWidget(QLabel(title, objectName="caption"))
        note = QLabel(objectName="dim")
        row = QHBoxLayout()
        row.setSpacing(8)
        group = QButtonGroup(self)
        buttons = []
        for text, value, tip in choices:
            b = ui.PictureChoice(text, value)
            b.toggled.connect(lambda on, tip=tip: on and note.setText(tip))
            b.clicked.connect(lambda _=False, v=value: self._set(key, v))
            group.addButton(b)
            row.addWidget(b)
            buttons.append(b)
            if value == self.settings[key]:
                b.setChecked(True)
        box.addLayout(row)
        box.addWidget(note)
        return buttons, note

    def _look(self):
        """Live-Bild passend zur Auswahl."""
        if self.isVisible() and not self.leaving and self.page == RECORD:
            self.live.show_window(self.target if self.settings["source"] == "fenster" else None, self.settings["chrome"])

    def refresh_mics(self):
        """Mikro-Liste neu aufbauen, wenn Mikros dazugekommen oder verschwunden sind."""
        try:
            devices = audio.microphones()
        except (OSError, audio.comtypes.COMError):
            devices = []
        if devices == self._devices:
            return
        self._devices = devices
        self.mics.hidePopup()
        self.mics.clear()
        self.mics.setEnabled(bool(devices))
        if devices:
            self.mics.addItem("Automatisch", "auto")
            self.mics.addItem("Kein Mikro", "aus")
        else:
            self.mics.addItem("Kein Mikro erkannt", None)
        for ident, name, _ in self._devices:
            self.mics.addItem(name, ident)
        self.mics.setCurrentIndex(max(0, self.mics.findData(self.settings["mic"])))
        self._mic_hint()

    def _mic_hint(self):
        choice = self.mics.currentData()
        bluetooth = [name for ident, name, bt in self._devices if bt and choice in ("auto", ident)]
        text = ""
        if choice != "auto" and bluetooth:
            text = ("Achtung: Dieses Bluetooth-Mikro schaltet deinen Kopfhörer in den Telefonmodus. Der Ton klingt dann anders und "
                    "oft lauter.")
        elif choice == "auto" and bluetooth and len(bluetooth) == len(self._devices):
            text = ("Dein Bluetooth-Mikro wird nur mitgenommen, solange ein anderes Programm es benutzt, z. B. Discord. "
                    "So wird dein Ton beim Start nicht plötzlich lauter.")
        self.mic_note.setText(text)
        self.mic_note.setVisible(bool(text))

    def update_state(self, running, busy, seconds, active):
        """Knöpfe und Anzeige an den Zustand der Aufnahme anpassen."""
        s = self.settings
        if self.framed and active and (not self.target or active.hwnd != self.target.hwnd):  # das Fenster bleibt offen, das Ziel wechselt
            self.target = active
            self._look()
        whole = s["source"] == "bildschirm"
        text = "Wird gespeichert …" if busy else f"Stoppen   {ui.clock(seconds)}" if running else "Aufnahme starten"
        self.record.setEnabled(not busy)
        self.record.show_state(text, running, self._keys_of("key_screen" if whole and s["two_keys"] else "key_record"))
        name = "ganzer Bildschirm"
        if active and (running or not whole):
            title, program = window_name(active.title), project_of(s, active.title) or active.app
            name = title if title.startswith(program) else f"{program} – {title}"
        line = f"{'Nimmt auf' if running else 'Erkannt'}: {name}"
        self.active.setText(self.active.fontMetrics().elidedText(line, Qt.TextElideMode.ElideRight, 560))
        for button, on, key in ((self.sound, s["sound"], "key_sound"), (self.mic, s["mic_on"], "key_mic")):
            button.setChecked(on)
            button.show_key(self._keys_of(key))
        self.snip.show_key(self._keys_of("key_snip") or "Win+Shift+S" * s["replace_snipping"])
        self.write.show_key(self._keys_of("key_note"))
        self.issue.show_key(self._keys_of("key_issue"))

    def _keys_of(self, key):
        return labels(self.settings[key]) if any(self.settings[key]) else ""

    def _set(self, key, value):
        self.settings[key] = value
        self.settings_changed.emit()
        self._show_keys()
        if key in ("source", "chrome"):
            self._look()

    def _set_key(self, key, slot, combo):
        combos = list(self.settings[key])
        combos[slot] = list(combo) if combo else None
        self._set(key, combos)

    def _show_keys(self):
        """Anzeige an „eigener Shortcut für den ganzen Bildschirm“ anpassen."""
        s = self.settings
        two = s["two_keys"]
        for b, key in zip(self.sources, ("key_record", "key_screen")):
            b.show_keys(self._keys_of(key) if two else "")
        if two:
            self.source_note.setText("Die Tasten starten direkt. Die Auswahl gilt für den roten Knopf.")
        else:
            self.source_note.setText(next(tip for _, value, tip in ui.SOURCES if value == s["source"]))
        for b in self.chrome:  # Chrome-Ausschnitte gibt es nur, wenn ein Fenster aufgenommen wird
            b.setEnabled(two or s["source"] == "fenster")
        self.record_name.setText("Fenster aufnehmen" if two else "Aufnahme an/aus")
        self.record_picture.show_kind("fenster" if two else s["source"])
        self.screen_row.setVisible(two)
        self.two.keys = [label(next((c for c in s[key] if c), None)) for key in ("key_record", "key_screen")]
        self.two.update()

    # --- Seite Einstellungen

    def _settings_page(self):
        inner = QWidget()
        both = QHBoxLayout(inner)
        both.setContentsMargins(0, 0, 12, 0)
        both.setSpacing(30)
        left, right = QVBoxLayout(), QVBoxLayout()
        left.setSpacing(8)
        right.setSpacing(9)
        both.addLayout(left, 5)
        both.addLayout(right, 9)

        def head(text, note=""):
            if left.count():
                left.addSpacing(14)
            left.addWidget(QLabel(text, objectName="caption"))
            if note:
                left.addWidget(QLabel(note, objectName="dim", wordWrap=True))

        def line(*widgets):
            """Eine Zeile aus Widgets, das zweite dehnt sich."""
            whole = QWidget()
            row = QHBoxLayout(whole)
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(10)
            for i, w in enumerate(widgets):
                row.addWidget(w, i == 1)
            left.addWidget(whole)
            return whole

        def tile(key, title, text):
            t = Tile(key, title, text, bool(self.settings[key]))
            t.toggled.connect(lambda on: (self._set(key, on), on and self.preview.emit(key)))
            return t

        def picker(key, title, text, places):
            w = SpotPicker(key, title, text, places, self.settings[key])
            w.chosen.connect(lambda place: (self._set(key, place), self.preview.emit(key)))
            return w

        head("Shortcuts", "Taste anklicken, dann die neue drücken. ⌫ entfernt sie.")
        for text, key, kind in (("Menü öffnen", "key_menu", "menu"), ("Fenster aufnehmen", "key_record", "fenster"),
                                ("Bildschirm aufnehmen", "key_screen", "bildschirm"), ("Ton stumm", "key_sound", "sound"),
                                ("Mikro stumm", "key_mic", "mic"), ("Screenshot", "key_snip", "snip"), ("Aufgabe schreiben", "key_note", "note"),
                                ("GitHub-Issue", "key_issue", "issue")):
            fields = QWidget()
            pair = QHBoxLayout(fields)
            pair.setContentsMargins(0, 0, 0, 0)
            pair.setSpacing(6)
            for slot in (0, 1):
                field = ui.KeyField(self.keys, self.settings[key][slot])
                field.changed.connect(lambda combo, k=key, i=slot: self._set_key(k, i, combo))
                pair.addWidget(field)
            picture, name = KeyPicture(kind), QLabel(text)
            row = line(picture, name, fields)
            if key == "key_record":
                self.record_picture, self.record_name = picture, name
            elif key == "key_screen":
                self.screen_row = row

        head("Speicherorte")
        for text, key, icon in (("Videos", "video_dir", "\ue714"), ("Screenshots", "picture_dir", "\ue722"), ("Aufgaben", "task_dir", "\ue73a")):
            where = QLabel()
            self._show_folder(where, text, key)
            b = QPushButton("Ändern …")
            b.clicked.connect(lambda _=False, w=where, n=text, k=key: self._folder(w, n, k))
            line(QLabel(icon, objectName="badge", alignment=CENTER), where, b)
        head("Konten")
        self.yt_state = QLabel()
        self.yt_button = QPushButton(clicked=lambda: self.youtube_clicked.emit())
        line(QLabel("\uf5b0", objectName="youtube", alignment=CENTER), self.yt_state, self.yt_button)
        self.hub_state = QLabel()
        self.hub_button = QPushButton(clicked=lambda: self.github_clicked.emit())
        line(QLabel("\ueccb", objectName="badge", alignment=CENTER), self.hub_state, self.hub_button)
        self.refresh_youtube()
        self._refresh_github()
        self.hub.changed.connect(self._refresh_github)
        left.addStretch()
        left.addWidget(QPushButton("Programm beenden", objectName="flat", clicked=lambda: self.quit_requested.emit()))

        self.two = tile("two_keys", "Zwei Shortcuts", "Einer fürs Fenster, einer für den ganzen Bildschirm.")
        self.hint = tile("tray_hint", "Hinweis zeigen", "Beim Start siehst du kurz, wo das Symbol sitzt.")
        self.autostart = tile("autostart", "Mit Windows starten", "Nach dem Hochfahren sofort da, als Symbol neben der Uhr.")
        cards = [MenuPicker(self.settings["menu_kind"]),
                 picker("corner", "Aufnahme-Anzeige", "Klick an, wo sie beim Aufnehmen sitzt. Im Video fehlt sie.", ui.CORNERS),
                 picker("toast_place", "Meldungen", "Klick an, wo sie erscheinen.", ui.TOAST_PLACES),
                 tile("frame", "Roter Rahmen", "Zeigt dir, was aufgenommen wird. Im Video ist er nicht."),
                 self.two, tile("replace_snipping", "Statt Windows", "Diese Tasten öffnen unseren Screenshot statt dem von Windows."),
                 tile("auto_compress", "Kleine Dateien", "Nimmt gleich klein auf, ohne sichtbaren Unterschied. Kein Warten."),
                 tile("beep", "Aufnahme-Ton", "Bei Start und Ende. Im Video hört man ihn nicht."),
                 tile("snip_beep", "Screenshot-Ton", "Kurzer Ton, sobald das Bild gemacht ist."), self.autostart,
                 tile("start_hidden", "Still starten", "Nur das Symbol neben der Uhr, das Menü bleibt zu."), self.hint]
        cards[0].chosen.connect(self._change_kind)
        grid = QGridLayout()
        grid.setSpacing(9)
        for i, card in enumerate(cards):
            card.setFixedHeight(168)
            grid.addWidget(card, i // 3, i % 3)
        right.addLayout(grid)
        times = QHBoxLayout()
        times.setSpacing(5)
        times.addWidget(QLabel("Meldung bleibt:", objectName="dim"))
        group = QButtonGroup(self)
        for text, value, tip in ui.TOAST_TIMES:
            chip = QPushButton(text, objectName="chip", checkable=True, checked=self.settings["toast_seconds"] == value, toolTip=tip)
            chip.clicked.connect(lambda _=False, v=value: (self._set("toast_seconds", v), self.preview.emit("toast_seconds")))
            group.addButton(chip)
            times.addWidget(chip, 1)
        right.addLayout(times)
        right.addStretch()
        scroll = QScrollArea(widgetResizable=True, widget=inner)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        return scroll

    def _show_folder(self, where, name, key):
        path = self.settings[key]
        where.setText(f"{name}<br><span style='color:#8b92a1; font-size:11px'>"
                      f"{escape(where.fontMetrics().elidedText(path, Qt.TextElideMode.ElideMiddle, 220))}</span>")
        where.setToolTip(path)

    def _folder(self, where, name, key):
        path = ui.ask_path(self, "Ordner wählen", self.settings[key])
        if path:
            self._set(key, str(Path(path)))
            self._show_folder(where, name, key)

    def refresh_youtube(self):
        on = self.account.logged_in
        self._show_account(self.yt_state, "YouTube", self.account.channel if on else "")
        self.yt_button.setText("Abmelden" if on else "Anmelden …")

    def _refresh_github(self):
        self._show_account(self.hub_state, "GitHub", self.hub.user)
        self.hub_button.setText("Abmelden" if self.hub.user else "Anmelden …")

    def _show_account(self, label, name, user):
        label.setText(f"{name}<br><span style='color:#8b92a1; font-size:11px'>{escape(user) if user else 'Nicht angemeldet'}</span>")

    # --- laufende Arbeiten

    def add_job(self, job):
        row = QWidget()
        box = QGridLayout(row)
        box.setContentsMargins(0, 0, 0, 0)
        box.setVerticalSpacing(3)
        text = QLabel(job.title, objectName="dim")
        bar = QProgressBar(maximum=1000, textVisible=False)
        bar.setFixedHeight(6)
        stop = QPushButton("✕", objectName="flat", toolTip="Abbrechen", clicked=job.cancel)
        box.addWidget(text, 0, 0)
        box.addWidget(bar, 1, 0)
        box.addWidget(stop, 0, 1, 2, 1)
        job.progressed.connect(lambda share, t: (bar.setValue(int(share * 1000)), text.setText(f"{job.title}: {t}  {share:.0%}")))
        job.finished.connect(lambda: (self.jobs.removeWidget(row), row.deleteLater(), self._place_work()))
        self.jobs.addWidget(row)
        row.show()  # sonst zählt die neue Zeile beim Platzieren noch nicht mit
        self._place_work()
