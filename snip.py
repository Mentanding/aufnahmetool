"""Eigenes Snipping-Tool: Vollbild, Rechteck oder Fenster fotografieren, mit geprüfter Zwischenablage."""
import ctypes
import time
from ctypes import byref, wintypes
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, QPoint, QPointF, QRect, QRectF, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QGuiApplication, QImage, QPainter, QPen
from PySide6.QtWidgets import QWidget

from capture import _MONITORINFOEX, _class_name, _rect, chrome_regions, _client_rect, window_info

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32
kernel32 = ctypes.windll.kernel32
for fn in (user32.GetDC, gdi32.CreateCompatibleDC, gdi32.CreateCompatibleBitmap, gdi32.SelectObject,
           kernel32.GlobalAlloc, kernel32.GlobalLock, user32.GetClipboardData, user32.SetClipboardData):
    fn.restype = ctypes.c_void_p
kernel32.GlobalSize.restype = ctypes.c_size_t

RED = QColor(230, 40, 50)
ACCENT = QColor(90, 170, 255)
TOPMOST = wintypes.HWND(-1)


# ---------------------------------------------------------------- Zwischenablage

def _open_clipboard():
    for _ in range(40):  # andere Programme halten die Zwischenablage manchmal kurz fest
        if user32.OpenClipboard(None):
            return True
        time.sleep(0.025)
    return False


def copy_image(image):
    """Legt das Bild in die Zwischenablage und liest es zur Kontrolle zurück. True nur, wenn es wirklich drin ist."""
    rgb = image.convertToFormat(QImage.Format.Format_RGB32)
    w, h = rgb.width(), rgb.height()
    upside_down = rgb.flipped(Qt.Orientation.Vertical)  # so erwartet es das Windows-Bildformat
    pixels = bytes(upside_down.constBits())
    header = b"".join(v.to_bytes(n, "little") for v, n in
                      ((40, 4), (w, 4), (h, 4), (1, 2), (32, 2), (0, 4), (len(pixels), 4), (0, 4), (0, 4), (0, 4), (0, 4)))
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    rgb.save(buf, "PNG", 80)
    png_format = user32.RegisterClipboardFormatW("PNG")
    dib = header + pixels
    for _ in range(3):
        if not _open_clipboard():
            continue
        try:
            user32.EmptyClipboard()
            for fmt, data in ((8, dib), (png_format, bytes(buf.data()))):
                handle = kernel32.GlobalAlloc(2, ctypes.c_size_t(len(data)))
                ptr = kernel32.GlobalLock(ctypes.c_void_p(handle))
                ctypes.memmove(ptr, data, len(data))
                kernel32.GlobalUnlock(ctypes.c_void_p(handle))
                user32.SetClipboardData(fmt, ctypes.c_void_p(handle))
        finally:
            user32.CloseClipboard()
        if _clipboard_holds(dib):
            return True
    return False


def _clipboard_holds(dib):
    if not _open_clipboard():
        return False
    try:
        handle = user32.GetClipboardData(8)
        if not handle or kernel32.GlobalSize(ctypes.c_void_p(handle)) < len(dib):
            return False
        ptr = kernel32.GlobalLock(ctypes.c_void_p(handle))
        same = ctypes.string_at(ptr, len(dib)) == dib
        kernel32.GlobalUnlock(ctypes.c_void_p(handle))
        return same
    finally:
        user32.CloseClipboard()


def save_original(image, folder, app):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    base = f"{app} {datetime.now():%Y.%m.%d - %H.%M.%S}"
    path, n = folder / f"{base}.png", 2
    while path.exists():
        path, n = folder / f"{base} ({n}).png", n + 1
    if not image.save(str(path), "PNG", 80):
        raise OSError(f"Das Bild konnte nicht gespeichert werden: {path}")
    return path


# ---------------------------------------------------------------- Fenster

def _bounds(hwnd):
    r = wintypes.RECT()
    if ctypes.windll.dwmapi.DwmGetWindowAttribute(wintypes.HWND(hwnd), 9, byref(r), ctypes.sizeof(r)):
        return _rect(hwnd)
    return r.left, r.top, r.right, r.bottom


