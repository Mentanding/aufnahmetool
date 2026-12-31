"""Bildbearbeitung für Screenshots. Alles Gezeichnete bleibt ein Objekt, das sich später noch ändern lässt."""
import copy
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QGuiApplication, QIcon, QImage, QKeySequence, QPainter, QPen, QPixmap, QShortcut
from PySide6.QtWidgets import (QButtonGroup, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton,
                               QSizePolicy, QVBoxLayout, QWidget)

from marks import COLORS, Colors, Mark, Stepper, bounds, draw, draw_crop, draw_cursor, drag_rect, edge_cursor, edges_at, key_button
from snip import copy_image

TOOLS = [("wahl", "A", "\ue8b0", "Auswählen", "Objekt anklicken, verschieben und an den Ecken ändern"),
         ("hand", "H", "\ue7c9", "Hand", "Bild verschieben, ohne etwas zu ändern. Mausrad: Zoom"),
         ("stift", "S", "\ue70f", "Stift", "Frei zeichnen"),
         ("pfeil", "P", "\ue8ad", "Pfeil", "Ziehen: Die Spitze ist dort, wo du loslässt"),
         ("kasten", "K", "\ue739", "Kasten", "Rahmen um eine Stelle ziehen"),
         ("text", "T", "\ue8d2", "Text", "Ins Bild klicken und schreiben"),
         ("zuschneiden", "Z", "\ue7a8", "Zuschneiden", "An Ecken und Kanten ziehen oder einen neuen Bereich aufziehen"),
         ("blur", "U", "\ue727", "Unkenntlich", "Bereich verwischen, die Stärke ist einstellbar"),
         ("schwarz", "W", "\ue73b", "Schwärzen", "Bereich schwarz abdecken")]
NAMES = {"stift": "Stift", "pfeil": "Pfeil", "kasten": "Kasten", "text": "Text", "blur": "Unkenntlich", "schwarz": "Geschwärzt"}
BOXES = ("blur", "schwarz", "kasten")
PENS = ("stift", "pfeil", "kasten", "text")


def blurred(image, rect, percent):
    """Bereich unkenntlich machen: so stark verkleinern, dass die Einzelheiten wirklich weg sind, und weich vergrößern."""
    part = image.copy(rect)
    factor = 1 + percent / 100 * max(48, min(rect.width(), rect.height()) / 3)
    smooth = Qt.TransformationMode.SmoothTransformation
    small = part.scaled(max(1, round(rect.width() / factor)), max(1, round(rect.height() / factor)),
                        Qt.AspectRatioMode.IgnoreAspectRatio, smooth)
    return small.scaled(rect.size(), Qt.AspectRatioMode.IgnoreAspectRatio, smooth)


def _checkers():
    """Karomuster hinter dem Bild, damit klar ist, wo der Screenshot aufhört."""
    pm = QPixmap(24, 24)
    pm.fill(QColor("#191c22"))
    p = QPainter(pm)
    for x, y in ((0, 0), (12, 12)):
        p.fillRect(x, y, 12, 12, QColor("#242830"))
    p.end()
    return QBrush(pm)


