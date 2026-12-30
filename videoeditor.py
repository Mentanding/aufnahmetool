"""Videobearbeitung direkt im Hauptfenster: schneiden, Bereich wählen und bei laufendem Video hineinzeichnen."""
import copy
import math
import shutil
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PySide6.QtCore import QIODevice, QPointF, QRectF, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QFont, QImage, QKeySequence, QPainter, QPainterPath, QPen, QPolygonF, QShortcut
from PySide6.QtMultimedia import QAudioFormat, QAudioSink, QMediaDevices, QMediaPlayer, QVideoSink
from PySide6.QtWidgets import (QButtonGroup, QComboBox, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton,
                               QSizePolicy, QVBoxLayout, QWidget)

import media
from capture import MIX, NO_WINDOW, SOUNDS, tool
from marks import COLORS, Colors, Mark, Stepper, bounds, draw, draw_crop, draw_cursor, drag_rect, edge_cursor, edges_at, key_button

TOOLS = [("wahl", "A", "\ue8b0", "Auswählen", "Zeichnung anklicken und verschieben"),
         ("stift", "S", "\ue70f", "Stift", "Einfach ins Bild zeichnen, auch während das Video läuft"),
         ("pfeil", "P", "\ue8ad", "Pfeil", "Ziehen: Die Spitze ist dort, wo du loslässt"),
         ("kasten", "K", "\ue739", "Kasten", "Rahmen um eine Stelle ziehen"),
         ("text", "T", "\ue8d2", "Text", "Ins Bild klicken und schreiben"),
         ("bereich", "B", "\ue7a8", "Bereich", "Nur einen Teil des Bildes behalten")]
VISIBLE = [("1 Sekunde", 1), ("2 Sekunden", 2), ("3 Sekunden", 3), ("5 Sekunden", 5), ("10 Sekunden", 10), ("bis zum Ende", 0)]
SHAPES = [("Frei", 0), ("16:9", 16 / 9), ("9:16 Handy", 9 / 16), ("1:1", 1), ("4:3", 4 / 3)]
MIN_CROP = 200
GROW_FPS = 25  # so fein wird das Entstehen eines Strichs im fertigen Video nachgezeichnet


@dataclass
class Project:
    duration: float
    pieces: list                # [Anfang, Ende, behalten], lückenlos
    crop: tuple = None          # x, y, Breite, Höhe
    marks: list = field(default_factory=list)
    volumes: list = field(default_factory=list)  # je Tonspur, 0 = stumm, 1 = unverändert
    short: tuple = None         # wird ein Short, siehe media.short_start

    def kept(self):
        return [(a, b) for a, b, keep in self.pieces if keep]

    def piece(self, t):
        return next((i for i, (a, b, _) in enumerate(self.pieces) if t < b), len(self.pieces) - 1)


# ---------------------------------------------------------------- Fertiges Video

def _overlay(marks, begin, end, area, folder, job):
    """Zeichnungen als durchsichtige Bilder mit Zeitplan für ffmpeg. Liefert (Liste, x, y) oder None."""
    marks = [m for m in marks if m.end > begin and m.start < end and bounds(m).intersects(area)]
    if not marks:
        return None
    box = QRectF()
    for m in marks:
        box = box.united(bounds(m))
    box = box.intersected(area).toAlignedRect().intersected(area.toRect())
    left, top = box.x() - box.x() % 2, box.y() - box.y() % 2  # gerade Zahlen, weil Farben nur in halber Auflösung gespeichert sind
    width, height = box.right() + 1 - left, box.bottom() + 1 - top
    width, height = width + width % 2, height + height % 2
    times = {begin}
    for m in marks:
        times |= {m.start, m.end}
        last = m.points[-1][2] if m.kind == "stift" else 0
        times |= {m.start + i / GROW_FPS for i in range(1, math.ceil(last * GROW_FPS) + 1)}
    times = sorted(t for t in times if begin <= t < end)

    def render(i):
        if job.cancelled:
            return
        image = QImage(width, height, QImage.Format.Format_ARGB32)
        image.fill(0)
        p = QPainter(image)
        p.translate(-left, -top)
        for m in marks:
            if m.start <= times[i] < m.end:
                draw(p, m, times[i])
        p.end()
        if not image.save(str(folder / f"{i}.png"), "PNG", 90):
            raise RuntimeError("Die Zeichnungen konnten nicht zwischengespeichert werden. Ist die Festplatte voll?")

    with ThreadPoolExecutor(4) as pool:
        list(pool.map(render, range(len(times))))
    lines = ["ffconcat version 1.0"]
    for i, t in enumerate(times):
        lines += [f"file {i}.png", f"duration {(times[i + 1] if i + 1 < len(times) else end) - t:.6f}"]
    plan = folder / "plan.txt"
    plan.write_text("\n".join(lines), "utf-8")
    return plan, left - int(area.x()), top - int(area.y())