def visible_windows(skip):
    """Alle sichtbaren Fenster außer skip von vorne nach hinten: [(hwnd, (l, t, r, b))]."""
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(hwnd, _):
        if user32.IsWindowVisible(wintypes.HWND(hwnd)) and not user32.IsIconic(wintypes.HWND(hwnd)):
            hidden = wintypes.DWORD()
            ctypes.windll.dwmapi.DwmGetWindowAttribute(wintypes.HWND(hwnd), 14, byref(hidden), 4)
            through = user32.GetWindowLongW(wintypes.HWND(hwnd), -20) & 0x20  # durchklickbare Einblendungen
            l, t, r, b = _bounds(hwnd)
            if not hidden.value and not through and hwnd != skip and r - l > 20 and b - t > 20:
                found.append((hwnd, (l, t, r, b)))
        return True

    user32.EnumWindows(each, 0)
    return found


def print_window(hwnd):
    """Fensterinhalt direkt vom Fenster holen, auch wenn etwas davorliegt. None, wenn das Fenster nichts liefert."""
    l, t, r, b = _rect(hwnd)
    w, h = r - l, b - t
    screen = user32.GetDC(None)
    dc = ctypes.c_void_p(gdi32.CreateCompatibleDC(ctypes.c_void_p(screen)))
    bmp = ctypes.c_void_p(gdi32.CreateCompatibleBitmap(ctypes.c_void_p(screen), w, h))
    old = gdi32.SelectObject(dc, bmp)
    ok = user32.PrintWindow(wintypes.HWND(hwnd), dc, 2)
    gdi32.SelectObject(dc, ctypes.c_void_p(old))
    header = (wintypes.DWORD * 10)(40, w, ctypes.c_uint32(-h).value, 1 | 32 << 16)
    data = ctypes.create_string_buffer(w * h * 4)
    gdi32.GetDIBits(dc, bmp, 0, h, data, byref(header), 0)
    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(dc)
    user32.ReleaseDC(None, ctypes.c_void_p(screen))
    raw = data.raw
    if not ok or raw.count(raw[:4]) * 4 >= len(raw):  # einfarbig: Fenster unterstützt das nicht
        return None
    return QImage(raw, w, h, w * 4, QImage.Format.Format_RGB32).copy()


# ---------------------------------------------------------------- Auswahl auf dem Bildschirm

