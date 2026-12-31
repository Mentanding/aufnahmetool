"""Aufgaben: Aufnahmen und Screenshots mit Beschreibung, jede in einem eigenen Ordner, als Todo-Liste im Menü.

In jedem Ordner liegen aufgabe.md und das Video oder Bild. Die Datei ist zugleich der Speicher der Liste: Ändert jemand
darin „Status: offen“ auf „Status: erledigt“, etwa Claude, wandert die Aufgabe hier unter „Erledigt“.
"""
import ctypes
import os
import re
import shutil
import time
from ctypes import wintypes
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QFile, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QImage, QKeySequence, QPainter, QPolygonF, QShortcut
from PySide6.QtWidgets import (QButtonGroup, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QScrollArea,
                               QVBoxLayout, QWidget)

import ui
from marks import key_button

KINDS = {"Bug": "#ff5a67", "Änderung": "#4c9bff", "Anpassung": "#ffb454"}
NOTE = "aufgabe.md"
BUG = re.compile(r"bug|fehler|kaputt|fix|quatsch|\bmist\b|springt|zittert|\bnicht (mehr )?(richtig|da|sichtbar)|(geht|gehen|funktionier\w*|klappt|lädt|öffnet)\b.{0,25}\bnicht|"
                 r"falsch|hängt|ruckel|verschwind|absturz|abgestürzt|crash|glitch", re.I)
CHANGE = re.compile(r"änder|\bstatt\b|anstatt|ersetz|austausch|umbau|\banders\b", re.I)


def guess(text):
    """Um was es wohl geht. Der Nutzer kann es im Fenster umstellen."""
    return "Bug" if BUG.search(text) else "Änderung" if CHANGE.search(text) else "Anpassung"


def headline(text):
    """Die erste Zeile als Titel."""
    line = next((s.strip() for s in text.splitlines() if s.strip()), "")
    return line if len(line) <= 70 else line[:69].rsplit(" ", 1)[0] + " …"


# ---------------------------------------------------------------- Ordner

@dataclass
class Task:
    folder: Path
    kind: str
    title: str
    text: str
    project: str
    when: str
    done: bool
    media: Path = None
    issue: str = ""  # Adresse auf GitHub


def _safe(name):
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", name).strip(" .")


def _take(media, target):
    """Verschiebt die Aufnahme in den Ordner der Aufgabe."""
    for _ in range(15):
        try:
            os.replace(media, target)
            return
        except PermissionError:
            time.sleep(0.2)
        except OSError:  # anderes Laufwerk
            shutil.copy2(media, target)
            media.unlink()
            return
    raise RuntimeError("Die Aufnahme ist gerade noch in einem anderen Programm oder im Videoeditor offen.")


def _write(folder, kind, text, facts):
    lines = [f"# {kind}: {headline(text)}", "", *(f"- {name}: {value}" for name, value in facts.items() if value), "", text.strip(), ""]
    (folder / NOTE).write_text("\n".join(lines), "utf-8")


def create(base, media, kind, text, project, title=""):
    """Legt den Ordner an und verschiebt die Aufnahme hinein. title: Titel des aufgenommenen Fensters."""
    project = _safe(project) or "Sonstiges"
    when = datetime.fromtimestamp(media.stat().st_mtime) if media else datetime.now()
    name = f"{when:%Y-%m-%d %H.%M} {kind} - {_safe(headline(text))[:60].strip(' .…')}"
    folder, n = Path(base) / project / name, 2
    while folder.exists():
        folder, n = folder.with_name(f"{name} ({n})"), n + 1
    folder.mkdir(parents=True)
    facts = {"Status": "offen", "Projekt": project, "Aufgenommen": f"{when:%d.%m.%Y %H:%M}", "Fenster": title}
    try:
        if media:
            video = media.suffix.lower() == ".mp4"
            target = folder / ("video.mp4" if video else "bild" + media.suffix.lower())
            _take(media, target)
            facts["Video" if video else "Bild"] = target.name
        _write(folder, kind, text, facts)
    except BaseException:
        if not any(folder.iterdir()):
            folder.rmdir()
        raise
    return folder