class Canvas(QWidget):
    changing = Signal()     # gleich ändert sich etwas (für Zurück)
    changed = Signal()
    picked = Signal(object)
    writing = Signal(bool)  # Textfeld offen
    zoomed = Signal()

    def __init__(self, image):
        super().__init__()
        self.base, self.marks, self.crop = image, [], None
        self.tool, self.color, self.thickness, self.strength = "stift", COLORS[0], 6, 60
        self.zoom, self.center = None, QPointF()  # None: eingepasst
        self.selected = self.draft = self.grab = self.mouse = self.cache = None
        self.setMinimumSize(420, 260)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMouseTracking(True)
        self.checkers = _checkers()
        self.field = QLineEdit(self, visible=False, placeholderText="Text schreiben, dann Enter")
        self.field.editingFinished.connect(self.text_done)

    # --- Bild

    def render_image(self):
        """Bild mit allen Objekten in der Reihenfolge, in der sie entstanden sind."""
        if self.cache is None:
            image = self.base.copy()
            for m in self.marks + ([self.draft] if self.draft and self.draft.kind != "text" else []):
                area = m.rect().toAlignedRect() & image.rect()
                part = blurred(image, area, m.strength) if m.kind == "blur" and not area.isEmpty() else None
                p = QPainter(image)
                if part:
                    p.drawImage(area.topLeft(), part)
                elif m.kind == "schwarz":
                    p.fillRect(area, QColor("black"))
                elif m.kind != "blur":
                    draw(p, m)
                p.end()
            self.cache = image
        return self.cache

    def result(self):
        image = self.render_image()
        return image.copy(QRectF(*self.crop).toRect() & image.rect()) if self.crop else image

    def refresh(self):
        self.cache = None
        self.update()

    # --- Ansicht

    def _whole(self):
        return QRectF(self.base.rect())

    def _shown(self):
        """Beim Zuschneiden das ganze Bild, sonst nur der gewählte Bereich."""
        return QRectF(*self.crop) if self.crop and self.tool != "zuschneiden" else self._whole()

    def scale(self):
        if self.zoom:
            return self.zoom
        r = self._shown()
        return min((self.width() - 48) / r.width(), (self.height() - 48) / r.height(), 1 / self.devicePixelRatioF())

    def _origin(self):
        """Wo die linke obere Ecke des ganzen Bildes im Fenster liegt."""
        center = self.center if self.zoom else self._shown().center()
        return QPointF(self.width() / 2, self.height() / 2) - center * self.scale()

    def _to_image(self, pos, clamp=True):
        q = (pos - self._origin()) / self.scale()
        if clamp:
            r = self._shown()
            q = QPointF(min(max(q.x(), r.left()), r.right()), min(max(q.y(), r.top()), r.bottom()))
        return q

    def zoom_at(self, pos, factor):
        point = self._to_image(pos, False)
        self.zoom = min(max(self.scale() * factor, 0.05), 16)
        self._center_on(QPointF(self.width() / 2, self.height() / 2) - pos, point)

    def _center_on(self, offset, point):
        """Legt point so, dass er um offset neben der Fenstermitte liegt. Das Bild bleibt dabei erreichbar."""
        q, r = point + offset / self.zoom, self._shown()
        self.center = QPointF(min(max(q.x(), r.left()), r.right()), min(max(q.y(), r.top()), r.bottom()))
        self.zoomed.emit()
        self.update()

    def fit(self):
        self.zoom = None
        self.zoomed.emit()
        self.update()

    def resizeEvent(self, _):
        self.zoomed.emit()

    def wheelEvent(self, e):
        if e.modifiers() & Qt.KeyboardModifier.ControlModifier or self.tool == "hand":
            self.zoom_at(e.position(), 1.2 ** (e.angleDelta().y() / 120))

    # --- Maus

    def _handle(self, pos):
        """Griff des gewählten Objekts unter der Maus: Kanten eines Rechtecks oder Ende eines Pfeils."""
        m, near = self.selected, 8 / self.scale()
        if not m:
            return None
        if m.kind in BOXES:
            edges = edges_at(m.rect(), pos, near)
            if edges and (edges != (0, 0) or self.tool in ("wahl", m.kind) and m.kind != "kasten"):
                return edges
        elif m.kind == "pfeil":
            for i in (0, -1):
                if (QPointF(*m.points[i][:2]) - pos).manhattanLength() < near * 1.8:
                    return i
        return None

    def mousePressEvent(self, e):
        if self.field.isVisible():
            self.text_done()
            return
        if e.button() == Qt.MouseButton.MiddleButton or e.button() == Qt.MouseButton.LeftButton and self.tool == "hand":
            middle = self._to_image(QPointF(self.width() / 2, self.height() / 2), False)
            self.zoom, self.center = self.scale(), middle
            self.grab = ("hand", e.position(), QPointF(self.center), None)
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            return
        if e.button() != Qt.MouseButton.LeftButton:
            return
        pos, free = self._to_image(e.position()), self._to_image(e.position(), False)
        if self.tool == "zuschneiden":
            self.changing.emit()
            old = self.crop or tuple(self._whole().getRect())
            edges = edges_at(QRectF(*old), free, 12 / self.scale())
            if edges == (0, 0) and not self.crop:  # noch das ganze Bild: neuen Bereich aufziehen
                edges = None
            self.grab = ("zuschneiden", pos, old, edges)
            return
        handle = self._handle(free)
        if handle is None and self.tool == "wahl":
            self.select(next((m for m in reversed(self.marks) if bounds(m).contains(pos)), None))
            handle = "objekt" if self.selected else None
        if handle is not None:
            self.changing.emit()
            self.grab = (handle if handle == "objekt" else "griff", pos, copy.deepcopy(self.selected), handle)
        elif self.tool == "text":
            self.draft = Mark("text", self.color, self.thickness, 0, 0, [(pos.x(), pos.y() + self.thickness * 5, 0)])
            self.field.setText("")
            self.field.setFixedWidth(230)
            self.field.move(int(min(e.position().x(), self.width() - 235)), int(min(e.position().y(), self.height() - 34)))
            self.field.show()
            self.field.setFocus()
            self.writing.emit(True)
        elif self.tool != "wahl":
            self.select(None)
            self.draft = Mark(self.tool, self.color, self.thickness, 0, 0, [(pos.x(), pos.y(), 0)], strength=self.strength)
            self.refresh()

    def mouseMoveEvent(self, e):
        self.mouse = e.position()
        pos = self._to_image(e.position())
        if self.grab:
            kind, start, old, handle = self.grab
            if kind == "hand":
                self.center = old
                self._center_on(QPointF(), old - (e.position() - start) / self.zoom)
            elif kind == "zuschneiden":
                self.crop = drag_rect(pos, start, old, handle, (self.base.width(), self.base.height()), smallest=8)
                self.zoomed.emit()
            else:
                self._change(kind, pos, start, old, handle)
                self.cache = None
        elif self.draft and self.draft.kind != "text":
            self.draft.points = self.draft.points[:None if self.draft.kind == "stift" else 1] + [(pos.x(), pos.y(), 0)]
            self.cache = None
        else:
            self._cursor()
        self.update()

    def _change(self, kind, pos, start, old, handle):
        m, d = self.selected, pos - start
        if kind == "objekt" or handle == (0, 0):
            m.points = [(x + d.x(), y + d.y(), t) for x, y, t in old.points]
        elif isinstance(handle, tuple):
            x, y, w, h = drag_rect(pos, start, old.rect().getRect(), handle, (self.base.width(), self.base.height()), smallest=4)
            m.points = [(x, y, 0), (x + w, y + h, 0)]
        else:
            m.points[handle] = (pos.x(), pos.y(), 0)

    def _cursor(self):
        free = self._to_image(self.mouse, False)
        if self.tool == "zuschneiden":
            edges = edges_at(QRectF(*self.crop) if self.crop else self._whole(), free, 12 / self.scale())
            plain = edges is None or edges == (0, 0) and not self.crop
            self.setCursor(Qt.CursorShape.CrossCursor if plain else edge_cursor(edges))
            return
        handle = self._handle(free)
        if isinstance(handle, tuple):
            self.setCursor(edge_cursor(handle))
        elif handle is not None:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        else:
            self.setCursor({"hand": Qt.CursorShape.OpenHandCursor, "wahl": Qt.CursorShape.ArrowCursor, "blur": Qt.CursorShape.CrossCursor,
                            "schwarz": Qt.CursorShape.CrossCursor}.get(self.tool, Qt.CursorShape.BlankCursor))

    def leaveEvent(self, _):
        self.mouse = None
        self.update()

    def mouseReleaseEvent(self, e):
        if self.grab:
            hand, self.grab = self.grab[0] == "hand", None
            if self.mouse:
                self._cursor()
            if not hand:
                if self.crop and QRectF(*self.crop).toRect() == self.base.rect():
                    self.crop = None
                self.changed.emit()
        elif self.draft and self.draft.kind != "text" and e.button() == Qt.MouseButton.LeftButton:
            mark, self.draft = self.draft, None
            r = mark.rect()
            if mark.kind == "stift" or max(r.width(), r.height()) >= 4 and (mark.kind == "pfeil" or min(r.width(), r.height()) >= 4):
                self._add(mark)
            self.refresh()

    def _add(self, mark):
        self.changing.emit()
        self.marks.append(mark)
        self.select(mark)
        self.changed.emit()

    def text_done(self):
        if self.field.isVisible():
            self.field.hide()
            mark, self.draft = self.draft, None
            mark.text = self.field.text().strip()
            if mark.text:
                self._add(mark)
            self.writing.emit(False)
            self.refresh()

    def select(self, mark):
        self.selected = mark
        self.picked.emit(mark)
        self.update()

    # --- Anzeige

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), self.checkers)
        scale, origin, shown = self.scale(), self._origin(), self._shown()
        target = QRectF(origin + shown.topLeft() * scale, shown.size() * scale)
        for i in range(8):  # weicher Schatten
            p.fillRect(target.adjusted(-i, -i, i, i + 2), QColor(0, 0, 0, 26))
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, scale * self.devicePixelRatioF() < 2)
        p.drawImage(target, self.render_image(), shown)
        p.setPen(QPen(QColor(255, 255, 255, 90), 1))
        p.drawRect(target.adjusted(-0.5, -0.5, 0.5, 0.5))
        p.save()
        p.translate(origin)
        p.scale(scale, scale)
        if self.tool == "zuschneiden":
            draw_crop(p, QRectF(*self.crop) if self.crop else self._whole(), self._whole(), scale, True)
        elif self.selected and self.tool != "hand":
            self._frame(p, self.selected, scale)
        p.restore()
        if self.mouse and self.tool in PENS and not self.grab and not self.field.isVisible() and self.cursor().shape() == Qt.CursorShape.BlankCursor:
            draw_cursor(p, self.mouse, self.tool, self.color, self.thickness * scale)

    @staticmethod
    def _frame(p, m, scale):
        """Rahmen und Griffe des gewählten Objekts."""
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setBrush(Qt.BrushStyle.NoBrush)
        r = m.rect() if m.kind in BOXES else bounds(m)
        if m.kind != "pfeil":
            p.setPen(QPen(QColor("#4c9bff"), 1.5 / scale, Qt.PenStyle.SolidLine if m.kind in BOXES else Qt.PenStyle.DashLine))
            p.drawRect(r)
        if m.kind in BOXES:
            c = r.center()
            spots = [QPointF(x, y) for x in (r.left(), c.x(), r.right()) for y in (r.top(), c.y(), r.bottom()) if (x, y) != (c.x(), c.y())]
        else:
            spots = [QPointF(*m.points[i][:2]) for i in (0, -1)] if m.kind == "pfeil" else []
        p.setPen(QPen(QColor("#1b63b8"), 1.5 / scale))
        p.setBrush(QColor("white"))
        for spot in spots:
            p.drawEllipse(spot, 4.5 / scale, 4.5 / scale)


