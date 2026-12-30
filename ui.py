"""Alle Fenster des Tools."""
import ctypes
from ctypes import wintypes
from pathlib import Path

from PySide6.QtCore import (QAbstractAnimation, QDateTime, QEasingCurve, QPoint, QPointF, QRect, QRectF, QSize, Qt, QThread, QTimer, QUrl,
                            QVariantAnimation, Signal)
from PySide6.QtGui import (QColor, QDesktopServices, QFont, QGuiApplication, QIcon, QImage, QPainter, QPainterPath, QPalette, QPen,
                           QPixmap, QPolygonF)
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer, QVideoSink
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDateTimeEdit, QDialog, QFileDialog, QFormLayout, QGridLayout,
                               QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPlainTextEdit, QProgressBar,
                               QPushButton, QScrollArea, QTabWidget, QVBoxLayout, QWidget)

import audio
import media
import youtube
from hotkeys import BACKSPACE, label, labels

STYLE = """
* { font-family: 'Segoe UI'; font-size: 13px; color: #e8eaf0; }
QWidget#root, QDialog, Editor, QMessageBox { background: #16181d; }
QToolTip { background: #242832; border: 1px solid #3a3f4b; padding: 4px; }
QLabel#dim { color: #8d94a3; font-size: 12px; }
QLabel#head { font-weight: 600; }
QPushButton { background: #242832; border: 1px solid #303541; border-radius: 7px; padding: 6px 11px; }
QPushButton:hover { background: #2d3340; }
QPushButton:pressed { background: #1e222b; }
QPushButton:checked { background: #21456f; border-color: #3f7fc4; }
QPushButton:disabled { color: #596070; background: #1c1f26; }
QPushButton#primary { background: #2f7fd6; border-color: #2f7fd6; font-weight: 600; }
QPushButton#primary:hover { background: #3f8fe6; }
QPushButton#record { background: #d3323f; border: none; border-radius: 10px; font-size: 15px; font-weight: 600; padding: 13px; }
QPushButton#record:hover { background: #e24350; }
QPushButton#record[running="true"] { background: #2a2f3a; border: 1px solid #d3323f; }
QPushButton#flat { background: transparent; border: none; padding: 3px 7px; color: #8d94a3; }
QPushButton#flat:hover { color: white; }
QComboBox, QLineEdit, QPlainTextEdit, QDateTimeEdit { background: #1e2129; border: 1px solid #303541; border-radius: 7px; padding: 5px 8px;
    selection-background-color: #2f7fd6; }
QComboBox QAbstractItemView { background: #1e2129; border: 1px solid #303541; selection-background-color: #21456f; outline: none; }
QTabWidget::pane { border: none; }
QTabBar::tab { background: transparent; color: #8d94a3; padding: 7px 13px; border-bottom: 2px solid transparent; }
QTabBar::tab:selected { color: white; border-bottom-color: #2f7fd6; }
QListWidget { background: #1a1d23; border: 1px solid #262a33; border-radius: 8px; outline: none; }
QListWidget::item { padding: 7px 8px; border-radius: 6px; }
QListWidget::item:selected { background: #21456f; }
QProgressBar { background: #242832; border: none; border-radius: 3px; height: 6px; }
QProgressBar::chunk { background: #2f7fd6; border-radius: 3px; }
QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; border: none; }
QScrollBar:vertical { background: transparent; width: 8px; }
QScrollBar::handle:vertical { background: #353b48; border-radius: 4px; min-height: 30px; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; }
QSlider::groove:horizontal { background: #2b303b; height: 4px; border-radius: 2px; }
QSlider::handle:horizontal { background: #5aaaff; width: 14px; margin: -5px 0; border-radius: 7px; }
"""

ICON_FONT = "Segoe Fluent Icons"
MIC, MIC_OFF, SPEAKER, SPEAKER_OFF = "\ue720", "\uf781", "\ue767", "\ue74f"
FPS = [("24", 24), ("30", 30), ("50", 50), ("60", 60), ("90", 90), ("120", 120), ("144", 144), ("165", 165), ("240", 240),
       ("Unbegrenzt", 0)]