def read(folder):
    content = (folder / NOTE).read_text("utf-8")
    head = re.match(rf"#\s*(?:({'|'.join(KINDS)}):\s*)?(.*)", content)
    facts = dict(re.findall(r"^- (\w+): *(.*?)\s*$", content.split("\n\n", 2)[1] if content.count("\n\n") else content, re.M))
    body = content.split("\n\n", 2)
    media = next((f for f in (folder / facts.get("Video", "video.mp4"), folder / facts.get("Bild", "bild.png")) if f.is_file()), None)
    kind = head and head[1] or "Anpassung"
    return Task(folder, kind, head[2] if head else folder.name, body[2].strip() if len(body) > 2 else "", folder.parent.name,
                facts.get("Aufgenommen", ""), facts.get("Status", "").lower().startswith("erledigt"), media, facts.get("Issue", ""))


def read_all(base):
    """Alle Aufgaben, die neuesten zuerst."""
    found = []
    for note in Path(base).glob(f"*/*/{NOTE}"):
        try:
            found.append(read(note.parent))
        except (OSError, UnicodeDecodeError):
            pass  # wird gerade geschrieben
    return sorted(found, key=lambda t: t.folder.name, reverse=True)


def set_done(task, done):
    """Ändert nur die Zeile mit dem Status, alles andere in der Datei bleibt."""
    note = task.folder / NOTE
    content, n = re.subn(r"^- Status:.*$", f"- Status: {'erledigt' if done else 'offen'}", note.read_text("utf-8"), count=1, flags=re.M)
    if not n:
        content = content.replace("\n", f"\n\n- Status: {'erledigt' if done else 'offen'}", 1)
    note.write_text(content, "utf-8")


def set_issue(task, url):
    """Merkt sich in der Datei, unter welcher Adresse die Aufgabe auf GitHub steht."""
    note = task.folder / NOTE
    note.write_text(re.sub(r"^(- Status:.*)$", rf"\1\n- Issue: {url}", note.read_text("utf-8"), count=1, flags=re.M), "utf-8")


def update(task, kind, text):
    parts = (task.folder / NOTE).read_text("utf-8").split("\n\n", 2)
    parts[0] = f"# {kind}: {headline(text)}"
    (task.folder / NOTE).write_text("\n\n".join([*parts[:2], text.strip() + "\n"]), "utf-8")


def for_claude(tasks):
    """Text zum Einfügen in Claude, mit den Ordnern der Aufgaben."""
    one = len(tasks) == 1
    lines = [f"Bitte erledige {'diese Aufgabe' if one else 'diese Aufgaben'}. {'Im' if one else 'In jedem'} Ordner liegt eine {NOTE} mit der "
             f"Beschreibung, daneben das Video oder Bild dazu. Ist {'sie' if one else 'eine'} fertig, ändere in der {NOTE} "
             "„Status: offen“ auf „Status: erledigt“.", ""]
    return "\n".join(lines + [f"{i}. {t.kind}: {t.title}\n   {t.folder}" for i, t in enumerate(tasks, 1)])


def copy_for_claude(tasks):
    QGuiApplication.clipboard().setText(for_claude(tasks))
    return ui.Toast("Für Claude kopiert", "Jetzt in Claude mit Strg+V einfügen.")


# ---------------------------------------------------------------- Bausteine

