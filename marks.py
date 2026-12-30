"""Zeichnungen und Bedienteile, die Bild- und Videobearbeitung gemeinsam nutzen."""
import math
from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QSlider, QWidget

COLORS = ["#ff3b30", "#ffcc00", "#34c759", "#0a84ff", "#ffffff", "#000000"]
ROUND = Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin


@dataclass(eq=False)
class Mark:
    """Eine Zeichnung. Punkte in Bildpixeln mit der Zeit seit dem Anfang, damit Striche im Video genauso entstehen."""
    kind: str
    color: str
    width: float
    start: float
    end: float
    points: list
    text: str = ""
    strength: int = 0  # Unkenntlich: 0 bis 100 %

    def rect(self):
        (x1, y1, _), (x2, y2, _) = self.points[0], self.points[-1]
        return QRectF(QPointF(x1, y1), QPointF(x2, y2)).normalized()


def shape(mark, t):
    """Umriss der Zeichnung zum Zeitpunkt t."""
    path = QPainterPath()
    pts = [QPointF(x, y) for x, y, dt in mark.points if dt <= t - mark.start + 1e-6] or [QPointF(*mark.points[0][:2])]
    if mark.kind == "text":
        font = QFont("Segoe UI", weight=QFont.Weight.Bold)
        font.setPixelSize(max(8, round(mark.width * 7)))
        path.addText(pts[0], font, mark.text)
    elif mark.kind == "kasten":
        path.addRoundedRect(QRectF(pts[0], pts[-1]).normalized(), mark.width, mark.width)
    elif mark.kind == "pfeil":
        a, b = pts[0], pts[-1]
        path.moveTo(a)
        path.lineTo(b)
        angle, head = math.atan2(b.y() - a.y(), b.x() - a.x()), mark.width * 4
        for side in (-0.5, 0.5):
            path.moveTo(b)
            path.lineTo(b.x() - head * math.cos(angle + side), b.y() - head * math.sin(angle + side))
    elif mark.kind == "stift":
        path.addPolygon(QPolygonF(pts))
        if len(pts) == 1:
            path.lineTo(pts[0] + QPointF(0.1, 0))
    else:
        path.addRect(mark.rect())
    return path


def draw(p, mark, t=math.inf):
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    path, color = shape(mark, t), QColor(mark.color)
    if mark.kind == "text":  # Umrandung, damit die Schrift auf jedem Hintergrund lesbar ist
        edge = QColor("white" if color.lightness() < 60 else "black")
        p.strokePath(path, QPen(edge, mark.width * 0.9, *ROUND))
        p.fillPath(path, color)
    else:
        p.strokePath(path, QPen(color, mark.width, *ROUND))


def bounds(mark):
    edge = {"text": mark.width + 2, "blur": 0, "schwarz": 0}.get(mark.kind, mark.width * 0.7 + 2)
    return shape(mark, math.inf).boundingRect().adjusted(-edge, -edge, edge, edge)


def draw_cursor(p, pos, tool, color, width):
    """Zeigt am Mauszeiger, wie groß und in welcher Farbe gleich gezeichnet wird. width in Bildschirmpixeln."""
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    if tool == "text":
        p.translate(pos)
        p.setOpacity(0.75)
        draw(p, Mark("text", color, width, 0, math.inf, [(0, width * 5, 0)], "Text"))
    else:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(color))
        p.drawEllipse(pos, width / 2, width / 2)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for radius, c in ((width / 2 + 0.5, "white"), (width / 2 + 1.5, "black")):  # auf hellem und dunklem Grund sichtbar
            p.setPen(QPen(QColor(c), 1))
            p.drawEllipse(pos, radius, radius)
    p.restore()


# ---------------------------------------------------------------- Rechtecke anfassen

def edges_at(r, pos, near):
    """Welche Kanten von r an pos liegen: (links/rechts, oben/unten), je -1, 0 oder 1. None: daneben."""
    if not r.adjusted(-near, -near, near, near).contains(pos):
        return None
    side = lambda v, a, b: -1 if abs(v - a) < near else 1 if abs(v - b) < near else 0
    return side(pos.x(), r.left(), r.right()), side(pos.y(), r.top(), r.bottom())


def drag_rect(pos, start, old, edges, size, ratio=0, smallest=1):
    """Neues Rechteck (x, y, b, h) beim Ziehen von start nach pos. edges None: neu aufziehen, (0, 0): verschieben."""
    w, h = size
    d = pos - start
    if edges == (0, 0):
        x, y, cw, ch = old
        return min(max(0, x + d.x()), w - cw), min(max(0, y + d.y()), h - ch), cw, ch
    r = QRectF(*old) if edges else QRectF(start, start)
    sx, sy = edges or (1 if d.x() >= 0 else -1, 1 if d.y() >= 0 else -1)
    fx = r.right() if sx < 0 else r.left()  # feste Ecke
    fy = r.bottom() if sy < 0 else r.top()
    cw = max(0.0, (pos.x() - fx) * sx) if sx else r.width()
    ch = max(0.0, (pos.y() - fy) * sy) if sy else r.height()
    room_x, room_y = fx if sx < 0 else w - fx, fy if sy < 0 else h - fy
    if ratio:
        cw = max(cw, ch * ratio) if sx and sy else cw if sx else ch * ratio
        cw = min(max(cw, smallest, smallest * ratio), room_x, room_y * ratio)
        ch = cw / ratio
    else:
        cw, ch = min(max(cw, smallest), room_x), min(max(ch, smallest), room_y)
    if cw < smallest - 1 or ch < smallest - 1:  # kein Platz
        return old
    return fx - cw if sx < 0 else fx, fy - ch if sy < 0 else fy, cw, ch