CHROME_MODES = [("Nur das Bild", "bild"), ("Bild + Tabs (ohne URL)", "tabs"), ("Bild + URL (ohne Tabs)", "url"),
                ("Ganzes Chrome-Fenster", "alles")]
CORNERS = ["oben links", "oben rechts", "unten links", "unten rechts"]
TOAST_PLACES = ["unten mitte", "unten links", "unten rechts", "oben mitte", "oben links", "oben rechts"]
TOAST_TIMES = [("5 Sekunden", 5), ("10 Sekunden", 10), ("15 Sekunden", 15), ("20 Sekunden", 20), ("30 Sekunden", 30),
               ("1 Minute", 60), ("Bis ich sie schließe", 0)]
PRIVACY = [("Privat", "private"), ("Nicht gelistet", "unlisted"), ("Öffentlich", "public")]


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


def open_path(path):
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))


def show_in_folder(path):
    import subprocess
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


class Toast(QWidget):
    """Meldung mit Vorschaubild und Knöpfen. Gleitet herein, zeigt die Restzeit und wartet, solange die Maus darauf liegt."""

    current = None
    questions = []
    place = "unten mitte"
    seconds = 15  # 0 = bleibt stehen, bis man sie schließt

    def __init__(self, title, text="", image=None, buttons=(), on_click=None, question=False):
        """question: bleibt stehen, bis sie beantwortet ist; neue Meldungen erscheinen dann daneben statt an ihrer Stelle."""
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
        if buttons:
            line = QHBoxLayout()
            line.setSpacing(6)
            for name, slot in buttons:
                b = QPushButton(name)
                b.clicked.connect(lambda _=False, s=slot: (self.dismiss(), s()))
                line.addWidget(b)
            outer.addLayout(line)
        self.setFixedWidth(390)
        self.setStyleSheet(STYLE)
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
        p.setPen(QPen(QColor("#343a47"), 1))
        p.setBrush(QColor("#1a1d23"))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 12, 12)
        if self.seconds and not self.leaving:  # schmaler Balken: so lange bleibt die Meldung noch
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#2f7fd6"))
            width = (self.width() - 28) * float(self.countdown.currentValue())
            p.drawRoundedRect(QRectF((self.width() - width) / 2, self.height() - 6, width, 2.5), 1.2, 1.2)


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


class UploadDialog(QDialog):
    def __init__(self, path, settings, parent=None):
        super().__init__(parent)
        self.path, self.settings, self.thumbnail, self.result_data = Path(path), settings, "", None
        self.setWindowTitle("Auf YouTube hochladen")
        self.setMinimumWidth(480)
        form = QFormLayout()
        form.setSpacing(9)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        self.title = QLineEdit(maxLength=100, placeholderText="Titel des Videos")
        self.text = QPlainTextEdit(placeholderText="Worum geht es in dem Video?")
        self.text.setFixedHeight(110)
        self.tags = QLineEdit(placeholderText="mit Komma trennen, z. B. gta, gameplay")
        self.privacy = _combo(PRIVACY, settings["privacy"])
        self.category = _combo([(k, k) for k in youtube.CATEGORIES], settings["category"])
        self.kids = _combo([("Nein, nicht speziell für Kinder", False), ("Ja, speziell für Kinder", True)], False)
        self.plan = QCheckBox("Später veröffentlichen am")
        self.when = QDateTimeEdit(QDateTime.currentDateTime().addDays(1), calendarPopup=True, displayFormat="dd.MM.yyyy  HH:mm")
        self.when.setEnabled(False)
        self.plan.toggled.connect(self.when.setEnabled)
        self.plan.toggled.connect(lambda on: self.privacy.setEnabled(not on))
        planned = QHBoxLayout()
        planned.addWidget(self.plan)
        planned.addWidget(self.when, 1)
        self.thumb = QPushButton("Bild wählen …  (optional)", clicked=self._thumb)
        for name, w in (("Titel", self.title), ("Beschreibung", self.text), ("Tags", self.tags), ("Sichtbarkeit", self.privacy),
                        ("Veröffentlichen", planned), ("Kategorie", self.category), ("Für Kinder?", self.kids),
                        ("Vorschaubild", self.thumb)):
            form.addRow(name, w)
        self.error = QLabel("", wordWrap=True)
        self.error.setStyleSheet("color:#ff7b84")
        row = QHBoxLayout()
        row.addWidget(QLabel(f"{self.path.name}  ·  {human_size(self.path.stat().st_size)}", objectName="dim", wordWrap=True), 1)
        row.addWidget(QPushButton("Abbrechen", clicked=self.reject))
        row.addWidget(QPushButton("Hochladen", objectName="primary", default=True, clicked=self._ok))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.addLayout(form)
        layout.addWidget(self.error)
        layout.addLayout(row)

    def _thumb(self):
        path = ask_path(self, "Vorschaubild (höchstens 2 MB)", "", "Bilder (*.png *.jpg *.jpeg)")
        if path:
            self.thumbnail = path
            self.thumb.setText(Path(path).name)

    def _ok(self):
        when = self.when.dateTime().toUTC().toString("yyyy-MM-ddTHH:mm:ss") + "Z" if self.plan.isChecked() else None
        if when and self.when.dateTime() <= QDateTime.currentDateTime():
            self.error.setText("Der Zeitpunkt muss in der Zukunft liegen.")
            return
        try:
            meta = youtube.metadata(self.title.text(), self.text.toPlainText(), self.tags.text(), self.privacy.currentData(),
                                    youtube.CATEGORIES[self.category.currentData()], self.kids.currentData(), when)
        except ValueError as e:
            self.error.setText(str(e))
            return
        self.settings.update(privacy=self.privacy.currentData(), category=self.category.currentData())
        self.result_data = meta, self.thumbnail
        self.accept()