class Picture(QWidget):
    """Vorschau der Aufnahme. Ein Klick öffnet sie."""

    def __init__(self, media, w, h):
        super().__init__()
        self.media, self.image, self.seconds = media, QImage(), 0
        self.setFixedSize(w, h)
        if media:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            self.setToolTip("Öffnen")

    def show_image(self, image, seconds=0):
        self.image, self.seconds = image, seconds
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        p.drawPixmap(0, 0, ui.rounded(self.image, w, h, self.devicePixelRatioF()))
        p.setPen(Qt.PenStyle.NoPen)
        if not self.media:
            font = p.font()
            font.setFamily(ui.ICON_FONT)
            font.setPixelSize(h // 3)
            p.setFont(font)
            p.setPen(QColor("#5b6373"))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "\ue70b")
        elif self.media.suffix.lower() == ".mp4":
            c, s = QPointF(w / 2, h / 2), h * 0.1
            p.setBrush(QColor(0, 0, 0, 150))
            p.drawEllipse(c, s * 2.1, s * 2.1)
            p.setBrush(QColor("white"))
            p.drawPolygon(QPolygonF([c + QPointF(-s * 0.7, -s), c + QPointF(-s * 0.7, s), c + QPointF(s, 0)]))
            if self.seconds:
                text = ui.clock(self.seconds)
                box = QRectF(w - 40, h - 20, 36, 16)
                p.setBrush(QColor(0, 0, 0, 180))
                p.drawRoundedRect(box, 4, 4)
                font = p.font()
                font.setPixelSize(11)
                p.setFont(font)
                p.setPen(QColor("white"))
                p.drawText(box, Qt.AlignmentFlag.AlignCenter, text)

    def mousePressEvent(self, e):
        if self.media:
            ui.open_path(self.media)
        else:
            e.ignore()


def _kind_style(color):
    return (f"QPushButton{{border:1px solid #292d37;border-radius:9px;padding:7px 12px;color:{color};font-weight:600}}"
            f"QPushButton:checked{{background:{color};color:#101216;border-color:{color}}}")


# ---------------------------------------------------------------- Fenster zum Aufschreiben

