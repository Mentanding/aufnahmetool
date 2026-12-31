"""Alle Fenster des Tools."""
import ctypes
import hashlib
import subprocess
import tempfile
import threading
import time
from ctypes import wintypes
from pathlib import Path

from PySide6.QtCore import (QAbstractAnimation, QDateTime, QEasingCurve, QEvent, QPoint, QPointF, QRect, QRectF, QSize, Qt, QThread, QTimer, QUrl,
                            QVariantAnimation, Signal)
from PySide6.QtGui import (QColor, QDesktopServices, QFont, QGuiApplication, QIcon, QImage, QPainter, QPainterPath, QPalette, QPen,
                           QPixmap, QPolygonF)
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer, QVideoSink
from PySide6.QtWidgets import (QButtonGroup, QComboBox, QDateTimeEdit, QDialog, QFileDialog, QFrame,
                               QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit,
                               QPushButton, QRadioButton, QVBoxLayout, QWidget)

import media
import youtube
from settings import FOLDER as settings_folder
from capture import NO_WINDOW, tool
from hotkeys import BACKSPACE, label
from marks import key_button

STYLE = """
* { font-family: 'Segoe UI Variable Text', 'Segoe UI'; font-size: 13px; color: #eceef3; }
QWidget#root, QDialog, Editor, QMessageBox { background: #101216; }
QToolTip { background: #20242c; border: 1px solid #343a46; padding: 4px; }
QLabel#dim { color: #8b92a1; font-size: 12px; }
QLabel#head, QLabel#primarytext { font-weight: 600; }
QLabel#cap { background: #2b303b; border: 1px solid #474e5d; border-bottom: 2px solid #474e5d; border-radius: 4px; padding: 0 4px;
    font-size: 11px; color: #cfd5e0; }
QLabel#cap:disabled { background: transparent; border-color: #2b303b; color: #4a5160; }
QPushButton#key { background: #2b303b; border: 1px solid #474e5d; border-bottom: 3px solid #474e5d; border-radius: 7px; padding: 4px 3px;
    font-weight: 600; }
QPushButton#key:hover { background: #363c49; border-color: #6b7488; }
QPushButton#key[state="frei"] { background: transparent; border: 1px dashed #3a4150; color: #6b7280; padding: 5px 3px 6px 3px; }
QPushButton#key[state="frei"]:hover { border-color: #4c9bff; color: white; }
QPushButton#key[state="wartet"] { background: #1b3557; border-color: #4c9bff; }
QPushButton#chip { padding: 6px 0; font-size: 12px; }
QLabel#badge, QLabel#youtube { font-family: 'Segoe Fluent Icons'; font-size: 17px; background: #262b35; border-radius: 6px;
    min-width: 46px; max-width: 46px; min-height: 34px; max-height: 34px; }
QLabel#youtube { background: #ff0033; font-size: 14px; }
QPushButton#step { padding: 0; font-size: 15px; border-radius: 7px; }
QLabel#icon, QPushButton#icon, QPushButton#play { font-family: 'Segoe Fluent Icons'; font-size: 15px; }
QPushButton { background: #1d2027; border: 1px solid #292d37; border-radius: 9px; padding: 7px 12px; }
QPushButton:hover { background: #272b35; border-color: #363c49; }
QPushButton:pressed { background: #181b21; }
QPushButton:checked { background: #1b3557; border-color: #4c9bff; }
QPushButton:disabled { color: #565c69; background: #16181d; border-color: #1f222a; }
QPushButton#primary { background: #2f7fd6; border-color: #2f7fd6; font-weight: 600; }
QPushButton#primary:hover { background: #4490e4; }
QPushButton#primary:disabled { background: #1a2c43; border-color: #1a2c43; color: #5f7897; }
QPushButton#flat { background: transparent; border: none; padding: 4px 8px; color: #8b92a1; }
QPushButton#flat:hover { color: white; }
QPushButton#play { background: #eceef3; color: #101216; border: none; border-radius: 17px; padding: 0; }
QPushButton#play:hover { background: white; }
QComboBox, QLineEdit, QPlainTextEdit, QDateTimeEdit { background: #181b21; border: 1px solid #292d37; border-radius: 9px; padding: 6px 9px;
    selection-background-color: #2f7fd6; }
QComboBox:hover { border-color: #363c49; }
QComboBox QAbstractItemView { background: #181b21; border: 1px solid #292d37; selection-background-color: #1b3557; outline: none; }
QListWidget { background: transparent; border: none; outline: none; }
QProgressBar { background: #23272f; border: none; border-radius: 3px; height: 6px; }
QProgressBar::chunk { background: #4c9bff; border-radius: 3px; }
QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; border: none; }
QScrollBar:vertical { background: transparent; width: 8px; }
QScrollBar::handle:vertical { background: #323844; border-radius: 4px; min-height: 30px; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; }
QSlider::groove:horizontal { background: #292d37; height: 4px; border-radius: 2px; }
QSlider::handle:horizontal { background: #4c9bff; width: 14px; margin: -5px 0; border-radius: 7px; }
"""

# Hochladen: Farben und Aufbau angelehnt an YouTube
UPLOAD_STYLE = """
UploadDialog { background: #212121; }
* { color: #f1f1f1; }
QLabel#title { font-size: 19px; font-weight: 600; }
QLabel#section { font-size: 15px; font-weight: 600; }
QLabel#dim, QLabel#counter { color: #aaaaaa; font-size: 12px; }
QFrame#field { background: transparent; border: 1px solid #535353; border-radius: 8px; }
QFrame#field:hover { border-color: #8a8a8a; }
QFrame#field[focus="true"] { border-color: #3ea6ff; }
QFrame#field QLineEdit, QFrame#field QPlainTextEdit { background: transparent; border: none; padding: 0; font-size: 14px; }
QFrame#card { background: #181818; border-radius: 12px; }
QFrame#line { background: #3a3a3a; }
QRadioButton { spacing: 10px; font-size: 14px; }
QRadioButton::indicator { width: 16px; height: 16px; border-radius: 10px; border: 2px solid #aaaaaa; }
QRadioButton::indicator:checked { border-color: #3ea6ff; background: qradialgradient(cx:.5, cy:.5, radius:.5, fx:.5, fy:.5,
    stop:0 #3ea6ff, stop:.5 #3ea6ff, stop:.6 transparent, stop:1 transparent); }
QPushButton { background: #3a3a3a; border: none; border-radius: 16px; padding: 8px 16px; font-weight: 600; }
QPushButton:hover { background: #4a4a4a; }
QPushButton#primary { background: #3ea6ff; color: #0f0f0f; }
QPushButton#primary:hover { background: #65b8ff; }
QPushButton#thumb { background: #181818; border: 1px dashed #606060; border-radius: 8px; padding: 0; color: #aaaaaa; font-size: 12px; }
QPushButton#thumb:hover { border-color: #aaaaaa; }
QPushButton#thumb:checked { border: 2px solid #f1f1f1; }
QComboBox, QDateTimeEdit { background: #181818; border: 1px solid #535353; border-radius: 8px; }
"""