# ---------------------------------------------------------------- Short

class _ShortPreview(QWidget):
    """Zeigt das laufende Video schon in der fertigen Short-Aufteilung."""

    def __init__(self, width, height):
        super().__init__()
        self.top = media.short_layout(width, height)
        self.image = None
        self.setFixedSize(270, 480)

    def show_frame(self, frame):
        if frame.isValid():
            self.image = frame.toImage()
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("black"))
        if self.image is None or self.image.isNull():
            return
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        iw, ih = self.image.width(), self.image.height()
        top = self.top / 4
        scale = min(270 / iw, top / ih)
        p.drawImage(QRectF((270 - iw * scale) / 2, (top - ih * scale) / 2, iw * scale, ih * scale), self.image)
        low = 480 - top
        scale = max(270 / iw, low / ih)
        w, h = 270 / scale, low / scale
        p.drawImage(QRectF(0, top, 270, low), self.image, QRectF((iw - w) / 2, (ih - h) / 2, w, h))


class _RangeBar(QWidget):
    """Zeitleiste mit Anfang, Ende und Abspielposition."""

    seek = Signal(float)
    changed = Signal()

    def __init__(self, duration):
        super().__init__()
        self.duration, self.start, self.end, self.pos = duration, 0.0, min(duration, 60.0), 0.0
        self.grab = None
        self.setFixedHeight(40)
        self.setMinimumWidth(330)

    def _x(self, t):
        return 8 + (self.width() - 16) * t / self.duration

    def _t(self, x):
        return max(0.0, min(self.duration, (x - 8) / (self.width() - 16) * self.duration))

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#2b303b"))
        p.drawRoundedRect(QRectF(8, 14, self.width() - 16, 12), 4, 4)
        a, b = self._x(self.start), self._x(self.end)
        p.setBrush(QColor("#2f7fd6"))
        p.drawRect(QRectF(a, 14, b - a, 12))
        p.setBrush(QColor("white"))
        for x in (a, b):
            p.drawRoundedRect(QRectF(x - 4, 8, 8, 24), 3, 3)
        p.setBrush(QColor("#ffcc00"))
        p.drawRect(QRectF(self._x(self.pos) - 1, 4, 2, 32))

    def mousePressEvent(self, e):
        x = e.position().x()
        near = {"start": abs(x - self._x(self.start)), "end": abs(x - self._x(self.end))}
        best = min(near, key=near.get)
        self.grab = best if near[best] < 10 else "pos"
        self.mouseMoveEvent(e)

    def mouseMoveEvent(self, e):
        t = self._t(e.position().x())
        if self.grab == "start":
            self.start = min(t, self.end - 1.0) if self.duration > 1 else 0.0
            self.end = min(self.end, self.start + media.SHORT_MAX)
        elif self.grab == "end":
            self.end = max(t, min(self.start + 1.0, self.duration))
            self.start = max(self.start, self.end - media.SHORT_MAX)
        if self.grab:
            self.pos = t
            self.seek.emit(t)
            self.changed.emit()
            self.update()

    def mouseReleaseEvent(self, _):
        self.grab = None