def export(path, project, replace, job):
    """Erstellt das bearbeitete Video. replace: Es tritt an die Stelle des Originals."""
    path = Path(path)
    info = media.probe(path)
    pieces = project.kept()
    begin, end = pieces[0][0], pieces[-1][1]
    whole = len(pieces) == 1 and begin < 0.01 and end > info["duration"] - 0.05
    if whole:
        begin, end = 0.0, info["duration"]
    x, y, w, h = project.crop or (0, 0, info["width"], info["height"])
    x, y, w, h = (int(v) // 2 * 2 for v in (x, y, w, h))
    out = path.with_name(f".{path.stem}.bearbeitet.mp4") if replace else media.sibling(path, " Short" if project.short else " bearbeitet")
    with tempfile.TemporaryDirectory() as tmp:
        job.progress(0.0, "Zeichnungen werden vorbereitet")
        cut = [] if whole else ["-ss", f"{begin:.6f}", "-t", f"{end - begin:.6f}"]
        cmd = ["-hwaccel", "cuda", *cut, "-i", path]
        plan = _overlay(project.marks, begin, end, QRectF(x, y, w, h), Path(tmp), job)
        graph = f"[0:v:0]crop={w}:{h}:{x}:{y}"
        if plan:
            cmd += ["-f", "concat", "-safe", "0", "-i", plan[0]]
            matrix = "bt709" if info["matrix"] == "bt709" else "bt601"
            graph = (f"[1:v]scale=out_color_matrix={matrix}:out_range=tv,format=yuva420p[z];{graph}[c];"
                     f"[c][z]overlay={plan[1]}:{plan[2]}:eof_action=repeat")
        graph += ",format=p010le"
        # Stummgeschaltetes kommt gar nicht erst ins Video, sonst bliebe es für andere hörbar.
        tracks = [(i, v, name) for i, v, name in zip(media.separate(info["audio"]), project.volumes, SOUNDS) if v]
        touched = info["audio"] == 2 or any(v != 1 for v in project.volumes)
        n = len(pieces)
        if n > 1:  # Teile einzeln ausschneiden und aneinanderhängen
            graph += f",split={n}" + "".join(f"[v{i}]" for i in range(n))
            for i, (a, b) in enumerate(pieces):
                graph += f";[v{i}]trim={a - begin:.6f}:{b - begin:.6f},setpts=PTS-STARTPTS[pv{i}]"
            graph += ";" + "".join(f"[pv{i}]" for i in range(n)) + f"concat=n={n}[v]"
        else:
            graph += "[v]"
        if whole and not touched:
            audio = ["-map", "0:a:0?" if project.short else "0:a?", "-c:a", "copy"]
        else:
            audio = ["-c:a", "aac", "-b:a", "192k"]
            for t, (i, v, _) in enumerate(tracks):
                graph += f";[0:a:{i}]volume={v:.2f}" + (",alimiter=limit=0.95:level=0" if v > 1 else "")
                if n > 1:
                    graph += f",asplit={n}" + "".join(f"[a{t}_{k}]" for k in range(n))
                    for k, (a, b) in enumerate(pieces):
                        graph += f";[a{t}_{k}]atrim={a - begin:.6f}:{b - begin:.6f},asetpts=PTS-STARTPTS[pa{t}_{k}]"
                    graph += ";" + "".join(f"[pa{t}_{k}]" for k in range(n)) + f"concat=n={n}:v=0:a=1"
                graph += f"[m{t}]" if project.short and len(tracks) > 1 else f",asplit[s{t}][m{t}]" if len(tracks) > 1 else f"[s{t}]"
            sounds = [(f"[s{t}]", name) for t, (*_, name) in enumerate(tracks)]
            if len(tracks) > 1:
                graph += f";[m0][m1]{MIX}[alles]"
                sounds.insert(0, ("[alles]", "Alles zusammen"))
            for k, (source, name) in enumerate(sounds[:1] if project.short else sounds):  # YouTube spielt nur die erste Spur
                audio += ["-map", source, f"-metadata:s:a:{k}", f"title={name}", f"-metadata:s:a:{k}", f"handler_name={name}"]
        length = sum(b - a for a, b in pieces) if not whole else end
        picture, codec = "[v]", media.av1(25)
        if project.short:
            graph += ";" + media.short_graph((x, y, w, h), project.short, info["fps"])
            picture, codec = "[short]", media.SHORT_CODEC
        try:
            media.run([*cmd, "-filter_complex", graph, "-map", picture, *audio, *codec, "-fps_mode", "passthrough",
                       "-movflags", "+faststart", out],
                      job, length, (0.02, 0.99), "Short wird erstellt" if project.short else "Video wird erstellt")
            if abs(media.probe(out)["duration"] - length) > 0.5:
                raise RuntimeError("Das bearbeitete Video ist unvollständig. Das Original ist unverändert.")
            if replace:
                media.put_in_place(out, path, job)
                return path
        except BaseException:
            out.unlink(missing_ok=True)
            raise
    return out


# ---------------------------------------------------------------- Vorschaubilder für die Zeitleiste

class Shots(QThread):
    """Holt kleine Bilder über das ganze Video in den Speicher. Beim Ziehen sind sie sofort da, das scharfe Bild folgt."""

    def __init__(self, path, info):
        super().__init__()
        self.path, self.info, self.proc, self.stopped = path, info, None, False
        self.rough, self.fine = (1.0, []), (1.0, [])  # (Abstand in Sekunden, JPEGs)

    def run(self):
        length = self.info["duration"]
        self.rough = max(0.5, length / 900), []
        self._read(*self.rough, ["-skip_frame", "nokey"], False)  # einzelne Bilder: Die Grafikkarte bräuchte länger zum Anlaufen
        if length < 300:  # alles zu lesen dauert bei langen Videos zu lang, da reichen die Schlüsselbilder
            self.fine = max(1 / 15, length / 1500), []
            self._read(*self.fine, [], True)

    def _read(self, step, shots, only, gpu):
        gpu = gpu and self.info["codec"] in ("h264", "hevc", "av1") and self.info["pix_fmt"] in ("yuv420p", "yuv420p10le")
        decode = ["-hwaccel", "cuda", "-hwaccel_output_format", "cuda"] if gpu else []
        small = "scale_cuda=960:-2:format=yuv420p,hwdownload,format=yuv420p," if gpu else "scale=960:-2,"
        if self.stopped:
            return
        self.proc = subprocess.Popen([tool("ffmpeg"), "-v", "error", "-nostdin", *only, *decode, "-i", str(self.path), "-an",
                                      "-vf", f"fps={1 / step:.6f}:start_time=0,{small}scale=out_color_matrix=bt601:out_range=pc,format=yuvj420p",
                                      "-c:v", "mjpeg", "-q:v", "4", "-f", "image2pipe", "-"],
                                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
        rest = b""
        while data := self.proc.stdout.read1(1 << 18):
            *done, rest = (rest + data).split(b"\xff\xd9")  # Ende eines JPEGs
            shots.extend(done)
        self.proc.wait()

    def at(self, t):
        for step, shots in (self.fine, self.rough):
            i = round(t / step)
            if i < len(shots) or shots and self.isFinished():
                return QImage.fromData(shots[min(i, len(shots) - 1)] + b"\xff\xd9")
        return None

    def stop(self):
        self.stopped = True
        if self.proc:
            self.proc.kill()
        self.wait()


# ---------------------------------------------------------------- Ton

RATE = 48000


class Sounds(QThread):
    """Legt die Tonspuren einzeln bereit: zum Anzeigen als Wellen und zum Abspielen mit eigener Lautstärke."""

    STEP = RATE // 100  # eine Säule der Welle steht für 10 ms

    def __init__(self, path, info):
        super().__init__()
        self.path, self.tracks, self.proc = path, media.separate(info["audio"]), None
        self.folder = Path(tempfile.mkdtemp())
        self.files = [self.folder / f"{i}.pcm" for i in self.tracks]
        for f in self.files:
            f.touch()
        self.waves = [np.zeros(0, np.float32) for _ in self.tracks]
        if self.tracks:
            cmd = [tool("ffmpeg"), "-v", "error", "-y", "-nostdin", "-i", str(path)]
            for i, f in zip(self.tracks, self.files):
                cmd += ["-map", f"0:a:{i}", "-f", "s16le", "-ar", str(RATE), "-ac", "2", str(f)]
            self.proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)

    def run(self):
        if self.proc:
            self.proc.wait()
        for k, f in enumerate(self.files):
            peaks = []
            with open(f, "rb") as source:
                while len(data := np.frombuffer(source.read(self.STEP * 4 * 6000), np.int16)):
                    data = data[:len(data) // (self.STEP * 2) * self.STEP * 2].reshape(-1, self.STEP * 2)
                    peaks.append(np.abs(data.astype(np.float32)).max(1) / 32768)
            self.waves[k] = np.concatenate(peaks) if peaks else self.waves[k]

    def stop(self):
        if self.proc:
            self.proc.kill()
        self.wait()
        shutil.rmtree(self.folder, ignore_errors=True)


class Mixer(QIODevice):
    """Mischt die Tonspuren beim Abspielen. So ist jede Änderung an der Lautstärke sofort zu hören."""

    def __init__(self, sounds, project, parent):
        super().__init__(parent)
        self.project, self.pos, self.sink = project, 0, None
        self.files = [open(f, "rb") for f in sounds.files]
        self.open(QIODevice.OpenModeFlag.ReadOnly)

    def isSequential(self):
        return True

    def bytesAvailable(self):
        return 1 << 20

    def readData(self, size):
        out = np.zeros(size // 4 * 2, np.float32)
        for f, volume in zip(self.files, self.project.volumes):
            f.seek(self.pos * 4)
            data = np.frombuffer(f.read(size // 4 * 4), np.int16)
            out[:len(data)] += data * volume
        self.pos += size // 4
        return np.clip(out, -32768, 32767).astype(np.int16).tobytes()

    def play(self, on, t):
        if self.sink:
            self.sink.stop()
            self.sink = None
        if on and self.files:
            form = QAudioFormat()
            form.setSampleRate(RATE)
            form.setChannelCount(2)
            form.setSampleFormat(QAudioFormat.SampleFormat.Int16)
            self.sink = QAudioSink(QMediaDevices.defaultAudioOutput(), form, self)
            self.sink.setBufferSize(RATE * 4 // 10)
            self.pos = int(t * RATE)
            self.sink.start(self)

    def follow(self, t):
        """Hält den Ton beim Bild, auch nach einem Sprung."""
        if self.sink:
            waiting = (self.sink.bufferSize() - self.sink.bytesFree()) // 4
            if abs(self.pos - waiting - t * RATE) > 0.15 * RATE:
                self.pos = int(t * RATE) + waiting

    def stop(self):
        self.play(False, 0)
        self.close()
        for f in self.files:
            f.close()


# ---------------------------------------------------------------- Bild

def _seconds(t):
    return f"{t:.2f}".rstrip("0").rstrip(".").replace(".", ",") + " s"


def _pill(p, x, y, text, limit):
    """Kleines Schild mittig über der Stelle (x, y)."""
    p.save()
    font = p.font()
    font.setPixelSize(13)
    font.setBold(True)
    p.setFont(font)
    w = p.fontMetrics().horizontalAdvance(text) + 18
    r = QRectF(min(max(x - w / 2, 2), limit - w - 2), max(0, y - 24), w, 22)
    p.setPen(QPen(QColor("white"), 1.2))
    p.setBrush(QColor("#12161e"))
    p.drawRoundedRect(r, 7, 7)
    p.drawText(r, Qt.AlignmentFlag.AlignCenter, text)
    p.restore()


class Canvas(QWidget):
    """Zeigt das laufende Video und nimmt Zeichnungen an."""

    changing = Signal()          # gleich ändert sich etwas (für Zurück)
    changed = Signal()
    picked = Signal(object)
    writing = Signal(bool)       # Textfeld offen
    stretch = Signal(object, int)  # Mausrad über einer Zeichnung
    zoom = Signal(int)           # Mausrad über dem Ausschnitt fürs Short
    painted = Signal()

    def __init__(self, project, size, now):
        super().__init__()
        self.project, self.size_px, self.now = project, size, now
        self.tool, self.color, self.thickness, self.seconds, self.shape = "stift", COLORS[0], 6, 3, 0
        self.frame = self.image = self.draft = self.selected = self.grab = self.mouse = None
        self.setMinimumSize(480, 200)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMouseTracking(True)
        self.field = QLineEdit(self, visible=False, placeholderText="Text schreiben, dann Enter")
        self.field.editingFinished.connect(self._text_done)

    def show_frame(self, frame):
        if frame.isValid():
            self.frame, self.image = frame, None  # erst beim Zeichnen umwandeln: schneller als der Bildschirm bringt nichts
            self.update()

    def show_shot(self, image):
        self.frame, self.image = None, image
        self.update()

    def _over(self):
        """Sichtbare Zeichnung unter der Maus."""
        if not self.mouse or self.draft or self.grab or self.tool == "bereich":
            return None
        pos, t = self._at(self.mouse), self.now()
        return next((m for m in reversed(self.project.marks) if m.start <= t < m.end and bounds(m).contains(pos)), None)

    def wheelEvent(self, e):
        self.mouse = e.position()
        if self.project.short and self.tool == "bereich":
            self.zoom.emit(e.angleDelta().y())
        else:
            self.stretch.emit(self._over(), e.angleDelta().y())

    # --- Ausschnitt fürs Short

    def base(self):
        return self.project.crop or (0, 0, *self.size_px)

    def part(self):
        """Der Teil des Videos, den man im Short verschieben kann."""
        return QRectF(*media.short_plan(self.base(), self.project.short)[-1][0])

    def set_part(self, center, width):
        self.project.short = (self.project.short[0], center.x(), center.y(), width)
        r = self.part()  # bleibt im Bild
        self.project.short = (self.project.short[0], r.center().x(), r.center().y(), r.width())
        self.update()

    def _view(self):
        w, h = self.size_px
        scale = min(self.width() / w, self.height() / h)
        return QRectF((self.width() - w * scale) / 2, (self.height() - h * scale) / 2, w * scale, h * scale), scale

    def _at(self, pos, clamp=True):
        view, scale = self._view()
        x, y = (pos.x() - view.x()) / scale, (pos.y() - view.y()) / scale
        if clamp:
            x, y = min(max(x, 0), self.size_px[0]), min(max(y, 0), self.size_px[1])
        return QPointF(x, y)

    def _px(self):
        """Strichstärke in Videopixeln, damit sie bei jeder Auflösung gleich wirkt."""
        return self.thickness * self.size_px[1] / 1080

    def _until(self, t):
        return min(self.project.duration, t + self.seconds) if self.seconds else self.project.duration

    # --- Maus

    def _crop_edges(self, pos):
        return edges_at(QRectF(*self.project.crop), pos, 10 / self._view()[1]) if self.project.crop else None

    def mousePressEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton:
            return
        if self.field.isVisible():
            self._text_done()
            return
        pos, t = self._at(e.position()), self.now()
        if self.tool == "bereich" and self.project.short:
            self.changing.emit()
            part = self.part()
            edges = edges_at(part, self._at(e.position(), False), 10 / self._view()[1])
            if not edges:  # daneben geklickt: dorthin holen
                self.set_part(pos, part.width())
                part = self.part()
            self.grab = ("ausschnitt", pos, part, edges or (0, 0))
        elif self.tool == "bereich":
            self.changing.emit()
            self.grab = ("bereich", pos, self.project.crop, self._crop_edges(self._at(e.position(), False)))
        elif self.tool == "wahl":
            hit = next((m for m in reversed(self.project.marks) if m.start <= t < m.end and bounds(m).contains(pos)), None)
            self.select(hit)
            if hit:
                self.changing.emit()
                self.grab = ("zeichnung", pos, list(hit.points), None)
        elif self.tool == "text":
            self.draft = Mark("text", self.color, self._px(), t, self._until(t), [(pos.x(), pos.y(), 0.0)])
            self.field.setText("")
            self.field.setFixedWidth(230)
            self.field.move(int(min(e.position().x(), self.width() - 235)), int(min(e.position().y(), self.height() - 34)))
            self.field.show()
            self.field.setFocus()
            self.writing.emit(True)
        else:
            self.draft = Mark(self.tool, self.color, self._px(), t, self._until(t), [(pos.x(), pos.y(), 0.0)])
        self.update()

    def mouseMoveEvent(self, e):
        self.mouse = e.position()
        pos = self._at(e.position())
        if self.grab:
            kind, start, old, edges = self.grab
            d = pos - start
            if kind == "zeichnung":
                self.selected.points = [(x + d.x(), y + d.y(), dt) for x, y, dt in old]
            elif kind == "ausschnitt":
                if edges == (0, 0):
                    self.set_part(old.center() + d, old.width())
                else:  # wächst und schrumpft um die Mitte
                    away = pos - old.center()
                    self.set_part(old.center(), old.width() * max(2 * abs(away.x()) / old.width() if edges[0] else 0,
                                                                  2 * abs(away.y()) / old.height() if edges[1] else 0))
            else:
                self.project.crop = drag_rect(pos, start, old, edges, self.size_px, self.shape, MIN_CROP)
            self.update()
        elif self.draft and self.draft.kind != "text":
            point = (pos.x(), pos.y(), max(0.0, self.now() - self.draft.start) if self.draft.kind == "stift" else 0.0)
            self.draft.points = self.draft.points[:None if self.draft.kind == "stift" else 1] + [point]
            self.update()
        else:
            at = self._at(e.position(), False)
            edges = None if self.tool != "bereich" else edges_at(self.part(), at, 10 / self._view()[1]) if self.project.short else self._crop_edges(at)
            plain = {"wahl": Qt.CursorShape.ArrowCursor, "bereich": Qt.CursorShape.CrossCursor}.get(self.tool, Qt.CursorShape.BlankCursor)
            self.setCursor(edge_cursor(edges) if edges else plain)
            self.update()

    def leaveEvent(self, _):
        self.mouse = None
        self.update()

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton:
            return
        if self.grab:
            self.grab = None
            self.changed.emit()
        elif self.draft and self.draft.kind != "text":
            mark, self.draft = self.draft, None
            a, b = mark.points[0], mark.points[-1]
            if mark.kind == "stift" or math.hypot(b[0] - a[0], b[1] - a[1]) > 8:
                self.changing.emit()
                mark.end = self._until(mark.start + b[2])  # die Zeit zählt ab dem fertigen Strich
                self.project.marks.append(mark)
                self.select(mark)
                self.changed.emit()
        self.update()

    def _text_done(self):
        if not self.field.isVisible():
            return
        self.field.hide()
        mark, self.draft = self.draft, None
        mark.text = self.field.text().strip()
        if mark.text:
            mark.points = [(mark.points[0][0], mark.points[0][1] + mark.width * 5, 0.0)]  # Klick = oben links, gezeichnet wird ab der Grundlinie
            self.changing.emit()
            self.project.marks.append(mark)
            self.select(mark)
            self.changed.emit()
        self.writing.emit(False)
        self.update()

    def set_shape(self, ratio):
        """Größter Bereich mit diesem Seitenverhältnis, mittig."""
        self.shape = ratio
        if ratio:
            w, h = self.size_px
            cw = min(w, h * ratio)
            self.project.crop = ((w - cw) / 2, (h - cw / ratio) / 2, cw, cw / ratio)
        self.update()

    def select(self, mark):
        self.selected = mark
        self.picked.emit(mark)
        self.update()

    # --- Anzeige

    def paintEvent(self, _):
        p = QPainter(self)
        view, scale = self._view()
        p.fillRect(view, QColor("black"))
        if self.image is None and self.frame is not None:
            image = self.frame.toImage()
            self.image = image.scaled((view.size() * self.devicePixelRatioF()).toSize(), Qt.AspectRatioMode.IgnoreAspectRatio,
                                      Qt.TransformationMode.SmoothTransformation)
        self.painted.emit()
        if self.image is not None:
            p.drawImage(view, self.image)
        p.save()
        p.setClipRect(view)
        p.translate(view.topLeft())
        p.scale(scale, scale)
        t = self.now()
        self.draw_marks(p)
        m = self.selected
        if m and m.start <= t < m.end and self.tool == "wahl":
            p.setPen(QPen(QColor("#5aaaff"), 1.5 / scale, Qt.PenStyle.DashLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(bounds(m))
        if self.project.crop:
            draw_crop(p, QRectF(*self.project.crop), QRectF(0, 0, *self.size_px), scale, self.tool == "bereich" and not self.project.short)
        if self.project.short:
            if self.tool == "bereich":
                draw_crop(p, self.part(), QRectF(*self.base()), scale, True)
            else:
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(QColor(255, 255, 255, 150), 1.5 / scale, Qt.PenStyle.DashLine))
                p.drawRect(self.part())
        p.restore()
        if self.mouse and self.tool not in ("wahl", "bereich") and not self.field.isVisible():
            draw_cursor(p, self.mouse, self.tool, self.color, self._px() * scale)
        m = self._over()
        if m:
            top = bounds(m)
            _pill(p, view.x() + top.center().x() * scale, view.y() + top.top() * scale - 4, f"↕  {_seconds(m.end - m.start)}", self.width())


    def draw_marks(self, p):
        t = self.now()
        for m in self.project.marks:
            if m.start <= t < m.end:
                draw(p, m, t)
        if self.draft and self.draft.kind != "text":
            draw(p, self.draft, math.inf)


# ---------------------------------------------------------------- Vorschau fürs Short

class Phone(QWidget):
    """Zeigt das Short schon so, wie es auf dem Handy aussieht. Ziehen verschiebt das Bild, das Mausrad ändert die Größe."""

    def __init__(self, canvas):
        super().__init__(cursor=Qt.CursorShape.SizeAllCursor)
        self.canvas, self.grab = canvas, None
        canvas.painted.connect(self.update)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
        self.setFixedWidth(270)

    def _screen(self):
        h = min(self.height() - 14, (self.width() - 14) * 16 / 9)
        return QRectF((self.width() - h * 9 / 16) / 2, (self.height() - h) / 2, h * 9 / 16, h)

    def paintEvent(self, _):
        c, project = self.canvas, self.canvas.project
        if not project.short:
            return
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        r = self._screen()
        p.setPen(QPen(QColor("#4a5262"), 2))
        p.setBrush(QColor("#050609"))
        p.drawRoundedRect(r.adjusted(-6, -6, 6, 6), 20, 20)
        shape = QPainterPath()
        shape.addRoundedRect(r, 14, 14)
        p.setClipPath(shape)
        p.translate(r.topLeft())
        p.scale(r.width() / 1080, r.width() / 1080)
        if c.image is None:
            return
        x, y, w, h = c.base()
        sx, sy = c.image.width() / c.size_px[0], c.image.height() / c.size_px[1]
        source = lambda q: QRectF(q[0] * sx, q[1] * sy, q[2] * sx, q[3] * sy)
        plan = media.short_plan((x, y, w, h), project.short)
        if len(plan) == 1 and plan[0][1][3] < 1918:  # unscharfer Hintergrund
            tiny = c.image.copy(source((x, y, w, h)).toRect()).scaled(54, 96, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                                                     Qt.TransformationMode.SmoothTransformation)
            tiny = tiny.scaled(tiny.width() // 4, tiny.height() // 4, mode=Qt.TransformationMode.SmoothTransformation)
            wide = 1920 * tiny.width() / tiny.height()
            p.drawImage(QRectF((1080 - wide) / 2, 0, wide, 1920), tiny)
            p.fillRect(QRectF(0, 0, 1080, 1920), QColor(0, 0, 0, 140))
        for part, place in plan:
            p.save()
            p.setClipRect(QRectF(*place), Qt.ClipOperation.IntersectClip)
            p.translate(place[0], place[1])
            p.scale(place[2] / part[2], place[3] / part[3])
            p.translate(-part[0], -part[1])
            p.drawImage(QRectF(0, 0, *c.size_px), c.image)
            c.draw_marks(p)
            p.restore()

    def mousePressEvent(self, e):
        self.canvas.changing.emit()
        self.grab = e.position(), self.canvas.part()

    def mouseMoveEvent(self, e):
        if self.grab:
            start, part = self.grab
            place = media.short_plan(self.canvas.base(), self.canvas.project.short)[-1][1]
            scale = part.width() / (self._screen().width() * place[2] / 1080)
            self.canvas.set_part(part.center() - (e.position() - start) * scale, part.width())

    def mouseReleaseEvent(self, _):
        if self.grab:
            self.grab = None
            self.canvas.changed.emit()

    def wheelEvent(self, e):
        self.canvas.zoom.emit(e.angleDelta().y())


class ViewsButton(QPushButton):
    """Kleines Handy mit einer oder zwei Ansichten darin."""

    def __init__(self, views, text, tip):
        super().__init__(checkable=True, toolTip=tip)
        self.views, self.name = views, text
        self.setAccessibleName(text)
        self.setFixedHeight(58)

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        phone = QRectF(10, 7, 25, 44)
        p.setPen(QPen(QColor("#9aa6ba"), 1.4))
        p.setBrush(QColor("#0b0d11"))
        p.drawRoundedRect(phone, 4, 4)
        p.setPen(Qt.PenStyle.NoPen)
        for r, color in ([((12, 18, 21, 22), "#3b82e6")] if self.views == 1 else [((12, 11, 21, 12), "#7fb0f5"), ((12, 24, 21, 24), "#3b82e6")]):
            p.setBrush(QColor(color))
            p.drawRect(QRectF(*r))
        p.setPen(QColor("white"))
        p.drawText(QRectF(42, 0, self.width() - 46, self.height()), Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextWordWrap, self.name)


# ---------------------------------------------------------------- Zeitleiste

class Timeline(QWidget):
    """Oben die Teile des Videos, darunter die Tonspuren und ein Balken je Zeichnung. Griffe ändern Anfang und Ende."""

    seek = Signal(float)
    changing = Signal()
    changed = Signal()
    picked = Signal(object)

    TOP, TRACK, SOUND, ROW, ROWS = 6, 30, 40, 19, 3
    LEFT = 128  # Spalte mit Namen und Lautstärke

    def __init__(self, project, sounds):
        super().__init__()
        self.sounds, self.loud = sounds, list(project.volumes)  # loud: Lautstärke vor dem Stummschalten
        self.marks_top = self.TOP + self.TRACK + 6 + len(project.volumes) * (self.SOUND + 4)
        self.project, self.pos, self.piece, self.selected, self.grab = project, 0.0, None, None, None
        self.hover, self.turned = None, (None, 0.0)  # Balken unter der Maus; zuletzt mit dem Rad geänderter samt Uhrzeit
        self.over = (None, None)
        self.settled = QTimer(self, interval=750, singleShot=True, timeout=lambda: (self.changed.emit(), self.update()))
        self.view = (0.0, project.duration)
        self.setFixedHeight(self.marks_top + self.ROW * self.ROWS)
        self.setMouseTracking(True)

    def _x(self, t):
        a, b = self.view
        return self.LEFT + (self.width() - self.LEFT - 8) * (t - a) / (b - a)

    def _t(self, x):
        a, b = self.view
        return min(max(a + (x - self.LEFT) / (self.width() - self.LEFT - 8) * (b - a), 0.0), self.project.duration)

    def stretch(self, mark, turn):
        """Mausrad: Zeichnung länger oder kürzer zeigen. Wer weiterdreht, bleibt bei ihr, auch wenn der Balken wegschrumpft."""
        now = time.monotonic()
        last, when = self.turned
        going = now - when < 0.7 and any(m is last for m in self.project.marks)
        if going:
            mark = last
        if not mark or not turn:
            return bool(mark)
        self._gesture(mark)
        steps = round((mark.end - mark.start) / 0.25) + (1 if turn > 0 else -1)
        mark.end = min(self.project.duration, mark.start + max(1, steps) * 0.25)
        self.picked.emit(mark)  # zeichnet auch das Bild neu
        self.settled.start()  # erst danach als ein Schritt für „Zurück“ werten
        return True

    def _gesture(self, what):
        """Merkt sich den Stand davor. Mehrere Drehungen oder Klicks kurz hintereinander zählen für „Zurück“ als einer."""
        now = time.monotonic()
        if self.turned[0] is not what or now - self.turned[1] > 0.7:
            if self.settled.isActive():
                self.settled.stop()
                self.changed.emit()
            self.changing.emit()
        self.turned = what, now

    def _sound(self, i):
        return QRectF(0, self.TOP + self.TRACK + 6 + i * (self.SOUND + 4), self.width(), self.SOUND)

    def set_volume(self, i, volume):
        self._gesture(SOUNDS[i])
        if volume:
            self.loud[i] = volume
        self.project.volumes[i] = min(2.0, max(0.0, round(volume, 1)))
        self.settled.start()
        self.update()

    def wheelEvent(self, e):
        kind, mark = self._hit(e.position())
        if kind in ("ton", "stumm", "leiser", "lauter"):
            if e.angleDelta().y():
                self.set_volume(mark, self.project.volumes[mark] + (0.1 if e.angleDelta().y() > 0 else -0.1))
            return
        if self.stretch(mark, e.angleDelta().y()):
            return
        t, (a, b) = self._t(e.position().x()), self.view
        full = self.project.duration
        size = min(full, max(min(2.0, full), (b - a) * (0.8 if e.angleDelta().y() > 0 else 1.25)))
        a = min(max(0.0, t - (t - a) / (b - a) * size), full - size)
        self.view = (a, a + size)
        self.update()

    def follow(self, t):
        self.pos = t
        a, b = self.view
        if not a <= t <= b:
            a = min(max(0.0, t - (b - a) * 0.1), self.project.duration - (b - a))
            self.view = (a, a + b - self.view[0])
        self.update()

    def bars(self):
        """Balken der Zeichnungen, überlappende in getrennten Zeilen."""
        ends, out = [-math.inf] * self.ROWS, []
        for m in sorted(self.project.marks, key=lambda m: m.start):
            x1, x2 = self._x(m.start), max(self._x(m.end), self._x(m.start) + 12)
            row = next((i for i, end in enumerate(ends) if end <= x1), self.ROWS - 1)
            ends[row] = x2 + 2
            out.append((m, QRectF(x1, self.marks_top + row * self.ROW, x2 - x1, self.ROW - 3)))
        return out

    def _hit(self, pos):
        """Was unter der Maus liegt: (Art, Gegenstand)."""
        pieces = self.project.pieces
        if pos.y() < self.TOP + self.TRACK + 3:
            if abs(pos.x() - self._x(pieces[0][0])) < 9:
                return "anfang", None
            if abs(pos.x() - self._x(pieces[-1][1])) < 9:
                return "ende", None
            return "leiste", None
        for i in range(len(self.project.volumes)):
            r = self._sound(i)
            if r.contains(pos):
                if pos.x() > self.LEFT - 4 or pos.y() < r.top() + 16:
                    return "ton", i
                return "stumm" if pos.x() < 34 else "leiser" if pos.x() < 58 else "lauter" if pos.x() > 100 else "ton", i
        for m, r in reversed(self.bars()):
            if r.adjusted(-4, -1, 4, 2).contains(pos):
                edge = min(6, r.width() / 3)
                return ("von" if pos.x() < r.left() + edge else "bis" if pos.x() > r.right() - edge else "balken"), m
        return "leiste", None

    def mousePressEvent(self, e):
        kind, mark = self._hit(e.position())
        t = self._t(e.position().x())
        if kind in ("stumm", "leiser", "lauter"):
            now = self.project.volumes[mark]
            self.set_volume(mark, {"stumm": 0.0 if now else self.loud[mark], "leiser": now - 0.1, "lauter": now + 0.1}[kind])
            return
        if e.position().x() < self.LEFT - 10:
            return
        if kind == "ton":
            kind, mark = "leiste", None
        if kind != "leiste":
            self.changing.emit()
        self.picked.emit(mark)
        p = self.project
        inside = p.pieces[0][0] <= t <= p.pieces[-1][1]
        self.piece = p.piece(t) if kind == "leiste" and inside and len(p.pieces) > 1 else None
        self.grab = kind, mark, t, (mark.start, mark.end) if mark else None
        self._drag(t)

    def mouseMoveEvent(self, e):
        if self.grab:
            self._drag(self._t(e.position().x()))
        else:
            kind, self.hover = self._hit(e.position())
            self.over = kind, self.hover
            self.update()
            self.setCursor(Qt.CursorShape.SizeHorCursor if kind in ("anfang", "ende", "von", "bis") else Qt.CursorShape.PointingHandCursor)

    def leaveEvent(self, _):
        self.hover, self.over = None, (None, None)
        self.update()

    def mouseReleaseEvent(self, _):
        if self.grab and self.grab[0] != "leiste":
            self.changed.emit()
        self.grab = None

    def _drag(self, t):
        kind, mark, start, old = self.grab
        pieces, full = self.project.pieces, self.project.duration
        if kind == "anfang":
            t = pieces[0][0] = max(0.0, min(t, pieces[0][1] - 0.2))
        elif kind == "ende":
            t = pieces[-1][1] = min(full, max(t, pieces[-1][0] + 0.2))
        elif kind == "von":
            mark.start = min(t, mark.end - 0.2)
        elif kind == "bis":
            mark.end = max(t, mark.start + 0.2)
        elif kind == "balken":
            shift = min(max(t - start, -old[0]), full - old[1])
            mark.start, mark.end = old[0] + shift, old[1] + shift
        if kind in ("leiste", "anfang", "ende"):
            self.seek.emit(min(t, full - 0.05))
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#20242d"))
        y, pieces = self.TOP, self.project.pieces
        p.drawRoundedRect(QRectF(self.LEFT, y, self.width() - self.LEFT - 8, self.TRACK), 6, 6)
        self._names(p)
        p.setPen(Qt.PenStyle.NoPen)
        p.save()
        p.setClipRect(QRectF(self.LEFT - 6, 0, self.width() - self.LEFT + 4, self.height()))
        for i in range(len(self.project.volumes)):
            self._wave(p, i)
        for i, (a, b, keep) in enumerate(pieces):
            r = QRectF(self._x(a) + (1.5 if i else 0), y, self._x(b) - self._x(a) - (1.5 if i else 0), self.TRACK)
            p.setBrush(QColor("#2f7fd6" if keep and i != self.piece else "#5aaaff" if keep else "#3a2529"))
            p.drawRoundedRect(r, 5, 5)
            if not keep:
                p.setPen(QColor("#ff9aa2" if i == self.piece else "#b5727a"))
                p.drawText(r, Qt.AlignmentFlag.AlignCenter, "entfernt" if r.width() > 58 else "✕")
                p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("white"))
        for x in (self._x(pieces[0][0]), self._x(pieces[-1][1])):
            p.drawRoundedRect(QRectF(x - 4, y - 3, 8, self.TRACK + 6), 3, 3)
        for m, r in self.bars():
            color = QColor(m.color)
            p.setPen(QPen(QColor("white" if m is self.selected else "#4a5060"), 1.5 if m is self.selected else 1))
            p.setBrush(color)
            p.drawRoundedRect(r, 4, 4)
            text = _seconds(m.end - m.start)
            if r.width() > 44:
                p.setPen(QColor("black" if color.lightnessF() > 0.6 or color.green() > 150 else "white"))
                p.drawText(r, Qt.AlignmentFlag.AlignCenter, text)
            p.setPen(Qt.PenStyle.NoPen)
        x = self._x(self.pos)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#ffcc00"))
        p.drawRect(QRectF(x - 1, 0, 2, self.height()))
        p.drawEllipse(QPointF(x, 3), 4, 4)
        p.restore()
        last, when = self.turned
        active = last if time.monotonic() - when < 0.7 else self.grab[1] if self.grab else self.hover
        for m, r in self.bars():
            if m is active:
                _pill(p, r.center().x(), r.top() - 2, f"↕  {_seconds(m.end - m.start)}", self.width())


    def _names(self, p):
        """Linke Spalte: was die Zeile zeigt, bei Tonspuren mit Stummschalter und Lautstärke."""
        small, icons = QFont(p.font()), QFont("Segoe Fluent Icons")
        small.setPixelSize(12)
        icons.setPixelSize(14)

        def text(r, value, color, font=small, align=Qt.AlignmentFlag.AlignCenter):
            p.setFont(font)
            p.setPen(QColor(color))
            p.drawText(r, align, value)

        left = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        text(QRectF(8, self.TOP, 22, self.TRACK), "\ue714", "#cfd5e0", icons)
        text(QRectF(36, self.TOP, 90, self.TRACK), "Video", "#cfd5e0", align=left)
        text(QRectF(8, self.marks_top, 22, self.ROW - 3), "\ue70f", "#8b92a1", icons)
        text(QRectF(36, self.marks_top, 90, self.ROW - 3), "Zeichnungen", "#8b92a1", align=left)
        for i, volume in enumerate(self.project.volumes):
            r = self._sound(i)
            text(QRectF(8, r.top(), 112, 15), SOUNDS[i], self.TINTS[i] if volume else "#6b7280", align=left)
            y = r.top() + 17
            for kind, x, w, sign, font in (("stumm", 6, 26, (("\ue767", "\ue74f"), ("\ue720", "\uf781"))[i][not volume], icons),
                                           ("leiser", 36, 20, "−", small), ("lauter", 102, 20, "+", small)):
                over = self.over == (kind, i)
                p.setPen(QPen(QColor("#4c9bff" if over else "#363c49"), 1))
                p.setBrush(QColor("#5c1a20" if kind == "stumm" and not volume else "#272b35" if over else "#1d2027"))
                p.drawRoundedRect(QRectF(x, y, w, 21), 6, 6)
                text(QRectF(x, y, w, 21), sign, "white", font)
            text(QRectF(56, y, 46, 21), f"{volume:.0%}".replace("%", " %") if volume else "stumm", "white" if volume else "#ff8a92")

    TINTS = ("#4fd1b5", "#ffb454")

    def _wave(self, p, i):
        """Die Tonspur als Welle, so hoch wie eingestellt laut."""
        r, volume, wave = self._sound(i), self.project.volumes[i], self.sounds.waves[i]
        area = QRectF(self.LEFT, r.top(), self.width() - self.LEFT - 8, r.height())
        p.setBrush(QColor("#181b21"))
        p.drawRoundedRect(area, 6, 6)
        middle = area.center().y()
        if len(wave):
            n = int(area.width() / 2)
            edges = np.clip(np.linspace(self.view[0], self.view[1], n + 1) * 100, 0, len(wave) - 1).astype(int)
            peaks = np.maximum.reduceat(wave, edges[:-1])
            # Wurzel: Auch leise Stimmen bleiben gut zu sehen.
            heights = np.sqrt(np.minimum(peaks * (volume or 1), 1.0)) * (area.height() / 2 - 2)
            p.setBrush(QColor(self.TINTS[i] if volume else "#3d434f"))
            p.drawRects([QRectF(area.left() + k * 2, middle - h, 1.4, 2 * h) for k, h in enumerate(np.maximum(heights, 0.6).tolist())])
        p.setBrush(QColor(16, 18, 22, 190))
        for a, b, keep in self.project.pieces:
            if not keep:
                p.drawRect(QRectF(self._x(a), area.top(), self._x(b) - self._x(a), area.height()))
        for a, b in ((0.0, self.project.pieces[0][0]), (self.project.pieces[-1][1], self.project.duration)):
            if b > a:
                p.drawRect(QRectF(self._x(a), area.top(), self._x(b) - self._x(a), area.height()))


# ---------------------------------------------------------------- Seite im Hauptfenster

def _clock(t):
    return f"{int(t) // 60}:{t % 60:04.1f}".replace(".", ",")


class VideoEditor(QWidget):
    back = Signal()
    action = Signal(str)                    # YouTube, Short, Ordner
    save_requested = Signal(object, bool)   # Projekt, Original ersetzen

    def __init__(self, path):
        super().__init__()
        self.path = Path(path)
        info = media.probe(path)
        duration = max(0.3, info["duration"])
        self.project = Project(duration, [[0.0, duration, True]], volumes=[1.0] * len(media.separate(info["audio"])))
        self.sounds = Sounds(path, info)
        self.mixer = Mixer(self.sounds, self.project, self)
        self.size_px = (info["width"], info["height"])
        self.undo_steps, self.redo_steps, self.before = [], [], None
        self.time, self.paused_by_text = 0.0, False
        self.shots = Shots(path, info)
        self.shots.start()
        self.jump = QTimer(self, singleShot=True, timeout=lambda: self._jump(self.time))  # scharfes Bild, sobald die Maus ruht

        self.canvas = Canvas(self.project, self.size_px, lambda: self.time)
        self.line = Timeline(self.project, self.sounds)
        self.sounds.finished.connect(self.line.update)
        self.sounds.start()
        self.player = QMediaPlayer(self)
        self.sink = QVideoSink(self)
        self.player.setVideoSink(self.sink)
        self.player.playingChanged.connect(lambda on: self.mixer.play(on, self.time))
        self.sink.videoFrameChanged.connect(self._frame)
        self.player.setSource(QUrl.fromLocalFile(str(path)))
        self.player.pause()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(9)
        layout.addLayout(self._head())
        layout.addLayout(self._tools())
        middle = QHBoxLayout()
        middle.setSpacing(12)
        middle.addWidget(self.canvas, 1)
        middle.addWidget(self._side())
        layout.addLayout(middle, 1)
        layout.addLayout(self._transport())
        layout.addWidget(self.line)

        for part in (self.canvas, self.line):
            part.changing.connect(self._remember)
            part.changed.connect(self._changed)
            part.picked.connect(self._picked)
        self.canvas.writing.connect(self._writing)
        self.line.seek.connect(self.seek)
        self.canvas.stretch.connect(self.line.stretch)
        self.canvas.zoom.connect(self._zoom_short)
        for keys, slot in (("Space", self.toggle), ("Delete", self.delete), ("Ctrl+Z", self.undo), ("Ctrl+Y", self.redo),
                           ("Ctrl+Shift+Z", self.redo), ("Left", lambda: self.seek(self.time - 1)), ("Right", lambda: self.seek(self.time + 1))):
            QShortcut(QKeySequence(keys), self, slot, context=Qt.ShortcutContext.WidgetWithChildrenShortcut)
        for b in self.findChildren(QPushButton):
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # sonst löst die Leertaste den letzten Knopf aus
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._tool("stift")
        self._changed()

    # --- Aufbau

    def _head(self):
        row = QHBoxLayout()
        row.setSpacing(6)
        row.addWidget(QPushButton("‹  Alle Videos", objectName="flat", clicked=self.leave))
        name = QLabel(objectName="head")
        name.setText(name.fontMetrics().elidedText(self.path.stem, Qt.TextElideMode.ElideMiddle, 420))
        row.addWidget(name, 1, Qt.AlignmentFlag.AlignCenter)
        self.upload = QPushButton("YouTube", objectName="flat", clicked=lambda: self.action.emit("youtube"))
        self.short_button = QPushButton("Short", objectName="chip", checkable=True, toolTip="Hochkant-Video fürs Handy daraus machen")
        self.short_button.setMinimumWidth(66)
        self.short_button.clicked.connect(self.set_short)
        for b in (self.upload, self.short_button, QPushButton("Ordner", objectName="flat", clicked=lambda: self.action.emit("folder"))):
            row.addWidget(b)
        return row

    def _side(self):
        """Rechts neben dem Bild, nur beim Short: Vorschau und Aufteilung."""
        self.side = QWidget(visible=False)
        box = QVBoxLayout(self.side)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(8)
        box.addWidget(Phone(self.canvas), 1)
        row = QHBoxLayout()
        row.setSpacing(6)
        group = QButtonGroup(self)
        self.views = {}
        for views, text, tip in ((1, "Eine\nAnsicht", "Ein großes Bild, das fast alles zeigt"),
                                 (2, "Zwei\nAnsichten", "Oben das ganze Bild, unten ein großer Ausschnitt")):
            b = self.views[views] = ViewsButton(views, text, tip)
            b.clicked.connect(lambda _=False, v=views: self._views(v))
            group.addButton(b)
            row.addWidget(b)
        box.addLayout(row)
        return self.side

    def _tools(self):
        rows, row = QVBoxLayout(), QHBoxLayout()
        rows.setSpacing(9)
        rows.addLayout(row)
        row.setSpacing(5)
        group = QButtonGroup(self)
        self.tools = {}
        for key, letter, icon, text, tip in TOOLS:
            b = key_button(text, letter, icon, tip=tip, checkable=True, clicked=lambda k=key: self._tool(k))
            b.setFixedWidth(b.minimumWidth())
            group.addButton(b)
            self.tools[key] = b
            row.addWidget(b)
            QShortcut(QKeySequence(letter), self, lambda k=key: self._tool(k), context=Qt.ShortcutContext.WidgetWithChildrenShortcut)
        row.addStretch()

        row = QHBoxLayout()
        rows.addLayout(row)
        self.pen = QWidget()  # Farbe, Stärke, Dauer
        box = QHBoxLayout(self.pen)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(12)
        colors = Colors()
        colors.picked.connect(lambda color: self._style(color=color))
        box.addWidget(colors)
        self.width_bar = Stepper("Stärke", 2, 24, 6, "px")
        self.width_bar.changed.connect(lambda v: self._style(thickness=v))
        box.addWidget(self.width_bar)
        box.addWidget(QLabel("Zu sehen:", objectName="dim"))
        self.visible = QComboBox(toolTip="So lange bleibt die Zeichnung im Video. Feiner geht es mit den Balken unter der Zeitleiste.")
        for text, seconds in VISIBLE:
            self.visible.addItem(text, seconds)
        self.visible.setCurrentIndex(2)
        self.visible.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.visible.activated.connect(lambda _: self._style(seconds=self.visible.currentData()))
        box.addWidget(self.visible)
        row.addWidget(self.pen)

        self.area = QWidget(visible=False)  # Form des Bereichs
        box = QHBoxLayout(self.area)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(5)
        self.area_size = QLabel(objectName="dim")
        box.addWidget(self.area_size)
        for text, ratio in SHAPES:
            b = QPushButton(text)
            b.clicked.connect(lambda _=False, r=ratio: self._crop(r))
            box.addWidget(b)
        box.addWidget(QPushButton("Ganzes Bild", clicked=lambda: self._crop(None)))
        row.addWidget(self.area)
        self.short_help = QLabel("Rahmen ziehen: verschieben   ·   Mausrad: größer oder kleiner", objectName="dim", visible=False)
        row.addWidget(self.short_help)
        row.addStretch()
        for w in (self.pen, self.area, self.short_help):
            w.setFixedHeight(34)
        return rows

    def _transport(self):
        row = QHBoxLayout()
        row.setSpacing(6)
        self.play = QPushButton("\ue768", objectName="play", clicked=self.toggle, toolTip="Leertaste")
        self.play.setFixedSize(38, 34)
        self.player.playingChanged.connect(lambda on: self.play.setText("\ue769" if on else "\ue768"))
        row.addWidget(self.play)
        self.clock = QLabel()
        self.clock.setMinimumWidth(104)
        row.addWidget(self.clock)
        row.addWidget(QPushButton("Hier teilen", clicked=self.split, toolTip="Schneidet das Video an der gelben Linie in zwei Teile"))
        self.drop = QPushButton("Löschen", clicked=self.delete, toolTip="Entf: gewählten Teil oder gewählte Zeichnung löschen")
        row.addWidget(self.drop)
        self.back_button = QPushButton("\ue7a7", objectName="icon", clicked=self.undo, toolTip="Zurück (Strg+Z)")
        self.forward_button = QPushButton("\ue7a6", objectName="icon", clicked=self.redo, toolTip="Vor (Strg+Y)")
        row.addWidget(self.back_button)
        row.addWidget(self.forward_button)
        row.addStretch()
        self.replace = QPushButton("Original ersetzen", clicked=self._replace)
        self.save = QPushButton("Als neues Video speichern", objectName="primary", clicked=lambda: self._save(False))
        row.addWidget(self.replace)
        row.addWidget(self.save)
        return row

    # --- Abspielen

    def _frame(self, frame):
        if not frame.isValid() or self.jump.isActive():  # noch von der alten Stelle
            return
        if self.player.isPlaying():
            self.time = frame.startTime() / 1e6 if frame.startTime() >= 0 else self.player.position() / 1000
        self.canvas.show_frame(frame)
        self.line.follow(self.time)
        self._clock()
        if self.player.isPlaying():
            self.mixer.follow(self.time)
            self._skip()

    def _skip(self):
        """Überspringt entfernte Teile, damit die Vorschau dem fertigen Video entspricht."""
        kept = self.project.kept()
        if self.time >= kept[-1][1] - 0.02:
            self.player.pause()
        elif not any(a - 0.05 <= self.time < b for a, b in kept):
            self._jump(next(a for a, b in kept if a > self.time))

    def _clock(self):
        self.clock.setText(f"{_clock(self.time)}  /  {_clock(sum(b - a for a, b in self.project.kept()))}")

    def seek(self, t):
        """Sofort das Vorschaubild zeigen, der Player braucht für das scharfe Bild einen Moment."""
        self.time = min(max(t, 0), self.project.duration - 0.05)
        shot = self.shots.at(self.time)
        if shot:
            self.canvas.show_shot(shot)
        if shot or not self.jump.isActive():
            self.jump.start(90)
        self.line.follow(self.time)
        self._clock()

    def _jump(self, t):
        self.time = t
        self.player.setPosition(int(t * 1000))

    def toggle(self):
        if self.player.isPlaying():
            self.player.pause()
            return
        if self.time >= self.project.kept()[-1][1] - 0.1:
            self._jump(self.project.kept()[0][0])
        self.player.play()

    def _writing(self, on):
        if on:
            self.paused_by_text = self.player.isPlaying()
            self.player.pause()
        elif self.paused_by_text:
            self.paused_by_text = False
            self.player.play()

    # --- Werkzeuge

    def _tool(self, key):
        self.canvas.tool = key
        self.tools[key].setChecked(True)
        self.pen.setVisible(key != "bereich")
        self.area.setVisible(key == "bereich" and not self.project.short)
        self.short_help.setVisible(key == "bereich" and bool(self.project.short))
        self._area_text()
        self.canvas.update()

    def _style(self, color=None, thickness=None, seconds=None):
        """Gilt für neue Zeichnungen und für die gerade gewählte."""
        c, mark = self.canvas, self.canvas.selected
        if c.tool != "wahl" and seconds is None:  # sonst färbt die Farbe für den nächsten Strich den letzten um
            mark = None
        if mark:
            self._remember()
        if color:
            c.color = color
            if mark:
                mark.color = color
        if thickness:
            c.thickness = thickness
            if mark:
                mark.width = c._px()
        if seconds is not None:
            c.seconds = seconds
            if mark:
                mark.end = c._until(mark.start + mark.points[-1][2])
        if mark:
            self._changed()

    def _crop(self, ratio):
        self._remember()
        if ratio is None:
            self.project.crop = None
        self.canvas.set_shape(ratio or 0)
        self._changed()

    # --- Short

    def set_short(self, on):
        """Macht aus der Bearbeitung ein Short oder wieder ein normales Video. Schnitte, Zeichnungen und Ton bleiben."""
        p, limit = self.project, media.SHORT_MAX
        if on == bool(p.short):
            return
        p.short = media.short_start(self.canvas.base()) if on else None
        if on and p.pieces == [[0.0, p.duration, True]] and p.duration > limit:
            p.pieces[0][1] = limit  # der Nutzer verschiebt Anfang und Ende dann selbst
        elif not on and p.pieces == [[0.0, limit, True]]:
            p.pieces[0][1] = p.duration
        self.short_button.setChecked(on)
        self.side.setVisible(on)
        self.upload.setVisible(not on)  # lädt das ganze Video hoch, das wäre hier missverständlich
        self.replace.setVisible(not on)
        self._tool("bereich" if on else "stift")
        self._changed()

    def _views(self, views):
        if views != self.project.short[0]:
            self._remember()
            x, y, w, h = self.canvas.base()
            self.project.short = (views, x + w / 2, y + h / 2, w * 0.85 if views == 1 else w)
            self._changed()

    def _zoom_short(self, turn):
        if turn:
            self.line._gesture("short")
            part = self.canvas.part()
            self.canvas.set_part(part.center(), part.width() * (0.94 if turn > 0 else 1 / 0.94))  # vor: näher heran
            self.line.settled.start()

    def _area_text(self):
        x, y, w, h = self.project.crop or (0, 0, *self.size_px)
        self.area_size.setText(f"{int(w) // 2 * 2} × {int(h) // 2 * 2}")

    def _picked(self, mark):
        self.canvas.selected = self.line.selected = mark
        if mark:
            self.line.piece = None
        self.canvas.update()
        self.line.update()

    def split(self):
        i = self.project.piece(self.time)
        a, b, keep = self.project.pieces[i]
        if min(self.time - a, b - self.time) < 0.2:
            return
        self._remember()
        self.project.pieces[i:i + 1] = [[a, self.time, keep], [self.time, b, keep]]
        self.line.piece = i + 1
        self.canvas.selected = self.line.selected = None
        self._changed()

    def delete(self):
        mark, i = self.canvas.selected, self.line.piece
        if mark:
            self._remember()
            self.project.marks.remove(mark)
            self._picked(None)
        elif i is not None and (len(self.project.kept()) > 1 or not self.project.pieces[i][2]):
            self._remember()
            self.project.pieces[i][2] = not self.project.pieces[i][2]  # noch einmal löschen holt den Teil zurück
        else:
            return
        self._changed()

    # --- Zurück und Vor

    def _state(self):
        return copy.deepcopy((self.project.pieces, self.project.crop, self.project.marks, self.project.volumes, self.project.short))

    def _remember(self):
        self.undo_steps.append(self._state())
        self.redo_steps.clear()

    def _changed(self):
        if self.undo_steps and repr(self.undo_steps[-1]) == repr(self._state()):
            self.undo_steps.pop()  # nur angeklickt, nichts geändert
        self.back_button.setEnabled(bool(self.undo_steps))
        self.forward_button.setEnabled(bool(self.redo_steps))
        short = self.project.short
        fits = sum(b - a for a, b in self.project.kept()) <= media.SHORT_MAX + 0.05
        self.save.setText("Als neues Video speichern" if not short else "Short erstellen" if fits else "Short: höchstens 3 Minuten")
        self.save.setEnabled(fits if short else bool(self.undo_steps))
        if short:
            self.views[short[0]].setChecked(True)
        self.replace.setEnabled(bool(self.undo_steps))
        self.replace.setText("Original ersetzen")
        self._area_text()
        self._clock()
        self.canvas.update()
        self.line.update()

    def _go(self, source, target):
        if source:
            target.append(self._state())
            now = self.project.short
            self.project.pieces, self.project.crop, self.project.marks, self.project.volumes, short = source.pop()
            self.project.short = now and (short or now)  # Zurück schaltet nicht zwischen Short und Video um
            self.line.piece = None
            self._picked(None)
            self._changed()

    def undo(self):
        self._go(self.undo_steps, self.redo_steps)

    def redo(self):
        self._go(self.redo_steps, self.undo_steps)

    # --- Speichern und verlassen

    def _replace(self):
        if "Wirklich" in self.replace.text():
            self._save(True)
        else:
            self.replace.setText("Wirklich ersetzen?")
            self.replace.setToolTip("Das alte Video ist danach endgültig weg.")

    def _save(self, replace):
        project = copy.deepcopy(self.project)
        self.close_video()
        self.save_requested.emit(project, replace)

    def close_video(self):
        """Gibt die Datei frei, damit sie ersetzt werden kann."""
        self.shots.stop()
        self.jump.stop()
        self.player.stop()
        self.mixer.stop()
        self.sounds.stop()
        self.player.setSource(QUrl())

    def leave(self):
        if self.undo_steps:
            box = QMessageBox(QMessageBox.Icon.Question, "Aufnahmetool", "Änderungen speichern?", parent=self)
            yes = box.addButton(self.save.text(), QMessageBox.ButtonRole.AcceptRole)
            yes.setEnabled(self.save.isEnabled())
            no = box.addButton("Verwerfen", QMessageBox.ButtonRole.DestructiveRole)
            box.addButton("Abbrechen", QMessageBox.ButtonRole.RejectRole)
            box.setWindowModality(Qt.WindowModality.WindowModal)
            box.exec()
            if box.clickedButton() is yes:
                self._save(False)
                return
            if box.clickedButton() is not no:
                return
        self.close_video()
        self.back.emit()

    def hideEvent(self, e):
        self.player.pause()
        super().hideEvent(e)