ICON_FONT = "Segoe Fluent Icons"
MIC, MIC_OFF, SPEAKER, SPEAKER_OFF = "\ue720", "\uf781", "\ue767", "\ue74f"
FPS = [("24", 24), ("30", 30), ("50", 50), ("60", 60), ("90", 90), ("120", 120), ("144", 144), ("165", 165), ("240", 240),
       ("Unbegrenzt", 0)]
SOURCES = [("Aktives Fenster", "fenster", "Nimmt nur das Fenster auf, in dem du gerade bist."),
           ("Ganzer Bildschirm", "bildschirm", "Nimmt alles auf, was auf dem Bildschirm zu sehen ist.")]
CHROME_MODES = [("Nur das Bild", "bild", "Nur die Webseite, ohne Tabs und ohne Adresszeile."),
                ("Mit Tabs", "tabs", "Webseite und Tabs links, ohne Adresszeile."),
                ("Mit Adresse", "url", "Webseite und Adresszeile oben, ohne Tabs."),
                ("Alles", "alles", "Das ganze Chrome-Fenster.")]
CORNERS = ["oben links", "oben rechts", "unten links", "unten rechts"]
TOAST_PLACES = ["unten mitte", "unten links", "unten rechts", "oben mitte", "oben links", "oben rechts"]
TOAST_TIMES = [("5 s", 5, "5 Sekunden"), ("10 s", 10, "10 Sekunden"), ("15 s", 15, "15 Sekunden"), ("20 s", 20, "20 Sekunden"),
               ("30 s", 30, "30 Sekunden"), ("1 min", 60, "1 Minute"), ("immer", 0, "Bis du sie schließt")]


def clock(seconds):
    s = int(seconds)
    return f"{s // 3600}:{s // 60 % 60:02}:{s % 60:02}" if s >= 3600 else f"{s // 60:02}:{s % 60:02}"


def human_size(n):
    if n >= 1e9:
        return f"{n / 1e9:.2f} GB".replace(".", ",")
    return f"{n / 1e6:.0f} MB" if n >= 1e6 else f"{n / 1e3:.0f} KB"


def app_icon(dot="#5aaaff", radius=14):
    pm = QPixmap(64, 64)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#1e2129"))
    p.drawRoundedRect(2, 2, 60, 60, 16, 16)
    p.setBrush(QColor(dot))
    p.drawEllipse(QPoint(32, 32), radius, radius)
    p.end()
    return QIcon(pm)


def dark_palette():
    pal = QPalette()
    for role, color in ((QPalette.ColorRole.Window, "#16181d"), (QPalette.ColorRole.Base, "#1e2129"),
                        (QPalette.ColorRole.Button, "#242832"), (QPalette.ColorRole.Text, "#e8eaf0"),
                        (QPalette.ColorRole.WindowText, "#e8eaf0"), (QPalette.ColorRole.ButtonText, "#e8eaf0"),
                        (QPalette.ColorRole.Highlight, "#2f7fd6"), (QPalette.ColorRole.Accent, "#2f7fd6")):
        pal.setColor(role, QColor(color))
    return pal


def dark_title(widget):
    """Titelleiste in der Farbe des Fensters."""
    for attribute, value in ((20, 1), (35, 0x161210)):
        ctypes.windll.dwmapi.DwmSetWindowAttribute(wintypes.HWND(int(widget.winId())), attribute, ctypes.byref(ctypes.c_int(value)), 4)


def bring_front(widget):
    """Holt ein Fenster nach vorn, auch wenn gerade ein anderes Programm den Fokus hat (Aufruf per Taste statt per Klick)."""
    widget.show()
    widget.raise_()
    widget.activateWindow()
    user, me = ctypes.windll.user32, ctypes.windll.kernel32.GetCurrentThreadId()
    user.GetForegroundWindow.restype = wintypes.HWND
    front = user.GetForegroundWindow()
    if front and front != int(widget.winId()):
        other = user.GetWindowThreadProcessId(wintypes.HWND(front), None)
        user.AttachThreadInput(me, other, True)
        user.SetForegroundWindow(wintypes.HWND(int(widget.winId())))
        user.AttachThreadInput(me, other, False)


def frame_at(path, second=0.0, width=320):
    """Ein Bild aus dem Video."""
    out = subprocess.run([tool("ffmpeg"), "-v", "error", "-ss", f"{second:.2f}", "-i", str(path), "-frames:v", "1", "-vf",
                          f"scale={width}:-2", "-f", "image2pipe", "-c:v", "bmp", "-"], capture_output=True, stdin=subprocess.DEVNULL,
                         creationflags=NO_WINDOW).stdout
    return QImage.fromData(out)


def rounded(image, w, h, dpr, radius=7, whole=False):
    """Bild auf w x h füllend zugeschnitten, mit runden Ecken. whole: ganz zu sehen statt zugeschnitten."""
    pm = QPixmap(int(w * dpr), int(h * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
    clip = QPainterPath()
    clip.addRoundedRect(QRectF(0, 0, w, h), radius, radius)
    p.setClipPath(clip)
    p.fillRect(QRectF(0, 0, w, h), QColor("#23272f"))
    if not image.isNull():
        across, down = w / image.width(), h / image.height()
        scale = min(across, down, 1) if whole else max(across, down)
        iw, ih = image.width() * scale, image.height() * scale
        p.drawImage(QRectF((w - iw) / 2, (h - ih) / 2, iw, ih), image)
    p.end()
    return pm


def open_path(path):
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))


def open_url(url):
    QDesktopServices.openUrl(QUrl(url))


def show_in_folder(path):
    subprocess.Popen(f'explorer /select,"{Path(path)}"')


def ask_path(parent, title, start="", kinds=""):
    """Datei wählen (kinds = Filter) oder Ordner (ohne Filter). Sperrt nur parent, nicht das ganze Programm."""
    dialog = QFileDialog(parent, title, start, kinds)
    dialog.setWindowModality(Qt.WindowModality.WindowModal)
    dialog.setFileMode(QFileDialog.FileMode.ExistingFile if kinds else QFileDialog.FileMode.Directory)
    return dialog.selectedFiles()[0] if dialog.exec() else ""


class Job(QThread):
    """Arbeit im Hintergrund. fn(job) meldet sich über job.progress und beachtet job.cancelled."""

    progressed = Signal(float, str)
    succeeded = Signal(object)
    failed = Signal(str)

    def __init__(self, title, fn):
        super().__init__()
        self.title, self.fn, self.cancelled = title, fn, False
        self.proc, self.held, self.lock = None, False, threading.Lock()

    def attach(self, proc):
        """Merkt sich das laufende ffmpeg, damit es sich anhalten lässt. None: ist fertig."""
        with self.lock:
            self.proc = proc
            if proc and self.held:
                ctypes.windll.ntdll.NtSuspendProcess(wintypes.HANDLE(int(proc._handle)))

    def hold(self, on):
        """Hält die Arbeit an, etwa damit eine Aufnahme die Grafikkarte für sich hat, und setzt sie fort."""
        with self.lock:
            if on != self.held and self.proc and self.proc.poll() is None:
                call = ctypes.windll.ntdll.NtSuspendProcess if on else ctypes.windll.ntdll.NtResumeProcess
                call(wintypes.HANDLE(int(self.proc._handle)))
            self.held = on

    def cancel(self):
        self.cancelled = True
        with self.lock:
            if self.proc:  # ein angehaltenes ffmpeg würde den Abbruch sonst nie bemerken
                self.proc.kill()

    def progress(self, share, text):
        self.progressed.emit(share, text)

    def run(self):
        try:
            self.succeeded.emit(self.fn(self))
        except media.Cancelled:
            self.failed.emit("")
        except Exception as e:  # jede Meldung soll beim Nutzer ankommen statt still zu verschwinden
            self.failed.emit(str(e) or type(e).__name__)