class ShortDialog(QDialog):
    def __init__(self, path, parent=None):
        super().__init__(parent)
        info = media.probe(path)
        self.setWindowTitle("Short erstellen")
        self.preview = _ShortPreview(info["width"], info["height"])
        self.bar = _RangeBar(max(0.1, info["duration"]))
        self.player = QMediaPlayer(self)
        self.sink, self.sound = QVideoSink(self), QAudioOutput(self)
        self.player.setVideoSink(self.sink)
        self.player.setAudioOutput(self.sound)
        self.sink.videoFrameChanged.connect(self.preview.show_frame)
        self.player.positionChanged.connect(self._moved)
        self.player.setSource(QUrl.fromLocalFile(str(path)))
        self.player.pause()
        self.bar.seek.connect(lambda t: self.player.setPosition(int(t * 1000)))
        self.bar.changed.connect(self._label)
        self.play = QPushButton("▶  Abspielen", clicked=self._toggle)
        self.player.playingChanged.connect(lambda on: self.play.setText("❚❚  Pause" if on else "▶  Abspielen"))
        self.info = QLabel(objectName="dim")
        side = QVBoxLayout()
        side.setSpacing(10)
        side.addWidget(QLabel("Bereich wählen", objectName="head"))
        side.addWidget(QLabel("Weiße Griffe verschieben: Anfang und Ende. Oben siehst du das ganze Bild, darunter die Handy-Ansicht aus der "
                              "Bildmitte.", objectName="dim", wordWrap=True))
        side.addWidget(self.bar)
        side.addWidget(self.info)
        side.addWidget(self.play)
        side.addStretch()
        row = QHBoxLayout()
        row.addWidget(QPushButton("Abbrechen", clicked=self.reject))
        row.addWidget(QPushButton("Short erstellen", objectName="primary", clicked=self.accept))
        side.addLayout(row)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(16)
        layout.addWidget(self.preview)
        layout.addLayout(side)
        self._label()

    def _label(self):
        b = self.bar
        self.info.setText(f"{clock(b.start)} bis {clock(b.end)}  ·  {b.end - b.start:.1f} s  (höchstens 3 Minuten)".replace(".", ","))

    def _toggle(self):
        if self.player.isPlaying():
            self.player.pause()
        else:
            if not self.bar.start <= self.bar.pos < self.bar.end - 0.1:
                self.player.setPosition(int(self.bar.start * 1000))
            self.player.play()

    def _moved(self, ms):
        self.bar.pos = ms / 1000
        self.bar.update()
        if self.player.isPlaying() and self.bar.pos >= self.bar.end:
            self._toggle()

    def done(self, code):
        self.player.stop()
        super().done(code)


# ---------------------------------------------------------------- Hauptfenster

def _combo(items, current):
    box = QComboBox()
    for text, value in items:
        box.addItem(text, value)
    box.setCurrentIndex(max(0, box.findData(current)))
    box.wheelEvent = lambda e: e.ignore()  # sonst verstellt Scrollen versehentlich die Auswahl
    return box