class Editor(QWidget):
    """Speichert die Bearbeitung neben dem Original als "… bearbeitet.png" und legt sie in die Zwischenablage."""

    finished = Signal(object, bool)  # Pfad, Zwischenablage geprüft

    def __init__(self, path):
        super().__init__()
        self.path = Path(path)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle(f"Bearbeiten – {self.path.name}")
        image = QImage(str(path)).convertToFormat(QImage.Format.Format_RGB32)
        self.canvas = c = Canvas(image)
        self.undo_steps, self.redo_steps, self.saved, self.last_group = [], [], False, None

        top = QHBoxLayout()
        top.setSpacing(5)
        group = QButtonGroup(self)
        self.tools = {}
        for key, letter, icon, text, tip in TOOLS:
            b = key_button(text, letter, icon, tip=tip, checkable=True, clicked=lambda k=key: self.use(k))
            b.setFixedWidth(b.minimumWidth())
            group.addButton(b)
            self.tools[key] = b
            top.addWidget(b)
            QShortcut(QKeySequence(letter), self, lambda k=key: self.use(k))
        top.addStretch()

        self.colors = Colors()
        self.colors.picked.connect(lambda color: self._style("color", color))
        self.width_bar = Stepper("Stärke", 1, 60, c.thickness, "px")
        self.width_bar.changed.connect(lambda v: self._style("width", v))
        self.blur_bar = Stepper("Unkenntlich", 5, 100, c.strength, "%", 5)
        self.blur_bar.changed.connect(lambda v: self._style("strength", v))
        self.hint = QLabel(objectName="dim")
        self.size_text = QLabel(objectName="head")
        self.whole = QPushButton("Ganzes Bild", clicked=self._uncrop)
        second = QHBoxLayout()
        second.setSpacing(12)
        for w in (self.colors, self.width_bar, self.blur_bar, self.size_text, self.whole, self.hint):
            second.addWidget(w)
        second.addStretch()
        self.back = QPushButton("\ue7a7", objectName="icon", clicked=self.undo, toolTip="Zurück (Strg+Z)")
        self.forward = QPushButton("\ue7a6", objectName="icon", clicked=self.redo, toolTip="Vor (Strg+Y)")
        self.done = key_button("Anwenden und Kopieren", "Enter", name="primary", clicked=self.finish,
                               tip="Speichert das Bild neben dem Original und legt es in die Zwischenablage")
        self.done.setFixedWidth(self.done.minimumWidth())
        for w in (self.back, self.forward, self.done):
            second.addWidget(w)

        side = QVBoxLayout()
        side.setSpacing(6)
        side.addWidget(QLabel("Verlauf", objectName="head"))
        side.addWidget(QLabel("Anklicken, um etwas nachträglich zu ändern", objectName="dim", wordWrap=True))
        self.list = QListWidget(focusPolicy=Qt.FocusPolicy.NoFocus)
        self.list.setIconSize(QSize(14, 14))
        self.list.itemClicked.connect(lambda item: self._from_list(item.data(Qt.ItemDataRole.UserRole)))
        side.addWidget(self.list, 1)
        self.remove = key_button("Löschen", "Entf", clicked=self.delete)
        side.addWidget(self.remove)
        zoom = QHBoxLayout()
        zoom.setSpacing(5)
        self.zoom_text = QLabel(alignment=Qt.AlignmentFlag.AlignCenter, toolTip="Strg + Mausrad")
        self.zoom_text.setMinimumWidth(48)
        middle = lambda: QPointF(c.width() / 2, c.height() / 2)
        for w in (QPushButton("−", objectName="step", clicked=lambda: c.zoom_at(middle(), 1 / 1.25)), self.zoom_text,
                  QPushButton("+", objectName="step", clicked=lambda: c.zoom_at(middle(), 1.25))):
            if isinstance(w, QPushButton):
                w.setFixedSize(26, 26)
            zoom.addWidget(w)
        zoom.addWidget(QPushButton("Einpassen", clicked=c.fit, toolTip="Strg+0"), 1)
        side.addLayout(zoom)
        panel = QWidget()
        panel.setLayout(side)
        side.setContentsMargins(0, 0, 0, 0)
        panel.setFixedWidth(212)

        body = QHBoxLayout()
        body.setSpacing(12)
        body.addWidget(c, 1)
        body.addWidget(panel)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(9)
        layout.addLayout(top)
        layout.addLayout(second)
        layout.addLayout(body, 1)

        for keys, slot in (("Ctrl+Z", self.undo), ("Ctrl+Y", self.redo), ("Ctrl+Shift+Z", self.redo), ("Delete", self.delete),
                           ("Ctrl+S", self.finish), ("Ctrl+C", self.finish), ("Esc", self._escape), ("Ctrl+0", c.fit),
                           ("+", lambda: self._bar().step(1)), ("-", lambda: self._bar().step(-1))):
            QShortcut(QKeySequence(keys), self, slot)
        self.enter = [QShortcut(QKeySequence(key), self, self.finish) for key in ("Return", "Enter")]
        c.changing.connect(self._remember)
        c.changed.connect(self._changed)
        c.picked.connect(self._picked)
        c.zoomed.connect(self._numbers)
        c.writing.connect(lambda on: [s.setEnabled(not on) for s in self.enter])  # Enter schließt dann nur das Textfeld
        for b in self.findChildren(QPushButton):
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.use("stift")
        self._changed()
        area = QGuiApplication.primaryScreen().availableGeometry()
        dpr = self.devicePixelRatioF()
        self.resize(min(int(area.width() * 0.88), max(1160, int(image.width() / dpr) + 300)),
                    min(int(area.height() * 0.88), max(560, int(image.height() / dpr) + 160)))

    # --- Werkzeuge

    def use(self, tool):
        c = self.canvas
        if c.field.isVisible() or c.grab or c.draft:
            return
        c.tool = tool
        self.tools[tool].setChecked(True)
        if tool not in ("wahl", "hand") and c.selected and c.selected.kind != tool:
            c.select(None)
        self._options()
        c.setCursor(Qt.CursorShape.OpenHandCursor if tool == "hand" else Qt.CursorShape.ArrowCursor)
        if c.mouse:
            c._cursor()
        c.zoomed.emit()
        c.update()

    def _kind(self):
        """Wofür die Regler gerade gelten: beim Auswählen für das gewählte Objekt, sonst für das Werkzeug."""
        c = self.canvas
        return c.selected.kind if c.tool == "wahl" and c.selected else c.tool

    def _bar(self):
        return self.blur_bar if self._kind() == "blur" else self.width_bar

    def _options(self):
        c, kind = self.canvas, self._kind()
        self.colors.setVisible(kind in PENS)
        self.width_bar.setVisible(kind in PENS)
        self.blur_bar.setVisible(kind == "blur")
        self.size_text.setVisible(kind == "zuschneiden")
        self.whole.setVisible(kind == "zuschneiden")
        self.hint.setText({"wahl": "Objekt anklicken, um es zu verschieben oder zu ändern", "hand": "Ziehen: verschieben  ·  Mausrad: Zoom",
                           "zuschneiden": "An Ecken und Kanten ziehen", "schwarz": "Bereich aufziehen, danach an den Punkten anpassen",
                           "blur": "Für Passwörter lieber „Schwärzen“ nehmen",
                           }.get(kind, ""))
        m = c.selected if c.tool == "wahl" else None
        self.width_bar.show_value(m.width if m and m.kind in PENS else c.thickness)
        blur = c.selected if c.selected and c.selected.kind == "blur" else None
        self.blur_bar.show_value(blur.strength if blur else c.strength)

    def _style(self, what, value):
        """Gilt für neue Objekte und beim Auswählen für das gewählte. Unkenntlich wirkt auch direkt nach dem Aufziehen."""
        c, m = self.canvas, self.canvas.selected
        fits = m and (m.kind == "blur" if what == "strength" else c.tool == "wahl" and m.kind in PENS)
        if fits:
            self._remember(what)
            setattr(m, what, value)
        if not fits or c.tool != "wahl":
            setattr(c, {"width": "thickness"}.get(what, what), value)
        if fits:
            self._changed()
        c.update()

    def _uncrop(self):
        if self.canvas.crop:
            self._remember()
            self.canvas.crop = None
            self._changed()

    def _numbers(self):
        c = self.canvas
        self.zoom_text.setText(f"{c.scale() * c.devicePixelRatioF():.0%}")
        _, _, w, h = c.crop or c._whole().getRect()
        self.size_text.setText(f"{round(w)} × {round(h)} von {c.base.width()} × {c.base.height()} px")

    # --- Verlauf

    def _fill(self):
        c = self.canvas
        self.list.clear()
        rows = [(m, {"text": f"„{m.text}“", "blur": f"Unkenntlich  {m.strength} %"}.get(m.kind, NAMES[m.kind]),
                 m.color if m.kind in PENS else "#000000" if m.kind == "schwarz" else "#8b92a1") for m in c.marks]
        if c.crop:
            rows.append(("zuschneiden", f"Zugeschnitten  {round(c.crop[2])} × {round(c.crop[3])}", "#4c9bff"))
        for i, (what, text, color) in enumerate(rows, 1):
            pm = QPixmap(28, 28)
            pm.fill(Qt.GlobalColor.transparent)
            p = QPainter(pm)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(QPen(QColor("#5a6272"), 2))
            p.setBrush(QColor(color))
            p.drawEllipse(3, 3, 22, 22)
            p.end()
            item = QListWidgetItem(QIcon(pm), f"{i}   {text}")
            item.setData(Qt.ItemDataRole.UserRole, i - 1 if isinstance(what, Mark) else -1)
            self.list.addItem(item)
            if what is c.selected:
                self.list.setCurrentItem(item)
        self.remove.setEnabled(bool(c.selected) or c.tool == "zuschneiden" and bool(c.crop))

    def _from_list(self, index):
        if index < 0:
            self.use("zuschneiden")
        else:
            self.use("wahl")
            self.canvas.select(self.canvas.marks[index])
        self._fill()

    def _picked(self, _):
        self._options()
        self._fill()

    def delete(self):
        c = self.canvas
        if c.selected:
            self._remember()
            c.marks.remove(c.selected)
            c.select(None)
            self._changed()
        elif c.tool == "zuschneiden":
            self._uncrop()

    # --- Zurück und Vor

    def _state(self):
        return copy.deepcopy((self.canvas.marks, self.canvas.crop))

    def _remember(self, group=None):
        """group: Ziehen am Regler zählt als ein einziger Schritt."""
        if group and self.undo_steps and self.last_group == (group, id(self.canvas.selected)):
            return
        self.last_group = group and (group, id(self.canvas.selected))
        self.undo_steps.append(self._state())
        self.redo_steps.clear()

    def _changed(self):
        if self.undo_steps and repr(self.undo_steps[-1]) == repr(self._state()):
            self.undo_steps.pop()  # nur angeklickt, nichts geändert
        self.back.setEnabled(bool(self.undo_steps))
        self.forward.setEnabled(bool(self.redo_steps))
        self._fill()
        self._numbers()
        self.canvas.refresh()

    def _go(self, source, target):
        c = self.canvas
        if source and not c.grab and not c.draft:
            self.last_group = None
            target.append(self._state())
            c.marks, c.crop = source.pop()
            c.select(None)
            self._changed()

    def undo(self):
        self._go(self.undo_steps, self.redo_steps)

    def redo(self):
        self._go(self.redo_steps, self.undo_steps)

    # --- Fertig

    def finish(self):
        self.canvas.text_done()
        out, n = self.path.with_name(f"{self.path.stem} bearbeitet.png"), 2
        while out.exists():  # eine frühere Bearbeitung bleibt erhalten
            out, n = self.path.with_name(f"{self.path.stem} bearbeitet {n}.png"), n + 1
        image = self.canvas.result()
        if not image.save(str(out), "PNG", 80):
            QMessageBox.warning(self, "Aufnahmetool", f"Das Bild konnte nicht gespeichert werden:\n{out}")
            return
        self.saved = True
        self.finished.emit(out, copy_image(image))
        self.close()

    def _escape(self):
        c = self.canvas
        if c.field.isVisible():
            c.field.clear()
            c.text_done()
        else:
            self.close()

    def closeEvent(self, e):
        if self.undo_steps and not self.saved:
            box = QMessageBox(QMessageBox.Icon.Question, "Aufnahmetool", "Änderungen speichern?", parent=self)
            yes = box.addButton("Speichern", QMessageBox.ButtonRole.AcceptRole)
            no = box.addButton("Verwerfen", QMessageBox.ButtonRole.DestructiveRole)
            box.addButton("Abbrechen", QMessageBox.ButtonRole.RejectRole)
            box.setWindowModality(Qt.WindowModality.WindowModal)  # nur dieses Fenster sperren, nicht das ganze Programm
            box.exec()
            if box.clickedButton() is yes:
                e.ignore()
                self.finish()
                return
            if box.clickedButton() is not no:
                e.ignore()
                return
        super().closeEvent(e)