# ---------------------------------------------------------------- Einblendungen

def _keep_on_top(widget):
    user = ctypes.windll.user32
    user.SetWindowPos(wintypes.HWND(int(widget.winId())), wintypes.HWND(-1), 0, 0, 0, 0, 0x0013 | 0x0040)


class RecordingBadge(QWidget):
    """Kleine Anzeige in der Ecke des aufgenommenen Bereichs. Holt sich viermal pro Sekunde den obersten Platz zurück und fehlt im Video."""

    def __init__(self):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.WindowTransparentForInput | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.time, self.sound, self.mic, self.blink = "00:00", True, False, True
        self.warning = ""
        self.timer = QTimer(self, interval=250, timeout=self._refresh)

    def place(self, area, corner):
        x = area.left() + 14 if "links" in corner else area.right() - self.width() - 13
        y = area.top() + 14 if "oben" in corner else area.bottom() - self.height() - 13
        if self.pos() != QPoint(x, y):
            self.move(x, y)

    def begin(self, area, corner):
        self.warning = ""
        self.resize(150, 34)
        self.place(area, corner)
        self.show()
        ctypes.windll.user32.SetWindowDisplayAffinity(wintypes.HWND(int(self.winId())), 0x11)
        self.timer.start()
        self._refresh()

    def end(self):
        self.timer.stop()
        self.hide()

    def _refresh(self):
        if not self.isVisible():
            self.show()
        _keep_on_top(self)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(255, 255, 255, 40), 1))
        p.setBrush(QColor(18, 20, 25, 225))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 17, 17)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 59, 72))
        p.drawEllipse(13, 12, 10, 10)
        p.setPen(QColor("white"))
        p.setFont(QFont("Segoe UI", 10, QFont.Weight.DemiBold))
        p.drawText(QRect(31, 0, 62, self.height()), Qt.AlignmentFlag.AlignVCenter, self.time)
        p.setFont(QFont(ICON_FONT, 10))
        for x, on, icons in ((96, self.sound, (SPEAKER, SPEAKER_OFF)), (120, self.mic, (MIC, MIC_OFF))):
            p.setPen(QColor("white") if on else QColor(255, 90, 100))
            p.drawText(QRect(x, 0, 20, self.height()), Qt.AlignmentFlag.AlignCenter, icons[0 if on else 1])


class RecordingFrame:
    """Dünner roter Rahmen mit REC-Schild um den aufgenommenen Bereich. Lässt Klicks durch und fehlt im Video.

    Vier schmale Streifen statt eines großen Fensters: Ein bildschirmgroßes Fenster würde Spiele bremsen.
    """

    WIDTH = 2

    def __init__(self):
        self.sides = []  # oben, unten, links, rechts, Schild
        for text in ("", "", "", "", "● REC"):
            side = QLabel(text, None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool | Qt.WindowType.WindowTransparentForInput
                           | Qt.WindowType.WindowDoesNotAcceptFocus)
            side.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
            side.setAlignment(Qt.AlignmentFlag.AlignCenter)
            side.setMinimumSize(1, 1)
            side.setStyleSheet("background:#ff3b48; color:white; font-size:10px; font-weight:600")
            ctypes.windll.user32.SetWindowDisplayAffinity(wintypes.HWND(int(side.winId())), 0x11)
            self.sides.append(side)

    def place(self, area, target):
        """area: Bereich auf dem Bildschirm. target: Fenster, über dem der Rahmen liegt; None = über allem."""
        x, y, w, h, d = area.x(), area.y(), area.width(), area.height(), self.WIDTH
        for side, rect in zip(self.sides, (QRect(x, y, w, d), QRect(x, y + h - d, w, d), QRect(x, y + d, d, h - 2 * d),
                                           QRect(x + w - d, y + d, d, h - 2 * d), QRect(x, y, 42, 14))):
            if side.geometry() != rect:
                side.setGeometry(rect)
            if not side.isVisible():
                side.show()
        user = ctypes.windll.user32
        user.GetWindow.restype = wintypes.HWND
        own = [int(side.winId()) for side in self.sides]
        if not target:
            for side in self.sides:
                _keep_on_top(side)
            return
        above = [target]
        for _ in own:
            above.append(user.GetWindow(wintypes.HWND(above[-1]), 3) if above[-1] else None)
        if set(above[1:]) == set(own):
            return  # liegt schon direkt über dem Fenster
        topmost = lambda hwnd: bool(user.GetWindowLongW(wintypes.HWND(hwnd), -20) & 8)
        after = above[1]
        while after in own:
            after = user.GetWindow(wintypes.HWND(after), 3)
        if topmost(target):
            after = after or -1
        elif not after or topmost(after):
            after = -2 if any(map(topmost, own)) else 0
        for hwnd in own:
            user.SetWindowPos(wintypes.HWND(hwnd), wintypes.HWND(after), 0, 0, 0, 0, 0x0013)

    def hide(self):
        for side in self.sides:
            side.hide()