class KeyField(QPushButton):
    """Knopf, der den nächsten Tastendruck als Shortcut übernimmt. Rücktaste oder Rechtsklick entfernt ihn."""

    changed = Signal(object)

    def __init__(self, keys, combo):
        super().__init__(label(combo))
        self.keys, self.combo = keys, combo
        self.setMinimumWidth(98)
        self.setToolTip("Anklicken und neue Tasten drücken. Rücktaste (Backspace) entfernt den Shortcut, Esc bricht ab.")
        self.waiting = False
        self.clicked.connect(self._listen)
        keys.recorded.connect(self._got)

    def _listen(self):
        if not self.keys.recording:
            self.waiting = self.keys.recording = True
            self.setText("Drücken …")

    def _got(self, combo):
        if self.waiting:
            self.waiting = False
            self._set(None if combo == (0, BACKSPACE) else combo or self.combo)

    def _set(self, combo):
        self.combo = combo
        self.setText(label(combo))
        self.changed.emit(combo)

    def contextMenuEvent(self, _):
        self._set(None)


class MainWindow(QWidget):
    record_clicked = Signal()
    snip_clicked = Signal()
    settings_changed = Signal()
    video_action = Signal(str, str)  # Aktion, Pfad
    youtube_clicked = Signal()
    toast_preview = Signal()
    quit_requested = Signal()
    closed = Signal()

    def __init__(self, settings, keys, account):
        super().__init__()
        self.settings, self.keys, self.account = settings, keys, account
        self.setObjectName("root")
        self.setWindowTitle("Aufnahmetool")
        self.setFixedWidth(400)
        self.resize(400, 520)
        tabs = QTabWidget()
        tabs.addTab(self._record_tab(), "Aufnahme")
        tabs.addTab(self._video_tab(), "Videos")
        tabs.addTab(self._settings_tab(), "Einstellungen")
        tabs.currentChanged.connect(lambda i: i == 1 and self.refresh_videos())
        self.jobs = QVBoxLayout()
        self.jobs.setSpacing(6)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 8, 14, 12)
        layout.addWidget(tabs, 1)
        layout.addLayout(self.jobs)

    def _set(self, key, value):
        self.settings[key] = value
        self.settings_changed.emit()

    def _set_key(self, key, slot, combo):
        combos = list(self.settings[key])
        combos[slot] = list(combo) if combo else None
        self._set(key, combos)

    # --- Seite Aufnahme

    def _record_tab(self):
        page = QWidget()
        box = QVBoxLayout(page)
        box.setContentsMargins(0, 12, 0, 0)
        box.setSpacing(11)
        self.record = QPushButton(objectName="record", clicked=lambda: self.record_clicked.emit())
        box.addWidget(self.record)
        self.active = QLabel(objectName="dim")
        box.addWidget(self.active)

        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(9)
        grid.setColumnStretch(1, 1)
        source = _combo([("Aktives Fenster", "fenster"), ("Ganzer Bildschirm", "bildschirm")], self.settings["source"])
        chrome = _combo(CHROME_MODES, self.settings["chrome"])
        fps = _combo(FPS, self.settings["fps"])
        self.mics = _combo([("Automatisch", "auto"), ("Kein Mikro", "aus")], "auto")
        self.mics.setMaximumWidth(280)
        for row, (text, w, key) in enumerate((("Aufnehmen", source, "source"), ("In Chrome", chrome, "chrome"),
                                              ("Bilder/s", fps, "fps"), ("Mikro", self.mics, "mic"))):
            grid.addWidget(QLabel(text), row, 0)
            grid.addWidget(w, row, 1)
            w.activated.connect(lambda _, w=w, k=key: self._set(k, w.currentData()))
        self.mics.activated.connect(self._mic_hint)
        self._devices = None
        self.mic_timer = QTimer(self, interval=1000, timeout=self.refresh_mics)  # läuft nur bei offenem Fenster
        box.addLayout(grid)
        self.mic_note = QLabel(objectName="dim", wordWrap=True)
        box.addWidget(self.mic_note)

        row = QHBoxLayout()
        self.sound = QPushButton(checkable=True, clicked=lambda on: self._set("sound", on))
        self.mic = QPushButton(checkable=True, clicked=lambda on: self._set("mic_on", on))
        row.addWidget(self.sound)
        row.addWidget(self.mic)
        box.addLayout(row)
        self.snip = QPushButton("Screenshot machen", clicked=lambda: self.snip_clicked.emit())
        box.addWidget(self.snip)
        box.addStretch()
        return page

    def showEvent(self, e):
        super().showEvent(e)
        self.refresh_mics()
        self.mic_timer.start()

    def hideEvent(self, e):
        super().hideEvent(e)
        self.mic_timer.stop()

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
        text = "Wird gespeichert …" if busy else f"■   Stoppen   {clock(seconds)}" if running else "●   Aufnahme starten"
        self.record.setText(text)
        self.record.setEnabled(not busy)
        self.record.setToolTip(labels(s["key_record"]))
        if self.record.property("running") != running:
            self.record.setProperty("running", running)
            self.record.style().unpolish(self.record)
            self.record.style().polish(self.record)
        name = "ganzer Bildschirm" if s["source"] == "bildschirm" or not active else f"{active.app} – {active.title}"
        line = f"{'Nimmt auf' if running else 'Erkannt'}: {name}"
        self.active.setText(self.active.fontMetrics().elidedText(line, Qt.TextElideMode.ElideRight, 368))
        for button, on, word, key in ((self.sound, s["sound"], "Ton", "key_sound"), (self.mic, s["mic_on"], "Mikro", "key_mic")):
            button.setChecked(on)
            button.setText(f"{word} {'an' if on else 'stumm'}  ·  {labels(s[key])}")

    # --- Seite Videos

    def _video_tab(self):
        page = QWidget()
        box = QVBoxLayout(page)
        box.setContentsMargins(0, 12, 0, 0)
        self.list = QListWidget()
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.itemDoubleClicked.connect(lambda _: self._act("play"))
        box.addWidget(self.list, 1)
        grid = QGridLayout()
        grid.setSpacing(6)
        actions = (("Abspielen", "play"), ("Im Ordner zeigen", "folder"), ("Auf YouTube hochladen", "youtube"),
                   ("Short erstellen", "short"), ("Verkleinern ohne sichtbaren Verlust", "compress"))
        for i, (text, action) in enumerate(actions):
            b = QPushButton(text)
            b.clicked.connect(lambda _=False, a=action: self._act(a))
            grid.addWidget(b, i // 2, i % 2, 1, 2 if action == "compress" else 1)
        box.addLayout(grid)
        return page

    def _act(self, action):
        item = self.list.currentItem()
        if item:
            self.video_action.emit(action, item.data(Qt.ItemDataRole.UserRole))

    def refresh_videos(self):
        files = []
        for f in Path(self.settings["video_dir"]).rglob("*.mp4"):
            if not f.name.startswith("."):
                st = f.stat()
                files.append((st.st_mtime, st.st_size, f))
        self.list.clear()
        for _, size, f in sorted(files, reverse=True)[:60]:
            item = QListWidgetItem(self.list.fontMetrics().elidedText(f.stem, Qt.TextElideMode.ElideMiddle, 268) + f"   {human_size(size)}")
            item.setData(Qt.ItemDataRole.UserRole, str(f))
            item.setToolTip(str(f))
            self.list.addItem(item)
        self.list.setCurrentRow(0)

    # --- Seite Einstellungen

    def _settings_tab(self):
        inner = QWidget()
        grid = QGridLayout(inner)
        grid.setContentsMargins(0, 12, 6, 0)
        grid.setVerticalSpacing(9)
        grid.setColumnStretch(0, 1)
        row = 0

        def add(text, widget=None, head=False):
            nonlocal row
            grid.addWidget(QLabel(text, objectName="head" if head else ""), row, 0, 1, 1 if widget else 2)
            if widget:
                grid.addWidget(widget, row, 1)
            row += 1

        add("Shortcuts", head=True)
        for text, key in (("Aufnahme an/aus", "key_record"), ("Ton stumm", "key_sound"), ("Mikro stumm", "key_mic"),
                          ("Screenshot", "key_snip")):
            pair = QWidget()
            line = QHBoxLayout(pair)
            line.setContentsMargins(0, 0, 0, 0)
            line.setSpacing(6)
            for slot in (0, 1):
                field = KeyField(self.keys, self.settings[key][slot])
                field.changed.connect(lambda combo, k=key, i=slot: self._set_key(k, i, combo))
                line.addWidget(field)
            add(text, pair)
        replace = QCheckBox("Windows-Snipping-Tool ersetzen\n(Win+Shift+S und Druck-Taste)", checked=self.settings["replace_snipping"])
        replace.toggled.connect(lambda on: self._set("replace_snipping", on))
        grid.addWidget(replace, row, 0, 1, 2)
        row += 1
        add("Anzeige", head=True)
        corner = _combo([(c.capitalize(), c) for c in CORNERS], self.settings["corner"])
        corner.activated.connect(lambda _: self._set("corner", corner.currentData()))
        add("Aufnahme-Anzeige", corner)
        beep = QCheckBox("Kurzer Ton bei Start und Ende (nicht im Video)", checked=self.settings["beep"])
        beep.toggled.connect(lambda on: self._set("beep", on))
        grid.addWidget(beep, row, 0, 1, 2)
        row += 1
        place = _combo([(c.title(), c) for c in TOAST_PLACES], self.settings["toast_place"])
        place.activated.connect(lambda _: (self._set("toast_place", place.currentData()), self.toast_preview.emit()))
        add("Meldungen", place)
        seconds = _combo(TOAST_TIMES, self.settings["toast_seconds"])
        seconds.activated.connect(lambda _: (self._set("toast_seconds", seconds.currentData()), self.toast_preview.emit()))
        add("Meldungen bleiben", seconds)
        hint = QCheckBox("Zeigen, wo das Symbol neben der Uhr sitzt", checked=self.settings["tray_hint"])
        hint.toggled.connect(lambda on: self._set("tray_hint", on))
        grid.addWidget(hint, row, 0, 1, 2)
        row += 1
        self.hint = hint
        add("Speicherorte", head=True)
        for text, key in (("Videos", "video_dir"), ("Screenshots", "picture_dir")):
            b = QPushButton("Ändern …", toolTip=self.settings[key])
            b.clicked.connect(lambda _=False, b=b, k=key: self._folder(b, k))
            add(text, b)
        add("YouTube", head=True)
        self.yt_state = QLabel(objectName="dim")
        self.yt_button = QPushButton(clicked=lambda: self.youtube_clicked.emit())
        grid.addWidget(self.yt_state, row, 0)
        grid.addWidget(self.yt_button, row, 1)
        row += 1
        self.refresh_youtube()
        grid.addWidget(QPushButton("Programm beenden", objectName="flat", clicked=lambda: self.quit_requested.emit()), row, 0, 1, 2)
        grid.setRowStretch(row + 1, 1)
        scroll = QScrollArea(widgetResizable=True, widget=inner)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        return scroll

    def _folder(self, button, key):
        path = ask_path(self, "Ordner wählen", self.settings[key])
        if path:
            self._set(key, str(Path(path)))
            button.setToolTip(path)

    def refresh_youtube(self):
        on = self.account.logged_in
        self.yt_state.setText(f"Angemeldet als {self.account.channel}" if on else "Nicht angemeldet")
        self.yt_button.setText("Abmelden" if on else "Anmelden …")

    # --- laufende Arbeiten

    def add_job(self, job):
        row = QWidget()
        box = QGridLayout(row)
        box.setContentsMargins(0, 0, 0, 0)
        box.setVerticalSpacing(3)
        text = QLabel(job.title, objectName="dim")
        bar = QProgressBar(maximum=1000, textVisible=False)
        bar.setFixedHeight(6)
        stop = QPushButton("✕", objectName="flat", toolTip="Abbrechen", clicked=lambda: setattr(job, "cancelled", True))
        box.addWidget(text, 0, 0)
        box.addWidget(bar, 1, 0)
        box.addWidget(stop, 0, 1, 2, 1)
        job.progressed.connect(lambda share, t: (bar.setValue(int(share * 1000)), text.setText(f"{job.title}: {t}  {share:.0%}")))
        job.finished.connect(row.deleteLater)
        self.jobs.addWidget(row)

    def closeEvent(self, e):  # läuft im Infobereich weiter, sonst gäbe es keine Shortcuts mehr
        e.ignore()
        self.hide()
        self.closed.emit()
