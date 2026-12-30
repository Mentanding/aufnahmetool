"""Bildbearbeitung für Screenshots: zuschneiden, zeichnen, unkenntlich machen, schwärzen, mit Zurück und Vor."""
from pathlib import Path

from PySide6.QtCore import QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication, QImage, QKeySequence, QPainter, QPen, QPolygonF, QShortcut
from PySide6.QtWidgets import (QButtonGroup, QHBoxLayout, QLabel, QMessageBox, QPushButton, QSizePolicy, QSlider,
                               QVBoxLayout, QWidget)

from snip import copy_image

COLORS = ["#ff3b30", "#ffcc00", "#34c759", "#0a84ff", "#ffffff", "#000000"]
TOOLS = [("stift", "Zeichnen"), ("zuschneiden", "Zuschneiden"), ("blur", "Unkenntlich"), ("schwarz", "Schwärzen")]
MAX_STEPS = 40


def blurred(image, rect):
    """Bereich unkenntlich machen: so stark verkleinern, dass die Einzelheiten wirklich weg sind, und weich vergrößern."""
    part = image.copy(rect)
    factor = max(16, min(64, min(rect.width(), rect.height()) // 5))
    smooth = Qt.TransformationMode.SmoothTransformation
    small = part.scaled(max(1, rect.width() // factor), max(1, rect.height() // factor),
                        Qt.AspectRatioMode.IgnoreAspectRatio, smooth)
    return small.scaled(rect.size(), Qt.AspectRatioMode.IgnoreAspectRatio, smooth)


class Canvas(QWidget):
    changed = Signal()

    def __init__(self, image):
        super().__init__()
        self.steps, self.index = [image], 0
        self.tool, self.color, self.thickness = "stift", QColor(COLORS[0]), 6
        self.points = []
        self.setMinimumSize(420, 260)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setCursor(Qt.CursorShape.CrossCursor)

    @property
    def image(self):
        return self.steps[self.index]

    def _commit(self, image):
        self.steps = self.steps[:self.index + 1] + [image]
        self.steps = self.steps[-MAX_STEPS:]
        self.index = len(self.steps) - 1
        self.update()
        self.changed.emit()

    def undo(self):
        self._go(-1)

    def redo(self):
        self._go(1)

    def _go(self, step):
        if 0 <= self.index + step < len(self.steps):
            self.index += step
            self.points = []
            self.update()
            self.changed.emit()

    def _view(self):
        """Lage des Bildes im Fenster; nie größer als in echt."""
        size = self.image.size()
        dpr = self.devicePixelRatioF()
        scale = min(self.width() / size.width(), self.height() / size.height(), 1 / dpr)
        w, h = size.width() * scale, size.height() * scale
        return QRectF((self.width() - w) / 2, (self.height() - h) / 2, w, h), scale

    def _to_image(self, pos):
        view, scale = self._view()
        return QPointF((pos.x() - view.x()) / scale, (pos.y() - view.y()) / scale)

    def _selection(self):
        a, b = self.points[0], self.points[-1]
        return QRectF(a, b).normalized().toAlignedRect() & self.image.rect()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.points = [self._to_image(e.position())]
            self.update()

    def mouseMoveEvent(self, e):
        if self.points:
            self.points.append(self._to_image(e.position()))
            self.update()

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton or not self.points:
            return
        rect = self._selection()
        result = None
        if self.tool == "stift":
            result = self.image.copy()
            p = QPainter(result)
            self._stroke(p)
            p.end()
        elif rect.width() >= 4 and rect.height() >= 4:
            if self.tool == "zuschneiden":
                result = self.image.copy(rect)
            else:
                result = self.image.copy()
                p = QPainter(result)
                if self.tool == "blur":
                    p.drawImage(rect, blurred(self.image, rect))
                else:
                    p.fillRect(rect, QColor("black"))
                p.end()
        self.points = []
        if result is not None:
            self._commit(result)
        self.update()

    def _stroke(self, p):
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(self.color, self.thickness, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        if len(self.points) == 1:
            p.drawPoint(self.points[0])
        else:
            p.drawPolyline(QPolygonF(self.points))

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        view, scale = self._view()
        p.drawImage(view, self.image)
        if not self.points:
            return
        p.translate(view.topLeft())
        p.scale(scale, scale)
        if self.tool == "stift":
            p.setClipRect(QRectF(self.image.rect()))
            self._stroke(p)
            return
        r = self._selection()
        if self.tool == "schwarz":
            p.fillRect(r, QColor("black"))
        elif self.tool == "blur" and r.width() >= 4 and r.height() >= 4:
            p.drawImage(r, blurred(self.image, r))
        else:
            for s in (QRect(0, 0, self.image.width(), r.top()), QRect(0, r.bottom() + 1, self.image.width(), self.image.height()),
                      QRect(0, r.top(), r.left(), r.height()), QRect(r.right() + 1, r.top(), self.image.width(), r.height())):
                p.fillRect(s & self.image.rect(), QColor(0, 0, 0, 150))
        p.setPen(QPen(QColor(90, 170, 255), 1.5 / scale))
        p.drawRect(r)


class Editor(QWidget):
    """Speichert die Bearbeitung neben dem Original als "… bearbeitet.png" und legt sie in die Zwischenablage."""

    finished = Signal(object, bool)  # Pfad, Zwischenablage geprüft

    def __init__(self, path):
        super().__init__()
        self.path = Path(path)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle(f"Bearbeiten – {self.path.name}")
        image = QImage(str(path)).convertToFormat(QImage.Format.Format_RGB32)
        self.canvas = Canvas(image)
        self.saved = 0

        bar = QHBoxLayout()
        bar.setSpacing(6)
        group = QButtonGroup(self)
        for key, text in TOOLS:
            b = QPushButton(text, checkable=True, checked=key == "stift")
            b.clicked.connect(lambda _, k=key: setattr(self.canvas, "tool", k))
            group.addButton(b)
            bar.addWidget(b)
        bar.addSpacing(10)
        colors = QButtonGroup(self)
        for c in COLORS:
            b = QPushButton(checkable=True, checked=c == COLORS[0])
            b.setFixedSize(24, 24)
            b.setStyleSheet(f"QPushButton{{background:{c};border:2px solid #3a3f4b;border-radius:12px;padding:0}}"
                            f"QPushButton:checked{{border-color:#5aaaff}}")
            b.clicked.connect(lambda _, c=c: self._pen(color=c))
            colors.addButton(b)
            bar.addWidget(b)
        width = QSlider(Qt.Orientation.Horizontal, minimum=2, maximum=40, value=6)
        width.setFixedWidth(90)
        width.setToolTip("Strichstärke")
        width.valueChanged.connect(lambda v: setattr(self.canvas, "thickness", v))
        bar.addWidget(width)
        bar.addStretch()
        self.back = QPushButton("↶ Zurück", clicked=self.canvas.undo, toolTip="Strg+Z")
        self.forward = QPushButton("Vor ↷", clicked=self.canvas.redo, toolTip="Strg+Y")
        done = QPushButton("Fertig", clicked=self.finish, toolTip="Speichern und kopieren (Strg+S)")
        done.setObjectName("primary")
        for b in (self.back, self.forward, done):
            bar.addWidget(b)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.addLayout(bar)
        layout.addWidget(self.canvas, 1)
        for keys, slot in (("Ctrl+Z", self.canvas.undo), ("Ctrl+Y", self.canvas.redo), ("Ctrl+Shift+Z", self.canvas.redo),
                           ("Ctrl+S", self.finish), ("Ctrl+C", self.finish), ("Esc", self.close)):
            QShortcut(QKeySequence(keys), self, slot)
        self.canvas.changed.connect(self._buttons)
        self._buttons()
        area = QGuiApplication.primaryScreen().availableGeometry()
        dpr = self.devicePixelRatioF()
        self.resize(min(int(area.width() * 0.85), max(860, int(image.width() / dpr) + 20)),
                    min(int(area.height() * 0.85), max(420, int(image.height() / dpr) + 66)))

    def _pen(self, color):
        self.canvas.color = QColor(color)

    def _buttons(self):
        self.back.setEnabled(self.canvas.index > 0)
        self.forward.setEnabled(self.canvas.index < len(self.canvas.steps) - 1)

    def finish(self):
        out = self.path.with_name(f"{self.path.stem} bearbeitet.png")
        if not self.canvas.image.save(str(out), "PNG", 80):
            QMessageBox.warning(self, "Aufnahmetool", f"Das Bild konnte nicht gespeichert werden:\n{out}")
            return
        self.saved = self.canvas.image.cacheKey()
        self.finished.emit(out, copy_image(self.canvas.image))
        self.close()

    def closeEvent(self, e):
        if self.canvas.index and self.saved != self.canvas.image.cacheKey():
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