class Toast(QWidget):
    """Meldung mit Vorschaubild und Knöpfen. Gleitet herein, zeigt die Restzeit und wartet, solange die Maus darauf liegt."""

    current = None
    questions = []
    place = "unten mitte"
    seconds = 15  # 0 = bleibt stehen, bis man sie schließt

    def __init__(self, title, text="", image=None, buttons=(), on_click=None, question=False, first=None):
        """question: bleibt stehen, bis sie beantwortet ist; neue Meldungen erscheinen dann daneben statt an ihrer Stelle.
        first: wichtigster Knopf (Name, Aktion, Taste) in einer eigenen Zeile."""
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool | Qt.WindowType.WindowStaysOnTopHint)
        Toast.questions = [t for t in Toast.questions if t.isVisible() and not t.leaving]
        if question:
            self.seconds = 0
        elif Toast.current:
            Toast.current.close()
        if not question:
            Toast.current = self
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.on_click = on_click
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 12, 12, 14)
        outer.setSpacing(9)
        row = QHBoxLayout()
        row.setSpacing(11)
        if image is not None and not image.isNull():
            dpr = self.devicePixelRatioF()
            pm = QPixmap.fromImage(image.scaled(QSize(int(112 * dpr), int(70 * dpr)), Qt.AspectRatioMode.KeepAspectRatio,
                                                Qt.TransformationMode.SmoothTransformation))
            pm.setDevicePixelRatio(dpr)
            row.addWidget(QLabel(pixmap=pm))
        words = QVBoxLayout()
        words.setSpacing(2)
        words.addWidget(QLabel(title, objectName="head"))
        if text:
            words.addWidget(QLabel(text, objectName="dim", wordWrap=True))
        words.addStretch()
        row.addLayout(words, 1)
        row.addWidget(QPushButton("✕", objectName="flat", clicked=self.dismiss), 0, Qt.AlignmentFlag.AlignTop)
        outer.addLayout(row)
        if first:
            b = key_button(first[0], first[2], name="primary", clicked=lambda: (self.dismiss(), first[1]()))
            for cap in b.findChildren(QLabel, "cap"):
                cap.setProperty("immer", True)
            outer.addWidget(b)
        if buttons:
            line = QHBoxLayout()
            line.setSpacing(6)
            for name, slot, *key in buttons:  # key: Taste, die dasselbe tut
                b = key_button(name, *key, clicked=lambda s=slot: (self.dismiss(), s())) if key else QPushButton(name)
                if not key:
                    b.clicked.connect(lambda _=False, s=slot: (self.dismiss(), s()))
                line.addWidget(b)
            outer.addLayout(line)
        self.setStyleSheet(STYLE)
        self.setFixedWidth(max(390, outer.minimumSize().width()))  # viele Knöpfe brauchen mehr Platz
        self.adjustSize()

        area = QGuiApplication.primaryScreen().availableGeometry()
        x = (area.left() + 16 if "links" in self.place else area.right() - self.width() - 15 if "rechts" in self.place
             else area.center().x() - self.width() // 2)
        taken = sum(t.height() + 10 for t in Toast.questions)
        y = area.top() + 16 + taken if "oben" in self.place else area.bottom() - self.height() - 15 - taken
        if question:
            Toast.questions.append(self)
        self.home = QPoint(x, y)
        self.away = QPoint(x, y + (-40 if "oben" in self.place else 40))
        self.leaving = False
        self.slide = QVariantAnimation(self, startValue=0.0, endValue=1.0)
        self.slide.valueChanged.connect(self._animate)
        self.slide.finished.connect(lambda: self.leaving and self.close())
        self.countdown = QVariantAnimation(self, startValue=1.0, endValue=0.0, duration=max(1, self.seconds) * 1000)
        self.countdown.valueChanged.connect(lambda _: self.update())
        self.countdown.finished.connect(self.dismiss)
        self._animate(0.0)
        self.show()
        _keep_on_top(self)
        self._run(QAbstractAnimation.Direction.Forward, 320)
        if self.seconds:
            self.countdown.start()

    def _run(self, direction, ms):
        self.slide.stop()
        self.slide.setDuration(ms)
        self.slide.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.slide.setDirection(direction)
        self.slide.start()

    def _animate(self, share):
        self.move(self.away + (self.home - self.away) * share)
        self.setWindowOpacity(share)

    def dismiss(self):
        if not self.leaving:
            self.leaving = True
            self.countdown.stop()
            self._run(QAbstractAnimation.Direction.Backward, 220)

    def release_keys(self):
        """Die Tasten auf den Knöpfen gelten nicht mehr."""
        for cap in self.findChildren(QLabel, "cap"):
            cap.setEnabled(bool(cap.property("immer")))

    def enterEvent(self, _):
        self.countdown.pause()

    def leaveEvent(self, _):
        self.countdown.resume()

    def mousePressEvent(self, _):
        if self.on_click and not self.leaving:
            if self not in Toast.questions:
                self.dismiss()
            self.on_click()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor("#2c313c"), 1))
        p.setBrush(QColor("#16181d"))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 13, 13)
        if self.seconds and not self.leaving:  # schmaler Balken: so lange bleibt die Meldung noch
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#2f7fd6"))
            width = (self.width() - 28) * float(self.countdown.currentValue())
            p.drawRoundedRect(QRectF((self.width() - width) / 2, self.height() - 6, width, 2.5), 1.2, 1.2)


