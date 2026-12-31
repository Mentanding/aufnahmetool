"""GitHub-Issues: Anmeldung, Auswahl des Repos und Absenden mit Video oder Bild.

Alles läuft über „gh“, GitHubs eigenes Programm. Nur damit lassen sich Videos an ein Issue hängen. Es merkt sich auch die
Anmeldung, geschützt in der Anmeldeinformationsverwaltung von Windows. Das Aufnahmetool sieht nie ein Passwort.
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication, QImage
from PySide6.QtWidgets import QComboBox, QCompleter, QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

import media
from capture import NO_WINDOW
from overlay import Choice

LIMIT = 9_500_000  # GitHub nimmt überall mindestens 10 MB, erst mit bezahltem Konto mehr
LABELS = {"Bug": "bug", "Änderung": "enhancement", "Anpassung": "enhancement"}
REPOS = '.[] | select(.has_issues and (.archived | not) and .permissions.push) | [.full_name, (.private | tostring)] | @tsv'


class LoggedOut(Exception):
    pass


# ---------------------------------------------------------------- gh

def _exe():
    """Zuerst das mitgelieferte, sonst das installierte."""
    base = Path(sys.executable if getattr(sys, "frozen", False) else __file__).parent
    places = [base / "gh" / "gh.exe", shutil.which("gh"), Path(os.environ.get("ProgramFiles", "")) / "GitHub CLI" / "gh.exe"]
    return str(next((p for p in places if p and Path(p).exists()), "gh"))


def _start(*args, cwd=None):
    env = {**os.environ, "GH_PROMPT_DISABLED": "1", "GH_NO_UPDATE_NOTIFIER": "1", "GH_TELEMETRY": "false", "NO_COLOR": "1"}
    try:
        return subprocess.Popen([_exe(), *map(str, args)], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, encoding="utf-8", errors="replace", env=env, cwd=cwd, creationflags=NO_WINDOW)
    except OSError:
        raise RuntimeError("GitHubs Programm „gh“ fehlt. Im fertigen Aufnahmetool ist es dabei.") from None


def _run(*args, cwd=None):
    proc = _start(*args, cwd=cwd)
    out, err = proc.communicate()
    if proc.returncode == 4 or "HTTP 401" in err or "gh auth login" in err:
        raise LoggedOut("Bitte zuerst bei GitHub anmelden.")
    return proc.returncode, out, err


def _ask(*args):
    code, out, err = _run(*args)
    if code:
        raise RuntimeError(_reason(err))
    return out


def _reason(err):
    if re.search(r"error connecting|dial tcp|no such host|timeout", err, re.I):
        return "Keine Verbindung zu GitHub."
    if "write access" in err:
        return "In diesem Repo darfst du keine Videos oder Bilder hochladen."
    return "GitHub meldet: " + (err.strip()[-300:] or "unbekannter Fehler")


class Hub(QObject):
    """Das GitHub-Konto und seine Repos."""

    changed = Signal()
    code = Signal(str)  # Einmal-Code, den man auf GitHub eintippt

    def __init__(self):
        super().__init__()
        self.user, self.repos, self.error = "", {}, ""  # repos: Name -> privat?, zuletzt benutzte zuerst
        self.busy = self.known = False  # known: schon nachgesehen, ob jemand angemeldet ist

    def refresh(self):
        if not self.busy:
            self.busy = True
            threading.Thread(target=self._load, daemon=True).start()

    def _load(self):
        try:
            user = _ask("api", "user", "--jq", ".login").strip()
            lines = _ask("api", "--paginate", "user/repos?per_page=100&sort=pushed", "--jq", REPOS).splitlines()
            self.repos = {name: private == "true" for name, private in (line.split("\t") for line in lines)}
            self.user, self.error = user, ""
        except LoggedOut:
            self.user, self.repos, self.error = "", {}, ""
        except RuntimeError as e:
            self.error = str(e)
        self.busy, self.known = False, True
        self.changed.emit()

    def login(self, job):
        proc = _start("auth", "login", "--hostname", "github.com", "--git-protocol", "https", "--web")
        job.attach(proc)
        for line in proc.stderr:
            found = re.search(r"\b[0-9A-Z]{4}-[0-9A-Z]{4}\b", line)
            if found:
                self.code.emit(found[0])
        failed = proc.wait()
        job.attach(None)
        if job.cancelled:
            raise media.Cancelled
        if failed:
            raise RuntimeError("Die Anmeldung wurde nicht abgeschlossen. Versuch es noch einmal.")
        self._load()

    def logout(self):
        _run("auth", "logout", "--hostname", "github.com", "--user", self.user)
        self.user, self.repos = "", {}
        self.changed.emit()


# ---------------------------------------------------------------- Issue anlegen

def small_video(path, out, job):
    """Kopie, die GitHub annimmt und jeder Browser abspielt: H.264, unter 10 MB. Das Original bleibt."""
    info = media.probe(path)
    if info["codec"] == "h264" and info["size"] <= LIMIT:
        shutil.copyfile(path, out)
        return
    for share in (0.94, 0.75, 0.55):  # wird es doch zu groß, nochmal mit weniger
        rate = min(LIMIT * 8 * share / max(info["duration"], 1) - 64_000, 8_000_000)
        if rate < 150_000:
            raise RuntimeError("Das Video ist zu lang für GitHub. Kürze es unter „Schneiden“ auf höchstens 4 Minuten.")
        side = 1920 if rate > 3e6 else 1600 if rate > 1.8e6 else 1280 if rate > 7e5 else 960
        media.run(["-i", path, "-map", "0:v:0", "-map", "0:a:0?",
                   "-vf", f"fps={min(30, info['fps'])},scale=w='min({side},iw)':h='min({side},ih)':force_original_aspect_ratio=decrease:"
                          "force_divisible_by=2,format=yuv420p",
                   "-c:v", "h264_nvenc", "-preset", "p6", "-tune", "hq", "-rc", "vbr", "-multipass", "fullres", "-b:v", int(rate),
                   "-maxrate", int(rate * 1.6), "-bufsize", int(rate * 2), "-g", 60, "-c:a", "aac", "-ac", 2, "-b:a", "64k",
                   "-movflags", "+faststart", out], job, info["duration"], (0.0, 0.6), "Mache das Video klein genug …")
        if out.stat().st_size <= LIMIT:
            return
    raise RuntimeError("Das Video lässt sich nicht klein genug für GitHub machen. Kürze es unter „Schneiden“.")


def _small_picture(path, folder):
    if path.stat().st_size <= LIMIT and path.suffix.lower() in (".png", ".jpg", ".jpeg"):
        return Path(shutil.copyfile(path, folder / ("bild" + path.suffix.lower())))
    out = folder / "bild.jpg"
    QImage(str(path)).save(str(out), "JPG", 90)
    return out


def create(repo, kind, title, text, shot, job):
    """Legt das Issue an und liefert seine Adresse. shot: Video, Bild oder None."""
    with tempfile.TemporaryDirectory(prefix="aufnahmetool-") as folder:
        folder, body, attach = Path(folder), text.strip(), []
        if shot:
            shot = Path(shot)
            when = datetime.fromtimestamp(shot.stat().st_mtime)
            if shot.suffix.lower() == ".mp4":
                small = folder / "video.mp4"
                small_video(shot, small, job)
            else:
                small = _small_picture(shot, folder)
            attach = ["--attach", small]
            body += f"\n\n![Aufnahme](./{small.name})\n\n<sub>Aufgenommen am {when:%d.%m.%Y um %H:%M}</sub>"
        note = folder / "text.md"
        note.write_text(body + "\n", "utf-8")
        if job.cancelled:
            raise media.Cancelled
        job.progress(0.65, "Lade zu GitHub hoch …")
        known = _run("api", "--paginate", f"repos/{repo}/labels?per_page=100", "--jq", ".[].name")[1].splitlines()
        label = ["--label", LABELS[kind]] if LABELS[kind] in known else []
        _, out, err = _run("issue", "create", "--repo", repo, "--title", f"{kind}: {title}", "--body-file", note, *label, *attach, cwd=folder)
        url = re.search(r"https://github\.com/\S+/issues/\d+", out)
        if not url:
            raise RuntimeError(_reason(err))
        return url[0]


def number(url):
    return "#" + url.rsplit("/", 1)[1]


def for_claude(repo, urls):
    """Auftrag zum Einfügen in Claude."""
    one = len(urls) == 1
    return "\n".join([f"Bitte erledige {'dieses GitHub-Issue' if one else 'diese GitHub-Issues'} in {repo}:", *urls, "",
                      f"Lesen: gh issue view NUMMER --repo {repo} --comments",
                      'Video oder Bild daraus laden: curl -L -H "Authorization: Bearer $(gh auth token)" -o DATEI LINK',
                      "Aus Videos holst du dir mit ffmpeg Einzelbilder.",
                      f"Ist {'es' if one else 'eins'} fertig, schreib kurz dazu, was du geändert hast, und schließ es: "
                      f"gh issue close NUMMER --repo {repo} --comment \"…\""])


# ---------------------------------------------------------------- Bedienteile

class RepoPicker(QWidget):
    """Anmelden, falls nötig, sonst das Repo wählen."""

    changed = Signal()

    def __init__(self, hub, run_job, repo):
        super().__init__()
        self.hub, self.run_job, self.wish, self.job, self.trouble = hub, run_job, repo, None, ""
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(5)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.name = QLabel("Repo", objectName="dim")
        self.list = Choice(editable=True, insertPolicy=QComboBox.InsertPolicy.NoInsert)
        self.list.setStyleSheet("QComboBox::drop-down{background:transparent;border:none;width:30px}")
        self.list.lineEdit().setPlaceholderText("Repo wählen oder Namen tippen …")
        self.list.completer().setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        self.list.completer().setFilterMode(Qt.MatchFlag.MatchContains)
        self.code = QLabel(textInteractionFlags=Qt.TextInteractionFlag.TextSelectableByMouse)
        self.code.setStyleSheet("font-size:22px;font-weight:700;letter-spacing:2px;color:white")
        self.enter = QPushButton("Bei GitHub anmelden", objectName="primary", clicked=self._login)
        self.go = QPushButton("Code kopieren und GitHub öffnen", objectName="primary", clicked=self._go)
        row.addWidget(self.name)
        row.addWidget(self.list, 1)
        row.addWidget(self.code)
        row.addWidget(self.go)
        row.addWidget(self.enter)
        box.addLayout(row)
        self.hint = QLabel(objectName="dim", wordWrap=True)
        box.addWidget(self.hint)
        self.list.currentTextChanged.connect(self._show)
        hub.changed.connect(self._fill)
        hub.code.connect(self._code)
        self._fill()
        hub.refresh()

    def repo(self):
        name = self.list.currentText().strip()
        return name if self.hub.user and name in self.hub.repos else ""

    def _fill(self):
        chosen = self.list.currentText() or self.wish
        self.list.blockSignals(True)
        self.list.clear()
        self.list.addItems(list(self.hub.repos))
        self.list.setCurrentIndex(-1)
        self.list.setCurrentText(chosen if chosen in self.hub.repos or not self.hub.known else "")
        self.list.blockSignals(False)
        self._show()

    def _show(self):
        inside, waiting = bool(self.hub.user), bool(self.job)
        self.name.setVisible(inside)
        self.list.setVisible(inside)
        self.enter.setVisible(self.hub.known and not inside and not waiting)
        self.enter.setText("Nochmal versuchen" if self.hub.error else "Bei GitHub anmelden")
        for w in (self.code, self.go):
            w.setVisible(waiting and bool(self.code.text()))
        color, repo = "", self.repo()
        if waiting:
            text = ("Diesen Code auf GitHub einfügen und dort zustimmen. Hier geht es dann von selbst weiter." if self.code.text()
                    else "Hole einen Code von GitHub …")
        elif not self.hub.known:
            text = "Sehe nach, ob du bei GitHub angemeldet bist …"
        elif self.hub.error:
            text = self.hub.error
        elif not inside:
            text = self.trouble or "Einmal anmelden, dann siehst du hier deine Repos."
        elif not repo:
            text = "In welches Repo soll das Issue?"
        elif self.hub.repos[repo]:
            text = "Privates Repo: Nur wer Zugriff hat, sieht das Issue."
        else:
            text, color = "Öffentliches Repo: Jeder im Internet kann Text und Aufnahme sehen.", "color:#ffc46b"
        self.hint.setStyleSheet(color)
        self.hint.setText(text)
        self.changed.emit()

    def _login(self):
        if self.hub.error:
            self.hub.refresh()
            return
        self.code.setText("")
        self.trouble = ""
        self.job = self.run_job("Anmeldung bei GitHub", self.hub.login, self._done, self._failed)
        self._show()

    def _code(self, code):
        if self.job:
            self.code.setText(code)
            self._show()

    def _go(self):
        QGuiApplication.clipboard().setText(self.code.text())
        QDesktopServices.openUrl(QUrl("https://github.com/login/device"))
        window, area = self.window(), self.screen().availableGeometry()  # Platz für den Browser, der Code bleibt sichtbar
        window.move(area.right() - window.frameGeometry().width() - 16, area.bottom() - window.frameGeometry().height() - 16)

    def _done(self, _):
        self.job = None
        self._show()

    def _failed(self, text):
        self.job, self.trouble = None, text
        self._show()

    def stop(self):
        """Das Fenster geht zu: nicht weiter auf die Anmeldung warten."""
        if self.job:
            self.job.cancel()


class SendAll(QDialog):
    """Mehrere Aufgaben auf einmal als Issues anlegen, oder nur anmelden."""

    def __init__(self, titles, picker):
        super().__init__()
        self.picker = picker
        self.setWindowTitle("GitHub")
        self.setFixedWidth(520)
        box = QVBoxLayout(self)
        box.setContentsMargins(18, 16, 18, 16)
        box.setSpacing(10)
        n = len(titles)
        box.addWidget(QLabel((f"{n} Issues anlegen" if n > 1 else "Ein Issue anlegen") if n else "Mit GitHub verbinden", objectName="head"))
        for title in titles[:8]:
            box.addWidget(QLabel(title, objectName="dim", textFormat=Qt.TextFormat.PlainText))
        if n > 8:
            box.addWidget(QLabel(f"und {n - 8} weitere", objectName="dim"))
        box.addWidget(picker)
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(QPushButton("Abbrechen" if n else "Schließen", clicked=self.reject))
        if n:
            self.send = QPushButton("Absenden", objectName="primary", clicked=self.accept, enabled=bool(picker.repo()))
            picker.changed.connect(lambda: self.send.setEnabled(bool(picker.repo())))
            row.addWidget(self.send)
        box.addLayout(row)

    def done(self, result):
        self.picker.stop()
        super().done(result)
