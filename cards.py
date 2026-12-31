"""Einstellungen als Bilder: Jede Kachel zeigt, was sie bewirkt, und spielt es vor, wenn die Maus darauf liegt."""
from PySide6.QtCore import QPointF, QRect, QRectF, Qt, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QFont, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QAbstractButton, QButtonGroup, QWidget

W, H = 160, 72  # Zeichenfläche der Bilder
DOT = QPointF(147, 67.5)  # unser Symbol neben der Uhr
BLUE, RED, NONE = QColor("#4c9bff"), QColor("#ff3b48"), Qt.PenStyle.NoPen
CENTER = Qt.AlignmentFlag.AlignCenter


def _box(p, r, color, radius=2.0, line=None, width=1.0):
    p.setPen(QPen(QColor(line), width) if line else NONE)
    p.setBrush(QColor(color) if color else Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(QRectF(*r) if isinstance(r, tuple) else r, radius, radius)


def _text(p, r, text, size, color="white", bold=True):
    font = QFont("Segoe UI")
    font.setPixelSize(size)
    font.setBold(bold)
    p.setFont(font)
    p.setPen(QColor(color))
    p.drawText(QRectF(*r), CENTER, text)


def _dot(p, center=DOT, radius=3.0):
    """Das Symbol des Aufnahmetools."""
    p.setPen(NONE)
    p.setBrush(BLUE)
    p.drawEllipse(center, radius, radius)


def _desk(p):
    """Bildschirm mit Taskleiste, rechts unten unser Symbol und die Uhr."""
    sky = QLinearGradient(0, 0, W, H)
    sky.setColorAt(0, QColor("#24344f"))
    sky.setColorAt(1, QColor("#416799"))
    p.setPen(NONE)
    p.setBrush(sky)
    p.drawRect(0, 0, W, H)
    _box(p, (0, 63, W, 9), "#12161e", 0)
    for i in range(4):
        _box(p, (64 + i * 8, 65, 5, 5), "#5d6b82", 1)
    _box(p, (152, 65.5, 5, 1.5), "#aab4c4", 0)
    _box(p, (152, 68.5, 5, 1.5), "#aab4c4", 0)
    _dot(p, radius=2)


def _window(p, r, bright=True):
    """Ein Fenster mit einem Video darin."""
    r = QRectF(*r) if isinstance(r, tuple) else r
    _box(p, r, "#e9eef7" if bright else "#7d8aa0", 2)
    film = r.adjusted(r.width() * 0.07, r.height() * 0.2, -r.width() * 0.07, -r.height() * 0.1)
    _box(p, film, "#3b82e6" if bright else "#5f7189", 1)
    c, s = film.center(), film.height() * 0.2
    p.setBrush(QColor("white"))
    p.drawPolygon(QPolygonF([c + QPointF(-s * 0.7, -s), c + QPointF(-s * 0.7, s), c + QPointF(s, 0)]))


def _key(p, x, y, text, width=34):
    _box(p, (x, y + 2, width, 20), "#0c0e12", 4)
    _box(p, (x, y, width, 20), "#343b49", 4, "#59627a")
    _text(p, (x + 1, y, width - 2, 20), text, 11 if len(text) < 5 else 7)


def _arrow(p, x, y, length):
    p.setPen(QPen(QColor("#c3ccdb"), 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawLine(QPointF(x, y), QPointF(x + length, y))
    p.drawLine(QPointF(x + length - 4, y - 3.5), QPointF(x + length, y))
    p.drawLine(QPointF(x + length - 4, y + 3.5), QPointF(x + length, y))


def _waves(p, x, y, t, color):
    """Schallwellen, die sich mit t ausbreiten. Ohne Ton ein durchgestrichener Lautsprecher daneben."""
    p.setBrush(Qt.BrushStyle.NoBrush)
    for i in range(3):
        strength = max(0.0, min(1.0, t * 3 - i))
        if strength:
            c = QColor(color)
            c.setAlphaF(strength * (1 - i * 0.22))
            p.setPen(QPen(c, 2.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            r = 9 + i * 8
            p.drawArc(QRectF(x - r, y - r, 2 * r, 2 * r), -48 * 16, 96 * 16)
    if t < 1:
        c = QColor("#c3ccdb")
        c.setAlphaF(max(0.0, 1 - t * 3))
        p.setPen(QPen(c, 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(x + 10, y - 6), QPointF(x + 22, y + 6))
        p.drawLine(QPointF(x + 22, y - 6), QPointF(x + 10, y + 6))


# Jede Zeichnung bekommt t von 0 (Einstellung aus) bis 1 (an) und die Tasten des Nutzers.

def _two_keys(p, t, keys):
    _box(p, (0, 0, W, H), "#20252f", 0)
    y = 25 - 17 * t
    _key(p, 22, y, keys[0])
    _arrow(p, 64, y + 10, 18)
    _window(p, (94, y - 1, 40, 23))
    _box(p, (94, y - 1, 40, 23), None, 1, RED, 1.8)
    p.setOpacity(p.opacity() * t)
    _key(p, 22, 41, keys[1])
    _arrow(p, 64, 51, 18)
    p.save()
    p.translate(94, 40)
    p.scale(0.25, 23 / H)
    _desk(p)
    p.restore()
    _window(p, (103, 44, 20, 12))
    _box(p, (94, 40, 40, 23), None, 1, RED, 1.8)


def _replace(p, t, _):
    _box(p, (0, 0, W, H), "#20252f", 0)
    _key(p, 12, 14, "Druck", 40)
    _text(p, (6, 42, 52, 14), "Win+Shift+S", 8, "#aab4c4", False)
    _arrow(p, 62, 32, 16)
    _box(p, (90, 10, 56, 44), "#416799", 2)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor("white"), 1.5, Qt.PenStyle.DashLine))
    p.drawRect(QRectF(97, 17, 34, 24))
    old, x, y = p.opacity(), 137, 51
    p.setOpacity(old * (1 - t))  # Windows
    _box(p, (x - 11, y - 11, 22, 22), "#12161e", 5)
    for i in range(4):
        _box(p, (x - 6.5 + i % 2 * 7, y - 6.5 + i // 2 * 7, 6, 6), "#35b6f2", 0.5)
    p.setOpacity(old * t)  # wir
    _box(p, (x - 11, y - 11, 22, 22), "#12161e", 5, BLUE, 1.5)
    _dot(p, QPointF(x, y), 5.5)


def _frame(p, t, _):
    _desk(p)
    _window(p, (36, 8, 88, 47))
    p.setOpacity(p.opacity() * t)
    _box(p, (36, 8, 88, 47), None, 1, RED, 2.4)
    _box(p, (40, 11, 24, 9), "#12161e", 2)
    _box(p, (42.5, 13.5, 4, 4), RED, 2)
    _text(p, (47, 11, 16, 9), "REC", 7)


def _smaller(p, t, _):
    _box(p, (0, 0, W, H), "#20252f", 0)
    p.setPen(QPen(QColor("#59627a"), 1.2, Qt.PenStyle.DashLine))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(QRectF(14, 8, 76, 56), 4, 4)
    w, h = 76 - 38 * t, 56 - 28 * t
    _window(p, (14, 64 - h, w, h))
    p.setPen(NONE)
    _text(p, (94, 22, 60, 26), f"{81 - 35 * t:.0f} MB", 17, "#6fe08c" if t > 0.95 else "white")


def _record_sound(p, t, _):
    _box(p, (0, 0, W, H), "#20252f", 0)
    _box(p, (48, 20, 32, 32), "#3a1a20", 16)
    _box(p, (55, 27, 18, 18), RED, 9)
    _waves(p, 82, 36, t, "#ff8a92")


def _snip_sound(p, t, _):
    _box(p, (0, 0, W, H), "#20252f", 0)
    _box(p, (50, 17, 14, 8), "#c3ccdb", 2)
    _box(p, (38, 22, 40, 29), "#c3ccdb", 5)
    _box(p, (49, 27, 19, 19), "#20252f", 9.5)
    _box(p, (53, 31, 11, 11), BLUE, 5.5)
    _waves(p, 82, 36, t, "#8fc0ff")


def _hidden(p, t, _):
    _desk(p)
    start, end = QRectF(50, 6, 60, 52), QRectF(DOT.x() - 2, DOT.y() - 2, 4, 4)
    mix = lambda a, b: a + (b - a) * t
    r = QRectF(mix(start.x(), end.x()), mix(start.y(), end.y()), mix(start.width(), end.width()), mix(start.height(), end.height()))
    old = p.opacity()
    if t < 1:  # unser Menü verschwindet im Symbol
        p.setOpacity(old * min(1.0, 2 - 2 * t))
        s = r.width() / 60
        _box(p, r, "#101216", 3 * s, "#59627a", 0.8)
        _box(p, (r.x() + 6 * s, r.y() + 7 * s, 48 * s, 10 * s), "#e0364a", 3 * s)
        for i in range(2):
            _box(p, (r.x() + (6 + i * 25) * s, r.y() + 22 * s, 23 * s, 14 * s), "#1b3557" if i == 0 else "#23272f", 2 * s)
        _box(p, (r.x() + 6 * s, r.y() + 41 * s, 48 * s, 5 * s), "#23272f", 2 * s)
    p.setOpacity(old * t)
    _dot(p, radius=3.2)
    _box(p, QRectF(DOT.x() - 7, DOT.y() - 7, 14, 14), None, 7, "white", 1.6)


def _hint(p, t, _):
    _desk(p)
    p.setOpacity(p.opacity() * t)
    lift = 6 * (1 - t)
    bubble = QPainterPath()
    bubble.addRoundedRect(QRectF(72, 22 - lift, 82, 29), 5, 5)
    tail = QPainterPath()
    tail.addPolygon(QPolygonF([QPointF(141, 50 - lift), QPointF(DOT.x(), 61 - lift), QPointF(151, 50 - lift)]))
    p.setPen(QPen(BLUE, 1.4))
    p.setBrush(QColor("#1a1d23"))
    p.drawPath(bubble.united(tail))
    _dot(p, QPointF(83, 36.5 - lift), 5)
    _text(p, (91, 24 - lift, 60, 25), "Ich bin hier!", 9)
    _dot(p, radius=3.2)


def _autostart(p, t, _):
    _desk(p)
    for x, y in ((38, 18), (52, 18), (38, 32), (52, 32)):  # Windows fährt hoch …
        _box(p, (x, y, 12.5, 12.5), "#5cc8ff", 1)
    old = p.opacity()
    p.setOpacity(old * t)
    _arrow(p, 72, 31, 16 * t)  # … und bringt das Aufnahmetool mit
    _dot(p, QPointF(108, 31), 7 + 6 * t)
    _box(p, QRectF(103.5, 26.5, 9, 9), "white", 4.5)
    _dot(p, radius=3.2)
    _box(p, QRectF(DOT.x() - 7, DOT.y() - 7, 14, 14), None, 7, "white", 1.6)
    p.setOpacity(old)


PICTURES = {"two_keys": _two_keys, "replace_snipping": _replace, "frame": _frame, "auto_compress": _smaller, "beep": _record_sound,
            "snip_beep": _snip_sound, "start_hidden": _hidden, "tray_hint": _hint, "autostart": _autostart}


def picture(kind):
    """Das Bild einer Kachel, zum Beispiel für eine Meldung."""
    image = QImage(W * 3, H * 3, QImage.Format.Format_RGB32)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(3, 3)
    PICTURES[kind](p, 1.0, ("", ""))
    p.end()
    return image


def _card(w, title, text, border, back, room=0):
    """Hintergrund und Beschriftung einer Kachel. Gibt den Painter zurück, verschoben und skaliert auf die Bildfläche."""
    p = QPainter(w)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    _box(p, QRectF(w.rect()).adjusted(1, 1, -1, -1), back, 11, border)
    top = 8 + _scale(w) * H + 7
    font = QFont(w.font())
    font.setPixelSize(13)
    font.setWeight(QFont.Weight.DemiBold)
    p.setFont(font)
    p.setPen(QColor("white"))
    p.drawText(QRectF(11, top, w.width() - 22 - room, 20), Qt.AlignmentFlag.AlignVCenter, title)
    font.setPixelSize(11)
    font.setWeight(QFont.Weight.Normal)
    p.setFont(font)
    p.setPen(QColor("#9aa1b0"))
    p.drawText(QRectF(11, top + 21, w.width() - 20, 46), Qt.TextFlag.TextWordWrap, text)
    clip = QPainterPath()
    clip.addRoundedRect(QRectF(8, 8, w.width() - 16, _scale(w) * H), 6, 6)
    p.setClipPath(clip)
    p.translate(8, 8)
    p.scale(_scale(w), _scale(w))
    return p


def _scale(w):
    return (w.width() - 16) / W


class Tile(QAbstractButton):
    """Ein Schalter mit Bild. Liegt die Maus darauf, läuft einmal ab, was er bewirkt."""

    HEIGHT = 166

    def __init__(self, kind, title, text, on):
        super().__init__(checkable=True, checked=on, cursor=Qt.CursorShape.PointingHandCursor)
        self.kind, self.title, self.text_below, self.keys = kind, title, text, ("", "")
        self.setAccessibleName(title)
        self.setAccessibleDescription(text)
        self.setFixedHeight(self.HEIGHT)
        self.share = float(on)
        self.show_effect = QVariantAnimation(self)
        self.show_effect.valueChanged.connect(self._step)
        self.toggled.connect(lambda on: self._run(self.share if not on else 0.0, float(on), 600))

    def _step(self, value):
        self.share = value
        self.update()

    def _run(self, start, end, ms):
        self.show_effect.stop()
        self.show_effect.setDuration(ms)
        self.show_effect.setStartValue(start)
        self.show_effect.setEndValue(end)
        self.show_effect.start()

    def enterEvent(self, _):
        self._run(0.0, 1.0, 900)

    def leaveEvent(self, _):
        self._run(self.share, float(self.isChecked()), 250)

    def paintEvent(self, _):
        on, hover = self.isChecked(), self.underMouse()
        p = _card(self, self.title, self.text_below, "#4c9bff" if hover or self.hasFocus() else "#2b4c78" if on else "#242832",
                  "#16202f" if on else "#15181d", 36)
        p.setOpacity(1.0 if on or hover else 0.5)
        PICTURES[self.kind](p, self.share, self.keys)
        p.resetTransform()
        p.setClipping(False)
        p.setOpacity(1)
        r = QRectF(self.width() - 43, 8 + _scale(self) * H + 8, 32, 18)
        _box(p, r, "#2f7fd6" if on else "#343a46", 9)
        _box(p, (r.x() + (16 if on else 2), r.y() + 2, 14, 14), "white" if on else "#9aa1b0", 7)


class _Spot(QAbstractButton):
    """Ein möglicher Platz auf dem kleinen Bildschirm. Am gewählten ist zu sehen, was dort erscheint."""

    def __init__(self, place, kind, parent):
        super().__init__(parent, checkable=True, cursor=Qt.CursorShape.PointingHandCursor, toolTip=place.capitalize())
        self.place, self.kind = place, kind
        self.setAccessibleName(place)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        r = QRectF(1, 1, w - 2, h - 2)
        if not self.isChecked():
            p.setPen(QPen(QColor("white" if self.underMouse() else "#a9bbd6"), 1.2, Qt.PenStyle.DashLine))
            p.setBrush(QColor(76, 155, 255, 130) if self.underMouse() else QColor(12, 16, 24, 90))
            p.drawRoundedRect(r, 3, 3)
        elif self.kind == "corner":
            _box(p, r, "#12161e", 4, BLUE, 1.6)
            _box(p, (5, h / 2 - 2.5, 5, 5), RED, 2.5)
            _text(p, (10, 0, w - 13, h), "0:12", 9)
        else:
            _box(p, r, "#12161e", 4, BLUE, 1.6)
            _dot(p, QPointF(9, h * 0.34), 2.5)
            _box(p, (15, h * 0.27, w - 23, 2.5), "#dfe5ef", 1)
            for i in range(2):
                _box(p, (6 + i * (w - 10) / 2, h * 0.56, (w - 18) / 2, h * 0.22), "#3a4354", 1.5)


class SpotPicker(QWidget):
    """Kleiner Bildschirm, auf dem man den gewünschten Platz anklickt."""

    chosen = Signal(str)

    def __init__(self, kind, title, text, places, current):
        super().__init__()
        self.kind, self.title, self.text = kind, title, text
        self.setFixedHeight(Tile.HEIGHT)
        group = QButtonGroup(self)
        self.spots = [_Spot(place, kind, self) for place in places]
        for spot in self.spots:
            group.addButton(spot)
            spot.setChecked(spot.place == current)
            spot.clicked.connect(lambda _=False, place=spot.place: self.chosen.emit(place))

    def resizeEvent(self, _):
        area, (w, h), gap = (QRectF(20, 5, 120, 53), (32, 14), 3) if self.kind == "corner" else (QRectF(0, 0, W, 63), (46, 22), 4)
        s = _scale(self)
        for spot in self.spots:
            x = area.left() + gap if "links" in spot.place else area.right() - gap - w if "rechts" in spot.place else area.center().x() - w / 2
            y = area.top() + gap if "oben" in spot.place else area.bottom() - gap - h
            spot.setGeometry(QRect(round(8 + x * s), round(8 + y * s), round(w * s), round(h * s)))

    def paintEvent(self, _):
        p = _card(self, self.title, self.text, "#242832", "#15181d")
        _desk(p)
        if self.kind == "corner":
            _box(p, (20, 5, 120, 53), "#5f7ea8", 1, RED, 2)


MENUS = {"overlay": ("Overlay", "Liegt über allem, bis du es schließt."),
         "fenster": ("Fenster", "Ein normales Fenster, frei verschiebbar."),
         "beides": ("Beides", "Taste: Overlay. Doppelklick aufs Symbol: Fenster.")}


class _Menu(QAbstractButton):
    """Eine Art, das Menü zu zeigen."""

    def __init__(self, kind, parent):
        super().__init__(parent, checkable=True, cursor=Qt.CursorShape.PointingHandCursor)
        self.kind = kind
        self.setAccessibleName("Menü als " + MENUS[kind][0])

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.scale(self.width() / 50, self.height() / 62)
        on = self.isChecked()
        p.setOpacity(1 if on or self.underMouse() else 0.55)
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(1, 1, 48, 44), 4, 4)
        p.setClipPath(clip)
        sky = QLinearGradient(0, 0, 50, 44)
        sky.setColorAt(0, QColor("#24344f" if self.kind == "fenster" else "#1b2d63"))
        sky.setColorAt(1, QColor("#416799" if self.kind == "fenster" else "#6b2530"))
        p.fillRect(QRectF(0, 0, 50, 46), sky)
        if self.kind != "overlay":
            x, y = (8, 8) if self.kind == "fenster" else (4, 5)
            _box(p, (x, y, 33, 27), "#1b1f28", 2, "#8a96ab", 0.8)
            _box(p, (x, y, 33, 6), "#cfd7e4", 2)
            _box(p, (x + 28, y + 2, 2.5, 2.5), RED, 1.2)
            _box(p, (x + 4, y + 11, 25, 11), "#343b49", 1.5)
        if self.kind != "fenster":
            x, y = (8, 9) if self.kind == "overlay" else (14, 17)
            _box(p, (x, y, 33, 25), "#0d1018", 5, BLUE, 0.8)
            _box(p, (x + 7, y + 3.5, 19, 4), "#2b7bff", 2)
            _box(p, (x + 4, y + 11, 25, 10), "#343b49", 2)
        p.setClipping(False)
        if on or self.underMouse():
            _box(p, (1, 1, 48, 44), None, 4, BLUE if on else "#a9bbd6", 1.6)
        _text(p, (0, 47, 50, 14), MENUS[self.kind][0], 9, "white" if on else "#a9b4c6", on)


class MenuPicker(QWidget):
    """Overlay, Fenster oder beides."""

    chosen = Signal(str)

    def __init__(self, current):
        super().__init__()
        self.kind = current
        group = QButtonGroup(self)
        self.kinds = [_Menu(kind, self) for kind in MENUS]
        for b in self.kinds:
            group.addButton(b)
            b.setChecked(b.kind == current)
            b.clicked.connect(lambda _=False, kind=b.kind: self._choose(kind))

    def _choose(self, kind):
        self.kind = kind
        self.update()
        self.chosen.emit(kind)

    def resizeEvent(self, _):
        s = _scale(self)
        for i, b in enumerate(self.kinds):
            b.setGeometry(QRect(round(8 + (2 + i * 53) * s), round(8 + 5 * s), round(50 * s), round(62 * s)))

    def paintEvent(self, _):
        p = _card(self, "Menü", MENUS[self.kind][1], "#242832", "#15181d")
        _box(p, (0, 0, W, H), "#20242e", 0)


class KeyPicture(QWidget):
    """Kleines Bild vor einem Shortcut."""

    def __init__(self, kind):
        super().__init__()
        self.kind = kind
        self.setFixedSize(46, 32)

    def show_kind(self, kind):
        self.kind = kind
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(0, 0, 46, 32), 5, 5)
        p.setClipPath(clip)
        if self.kind in ("fenster", "bildschirm"):
            whole = self.kind == "bildschirm"
            _box(p, (0, 0, 46, 32), "#416799" if whole else "#262b35", 0)
            _box(p, (0, 28, 46, 4), "#12161e", 0)
            _window(p, (10, 5, 26, 18))
            _box(p, (1, 1, 44, 30) if whole else (10, 5, 26, 18), None, 4 if whole else 1, RED, 2)
            return
        _box(p, (0, 0, 46, 32), "#262b35", 0)
        if self.kind == "snip":
            p.setPen(QPen(QColor("white"), 1.5, Qt.PenStyle.DashLine))
            p.setBrush(QColor(76, 155, 255, 90))
            p.drawRect(QRectF(11, 7, 24, 18))
            return
        font = QFont("Segoe Fluent Icons")
        font.setPixelSize(17)
        p.setFont(font)
        p.setPen(QColor("white"))
        if self.kind in ("note", "issue", "menu"):
            p.drawText(QRectF(0, 0, 46, 32), CENTER, {"note": "\ue73a", "issue": "\ueccb", "menu": "\ue80a"}[self.kind])
            return
        p.drawText(QRectF(3, 0, 26, 32), CENTER, {"sound": "\ue767", "mic": "\ue720"}[self.kind])
        p.setPen(QPen(RED, 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))  # die Taste schaltet stumm
        p.drawLine(QPointF(31, 12), QPointF(39, 20))
        p.drawLine(QPointF(39, 12), QPointF(31, 20))