class NoteWindow(QWidget):
    """Geht nach der Aufnahme auf: Text schreiben, fertig."""

    saved = Signal(object, str, str, str)  # Aufnahme oder None, Art, Text, Projekt

    def __init__(self, media=None, project="", projects=(), task=None, text="", picker=None):
        """task: vorhandene Aufgabe ändern statt eine neue anzulegen. text: schon geschriebener Text.
        picker: Auswahl des Repos, dann wird es ein GitHub-Issue statt einer Aufgabe."""
        super().__init__(None, Qt.WindowType.Window | Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setObjectName("root")
        self.picker = picker
        self.setWindowTitle("GitHub-Issue schreiben" if picker else "Aufgabe ändern" if task else "Aufgabe schreiben")
        self.setWindowIcon(ui.app_icon())
        self.setStyleSheet(ui.STYLE)
        self.media, self.chosen, self.sure = media, bool(task), False
        ctypes.windll.user32.GetForegroundWindow.restype = wintypes.HWND
        self.before = ctypes.windll.user32.GetForegroundWindow()  # dorthin geht es danach zurück

        left = QVBoxLayout()
        left.setSpacing(7)
        self.picture = Picture(media, 256, 144)
        if media:
            image = QImage(str(media)) if media.suffix.lower() != ".mp4" else ui.frame_at(media, width=512)
            self.picture.show_image(image)
        left.addWidget(self.picture)
        self.drop = QPushButton("Ohne Aufnahme senden" if picker else "Ohne Aufnahme speichern", objectName="flat", clicked=self._without,
                                visible=bool(media and (picker or not task)))
        left.addWidget(self.drop, 0, Qt.AlignmentFlag.AlignLeft)
        left.addStretch()

        right = QVBoxLayout()
        right.setSpacing(9)
        row = QHBoxLayout()
        row.setSpacing(6)
        group = QButtonGroup(self)
        self.kinds = {}
        for kind, color in KINDS.items():
            b = self.kinds[kind] = QPushButton(kind, checkable=True, focusPolicy=Qt.FocusPolicy.NoFocus)
            b.setStyleSheet(_kind_style(color))
            b.clicked.connect(self._choose)
            group.addButton(b)
            row.addWidget(b)
        row.addStretch()
        right.addLayout(row)
        self.text = QPlainTextEdit(placeholderText="Was ist dir aufgefallen?\nDie erste Zeile wird der Titel.", tabChangesFocus=True)
        self.text.setMinimumHeight(150)
        right.addWidget(self.text, 1)
        self.title = QLabel(objectName="dim")
        right.addWidget(self.title)
        self.project = QComboBox(editable=True, visible=not task and not picker, toolTip="Unter diesem Namen landet die Aufgabe im Ordner")
        self.project.addItems(sorted({*projects, project} - {""}))
        self.project.setCurrentText(project)
        line = QHBoxLayout()
        line.setSpacing(6)
        if picker:
            right.addWidget(picker)
            picker.changed.connect(self._ready)
        elif not task:
            line.addWidget(QLabel("Projekt", objectName="dim"))
        line.addWidget(self.project, 1)
        line.addStretch()
        self.cancel = QPushButton("Abbrechen", clicked=self.close)
        self.save = key_button("Absenden" if picker else "Speichern", "Strg+Enter", name="primary", clicked=self._save)
        line.addWidget(self.cancel)
        line.addWidget(self.save)
        right.addLayout(line)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(16)
        layout.addLayout(left)
        layout.addLayout(right, 1)
        self.resize(760, 390 if picker else 330)
        for keys in ("Ctrl+Return", "Ctrl+Enter"):
            QShortcut(QKeySequence(keys), self, self._save)
        QShortcut(QKeySequence("Esc"), self, self.close)
        self.text.textChanged.connect(self._typed)
        if task:
            self.kinds[task.kind].setChecked(True)
            self.text.setPlainText(task.text)
        self._typed()
        self.first = self.text.toPlainText()
        if text:
            self.text.setPlainText(text)
        area = QGuiApplication.primaryScreen().availableGeometry()
        self.move(area.center() - self.rect().center())
        ui.dark_title(self)
        ui.bring_front(self)
        self.text.setFocus()

    def kind(self):
        return next(k for k, b in self.kinds.items() if b.isChecked())

    def _choose(self):
        self.chosen = True
        self._typed()

    def _typed(self):
        text = self.text.toPlainText()
        if not self.chosen:
            self.kinds[guess(text)].setChecked(True)
        self.title.setText(f"Titel:  {self.kind()}: {headline(text)}" if text.strip() else "Titel:  entsteht aus der ersten Zeile")
        self._ready()
        self.sure = False
        self.cancel.setText("Abbrechen")

    def _ready(self):
        self.save.setEnabled(bool(self.text.toPlainText().strip()) and (not self.picker or bool(self.picker.repo())))

    def _without(self):
        self.media = None
        self.picture.media = None
        self.picture.show_image(QImage())
        self.drop.hide()

    def _save(self):
        if self.save.isEnabled():
            self.saved.emit(self.media, self.kind(), self.text.toPlainText(),
                            self.picker.repo() if self.picker else self.project.currentText().strip())
            self.sure = True
            self.close()

    def closeEvent(self, e):
        if not self.sure and self.text.toPlainText() != self.first:
            self.sure = True
            self.cancel.setText("Text wirklich verwerfen?")
            e.ignore()
            return
        super().closeEvent(e)
        if self.picker:
            self.picker.stop()
        if self.before and self.isActiveWindow():
            ctypes.windll.user32.SetForegroundWindow(wintypes.HWND(self.before))


# ---------------------------------------------------------------- Seite im Hauptfenster

class _Row(QFrame):
    """Eine Aufgabe: abhaken, ansehen, weitergeben."""

    clicked = Signal()

    def __init__(self, task, page):
        super().__init__(objectName="task", cursor=Qt.CursorShape.PointingHandCursor, toolTip="Anklicken: Text lesen und ändern")
        self.setStyleSheet("QFrame#task{background:#15181d;border:1px solid #242832;border-radius:11px}"
                           "QFrame#task:hover{border-color:#4c9bff}")
        row = QHBoxLayout(self)
        row.setContentsMargins(9, 9, 7, 9)
        row.setSpacing(10)
        check = QPushButton("\ue73e" if task.done else "", toolTip="Wieder offen" if task.done else "Erledigt")
        check.setFixedSize(26, 26)
        check.setStyleSheet("QPushButton{font-family:'Segoe Fluent Icons';border-radius:13px;padding:0;border:2px solid #4a5262;"
                            f"background:{'#2f9e62' if task.done else 'transparent'}}}QPushButton:hover{{border-color:#4fd18b}}")
        check.clicked.connect(lambda: page.finish(task, not task.done))
        row.addWidget(check)
        self.picture = Picture(task.media, 96, 60)
        row.addWidget(self.picture)
        words = QVBoxLayout()
        words.setSpacing(3)
        line = QHBoxLayout()
        line.setSpacing(6)
        badge = QLabel(task.kind)
        badge.setStyleSheet(f"background:{'#3a404c' if task.done else KINDS[task.kind]};color:#101216;border-radius:4px;padding:1px 6px;"
                            "font-size:11px;font-weight:600")
        line.addWidget(badge)
        line.addWidget(QLabel(task.project + (f"  ·  GitHub #{task.issue.rsplit('/', 1)[-1]}" if task.issue else ""), objectName="dim"))
        line.addStretch()
        words.addLayout(line)
        title = QLabel(objectName="dim" if task.done else "head", wordWrap=True, textFormat=Qt.TextFormat.PlainText)
        title.setText(title.fontMetrics().elidedText(task.title, Qt.TextElideMode.ElideRight, 300))
        words.addWidget(title)
        words.addWidget(QLabel(task.when, objectName="dim"))
        row.addLayout(words, 1)
        icons = QGridLayout()
        icons.setSpacing(3)
        github = (("\ue8a7", "Issue auf GitHub ansehen", lambda: ui.open_url(task.issue)) if task.issue else
                  ("\ueccb", "Als GitHub-Issue senden", lambda: page.issue_wanted.emit([task])))
        for i, (sign, tip, slot) in enumerate((github, ("\ue8c8", "Für Claude kopieren", lambda: page.copy([task])),
                                               ("\ue8b7", "Ordner zeigen", lambda: ui.show_in_folder(task.media or task.folder / NOTE)),
                                               ("\ue74d", "In den Papierkorb", lambda: page.delete(task)))):
            b = QPushButton(sign, toolTip=tip)
            b.setStyleSheet("QPushButton{font-family:'Segoe Fluent Icons';font-size:13px;border:none;background:transparent;padding:0;"
                            "color:#8b92a1;border-radius:6px}QPushButton:hover{color:white;background:#2b303b}")
            b.setFixedSize(26, 26)
            b.clicked.connect(lambda _=False, s=slot: s())
            icons.addWidget(b, i // 2, i % 2)
        row.addLayout(icons)

    def mousePressEvent(self, _):
        self.clicked.emit()


class TaskPage(QWidget):
    """Todo-Liste: offene und erledigte Aufgaben."""

    new_clicked = Signal()
    issue_wanted = Signal(list)  # Aufgaben, die zu GitHub sollen

    def __init__(self, settings, shortcut):
        """shortcut: liefert den Namen der Taste, die eine Aufgabe schreibt."""
        super().__init__()
        self.settings, self.shortcut = settings, shortcut
        self.tasks, self.rows, self.previews, self.note, self.toast = [], {}, None, None, None
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 12, 0, 0)
        box.setSpacing(9)
        top = QHBoxLayout()
        top.setSpacing(6)
        group = QButtonGroup(self)
        self.open, self.done = (QPushButton(objectName="chip", checkable=True) for _ in range(2))
        for b in (self.open, self.done):
            b.setMinimumWidth(96)
            b.clicked.connect(self._fill)
            group.addButton(b)
            top.addWidget(b)
        self.open.setChecked(True)
        top.addStretch()
        top.addWidget(QPushButton("＋  Neu", clicked=self.new_clicked.emit, toolTip="Aufgabe ohne Aufnahme schreiben"))
        box.addLayout(top)
        self.scroll = QScrollArea(widgetResizable=True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        box.addWidget(self.scroll, 1)
        self.all = QPushButton("Alle offenen für Claude kopieren", objectName="primary", clicked=lambda: self.copy(self._shown()))
        self.github = QPushButton("Alle offenen zu GitHub", clicked=lambda: self.issue_wanted.emit(self._unsent()))
        both = QHBoxLayout()
        both.setSpacing(9)
        both.addWidget(self.all, 1)
        both.addWidget(self.github, 1)
        box.addLayout(both)
        self.look = QTimer(self, interval=2000, timeout=self._changed)  # Claude hakt in den Dateien ab
        self.stamp = None

    def _stamp(self):
        return sorted((str(f), f.stat().st_mtime) for f in Path(self.settings["task_dir"]).glob(f"*/*/{NOTE}"))

    def _changed(self):
        try:
            if self._stamp() != self.stamp:
                self.refresh()
        except OSError:
            pass

    def showEvent(self, e):
        super().showEvent(e)
        self.refresh()
        self.look.start()

    def hideEvent(self, e):
        super().hideEvent(e)
        self.look.stop()

    def refresh(self):
        self.tasks, self.stamp = read_all(self.settings["task_dir"]), self._stamp()
        self._fill()

    def _shown(self):
        return [t for t in self.tasks if t.done == self.done.isChecked()]

    def _unsent(self):
        """Offene Aufgaben, die noch nicht auf GitHub stehen, die ältesten zuerst."""
        return [t for t in reversed(self.tasks) if not t.done and not t.issue]

    def _fill(self):
        done = sum(t.done for t in self.tasks)
        self.open.setText(f"Offen  {len(self.tasks) - done}")
        self.done.setText(f"Erledigt  {done}")
        shown, place = self._shown(), self.scroll.verticalScrollBar().value()
        self.all.setVisible(bool(shown) and not self.done.isChecked())
        self.github.setVisible(bool(self._unsent()) and not self.done.isChecked())
        inner = QWidget()
        box = QVBoxLayout(inner)
        box.setContentsMargins(0, 0, 6, 0)
        box.setSpacing(7)
        grid = QGridLayout()
        grid.setSpacing(10)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        box.addLayout(grid)
        self.rows = {}
        for i, task in enumerate(shown[:100]):
            row = _Row(task, self)
            row.clicked.connect(lambda t=task: self.edit(t))
            grid.addWidget(row, i // 2, i % 2)
            if task.media:
                self.rows[str(task.media)] = row
        if not shown:
            box.addStretch()
            box.addWidget(QLabel("Noch nichts erledigt." if self.done.isChecked() else
                                 f"Nichts offen.\n\nNimm etwas auf oder mach einen Screenshot, drück dann {self.shortcut()} "
                                 "und schreib auf, was zu tun ist.", objectName="dim", wordWrap=True, alignment=Qt.AlignmentFlag.AlignCenter))
        box.addStretch()
        self.scroll.setWidget(inner)
        self.scroll.verticalScrollBar().setValue(place)
        files = [(str(t.media), t.media.stat().st_mtime) for t in self.tasks if t.media and t.media.exists()]
        self.previews = ui.load_previews(self.previews, sorted(files, key=lambda f: f[0] not in self.rows),
                                         ui.settings_folder / "vorschau_aufgaben",
                                         lambda path, image, seconds: path in self.rows and self.rows[path].picture.show_image(image, seconds))

    def finish(self, task, done):
        set_done(task, done)
        QTimer.singleShot(0, self.refresh)  # erst nach dem Klick, sonst verschwindet der Knopf unter der Maus

    def copy(self, tasks):
        self.toast = copy_for_claude(tasks)

    def delete(self, task):
        gone = QFile.moveToTrash(str(task.folder))
        if not (gone[0] if isinstance(gone, tuple) else gone):
            self.toast = ui.Toast("Aufgabe nicht gelöscht", "Eine Datei darin wird gerade benutzt.")
        QTimer.singleShot(0, self.refresh)

    def edit(self, task):
        self.note = NoteWindow(task.media, task=task)
        self.note.saved.connect(lambda _media, kind, text, _project: (update(task, kind, text), self.refresh()))