class Loading(QWidget):
    """Ladeanzeige nach der Aufnahme. Lässt sich klein machen oder ausblenden, die Arbeit läuft trotzdem weiter."""

    clicked = Signal()

    def __init__(self):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setStyleSheet(STYLE)
        self.leaving = False  # für das Stapeln mit den Meldungen
        self.active = self.small = self.dismissed = self.paused = False
        self.share, self.since = 0.0, None
        self.title, self.text = QLabel(objectName="head"), QLabel(objectName="dim")
        box = QVBoxLayout(self)
        box.setContentsMargins(16, 11, 10, 18)
        box.setSpacing(1)
        row = QHBoxLayout()
        row.setSpacing(0)
        row.addWidget(self.title, 1)
        self.less = QPushButton("—", objectName="flat", toolTip="Klein machen", clicked=lambda: self._size(True))
        self.close_button = QPushButton("✕", objectName="flat", toolTip="Ausblenden. Es läuft im Hintergrund weiter.", clicked=self._dismiss)
        row.addWidget(self.less)
        row.addWidget(self.close_button)
        box.addLayout(row)
        box.addWidget(self.text)

    def begin(self):
        """Neue Arbeit: wieder zeigen, auch wenn die letzte ausgeblendet wurde."""
        self.active, self.dismissed, self.share, self.since = True, False, 0.0, None
        self.title.setText("")
        self._size(False)

    def end(self):
        self.active = False
        self._show()

    def pause(self, on):
        """Während einer Aufnahme verschwindet die Anzeige."""
        self.paused, self.since = on, None
        self._show()

    def report(self, title, share, text):
        now = time.monotonic()
        key = (title, text)
        if self.since is None or self.since[2] != key or share < self.since[1]:
            self.since = (now, share, key)  # neuer Abschnitt: Restzeit neu schätzen
        start, first, _ = self.since
        left = ""
        if now - start > 2 and share - first > 0.02:
            rest = (now - start) * (1 - share) / (share - first)
            left = f"  ·  noch etwa {rest / 60:.0f} min" if rest > 90 else f"  ·  noch etwa {max(5, round(rest / 5) * 5)} s"
        self.share = share
        self.title.setText(title)
        self.text.setText(f"{share:.0%}{left}" + (f"  ·  {text}" if text and not left else ""))
        self._show()
        self.update()

    def _dismiss(self):
        self.dismissed = True
        self._show()

    def _size(self, small):
        self.small = small
        for w in (self.title, self.text, self.less, self.close_button):
            w.setVisible(not small)
        self.setFixedSize(*((92, 34) if small else (340, 76)))
        self._show()
        self.update()

    def _show(self):
        on = self.active and not self.dismissed and not self.paused
        if not on:
            self.hide()
            if self in Toast.questions:
                Toast.questions.remove(self)
            return
        if not self.isVisible():
            Toast.questions = [t for t in Toast.questions if t.isVisible() and not t.leaving]
            self.taken = sum(t.height() + 10 for t in Toast.questions)
            Toast.questions.append(self)
            self.show()
            ctypes.windll.user32.SetWindowDisplayAffinity(wintypes.HWND(int(self.winId())), 0x11)
            _keep_on_top(self)
        area, place = QGuiApplication.primaryScreen().availableGeometry(), Toast.place
        x = (area.left() + 16 if "links" in place else area.right() - self.width() - 15 if "rechts" in place
             else area.center().x() - self.width() // 2)
        y = area.top() + 16 + self.taken if "oben" in place else area.bottom() - self.height() - 15 - self.taken
        self.move(x, y)

    def mousePressEvent(self, _):
        if self.small:
            self._size(False)
        else:
            self.clicked.emit()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor("#2c313c"), 1))
        p.setBrush(QColor("#16181d"))
        radius = 17 if self.small else 13
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)
        if self.small:
            ring = QRectF(10, 9, 16, 16)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor("#2c313c"), 3))
            p.drawEllipse(ring)
            p.setPen(QPen(QColor("#4c9bff"), 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawArc(ring, 90 * 16, -round(self.share * 360 * 16))
            p.setPen(QColor("#eceef3"))
            p.setFont(QFont("Segoe UI", 10, QFont.Weight.DemiBold))
            p.drawText(QRect(34, 0, 56, 34), Qt.AlignmentFlag.AlignVCenter, f"{self.share:.0%}")
            return
        p.setPen(Qt.PenStyle.NoPen)
        width = self.width() - 32
        for share, color in ((1, "#23272f"), (self.share, "#4c9bff")):
            p.setBrush(QColor(color))
            p.drawRoundedRect(QRectF(16, self.height() - 15, max(5, width * share), 5), 2.5, 2.5)


class TrayHint(QWidget):
    """Sprechblase, deren Pfeil auf das Symbol neben der Uhr zeigt."""

    TAIL = 16

    def __init__(self, tray, title, text, on_never):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool | Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 14, 14, 14 + self.TAIL)
        outer.setSpacing(10)
        row = QHBoxLayout()
        row.setSpacing(13)
        row.addWidget(QLabel(pixmap=app_icon().pixmap(40, 40)), 0, Qt.AlignmentFlag.AlignTop)
        words = QVBoxLayout()
        words.setSpacing(3)
        words.addWidget(QLabel(title, objectName="head"))
        words.addWidget(QLabel(text, objectName="dim", wordWrap=True))
        row.addLayout(words, 1)
        outer.addLayout(row)
        line = QHBoxLayout()
        line.addWidget(QPushButton("Nicht mehr zeigen", objectName="flat", clicked=lambda: (self.close(), on_never())))
        line.addStretch()
        line.addWidget(QPushButton("Verstanden", clicked=self.close))
        outer.addLayout(line)
        self.setFixedWidth(370)
        self.setStyleSheet(STYLE)
        self.adjustSize()

        self.tray = tray
        self._aim()
        QTimer(self, interval=250, timeout=self._aim).start()  # Windows verschiebt die Symbole nach dem Start noch
        self.hop = QVariantAnimation(self, startValue=0.0, endValue=1.0, duration=900, loopCount=10)
        self.hop.setKeyValueAt(0.5, 0.0)
        self.hop.setKeyValueAt(0.75, 1.0)
        self.hop.setEndValue(0.0)
        self.hop.valueChanged.connect(lambda v: self.move(self.home - QPoint(0, round(9 * v))))
        self.hop.finished.connect(self.close)
        self.move(self.home)
        self.show()
        _keep_on_top(self)
        self.hop.start()

    def _aim(self):
        area = QGuiApplication.primaryScreen().availableGeometry()
        icon = self.tray.geometry()
        target = icon.center().x() if icon.isValid() and icon.width() else area.right() - 150
        x = max(area.left() + 8, min(target - self.width() // 2, area.right() - self.width() - 8))
        self.tip = target - x
        self.home = QPoint(x, area.bottom() - self.height() - 4)
        self.update()

    def enterEvent(self, _):
        self.hop.pause()

    def leaveEvent(self, _):
        self.hop.resume()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        bottom = self.height() - self.TAIL
        bubble = QPainterPath()
        bubble.addRoundedRect(QRectF(1, 1, self.width() - 2, bottom - 1), 12, 12)
        tail = QPainterPath()
        tail.addPolygon(QPolygonF([QPointF(self.tip - 13, bottom - 1), QPointF(self.tip, self.height() - 2), QPointF(self.tip + 13, bottom - 1)]))
        p.setPen(QPen(QColor("#2f7fd6"), 1.5))
        p.setBrush(QColor("#1a1d23"))
        p.drawPath(bubble.united(tail))


# ---------------------------------------------------------------- YouTube

class YouTubeSetup(QDialog):
    """Einmalige Einrichtung und Anmeldung."""

    STEPS = [
        ("Google-Projekt anlegen (Name egal)", "https://console.cloud.google.com/projectcreate"),
        ("„YouTube Data API v3“ aktivieren", "https://console.cloud.google.com/apis/library/youtube.googleapis.com"),
        ("Zielgruppe „Extern“, dann „App veröffentlichen“", "https://console.cloud.google.com/auth/audience"),
        ("Client „Desktop-App“ erstellen, JSON-Datei laden", "https://console.cloud.google.com/auth/clients"),
    ]

    def __init__(self, account, run_job, parent=None):
        super().__init__(parent)
        self.account, self.run_job = account, run_job
        self.setWindowTitle("YouTube verbinden")
        self.setFixedWidth(460)
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(18, 16, 18, 16)
        self.box.setSpacing(9)
        self._fill()

    def _fill(self):
        while self.box.count():
            item = self.box.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        if not self.account.has_client:
            self.box.addWidget(QLabel("Einmal einrichten, dann nie wieder", objectName="head"))
            self.box.addWidget(QLabel("Google erlaubt Uploads nur Programmen mit eigenem Zugang. Den legst du kostenlos in deinem "
                                      "Google-Konto an, das dauert etwa fünf Minuten.", objectName="dim", wordWrap=True))
            for i, (text, url) in enumerate(self.STEPS, 1):
                b = QPushButton(f"{i}.  {text}  ↗")
                b.setStyleSheet("text-align:left")
                b.clicked.connect(lambda _=False, u=url: QDesktopServices.openUrl(QUrl(u)))
                self.box.addWidget(b)
            b = QPushButton("5.  Heruntergeladene JSON-Datei auswählen …", objectName="primary", clicked=self._choose)
            b.setStyleSheet("text-align:left")
            self.box.addWidget(b)
            self.box.addWidget(QLabel("„App veröffentlichen“ ist wichtig, sonst läuft die Anmeldung alle 7 Tage ab. Eine Prüfung "
                                      "durch Google ist dafür nicht nötig.", objectName="dim", wordWrap=True))
        else:
            self.box.addWidget(QLabel("Mit Google anmelden", objectName="head"))
            self.box.addWidget(QLabel("Die Anmeldung öffnet sich in deinem Browser, dein Passwort sieht nur Google. Bei „Google hat diese App "
                                      "nicht überprüft“ auf „Erweitert“ und weiter klicken: Es ist deine eigene App. Danach alle Häkchen setzen.",
                                      objectName="dim", wordWrap=True))
            self.box.addWidget(QPushButton("Mit Google anmelden", objectName="primary", clicked=self._login))
            self.box.addWidget(QPushButton("Andere Zugangsdatei wählen …", objectName="flat", clicked=self._choose))
        self.status = QLabel("", objectName="dim", wordWrap=True)
        self.box.addWidget(self.status)

    def _choose(self):
        path = ask_path(self, "Zugangsdatei von Google", str(Path.home() / "Downloads"), "JSON (*.json)")
        if path:
            try:
                self.account.load_client(path)
            except (RuntimeError, OSError) as e:
                self.status.setText(str(e))
                return
            self._fill()

    def _login(self):
        self.status.setText("Warte auf die Anmeldung im Browser …")
        self.run_job("Anmeldung bei Google", self.account.login, lambda _: self.accept(), self.status.setText)


class _Field(QFrame):
    """Eingabefeld mit Überschrift im Rahmen und Zeichenzähler, wie auf YouTube."""

    def __init__(self, name, editor, limit=0):
        super().__init__(objectName="field")
        self.editor, self.limit = editor, limit
        box = QVBoxLayout(self)
        box.setContentsMargins(12, 7, 12, 6)
        box.setSpacing(3)
        box.addWidget(QLabel(name, objectName="dim"))
        box.addWidget(editor)
        self.counter = QLabel(objectName="counter", alignment=Qt.AlignmentFlag.AlignRight)
        if limit:
            box.addWidget(self.counter)
            editor.textChanged.connect(self._count)
            self._count()
        editor.installEventFilter(self)

    def value(self):
        return self.editor.text() if isinstance(self.editor, QLineEdit) else self.editor.toPlainText()

    def _count(self, *_):
        self.counter.setText(f"{len(self.value())}/{self.limit}")

    def eventFilter(self, _, e):
        if e.type() in (QEvent.Type.FocusIn, QEvent.Type.FocusOut):
            self.setProperty("focus", e.type() == QEvent.Type.FocusIn)
            self.style().unpolish(self)
            self.style().polish(self)
        return False


class _Preview(QWidget):
    """Kleiner Videoplayer: Klick spielt ab oder hält an."""

    def __init__(self, path, width, height):
        super().__init__()
        self.setFixedSize(width, height)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.image, self.share = None, 0.0
        self.player = QMediaPlayer(self)
        self.sink, self.sound = QVideoSink(self), QAudioOutput(self)
        self.player.setVideoSink(self.sink)
        self.player.setAudioOutput(self.sound)
        self.sink.videoFrameChanged.connect(self._frame)
        self.player.playingChanged.connect(lambda _: self.update())
        self.player.setSource(QUrl.fromLocalFile(str(path)))
        self.player.pause()

    def _frame(self, frame):
        if frame.isValid():
            self.image = frame
            self.share = self.player.position() / max(1, self.player.duration())
            self.update()

    def mousePressEvent(self, _):
        if self.player.isPlaying():
            self.player.pause()
        else:
            self.player.play()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(self.rect()), 12, 12)
        p.setClipPath(clip)
        p.fillRect(self.rect(), QColor("black"))
        if self.image:
            image = self.image.toImage()
            scale = min(self.width() / image.width(), self.height() / image.height())
            w, h = image.width() * scale, image.height() * scale
            p.drawImage(QRectF((self.width() - w) / 2, (self.height() - h) / 2, w, h), image)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 70))
        p.drawRect(QRectF(0, self.height() - 4, self.width(), 4))
        p.setBrush(QColor("#ff0033"))
        p.drawRect(QRectF(0, self.height() - 4, self.width() * self.share, 4))
        if not self.player.isPlaying():
            c = QPointF(self.rect().center())
            p.setBrush(QColor(0, 0, 0, 160))
            p.drawEllipse(c, 25, 25)
            p.setBrush(QColor("white"))
            p.drawPolygon(QPolygonF([c + QPointF(-7, -11), c + QPointF(-7, 11), c + QPointF(12, 0)]))


