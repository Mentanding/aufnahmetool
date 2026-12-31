"""Seite „Fehler melden“: führt zu GitHub und erklärt den Weg dorthin."""
import platform
from urllib.parse import urlencode

from PySide6.QtCore import QPointF, QRectF, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QPen, QPolygonF
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget

from cards import _arrow, _box, _card, _key, _text, _window
from settings import VERSION

ISSUES = "https://github.com/Mentanding/aufnahmetool/issues"
GREEN = "#2da44e"


def report_url(text):
    """Adresse der neuen Meldung auf GitHub, Titel und Text sind schon ausgefüllt."""
    text = text.strip()
    system = f"\n\n---\nAufnahmetool {VERSION}, Windows {platform.version()}"
    while True:
        url = f"{ISSUES}/new?" + urlencode({"title": text.split("\n")[0][:80], "body": (text or "Was ist passiert?\n") + system})
        if len(url) < 7000:  # längere Adressen nimmt GitHub nicht an
            return url
        text = text[:len(text) * 9 // 10] + " …"


def _page(p):
    """Leere Webseite."""
    _box(p, (0, 0, 160, 72), "#262b35", 0)
    _box(p, (22, 6, 116, 70), "#e9eef7", 4)
    _box(p, (22, 6, 116, 9), "#c6cfdd", 4)
    for i in range(3):
        _box(p, (27 + i * 6, 9, 3, 3), "#8a94a6", 1.5)


def _lines(p, x, y, *widths):
    for i, w in enumerate(widths):
        _box(p, (x, y + i * 7, w, 2.6), "#8793a8", 1)


def _mouse(p, x, y):
    p.setPen(QPen(QColor("#12161e"), 1))
    p.setBrush(QColor("white"))
    p.drawPolygon(QPolygonF([QPointF(x + a, y + b) for a, b in ((0, 0), (0, 13), (3.3, 10), (5.6, 15), (8, 14), (5.7, 9.2), (10, 9))]))


def _write(p):
    _box(p, (0, 0, 160, 72), "#262b35", 0)
    _box(p, (26, 10, 108, 34), "#12161e", 4, "#4c9bff")
    _lines(p, 33, 18, 82, 60)
    _box(p, (33, 31, 1.2, 8), "white", 0)
    _box(p, (26, 50, 108, 14), "#2b7bff", 4)
    _text(p, (26, 50, 108, 14), "Auf GitHub melden", 8)
    _mouse(p, 122, 56)


def _login(p):
    _page(p)
    _box(p, (71, 19, 18, 18), "#8793a8", 9)
    _box(p, (76.5, 22, 7, 7), "white", 3.5)
    _box(p, (74, 30, 12, 5), "white", 2.5)
    _box(p, (46, 41, 68, 8), "white", 2, "#a9b4c6")
    _box(p, (46, 53, 68, 11), GREEN, 3)
    _text(p, (46, 53, 68, 11), "Sign in", 8)


def _paste(p):
    _box(p, (0, 0, 160, 72), "#262b35", 0)
    _key(p, 10, 25, "Strg+V", 40)
    _arrow(p, 57, 36, 18)
    _box(p, (84, 8, 66, 56), "#e9eef7", 4)
    _lines(p, 90, 14, 50)
    _window(p, (90, 22, 54, 36), False)


def _send(p):
    _page(p)
    _lines(p, 30, 22, 80, 96, 60)
    _box(p, (92, 48, 40, 14), GREEN, 3)
    _text(p, (92, 48, 40, 14), "Create", 9)
    _mouse(p, 129, 58)


STEPS = [(_write, "1  Hier aufschreiben", "Oben eintippen, was passiert ist. Dann auf den blauen Knopf drücken."),
         (_login, "2  Bei GitHub anmelden", "Noch kein Konto? Klick auf dieses Bild, leg eins an (kostenlos) und drück danach nochmal den blauen Knopf."),
         (_paste, "3  Bild dazu, wenn du magst", "Screenshot machen, auf GitHub in den Text klicken und Strg+V drücken."),
         (_send, "4  Grüner Knopf", "Unten auf „Create“ drücken. Fertig! Antworten kommen per E-Mail.")]


class _Step(QWidget):
    """Ein Schritt der Anleitung als Bild."""

    def __init__(self, draw, title, text):
        super().__init__()
        self.draw, self.title, self.text = draw, title, text
        self.setMinimumWidth(200)
        self.setFixedHeight(190)
        self.setAccessibleName(f"{title}. {text}")
        if draw is _login:
            self.setCursor(Qt.CursorShape.PointingHandCursor)

    def paintEvent(self, _):
        p = _card(self, self.title, self.text, "#2b4c78", "#16202f")
        self.draw(p)

    def mousePressEvent(self, _):
        if self.draw is _login:
            QDesktopServices.openUrl(QUrl("https://github.com/signup"))


class BugPage(QWidget):
    sent = Signal()  # der Browser ist jetzt dran

    def __init__(self):
        super().__init__()
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(10)
        box.addWidget(QLabel("Was ist passiert?", objectName="caption"))
        self.text = QPlainTextEdit(placeholderText="Zum Beispiel: Ich habe Strg+F9 gedrückt, aber die Aufnahme startet nicht.", tabChangesFocus=True)
        self.text.setMinimumHeight(90)
        box.addWidget(self.text, 1)
        box.addWidget(QLabel("Meldungen auf GitHub kann jeder lesen. Schreib nichts Privates hinein und zeig auf Bildern keine Passwörter.",
                             objectName="dim", wordWrap=True))
        row = QHBoxLayout()
        row.setSpacing(10)
        self.send = QPushButton("Auf GitHub melden", objectName="primary", clicked=self._send)
        self.help = QPushButton("Noch nie gemacht? So geht’s", checkable=True)
        for b in (self.send, self.help):
            b.setMinimumHeight(44)
            row.addWidget(b, 1)
        box.addLayout(row)
        self.guide = QWidget(visible=False)
        steps = QHBoxLayout(self.guide)
        steps.setContentsMargins(0, 6, 0, 0)
        steps.setSpacing(9)
        for step in STEPS:
            steps.addWidget(_Step(*step), 1)
        self.help.toggled.connect(self.guide.setVisible)
        box.addWidget(self.guide)
        box.addWidget(QPushButton("Schon gemeldete Fehler ansehen", objectName="flat", clicked=lambda: self._open(ISSUES)), 0, Qt.AlignmentFlag.AlignCenter)

    def focusInEvent(self, _):
        self.text.setFocus()

    def _send(self):
        self._open(report_url(self.text.toPlainText()))

    def _open(self, url):
        QDesktopServices.openUrl(QUrl(url))
        self.sent.emit()