class SnipOverlay(QWidget):
    """Eingefrorener Bildschirm mit Auswahl 1 = Vollbild, 2 = Rechteck, 3 = Fenster. Nimmt keinem Programm den Fokus."""

    done = Signal(QImage, str)
    closed = Signal()

    CHOICES = ["1  Vollbild", "2  Rechteck", "3  Fenster"]

    def __init__(self, keys, settings):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setMouseTracking(True)
        self.keys, self.settings = keys, settings
        keys.picked.connect(self._pick)
        self.active = False
        self.moving = QVariantAnimation(self, startValue=0.0, endValue=1.0, duration=180)
        self.moving.valueChanged.connect(lambda _: self.update())

    def start(self):
        if self.active:
            return
        pos = wintypes.POINT()
        user32.GetCursorPos(byref(pos))
        user32.MonitorFromPoint.restype = wintypes.HMONITOR
        mi = _MONITORINFOEX(size=ctypes.sizeof(_MONITORINFOEX))
        user32.GetMonitorInfoW(wintypes.HMONITOR(user32.MonitorFromPoint(pos, 2)), byref(mi))
        self.origin = mi.monitor.left, mi.monitor.top
        self.monitor_screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        self.mode, self.level, self.drag, self.hover = 0, self.settings["snip_level"], None, None
        self.regions = {}
        self.over = self.pressed = None  # Knopf unter der Maus; gedrückter Knopf samt Stelle
        self.old_spot = self.spot = "oben"
        self.moving.stop()
        self._grab()
        self.active = self.keys.picking = True
        self.setGeometry(self.monitor_screen.geometry())
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.show()
        hwnd = wintypes.HWND(int(self.winId()))
        user32.SetWindowDisplayAffinity(hwnd, 0x11)  # taucht weder in Fotos noch in Aufnahmen auf
        user32.SetWindowPos(hwnd, TOPMOST, 0, 0, 0, 0, 0x13)
        if self.settings["snip_mode"]:  # gleich im zuletzt benutzten Modus, 1/2/3 wechseln wie sonst
            self._pick(self.settings["snip_mode"])

    def _grab(self):
        self.windows = visible_windows(int(self.winId()))
        self.shot = self.monitor_screen.grabWindow(0).toImage().convertToFormat(QImage.Format.Format_RGB32)
        self.dpr = self.shot.devicePixelRatio()
        self.shot.setDevicePixelRatio(1)

    def _finish(self, image, app):
        if self.mode:
            self.settings["snip_mode"] = self.mode
        if self.mode == 3:
            self.settings["snip_level"] = self.level
        self._close()
        self.done.emit(image, app)

    def _close(self):
        self.active = self.keys.picking = False
        self.hide()
        self.closed.emit()

    # --- Eingaben

    def _pick(self, number):
        if not self.active:
            return
        if number == 0:
            self._close()
        elif number == 1:
            self.mode = 0  # Vollbild löst sofort aus und wird deshalb nicht als Startmodus gemerkt
            self._finish(self.shot, "Bildschirm")
        else:
            self.mode, self.drag = number, None
            self.setCursor(Qt.CursorShape.CrossCursor if number == 2 else Qt.CursorShape.PointingHandCursor)
            if number == 3:
                self._hover(self.mapFromGlobal(QCursor.pos()))
                # Ausgefahrene Tableisten klappen zu, sobald die Maus Chrome verlässt. Danach neu hinsehen.
                QTimer.singleShot(400, self._refresh)
            self.update()

    def _refresh(self):
        if self.active and self.mode == 3:
            self._grab()
            self.regions.clear()
            self._hover(self.mapFromGlobal(QCursor.pos()))
            self.update()

    def _to_screen(self, p):
        return round(p.x() * self.dpr) + self.origin[0], round(p.y() * self.dpr) + self.origin[1]

    def _local(self, rect):
        l, t, r, b = rect
        ox, oy = self.origin
        return QRectF((l - ox) / self.dpr, (t - oy) / self.dpr, (r - l) / self.dpr, (b - t) / self.dpr)

    def _hover(self, p):
        x, y = self._to_screen(p)
        hit = None if self._button_at(p) is not None else next((w for w in self.windows if w[1][0] <= x < w[1][2] and w[1][1] <= y < w[1][3]), None)
        if hit != self.hover:
            self.hover = hit
            self.update()

    def _is_chrome(self):
        return bool(self.hover) and self._info().is_chrome

    def _info(self):
        return window_info(self.hover[0])

    def _area(self, level):
        """Bereich des Fensters unter der Maus in Bildschirmkoordinaten. 0 = alles, 1 = ohne Tabs, 2 = nur die Seite."""
        hwnd, bounds = self.hover
        if level == 0 or not self._is_chrome():
            return bounds
        if (hwnd, level) not in self.regions:
            found = chrome_regions(hwnd, {1: "url", 2: "bild"}[level])
            if found is None:  # Chrome meldet die Seite gerade nicht: beim nächsten Zeichnen erneut fragen
                return bounds
            area = bounds
            if found:
                x, y, w, h = found[0]
                cx, cy, *_ = _client_rect(hwnd)
                area = (cx + x, cy + y, cx + x + w, cy + y + h)
            self.regions[hwnd, level] = area
        return self.regions[hwnd, level]

    def mouseMoveEvent(self, e):
        if self.pressed and (e.position() - self.pressed[1]).manhattanLength() > 8:  # kein Klick, sondern ein Rechteck
            self.drag, self.pressed = [self.pressed[1], e.position()], None
        over = None if self.drag else self._button_at(e.position())
        if over != self.over:
            self.over = over
            shapes = {0: Qt.CursorShape.ArrowCursor, 2: Qt.CursorShape.CrossCursor}
            self.setCursor(Qt.CursorShape.PointingHandCursor if over is not None else shapes.get(self.mode, Qt.CursorShape.PointingHandCursor))
            self.update()
        if self.mode == 3:
            self._hover(e.position())
        elif self.drag:
            self.drag[1] = e.position()
            self._dodge()
            self.update()

    def wheelEvent(self, e):
        if self.mode == 3 and self._is_chrome() and e.angleDelta().y():
            self.level = max(0, min(2, self.level + (1 if e.angleDelta().y() < 0 else -1)))
            self.update()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.RightButton:
            self._close()
        elif e.button() == Qt.MouseButton.LeftButton:
            choice = self._button_at(e.position())
            if choice is not None and self.mode == 2:
                self.pressed = choice, e.position()  # erst beim Loslassen klar: Klick oder Rechteck
            elif choice is not None:
                self._pick(choice + 1)
            elif self.mode == 2:
                self.drag = [e.position(), e.position()]
            elif self.mode == 3 and self.hover:
                self._shoot_window()

    def mouseReleaseEvent(self, e):
        if self.pressed and e.button() == Qt.MouseButton.LeftButton:
            choice, self.pressed = self.pressed[0], None
            self._pick(choice + 1)
        elif self.mode == 2 and self.drag and e.button() == Qt.MouseButton.LeftButton:
            r = self._selection()
            self.drag = None
            if r.width() >= 4 and r.height() >= 4:
                self._finish(self.shot.copy(r), "Ausschnitt")
            else:
                self._move_bar("oben")
            self.update()

    def _selection(self):
        a, b = (QPoint(round(p.x() * self.dpr), round(p.y() * self.dpr)) for p in self.drag)
        return QRect(min(a.x(), b.x()), min(a.y(), b.y()), abs(a.x() - b.x()), abs(a.y() - b.y())) & self.shot.rect()

    def _shoot_window(self):
        hwnd, _ = self.hover
        app = self._info().app
        l, t, r, b = self._area(self.level)
        ox, oy = self.origin
        spot = QRect(l - ox, t - oy, r - l, b - t)
        above = self.windows[:self.windows.index(self.hover)]
        covered = any(w[0] < r and w[2] > l and w[1] < b and w[3] > t for _, w in above)
        image = None
        if covered or not self.shot.rect().contains(spot):
            whole = print_window(hwnd)
            if whole:
                wl, wt, *_ = _rect(hwnd)
                image = whole.copy(QRect(l - wl, t - wt, r - l, b - t) & whole.rect())
        self._finish(image or self.shot.copy(spot & self.shot.rect()), app)

    # --- Anzeige

    def _bar(self, spot):
        """Platz der Auswahl samt Hinweis, oben oder unten in der Mitte."""
        return QRectF((self.width() - 366) / 2, 18 if spot == "oben" else self.height() - 84, 366, 66)

    def _shown_spot(self):
        """Wo die Auswahl gerade zu sehen ist und wie deutlich: Sie blendet am alten Platz aus und am neuen ein."""
        share = self.moving.currentValue() if self.moving.state() == QVariantAnimation.State.Running else 1.0
        spot = self.old_spot if share < 0.5 else self.spot
        return spot, 0.0 if spot is None else abs(2 * share - 1)

    def _move_bar(self, spot):
        if spot != self.spot:
            self.old_spot, self.spot = self._shown_spot()[0], spot
            self.moving.stop()
            self.moving.start()

    def _dodge(self):
        """Macht dem Rechteck Platz. Nur beim Ziehen: Sonst liefe die Auswahl weg, wenn man sie anklicken will."""
        used = QRectF(*self.drag).normalized().adjusted(-40, -40, 40, 40)
        free = [s for s in ("oben", "unten") if not self._bar(s).intersects(used)]
        self._move_bar(self.spot if self.spot in free else free[0] if free else None)

    def _buttons(self):
        w, h, gap = 118, 34, 6
        bar = self._bar(self._shown_spot()[0] or "oben")
        return [QRectF(bar.x() + i * (w + gap), bar.y(), w, h) for i in range(3)]

    def _button_at(self, p):
        return next((i for i, r in enumerate(self._buttons()) if r.contains(p)), None)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        full = QRectF(self.rect())
        p.drawImage(full, self.shot)
        p.fillRect(full, QColor(0, 0, 0, 110))
        hint = "Taste 1, 2 oder 3 drücken  ·  Esc bricht ab"
        if self.mode == 2:
            hint = "Rechteck aufziehen  ·  Esc bricht ab"
            if self.drag:
                px = self._selection()
                r = QRectF(px.x() / self.dpr, px.y() / self.dpr, px.width() / self.dpr, px.height() / self.dpr)
                p.drawImage(r, self.shot, QRectF(px))
                p.setPen(QPen(ACCENT, 1.5))
                p.drawRect(r)
                self._tag(p, QPointF(r.x(), r.bottom() + 6), f"{px.width()} × {px.height()}", ACCENT)
        elif self.mode == 3:
            hint = "Fenster anklicken  ·  Esc bricht ab"
            if self.hover:
                hint = self._paint_window(p)
        p.setFont(QFont("Segoe UI", 10))
        spot, visible = self._shown_spot()
        p.setOpacity(visible)
        for i, r in enumerate(self._buttons()):
            p.setPen(QPen(QColor("white") if self.over == i else ACCENT, 2 if self.over == i else 1.2))
            p.setBrush(ACCENT.darker(140) if self.over == i else ACCENT.darker(180) if self.mode == i + 1 else QColor(24, 26, 32))
            p.drawRoundedRect(r, 8, 8)
            p.setPen(QColor("white"))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, self.CHOICES[i])
        width = p.fontMetrics().horizontalAdvance(hint) + 28
        box = QRectF((self.width() - width) / 2, self._bar(spot or "oben").y() + 40, width, 26)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(24, 26, 32))
        p.drawRoundedRect(box, 8, 8)
        p.setPen(QColor(215, 220, 230))
        p.drawText(box, Qt.AlignmentFlag.AlignCenter, hint)

    def _paint_window(self, p):
        whole, area = self._local(self.hover[1]), self._local(self._area(self.level))
        scale = self.dpr
        source = QRectF(whole.x() * scale, whole.y() * scale, whole.width() * scale, whole.height() * scale)
        p.drawImage(whole, self.shot, source)
        chrome = self._is_chrome()
        if chrome and self.level:
            no_tabs = self._local(self._area(1))
            for outer, inner, text in ((whole, no_tabs, "Tabs nicht im Bild"), (no_tabs, area, "URL-Leiste nicht im Bild")):
                strips = _around(outer, inner)
                for s in strips:
                    p.fillRect(s, QColor(RED.red(), RED.green(), RED.blue(), 150))
                big = max(strips, key=lambda s: s.width() * s.height(), default=None)
                if big and min(big.width(), big.height()) > 8:
                    self._strip_text(p, big, text)
        p.setPen(QPen(ACCENT, 3))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(area.adjusted(1.5, 1.5, -1.5, -1.5))
        if not chrome:
            return "Klick macht das Foto  ·  Esc bricht ab"
        return ["Klick: ganzes Chrome  ·  Mausrad runter: ohne Tabs", "Klick: ohne Tabs  ·  Mausrad runter: auch ohne URL-Leiste",
                "Klick: nur die Seite  ·  Mausrad hoch: wieder mehr"][self.level]

    @staticmethod
    def _strip_text(p, r, text):
        p.save()
        p.setPen(QColor("white"))
        p.setFont(QFont("Segoe UI", 10, QFont.Weight.DemiBold))
        p.translate(r.center())
        if r.height() > r.width():  # senkrechte Tableiste
            p.rotate(-90)
            r = QRectF(0, 0, r.height(), r.width())
        width = p.fontMetrics().horizontalAdvance(text) + 20
        box = QRectF(-width / 2, -min(12, r.height() / 2), width, min(24, r.height()))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(90, 8, 16, 235))
        p.drawRoundedRect(box, 6, 6)
        p.setPen(QColor("white"))
        p.drawText(box, Qt.AlignmentFlag.AlignCenter, text)
        p.restore()

    @staticmethod
    def _tag(p, pos, text, color):
        p.setFont(QFont("Segoe UI", 9))
        w = p.fontMetrics().horizontalAdvance(text) + 14
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(24, 26, 32, 230))
        p.drawRoundedRect(QRectF(pos.x(), pos.y(), w, 22), 6, 6)
        p.setPen(color)
        p.drawText(QRectF(pos.x(), pos.y(), w, 22), Qt.AlignmentFlag.AlignCenter, text)


def _around(outer, inner):
    """Die Streifen von outer, die nicht zu inner gehören."""
    strips = [QRectF(outer.left(), outer.top(), outer.width(), inner.top() - outer.top()),
              QRectF(outer.left(), inner.bottom(), outer.width(), outer.bottom() - inner.bottom()),
              QRectF(outer.left(), inner.top(), inner.left() - outer.left(), inner.height()),
              QRectF(inner.right(), inner.top(), outer.right() - inner.right(), inner.height())]
    return [s for s in strips if s.width() > 0 and s.height() > 0]