class UploadDialog(QDialog):
    """Aufbau wie beim Hochladen auf YouTube: links die Angaben, rechts das Video und wer es sehen darf."""

    THUMB = (140, 79)

    def __init__(self, path, settings, channel="", parent=None):
        super().__init__(parent)
        self.path, self.settings, self.thumbnail, self.result_data = Path(path), settings, "", None
        self.setWindowTitle("Video hochladen")
        self.setFixedSize(980, 720)

        self.title = _Field("Titel (erforderlich)", QLineEdit(maxLength=100, placeholderText="Gib deinem Video einen Titel"), 100)
        text = QPlainTextEdit(placeholderText="Erzähl den Zuschauern von deinem Video")
        text.setFixedHeight(96)
        self.text = _Field("Beschreibung", text, 5000)
        self.tags = _Field("Tags", QLineEdit(placeholderText="Mit Komma trennen, z. B. gta, gameplay"))
        self.category = _combo([(k, k) for k in youtube.CATEGORIES], settings["category"])

        left = QVBoxLayout()
        left.setSpacing(12)
        left.addWidget(QLabel("Details", objectName="section"))
        left.addWidget(self.title)
        left.addWidget(self.text)
        left.addWidget(QLabel("Thumbnail", objectName="section"))
        thumbs = QHBoxLayout()
        thumbs.setSpacing(9)
        self.thumb_group = QButtonGroup(self)
        self.own = QPushButton("＋\nEigenes Bild", objectName="thumb", clicked=self._own_thumb)
        self.auto = QPushButton("Automatisch\nvon YouTube", objectName="thumb", checkable=True, checked=True, clicked=lambda: self._pick(""))
        self.shots = [QPushButton("lädt …", objectName="thumb", checkable=True, enabled=False) for _ in range(2)]
        for b in (self.own, self.auto, *self.shots):
            b.setFixedSize(*self.THUMB)
            thumbs.addWidget(b)
            if b is not self.own:
                self.thumb_group.addButton(b)
        thumbs.addStretch()
        left.addLayout(thumbs)
        left.addWidget(QLabel("Zielgruppe", objectName="section"))
        audience = QHBoxLayout()
        audience.setSpacing(22)
        self.kids = QRadioButton("Speziell für Kinder")
        self.no_kids = QRadioButton("Nicht speziell für Kinder", checked=True)
        self.kids_group = QButtonGroup(self)
        for b in (self.no_kids, self.kids):
            self.kids_group.addButton(b)
            audience.addWidget(b)
        audience.addStretch()
        left.addLayout(audience)
        more = QHBoxLayout()
        more.setSpacing(12)
        more.addWidget(self.tags, 1)
        kind = QVBoxLayout()
        kind.setSpacing(5)
        kind.addWidget(QLabel("Kategorie", objectName="dim"))
        kind.addWidget(self.category)
        more.addLayout(kind)
        left.addLayout(more)
        left.addStretch()

        right = QVBoxLayout()
        right.setSpacing(12)
        card = QFrame(objectName="card")
        box = QVBoxLayout(card)
        box.setContentsMargins(0, 0, 0, 12)
        box.setSpacing(3)
        self.preview = _Preview(path, 316, 178)
        box.addWidget(self.preview)
        for name, value in (("Dateiname", self.path.name), ("Größe", human_size(self.path.stat().st_size))):
            line = QLabel(value)
            line.setText(line.fontMetrics().elidedText(value, Qt.TextElideMode.ElideMiddle, 285))
            for w in (QLabel(name, objectName="dim"), line):
                w.setContentsMargins(14, 5 if w is not line else 0, 14, 0)
                box.addWidget(w)
        right.addWidget(card)
        right.addWidget(QLabel("Sichtbarkeit", objectName="section"))
        self.privacy = {}
        self.privacy_group = QButtonGroup(self)
        for text, key, note in (("Privat", "private", "Nur du kannst das Video ansehen"),
                                ("Nicht gelistet", "unlisted", "Alle, die den Link haben"),
                                ("Öffentlich", "public", "Alle können das Video ansehen"),
                                ("Planen", "plan", "Zu diesem Zeitpunkt wird es öffentlich")):
            b = QRadioButton(text, checked=key == settings["privacy"])
            b.toggled.connect(self._labels)
            self.privacy[key] = b
            self.privacy_group.addButton(b)
            words = QLabel(note, objectName="dim")
            words.setContentsMargins(30, 0, 0, 0)
            group = QVBoxLayout()
            group.setSpacing(1)
            group.addWidget(b)
            group.addWidget(words)
            right.addLayout(group)
        self.when = QDateTimeEdit(QDateTime.currentDateTime().addDays(1), calendarPopup=True, displayFormat="dd.MM.yyyy  HH:mm")
        right.addWidget(self.when)
        right.addStretch()

        self.error = QLabel(f"Wird auf den Kanal „{channel}“ hochgeladen" if channel else "", objectName="dim", wordWrap=True)
        self.ok = QPushButton(objectName="primary", default=True, clicked=self._ok)
        self.ok.setFixedWidth(150)
        columns = QHBoxLayout()
        columns.setContentsMargins(24, 16, 24, 10)
        columns.setSpacing(26)
        columns.addLayout(left, 1)
        columns.addLayout(right)
        foot = QHBoxLayout()
        foot.setContentsMargins(24, 12, 24, 14)
        foot.setSpacing(9)
        foot.addWidget(self.error, 1)
        foot.addWidget(QPushButton("Abbrechen", clicked=self.reject))
        foot.addWidget(self.ok)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        head = QLabel("Video hochladen", objectName="title")
        head.setContentsMargins(24, 14, 24, 12)
        for part in (head, self._line(), columns, self._line(), foot):
            layout.addLayout(part, 1 if part is columns else 0) if isinstance(part, QHBoxLayout) else layout.addWidget(part)
        self._labels()
        self.title.editor.setFocus()

        duration = media.probe(path)["duration"]
        self.loader = Job("", lambda job: [frame_at(path, duration * at, 1280) for at in (0.3, 0.7)])
        self.loader.succeeded.connect(self._show_shots)
        self.loader.start()

    @staticmethod
    def _line():
        line = QFrame(objectName="line")
        line.setFixedHeight(1)
        return line

    def _labels(self, *_):
        plan = self.privacy["plan"].isChecked()
        self.when.setVisible(plan)
        self.ok.setText("Planen" if plan else "Veröffentlichen" if self.privacy["public"].isChecked() else "Hochladen")

    def _show_shots(self, images):
        folder = Path(tempfile.gettempdir())
        for i, (b, image) in enumerate(zip(self.shots, images)):
            if image.isNull():
                b.hide()
                continue
            path = folder / f"aufnahmetool-thumbnail-{i}-{hashlib.md5(str(self.path).encode()).hexdigest()[:8]}.jpg"
            image.save(str(path), "JPG", 88)
            self._face(b, image)
            b.setEnabled(True)
            b.clicked.connect(lambda _=False, p=str(path): self._pick(p))

    def _face(self, button, image):
        w, h = self.THUMB[0] - 4, self.THUMB[1] - 4
        button.setText("")
        button.setIcon(QIcon(rounded(image, w, h, self.devicePixelRatioF(), 6)))
        button.setIconSize(QSize(w, h))

    def _pick(self, path):
        self.thumbnail = path

    def _own_thumb(self):
        path = ask_path(self, "Vorschaubild (höchstens 2 MB)", "", "Bilder (*.png *.jpg *.jpeg)")
        if path:
            self.own.setCheckable(True)
            self.thumb_group.addButton(self.own)
            self.own.setChecked(True)
            self._face(self.own, QImage(path))
            self._pick(path)
        elif self.own.isCheckable():
            self.own.setChecked(True)

    def _ok(self):
        plan = self.privacy["plan"].isChecked()
        when = self.when.dateTime().toUTC().toString("yyyy-MM-ddTHH:mm:ss") + "Z" if plan else None
        privacy = next(k for k, b in self.privacy.items() if b.isChecked())
        try:
            if plan and self.when.dateTime() <= QDateTime.currentDateTime():
                raise ValueError("Der Zeitpunkt muss in der Zukunft liegen.")
            meta = youtube.metadata(self.title.value(), self.text.value(), self.tags.value(), "private" if plan else privacy,
                                    youtube.CATEGORIES[self.category.currentData()], self.kids.isChecked(), when)
        except ValueError as e:
            self.error.setText(str(e))
            self.error.setStyleSheet("color:#ff7b84")
            return
        self.settings["category"] = self.category.currentData()
        if not plan:
            self.settings["privacy"] = privacy
        self.result_data = meta, self.thumbnail
        self.accept()

    def done(self, code):
        self.preview.player.stop()
        self.loader.wait()
        super().done(code)