def edge_cursor(edges):
    name = {(-1, -1): "SizeFDiag", (1, 1): "SizeFDiag", (-1, 1): "SizeBDiag", (1, -1): "SizeBDiag", (0, 0): "SizeAll"}.get(edges)
    return getattr(Qt.CursorShape, (name or ("SizeHor" if edges[0] else "SizeVer")) + "Cursor")


def draw_crop(p, r, whole, scale, handles):
    """Dunkelt alles außerhalb von r ab. handles: Ecken und Kanten zum Anfassen."""
    outside = QPainterPath()
    outside.addRect(whole)
    outside.addRect(r)
    p.fillPath(outside, QColor(0, 0, 0, 165))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor("white"), 1.5 / scale))
    p.drawRect(r)
    if not handles:
        return
    p.setPen(QPen(QColor(255, 255, 255, 70), 1 / scale))
    for i in (1, 2):  # Drittel als Hilfe
        p.drawLine(QPointF(r.left() + r.width() * i / 3, r.top()), QPointF(r.left() + r.width() * i / 3, r.bottom()))
        p.drawLine(QPointF(r.left(), r.top() + r.height() * i / 3), QPointF(r.right(), r.top() + r.height() * i / 3))
    p.setPen(QPen(QColor("white"), 4.5 / scale))
    k, c = min(18 / scale, r.width() / 3, r.height() / 3), r.center()
    for x, sx in ((r.left(), 1), (r.right(), -1)):
        p.drawLine(QPointF(x, c.y() - k / 2), QPointF(x, c.y() + k / 2))
        for y, sy in ((r.top(), 1), (r.bottom(), -1)):
            p.drawPolyline(QPolygonF([QPointF(x + sx * k, y), QPointF(x, y), QPointF(x, y + sy * k)]))
    for y in (r.top(), r.bottom()):
        p.drawLine(QPointF(c.x() - k / 2, y), QPointF(c.x() + k / 2, y))


# ---------------------------------------------------------------- Bedienteile

def key_button(text, key="", icon="", name="", tip="", checkable=False, clicked=None):
    """Knopf, der seine Taste vor dem Text zeigt."""
    b = QPushButton(objectName=name, checkable=checkable, toolTip=tip)
    b.setAccessibleName(text)
    box = QHBoxLayout(b)
    box.setContentsMargins(9, 0, 11, 0)
    box.setSpacing(6)
    box.addStretch()
    for value, kind in ((key, "cap"), (icon, "icon"), (text, name and f"{name}text")):
        if value:
            part = QLabel(value, objectName=kind, alignment=Qt.AlignmentFlag.AlignCenter)
            part.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            box.addWidget(part, 0, Qt.AlignmentFlag.AlignVCenter)
    box.addStretch()
    b.ensurePolished()
    b.setMinimumWidth(box.sizeHint().width())
    b.setMinimumHeight(33)
    if clicked:
        b.clicked.connect(lambda _=False: clicked())
    return b


class Stepper(QWidget):
    """Schieberegler mit − und + und Anzeige des Werts."""

    changed = Signal(int)

    def __init__(self, name, low, high, value, unit, step=1):
        super().__init__()
        self.unit = unit
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        box = QHBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(5)
        box.addWidget(QLabel(name, objectName="dim"))
        self.bar = QSlider(Qt.Orientation.Horizontal, minimum=low, maximum=high, value=value)
        self.bar.setFixedWidth(100)
        self.text = QLabel()
        self.text.setMinimumWidth(38)
        less, more = (QPushButton(sign, objectName="step", autoRepeat=True) for sign in "−+")
        less.clicked.connect(lambda: self.bar.setValue(self.bar.value() - step))
        more.clicked.connect(lambda: self.bar.setValue(self.bar.value() + step))
        for w in (less, self.bar, more, self.text):
            w.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            box.addWidget(w)
        for b in (less, more):
            b.setFixedSize(26, 26)
        self.bar.valueChanged.connect(self._moved)
        self.text.setText(f"{value} {unit}")
        self.step = lambda sign: self.bar.setValue(self.bar.value() + sign * step)

    def _moved(self, value):
        self.text.setText(f"{value} {self.unit}")
        self.changed.emit(value)

    def show_value(self, value):
        """Zeigt den Wert des gewählten Objekts, ohne ihn zu ändern."""
        self.bar.blockSignals(True)
        self.bar.setValue(round(value))
        self.bar.blockSignals(False)
        self.text.setText(f"{self.bar.value()} {self.unit}")


class Colors(QWidget):
    picked = Signal(str)

    def __init__(self):
        super().__init__()
        box = QHBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(6)
        group = QButtonGroup(self)
        for c in COLORS:
            b = QPushButton(checkable=True, checked=c == COLORS[0], focusPolicy=Qt.FocusPolicy.NoFocus)
            b.setFixedSize(22, 22)
            b.setStyleSheet(f"QPushButton{{background:{c};border:2px solid #3a3f4b;border-radius:11px;padding:0}}"
                            f"QPushButton:checked{{border-color:#4c9bff}}")
            b.clicked.connect(lambda _=False, c=c: self.picked.emit(c))
            group.addButton(b)
            box.addWidget(b)