# ---------------------------------------------------------------- Hauptfenster

def _combo(items, current):
    box = QComboBox()
    for text, value in items:
        box.addItem(text, value)
    box.setCurrentIndex(max(0, box.findData(current)))
    box.wheelEvent = lambda e: e.ignore()  # sonst verstellt Scrollen versehentlich die Auswahl
    return box


class PictureChoice(QPushButton):
    """Auswahl als kleines Bild: farbig und rot umrahmt ist, was ins Video kommt, der Rest ist grau."""

    def __init__(self, text, kind):
        super().__init__(checkable=True)
        self.name, self.kind = text, kind
        self.show_keys("")
        self.setAccessibleName(text)

    def show_keys(self, text):
        """Shortcut unter dem Namen, leer = keine Zeile dafür."""
        self.keys = text
        self.setFixedHeight(106 if text else 90)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        on = self.isChecked()
        p.setOpacity(1 if self.isEnabled() else 0.35)
        p.setPen(QPen(QColor("#4c9bff" if on else "#363c49" if self.underMouse() else "#242832"), 1.5 if on else 1))
        p.setBrush(QColor("#17273d" if on else "#181b21"))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 11, 11)
        p.save()
        if self.kind in ("fenster", "bildschirm"):
            p.translate(self.width() / 2 - 41, 9)
            self._screen(p)
        else:
            p.translate(self.width() / 2 - 36, 11)
            self._chrome(p)
        p.restore()
        font = QFont(self.font())
        font.setPixelSize(12)
        font.setWeight(QFont.Weight.DemiBold if on else QFont.Weight.Normal)
        p.setFont(font)
        p.setPen(QColor("white" if on else "#aab0bd"))
        p.drawText(QRect(0, 66, self.width(), 18), Qt.AlignmentFlag.AlignCenter, self.name)
        font.setPixelSize(11)
        font.setWeight(QFont.Weight.Normal)
        p.setFont(font)
        p.setPen(QColor("#8fb8ee" if on else "#7d8492"))
        p.drawText(QRect(0, 83, self.width(), 16), Qt.AlignmentFlag.AlignCenter, self.keys)

    @staticmethod
    def _page(p, r, bright):
        """Eine Webseite mit Video."""
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#e9eef7" if bright else "#2a2f39"))
        p.drawRect(r)
        film = QRectF(r.left() + 4, r.top() + 4, r.width() - 8, r.height() - 13)
        p.setBrush(QColor("#3b82e6" if bright else "#363c48"))
        p.drawRect(film)
        c = film.center()
        p.setBrush(QColor("white" if bright else "#4a5160"))
        p.drawPolygon(QPolygonF([c + QPointF(-3.5, -5), c + QPointF(-3.5, 5), c + QPointF(5, 0)]))
        p.setBrush(QColor("#9fb0c8" if bright else "#363c48"))
        p.drawRect(QRectF(r.left() + 4, r.bottom() - 6, r.width() * 0.55, 2.5))

    @staticmethod
    def _recorded(p, r):
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor("#ff3b48"), 1.8))
        p.drawRect(r)

    def _chrome(self, p):
        """Chrome mit Adresszeile oben und Tabs links, 72 x 50."""
        tabs, url = self.kind in ("tabs", "alles"), self.kind in ("url", "alles")
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#20242d"))
        p.drawRect(QRectF(0, 0, 72, 50))
        self._page(p, QRectF(17, 11, 55, 39), True)
        p.setBrush(QColor("#c9d3e2" if url else "#262b35"))
        p.drawRect(QRectF(17, 0, 55, 11))
        p.setBrush(QColor("white" if url else "#363c48"))
        p.drawRoundedRect(QRectF(21, 3, 40, 5), 2.5, 2.5)
        p.setBrush(QColor("#c9d3e2" if tabs else "#262b35"))
        p.drawRect(QRectF(0, 11, 17, 39))
        if tabs and url:
            p.drawRect(QRectF(0, 0, 17, 11))
        for i, color in enumerate(("#3b82e6", "#7f8da3", "#7f8da3", "#7f8da3")):
            p.setBrush(QColor(color if tabs else "#363c48"))
            p.drawRoundedRect(QRectF(3, 14.5 + i * 8, 11, 4.5), 1.5, 1.5)
        x, y = 0 if tabs else 17, 0 if url else 11
        self._recorded(p, QRectF(x, y, 72 - x, 50 - y))

    def _screen(self, p):
        """Bildschirm mit einem Fenster vorn und einem dahinter, 82 x 52."""
        whole = self.kind == "bildschirm"
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#5b7fb0" if whole else "#20242d"))
        p.drawRect(QRectF(0, 0, 82, 52))
        p.setBrush(QColor("#d5deea" if whole else "#2a2f39"))
        p.drawRect(QRectF(5, 5, 30, 24))
        self._page(p, QRectF(22, 11, 46, 30), True)
        p.setBrush(QColor("#1d2b40" if whole else "#262b35"))
        p.drawRect(QRectF(0, 46, 82, 6))
        p.setBrush(QColor("#9db7da" if whole else "#363c48"))
        for i in range(4):
            p.drawRect(QRectF(31 + i * 5.5, 47.5, 3.5, 3))
        self._recorded(p, QRectF(0, 0, 82, 52) if whole else QRectF(22, 11, 46, 30))


class KeyField(QPushButton):
    """Knopf, der den nächsten Tastendruck als Shortcut übernimmt. Rücktaste oder Rechtsklick entfernt ihn."""

    changed = Signal(object)

    def __init__(self, keys, combo):
        super().__init__(objectName="key")
        self.keys, self.combo, self.waiting = keys, combo, False
        self.setFixedWidth(84)
        self.setToolTip("Anklicken und neue Tasten drücken. Rücktaste (Backspace) entfernt den Shortcut, Esc bricht ab.")
        self._show()
        self.clicked.connect(self._listen)
        keys.recorded.connect(self._got)

    def _show(self):
        """Sieht aus wie eine Taste; ein freier Platz ist ein gestricheltes Plus."""
        self.setText("Drücken …" if self.waiting else label(self.combo) if self.combo else "+")
        self.setProperty("state", "wartet" if self.waiting else "belegt" if self.combo else "frei")
        self.style().unpolish(self)
        self.style().polish(self)

    def _listen(self):
        if not self.keys.recording:
            self.waiting = self.keys.recording = True
            self._show()

    def _got(self, combo):
        if self.waiting:
            self.waiting = False
            self._set(None if combo == (0, BACKSPACE) else combo or self.combo)

    def _set(self, combo):
        self.combo = combo
        self._show()
        self.changed.emit(combo)

    def contextMenuEvent(self, _):
        self._set(None)


_running = set()  # laufende Threads, damit sie nicht mitten in der Arbeit verschwinden


class Previews(QThread):
    """Holt Vorschaubilder von Videos (samt Länge) und Bildern nach und nach und merkt sie sich auf der Festplatte."""

    ready = Signal(str, QImage, float)

    def __init__(self, files, folder):
        super().__init__()
        self.files, self.folder, self.stop = files, folder, False

    def run(self):
        self.folder.mkdir(parents=True, exist_ok=True)
        known = set()
        for path, when in self.files:
            known.add(name := hashlib.md5(f"{path}|{when:.0f}".encode()).hexdigest() + ".png")
            if self.stop:
                return
            image = QImage(str(self.folder / name))
            if image.isNull():
                seconds = 0
                if path.lower().endswith(".mp4"):
                    try:
                        seconds = media.probe(path)["duration"]
                    except (RuntimeError, OSError, ValueError, KeyError):
                        continue  # wird gerade geschrieben oder ist beschädigt
                    image = frame_at(path, min(1.0, seconds / 3))
                else:
                    image = QImage(path)
                    if image.width() > 400 or image.height() > 400:
                        image = image.scaled(400, 400, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
                if image.isNull():
                    continue
                image.setText("sekunden", str(seconds))
                image.save(str(self.folder / name))
            self.ready.emit(path, image, float(image.text("sekunden") or 0))
        for old in self.folder.glob("*.png"):
            if old.name not in known:
                old.unlink(missing_ok=True)


def load_previews(old, files, folder, ready):
    """Startet das Laden der Vorschaubilder und beendet das vorige."""
    if old:
        old.stop = True
    previews = Previews(files, folder)
    previews.ready.connect(ready)
    _running.add(previews)
    previews.finished.connect(lambda: _running.discard(previews))
    previews.start()
    return previews
