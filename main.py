"""Aufnahmetool: Bildschirm aufnehmen, Screenshots machen, Videos verkleinern, Shorts erstellen, auf YouTube hochladen."""
import ctypes
import ctypes.wintypes
import io
import sys
import threading
import time
import wave
import winsound
from pathlib import Path

ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Aufnahmetool")

import numpy as np
from PySide6.QtCore import QFile, QObject, QRect, QTimer, QUrl, Signal
from PySide6.QtGui import QCursor, QDesktopServices, QGuiApplication, QImage
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

import capture
import issues
import media
import overlay
import settings as store
import tasks
import ui
import videoeditor
import youtube
from capture import Recorder
from cards import picture
from editor import Editor
from hotkeys import DELETE, PRINT, SHIFT, SPACE, WIN, Hotkeys, label
from snip import SnipOverlay, copy_image, save_original

NAME = "Aufnahmetool"


def _chime(*notes):
    """Kurzer, weicher Klang aus zwei Tönen als WAV."""
    t = np.arange(int(48000 * 0.075)) / 48000
    fade = np.minimum(1, np.minimum(t / 0.006, (t[-1] - t) / 0.05))
    pcm = (np.concatenate([np.sin(2 * np.pi * f * t) * fade for f in notes]) * 6500).astype("<i2").tobytes()
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setparams((1, 2, 48000, 0, "NONE", ""))
        w.writeframes(pcm)
    return out.getvalue()


CHIME_START, CHIME_STOP, CHIME_SNIP = _chime(660, 990), _chime(990, 660), _chime(1320)


def play(sound):
    """Spielt den Klang ab und kehrt erst danach zurück."""
    try:
        winsound.PlaySound(sound, winsound.SND_MEMORY | winsound.SND_NODEFAULT)
    except RuntimeError:  # kein Tonausgang
        pass


class App(QObject):
    chimed = Signal(object)  # Startton ist verklungen, jetzt dieses Fenster aufnehmen

    def __init__(self):
        super().__init__()
        self.settings = store.load()
        self.account = youtube.Account(store.FOLDER)
        self.keys = Hotkeys()
        self.badge = ui.RecordingBadge()
        self.frame = ui.RecordingFrame()
        self.loading = ui.Loading()
        self.loading.clicked.connect(lambda: self.show_window())
        self.watched = None     # Arbeit, die die Ladeanzeige gerade zeigt
        self.snipper = SnipOverlay(self.keys, self.settings)
        self.recorder = None
        self.shown_icon = None
        self.starting = False
        self.saving = False
        self.quitting = False
        self.active = None      # zuletzt aktives fremdes Fenster
        self.jobs = set()
        self.editors = set()
        self.dialogs = set()    # offene Dialoge
        self.titles = {}        # Aufnahme oder Screenshot -> Titel des Fensters darauf
        self.recorded_title = ""
        self.last = None        # letzte Aufnahme oder letzter Screenshot, zu dem noch keine Aufgabe gehört
        self.note_next = None  # was nach dem Speichern gleich geschrieben wird: write_task oder write_issue
        self.note = None
        self.tasks = tasks.TaskPage(self.settings, self._note_key)
        self.tasks.new_clicked.connect(lambda: self.write_task(None))
        self.tasks.issue_wanted.connect(self._send_tasks)
        self.hub = issues.Hub()
        self.window = overlay.Overlay(self.settings, self.keys, self.account, self.hub, self.tasks)

        self.keys.triggered.connect(self._hotkey)
        self.keys.quick_pressed.connect(self._quick)
        self.quick = {}         # Tasten der aktuellen Screenshot-Meldung
        self.quick_toast = None
        self.chimed.connect(self._start)
        self.snipper.done.connect(self._snipped)
        w = self.window
        w.record_clicked.connect(self._record_from_window)
        w.note_clicked.connect(lambda: self._note_hotkey(self.write_task))
        w.issue_clicked.connect(lambda: self._note_hotkey(self.write_issue))
        w.github_clicked.connect(self._github_button)
        w.snip_clicked.connect(self._snip_from_window)
        w.settings_changed.connect(self._apply)
        w.video_action.connect(self.video_action)
        w.picture_action.connect(self.picture_action)
        w.cut.edited.connect(self._save_edit)
        w.youtube_clicked.connect(self._youtube_button)
        w.preview.connect(self._preview)
        w.quit_requested.connect(self.quit)

        # normal, dazu zwei zum Blinken während der Aufnahme
        self.icons = [ui.app_icon(), ui.app_icon("#ff2d3c", 26), ui.app_icon("#5c1a20", 26)]
        self.tray = QSystemTrayIcon(self.icons[0], toolTip=NAME)
        menu = QMenu()
        menu.addAction("Öffnen", lambda: self.show_window(tray=True))
        self.tray_record = menu.addAction("Aufnahme starten", lambda: self.toggle(self.active))
        menu.addAction("Screenshot", self.snipper.start)
        menu.addSeparator()
        menu.addAction("Beenden", self.quit)
        self.menu = menu
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(lambda why: why == QSystemTrayIcon.ActivationReason.DoubleClick and self.show_window(tray=True))
        self.tray.show()

        self.tray_hint = None

        self.timer = QTimer(self, interval=200, timeout=self._tick)
        self.timer.start()
        self._apply()
        for tmp in capture.unfinished(self.settings["video_dir"]):
            self.run_job("Rette abgebrochene Aufnahme", lambda job, t=tmp: capture.finish(t), self._recorded)
        threading.Thread(target=capture.small_works, daemon=True).start()  # vorab klären, damit der Start nicht wartet

    # --- Hintergrundarbeiten

    def run_job(self, title, fn, on_success=None, on_error=None):
        job = ui.Job(title, fn)
        self.jobs.add(job)
        self.window.add_job(job)
        if on_success:
            job.succeeded.connect(on_success)
        job.failed.connect(on_error or (lambda text: text and self._error(title, text)))
        job.finished.connect(lambda: self.jobs.discard(job))
        job.start()
        return job

    def _watch(self, title, job):
        """Zeigt die Arbeit in der Ladeanzeige."""
        self.watched = job
        self.loading.begin()
        self.loading.report(title, 0.0, "")
        job.progressed.connect(lambda share, text: self.watched is job and self.loading.report(title, share, text))
        job.finished.connect(lambda: self.watched is job and self.loading.end())

    def _error(self, title, text):
        self.toast = ui.Toast(f"{title}: das hat nicht geklappt", text)

    def _preview(self, key):
        """Zeigt sofort, was eine gerade geänderte Einstellung bewirkt."""
        if key == "tray_hint":
            self._show_tray_hint("Hier sitzt das Symbol")
        elif key in ("beep", "snip_beep") and not self.recorder and not self.starting:  # sonst wäre der Ton im Video
            threading.Thread(target=play, args=(CHIME_START if key == "beep" else CHIME_SNIP,), daemon=True).start()
        elif key in ("toast_place", "toast_seconds"):
            self._toast_preview()

    def _toast_preview(self):
        self.toast = ui.Toast("So sehen deine Meldungen aus", "Zum Beispiel nach einer Aufnahme oder einem Screenshot.")

    def _show_tray_hint(self, title):
        """Zeigt mit einem Pfeil, wo das Programm zu finden ist."""
        if self.tray_hint:
            self.tray_hint.close()
        if self.settings["tray_hint"]:
            self.tray_hint = ui.TrayHint(self.tray, title, f"{label(next((c for c in self.settings['key_menu'] if c), None))} öffnet das Menü. " * any(self.settings["key_menu"])
                                         + "Das Symbol sitzt hier unten rechts neben der Uhr. Siehst du es nicht, klick auf den kleinen "
                                         "Pfeil ⌃ und zieh es neben die Uhr.\nDoppelklick darauf = öffnen, Rechtsklick = beenden.", self._no_tray_hint)

    def _no_tray_hint(self):
        self.window.hint.setChecked(False)

    def ask_autostart(self):
        """Fragt einmal, ob das Programm mit Windows starten soll. Ohne Antwort kommt die Frage beim nächsten Öffnen wieder."""
        if self.settings["autostart"] is None:
            self.question = ui.Toast("Mit Windows starten?", "Dann ist das Aufnahmetool nach dem Hochfahren sofort da. "
                                     "Ändern kannst du das in den Einstellungen.", picture("autostart"), question=True,
                                     buttons=[("Ja, mitstarten", lambda: self._autostart(True)), ("Nein", lambda: self._autostart(False))])
            self.window.autostart.toggled.connect(self.question.dismiss)  # dort beantwortet

    def _autostart(self, on):
        self.settings["autostart"] = on
        self.window.autostart.setChecked(on)
        self._apply()

    # --- Einstellungen und Shortcuts

    def _apply(self):
        store.save(self.settings)
        s = self.settings
        if s["autostart"] is not None:
            store.set_autostart(s["autostart"])
        ui.Toast.place, ui.Toast.seconds = s["toast_place"], s["toast_seconds"]
        bindings = [(name, combo) for name in ("record", "sound", "mic", "snip", "note", "issue", "menu") for combo in s[f"key_{name}"]]
        if s["two_keys"]:
            bindings += [("screen", combo) for combo in s["key_screen"]]
        if s["replace_snipping"]:
            bindings += [("snip", (WIN | SHIFT, 0x53)), ("snip", (0, PRINT))]
        self.keys.replace_windows = s["replace_snipping"]
        self.keys.set_bindings(bindings)
        if self.recorder:
            self.recorder.audio.sys.muted = not s["sound"]
            self.recorder.audio.micro.muted = not s["mic_on"]
        self._tick()

    def _hotkey(self, name):
        if name == "menu":
            if self.window.in_front() and self.window.framed == (self.settings["menu_kind"] == "fenster"):
                self.window.leave()
            else:
                self.show_window()
        elif name in ("record", "screen") and self.window.in_front():  # erst das Menü weg, dann aufnehmen
            self._without_menu(lambda: self.toggle(self.active, "bildschirm" if name == "screen" else
                                                   "fenster" if self.settings["two_keys"] else None))
        elif name == "record":
            self.toggle(capture.foreground_window(), "fenster" if self.settings["two_keys"] else None)
        elif name == "screen":
            self.toggle(None, "bildschirm")
        elif name == "snip":
            self.snipper.start()
        elif name == "note":
            self._note_hotkey(self.write_task)
        elif name == "issue":
            self._note_hotkey(self.write_issue)
        else:
            key = {"sound": "sound", "mic": "mic_on"}[name]
            self.settings[key] = not self.settings[key]
            self._apply()

    # --- Aufnahme

    def toggle(self, window, source=None):
        """source: „fenster“ oder „bildschirm“, sonst gilt die Auswahl im Menü."""
        if self.saving or self.starting:
            return
        if self.recorder:
            self.stop()
            return
        if (source or self.settings["source"]) == "bildschirm":
            window = None
        self._hold(True)
        if self.settings["beep"]:  # erst der Ton, dann die Aufnahme: So ist er nicht im Video
            self.starting = True
            threading.Thread(target=lambda: (play(CHIME_START), self.chimed.emit(window)), daemon=True).start()
        else:
            self._start(window)

    def _start(self, window):
        self.starting = False
        s = self.settings
        if window and not ctypes.windll.user32.IsWindow(ctypes.wintypes.HWND(window.hwnd)):
            window = None
        try:
            self.recorder = Recorder(window, s["chrome"], s["fps"], s["video_dir"], s["mic"],
                                     not s["sound"], not s["mic_on"], s["auto_compress"])
        except OSError as e:
            self._error("Aufnahme starten", str(e))
            self._hold(False)
            return
        front = window or self.active
        self.recorded_title = front.title if front else ""
        self.badge.begin(self._badge_area(), s["corner"])
        self.tray_record.setText("Aufnahme stoppen")
        self.timer.setInterval(50)  # Größenwechsel wie F11 schnell bemerken
        self._tick()

    def _badge_area(self):
        """Wo die Anzeige hingehört: ins aufgenommene Fenster, sonst (minimiert, winzig, ganzer Bildschirm) auf den Bildschirm."""
        target = self.recorder.target
        if not target:
            return QGuiApplication.primaryScreen().geometry()
        area = self._on_screen(target.hwnd, *capture._client_rect(target.hwnd))
        return area if area.width() >= 200 and area.height() >= 80 else self._screen_of(target.hwnd).geometry()

    def _place_frame(self):
        """Roter Rahmen um genau das, was aufgenommen wird, in Chrome also nur um den gewählten Ausschnitt."""
        target = self.recorder.target
        if not target:
            area = self._badge_area()
        else:
            l, t, r, b = capture._client_rect(target.hwnd)
            if len(self.recorder.regions) == 1:
                x, y, w, h = self.recorder.regions[0]
                l, t, r, b = l + x, t + y, l + x + w, t + y + h
            area = self._on_screen(target.hwnd, l, t, r, b)
        if self.settings["frame"] and area.width() > 20 and area.height() > 20:
            self.frame.place(area, target and target.hwnd)
        else:  # abgeschaltet oder Fenster minimiert
            self.frame.hide()

    def _on_screen(self, hwnd, l, t, r, b):
        """Rechnet Bildschirmpixel in Qt-Koordinaten um und schneidet auf den Bildschirm zu."""
        screen = self._screen_of(hwnd)
        g, dpr = screen.geometry(), screen.devicePixelRatio()
        return QRect(round(g.left() + (l - g.left()) / dpr), round(g.top() + (t - g.top()) / dpr),
                     round((r - l) / dpr), round((b - t) / dpr)).intersected(g)

    @staticmethod
    def _screen_of(hwnd):
        l, t, r, b = capture._rect(hwnd)
        for screen in QGuiApplication.screens():
            g, dpr = screen.geometry(), screen.devicePixelRatio()
            if g.left() <= (l + r) / 2 / dpr <= g.right() and g.top() <= (t + b) / 2 / dpr <= g.bottom():
                return screen
        return QGuiApplication.primaryScreen()

    def stop(self):
        recorder, self.recorder, self.saving = self.recorder, None, True
        beep = self.settings["beep"]
        self.badge.end()
        self.frame.hide()
        self.shown_icon = None
        self.tray.setIcon(self.icons[0])
        self.tray_record.setText("Aufnahme starten")
        self.timer.setInterval(200)

        def work(job):
            job.progress(0.2, "wird gespeichert")
            recorder.stop(lambda: beep and threading.Thread(target=play, args=(CHIME_STOP,)).start())
            job.progress(0.5, "wird gespeichert")
            return capture.finish(recorder.tmp, lambda share: job.progress(0.3 + 0.6 * share, "wird gespeichert"))

        job = self.run_job("Aufnahme", work, self._recorded)
        self.loading.pause(False)
        self._watch("Aufnahme wird gespeichert", job)
        job.finished.connect(self._saved)
        self._tick()

    def _saved(self):
        self.saving, self.note_next = False, None
        self._tick()
        if self.quitting:
            self.quit()
            return
        self._hold(False)

    def _recorded(self, path):
        self.window.refresh_videos()
        self.last = path
        self.titles[path] = self.recorded_title
        if self.note_next:
            self.note_next(path)
            return
        info = media.probe(path)
        self.toast = ui.Toast("Aufnahme gespeichert",
                              f"{path.name}\n{ui.clock(info['duration'])}  ·  {ui.human_size(info['size'])}",
                              ui.frame_at(path), on_click=lambda: self.video_action("edit", str(path)), first=self._note_button(path),
                              buttons=[(text, lambda a=a: self.video_action(a, str(path))) for text, a in
                                       (("Bearbeiten", "edit"), ("YouTube", "youtube"), ("Short", "short"), ("Issue", "issue"), ("Ordner", "folder"))])

    def _hold(self, on):
        """Während einer Aufnahme hat sie die Grafikkarte für sich allein."""
        self.loading.pause(on)
        for job in self.jobs:
            job.hold(on)

    def _tick(self):
        self._watch_quick()
        seconds = 0
        if self.recorder:
            seconds = time.time() - self.recorder.started
            self.badge.time = ui.clock(seconds)
            self.badge.sound = self.settings["sound"]
            self.badge.mic = self.recorder.audio.mic_open and self.settings["mic_on"]
            if not self.recorder.tick():
                self.stop()  # aufgenommenes Fenster wurde geschlossen
                return
            self.badge.place(self._badge_area(), self.settings["corner"])  # wandert mit dem Fenster mit
            self._place_frame()
            icon = self.icons[1 + int(seconds / 0.6) % 2]
            if icon is not self.shown_icon:
                self.shown_icon = icon
                self.tray.setIcon(icon)
        else:
            self.active = capture.foreground_window() or self.active
        if self.window.isVisible():
            self.window.update_state(bool(self.recorder), self.saving, seconds, self.recorder.target if self.recorder else self.active)

    # --- Videos

    def video_action(self, action, path):
        name = Path(path).name
        if action in ("edit", "short"):
            if self.window.cut.unsaved():  # erst zeigen, worum es bei der Frage geht
                self.show_window(overlay.CUT)
            try:
                if self.window.cut.open(path, action == "short"):
                    self.show_window(overlay.CUT)
            except (RuntimeError, KeyError, ValueError) as e:
                self._error(name, str(e))
        elif action == "folder":
            self.window.step_aside()
            ui.show_in_folder(path)
        elif action == "note":
            self.write_task(Path(path))
        elif action == "issue":
            self.write_issue(Path(path))
        elif action == "compress":
            self.run_job("Verkleinern", lambda job: media.compress(path, job), lambda r: self._compressed(path, r))
        elif action == "youtube":
            self.upload(path)

    def _save_edit(self, path, project, replace):
        short = bool(project.short)
        job = self.run_job("Short" if short else "Bearbeiten", lambda job: videoeditor.export(path, project, replace, job),
                           self._short_done if short else lambda out: self._edit_done(out, path))
        if replace:
            self.window.cut.busy.add(path)
            job.finished.connect(lambda: self.window.cut.busy.discard(path))
        self._watch("Short wird erstellt" if short else "Video wird erstellt", job)

    def _edit_done(self, path, source):
        self.window.refresh_videos()
        self.last = path
        self.titles[path] = self.titles.get(Path(source), "")
        info = media.probe(path)
        self.toast = ui.Toast("Bearbeitetes Video gespeichert", f"{path.name}\n{ui.clock(info['duration'])}  ·  {ui.human_size(info['size'])}",
                              ui.frame_at(path), on_click=lambda: ui.open_path(path),
                              buttons=[("YouTube", lambda: self.upload(path)), ("Ordner", lambda: ui.show_in_folder(path))])

    def _compressed(self, original, r):
        self.window.refresh_videos()
        saved = f"{ui.human_size(r['before'])} → {ui.human_size(r['after'])}  (−{100 - 100 * r['after'] / r['before']:.0f} %)"
        done = lambda note: self._compress_done(r["path"], f"{saved}\n{note}")

        def delete():
            try:
                Path(original).unlink()
            except OSError:
                done("Das Original wird gerade benutzt und wurde nicht gelöscht.")
                return
            self.window.refresh_videos()
            done(f"Original gelöscht, {ui.human_size(r['before'])} frei.")

        self.question = ui.Toast("Original behalten?",
                                 f"Verkleinert: {saved}\nKein sichtbarer Unterschied. Löschen ist endgültig.",
                                 ui.frame_at(r["path"]), on_click=lambda: ui.open_path(r["path"]), question=True,
                                 buttons=[("Original löschen", delete), ("Original behalten", lambda: done("Das Original bleibt erhalten."))])

    def _compress_done(self, path, text):
        self.toast = ui.Toast("Video verkleinert", text, ui.frame_at(path), on_click=lambda: ui.open_path(path),
                              buttons=[("YouTube", lambda: self.upload(path)), ("Ordner", lambda: ui.show_in_folder(path))])

    def _short_done(self, path):
        self.window.refresh_videos()
        self.toast = ui.Toast("Short fertig", path.name, ui.frame_at(path), on_click=lambda: ui.open_path(path),
                              buttons=[("YouTube", lambda: self.upload(path)), ("Ordner", lambda: ui.show_in_folder(path))])

    def _open(self, dialog, on_accept):
        """Zeigt einen Dialog, ohne den Rest zu sperren: Screenshots, Meldungen und Aufnahme gehen weiter."""
        self.window.step_aside()
        dialog.setStyleSheet(ui.STYLE + (ui.UPLOAD_STYLE if isinstance(dialog, ui.UploadDialog) else ""))
        ui.dark_title(dialog)
        self.dialogs.add(dialog)
        dialog.accepted.connect(on_accept)
        dialog.finished.connect(lambda _: self.dialogs.discard(dialog))
        dialog.show()
        dialog.activateWindow()

    # --- YouTube

    def connect_youtube(self, then=lambda: None):
        for dialog in list(self.dialogs):
            if isinstance(dialog, ui.YouTubeSetup):  # schon offen: durch ein neues ersetzen
                dialog.reject()
        self._open(ui.YouTubeSetup(self.account, self.run_job), lambda: (self.window.refresh_youtube(), then()))

    def _youtube_button(self):
        if self.account.logged_in:
            self.account.logout()
            self.window.refresh_youtube()
        else:
            self.connect_youtube()

    def upload(self, path):
        if not self.account.logged_in:
            self.connect_youtube(lambda: self.upload(path))
            return
        dialog = ui.UploadDialog(path, self.settings, self.account.channel)
        self._open(dialog, lambda: self._start_upload(path, dialog))

    def _start_upload(self, path, dialog):
        self._apply()
        meta, thumbnail = dialog.result_data
        short = media.is_short(media.probe(path))
        self.run_job("YouTube", lambda job: youtube.upload(self.account, path, meta, thumbnail, job),
                     lambda r: self._uploaded(meta["snippet"]["title"], *r, short))

    def _uploaded(self, title, video, note, short):
        url = QUrl(f"https://www.youtube.com/shorts/{video}" if short else f"https://youtu.be/{video}")
        if short:
            note = "YouTube verarbeitet das Short noch. Bis dahin kann es in Studio unter „Videos“ stehen, danach unter „Shorts“." + (
                f"\n{note}" if note else "")
        studio = QUrl(f"https://studio.youtube.com/video/{video}/edit")
        self.toast = ui.Toast("Short auf YouTube hochgeladen" if short else "Auf YouTube hochgeladen", title + (f"\n{note}" if note else ""),
                              buttons=[("Ansehen", lambda: QDesktopServices.openUrl(url)),
                                       ("Link kopieren", lambda: QGuiApplication.clipboard().setText(url.toString())),
                                       ("In Studio öffnen", lambda: QDesktopServices.openUrl(studio))])

    # --- Screenshots

    def _snip_from_window(self):
        self._without_menu(self.snipper.start)

    def _snipped(self, image, app):
        if self.settings["snip_beep"] and not self.recorder:  # sonst wäre der Ton im Video
            threading.Thread(target=play, args=(CHIME_SNIP,), daemon=True).start()
        store.save(self.settings)  # Modus und Mausrad-Stufe fürs nächste Mal
        copied = copy_image(image)
        try:
            path = save_original(image, self.settings["picture_dir"], app)
        except OSError as e:
            self._error("Screenshot speichern", str(e))
            return
        front = capture.foreground_window() or self.active
        self.titles[path] = front.title if front and app in (front.app, "Ausschnitt", "Bildschirm") else ""
        self._picture_toast("Screenshot", path, image, copied)

    def _picture_toast(self, title, path, image, copied):
        self.last = path
        self.window.refresh_pictures()
        state = "✓ In der Zwischenablage, einfügen mit Strg+V" if copied else "✗ Nicht in der Zwischenablage! Ein anderes Programm blockiert sie."
        actions = [("Bearbeiten", lambda: self.edit(path), "Leertaste"), ("Löschen", lambda: self._delete_picture(path), "Entf"),
                   ("Ordner", lambda: ui.show_in_folder(path), "P")]
        buttons = [*actions, ("Issue", lambda: self.write_issue(path))]
        if not copied:
            buttons.insert(0, ("Nochmal kopieren", lambda: self._picture_toast(title, path, image, copy_image(image))))
        self.toast = self.quick_toast = ui.Toast(f"{title}  ·  {image.width()} × {image.height()}", state, image, buttons,
                                                 on_click=lambda: self.edit(path), first=self._note_button(path))
        self.quick = {key: action for key, (_, action, _) in zip("edp", actions)}
        ctypes.windll.user32.GetAsyncKeyState(1)  # frühere Klicks vergessen
        self.keys.quick = {SPACE: "e", DELETE: "d", 0x50: "p"}

    def _quick(self, name):
        """Taste zur Screenshot-Meldung. Leer: Es wurde etwas anderes getippt, dann gelten die Tasten nicht mehr."""
        toast, self.quick_toast = self.quick_toast, None
        if not toast or not toast.isVisible():
            return
        if name:
            toast.dismiss()
            self.quick[name]()
        else:
            toast.release_keys()

    def _watch_quick(self):
        """Nimmt die Tasten zurück, wenn die Meldung weg ist oder woanders geklickt wurde."""
        if not self.quick_toast:
            return
        toast = self.quick_toast
        clicked = ctypes.windll.user32.GetAsyncKeyState(1) & 0x8001
        if not toast.isVisible() or toast.leaving or clicked and not toast.geometry().contains(QCursor.pos()):
            self.keys.quick = {}
            self._quick("")

    def _delete_picture(self, path):
        gone = QFile.moveToTrash(str(path))
        ok = gone[0] if isinstance(gone, tuple) else gone
        self.window.refresh_pictures()
        self.toast = ui.Toast("Screenshot gelöscht" if ok else "Screenshot nicht gelöscht",
                              "Er liegt im Papierkorb." if ok else "Die Datei wird gerade benutzt.")

    def picture_action(self, action, path):
        """Knöpfe auf der Seite „Screenshots“."""
        path = Path(path)
        if not path.exists():
            self.window.refresh_pictures()
        elif action == "edit":
            self.edit(path)
        elif action == "note":
            self.write_task(path)
        elif action == "issue":
            self.write_issue(path)
        elif action == "folder":
            self.window.step_aside()
            ui.show_in_folder(path)
        elif action == "delete":
            self._delete_picture(path)
        elif action == "copy":
            copied = copy_image(image := QImage(str(path)))
            self.toast = ui.Toast("Kopiert" if copied else "Nicht kopiert",
                                  "Einfügen mit Strg+V" if copied else "Ein anderes Programm blockiert die Zwischenablage.", image)

    def edit(self, path):
        self.window.step_aside()
        for editor in self.editors:
            if editor.path == Path(path):
                ui.bring_front(editor)
                return
        editor = Editor(path)
        editor.setStyleSheet(ui.STYLE + "Editor{background:#101216}")
        editor.setWindowIcon(ui.app_icon())
        ui.dark_title(editor)
        self.editors.add(editor)
        editor.destroyed.connect(lambda: self.editors.discard(editor))

        def finished(out, copied):
            self.titles[Path(out)] = self.titles.get(Path(path), "")
            self._picture_toast("Bearbeitet", out, QImage(str(out)), copied)

        editor.finished.connect(finished)
        ui.bring_front(editor)

    # --- Aufgaben

    def _note_key(self):
        return label(next((c for c in self.settings["key_note"] if c), None))

    def _note_button(self, path):
        """Knopf in der Meldung, wenn die Aufnahme aus einem bekannten Spiel oder Projekt stammt."""
        project = store.project_of(self.settings, self.titles.get(path, ""))
        key = self._note_key() if any(self.settings["key_note"]) else ""
        return project and (f"Aufgabe für {project} schreiben", lambda: self.write_task(path), key)

    def _note_hotkey(self, write):
        """Aufgabe oder Issue zur letzten Aufnahme. Läuft noch eine, wird sie erst beendet."""
        if self.recorder or self.saving:
            self.note_next = write
            if self.recorder:
                self.stop()
        elif not self.starting:
            write(self.last if self.last and self.last.exists() else None)

    def write_task(self, media, text=""):
        """Öffnet das Fenster zum Aufschreiben. Das Projekt ergibt sich aus dem aufgenommenen Fenster."""
        if self.note:
            ui.bring_front(self.note)
            return
        if ui.Toast.current and ui.Toast.current.isVisible():
            ui.Toast.current.dismiss()
        title = store.window_name(self.titles.get(media, ""))
        known = {t.name for t in Path(self.settings["task_dir"]).glob("*") if t.is_dir()} | set(self.settings["projects"].values())
        project = store.project_of(self.settings, title)
        if not project and media and media.suffix == ".mp4" and media.parent.name != "Chrome":
            project = media.parent.name
        if not project and not title:  # unbekannt, woher: vermutlich geht es am selben Projekt weiter
            project = next((t.project for t in tasks.read_all(self.settings["task_dir"])), "")
        self.note = tasks.NoteWindow(media, project, known, text=text)
        self.note.destroyed.connect(lambda: setattr(self, "note", None))
        self.note.saved.connect(lambda media, kind, text, name: self._save_task(media, kind, text, name, title, project))

    def _save_task(self, media, kind, text, name, title, guessed):
        if title and name and name != guessed:  # beim nächsten Mal von selbst erkennen
            self.settings["projects"][title] = name
            store.save(self.settings)
        if media and media == self.last:
            self.last = None
        self.run_job("Aufgabe", lambda job: tasks.create(self.settings["task_dir"], media, kind, text, name, title), self._task_saved,
                     lambda error: (self._error("Aufgabe speichern", error), self.write_task(media, text)))

    def _task_saved(self, folder):
        self.window.refresh_videos()
        self.window.refresh_pictures()
        self.tasks.refresh()
        task = tasks.read(folder)
        show = lambda: self.show_window(overlay.TASKS)
        self.toast = ui.Toast("Aufgabe gespeichert", f"{task.kind}: {task.title}", on_click=show,
                              buttons=[("Für Claude kopieren", lambda: self.tasks.copy([task])), ("Alle Aufgaben", show),
                                       ("Ordner", lambda: ui.show_in_folder(folder / tasks.NOTE))])

    # --- GitHub

    def _picker(self):
        return issues.RepoPicker(self.hub, self.run_job, self.settings["issue_repo"])

    def _github_button(self):
        if self.hub.user:
            self.run_job("Abmelden", lambda job: self.hub.logout())
        else:
            self._open(issues.SendAll([], self._picker()), lambda: None)

    def write_issue(self, media, text="", task=None):
        """Öffnet das Fenster zum Aufschreiben, der Text geht als Issue zu GitHub. Die Aufnahme bleibt, wo sie ist."""
        if self.note:
            ui.bring_front(self.note)
            return
        if ui.Toast.current and ui.Toast.current.isVisible():
            ui.Toast.current.dismiss()
        self.window.step_aside()
        self.note = tasks.NoteWindow(media, task=task, text=text, picker=self._picker())
        self.note.destroyed.connect(lambda: setattr(self, "note", None))
        self.note.saved.connect(lambda media, kind, text, repo: self._send_issue(media, kind, text, repo, task))

    def _send_issue(self, media, kind, text, repo, task):
        title = tasks.headline(text)

        def work(job):
            url = issues.create(repo, kind, title, text, media, job)
            if task:
                tasks.set_issue(task, url)
            return url

        self._keep_repo(repo)
        self.run_job("GitHub-Issue", work, lambda url: self._issues_done(repo, [url], f"{kind}: {title}"),
                     lambda error: (self._error("GitHub-Issue", error), self.write_issue(media, text, task)))

    def _send_tasks(self, chosen):
        if len(chosen) == 1:
            self.write_issue(chosen[0].media, task=chosen[0])
            return
        dialog = issues.SendAll([f"{t.kind}: {t.title}" for t in chosen], self._picker())
        self._open(dialog, lambda: self._send_all(chosen, dialog.picker.repo()))

    def _send_all(self, chosen, repo):
        def work(job):
            urls = []
            for task in chosen:
                try:
                    urls.append(issues.create(repo, task.kind, task.title, task.text, task.media, job))
                except (RuntimeError, OSError, issues.LoggedOut) as e:
                    raise RuntimeError(f"{len(urls)} von {len(chosen)} Issues sind angelegt, dann ging es nicht weiter. {e}") from None
                tasks.set_issue(task, urls[-1])
            return urls

        self._keep_repo(repo)
        self.run_job(f"{len(chosen)} GitHub-Issues", work, lambda urls: self._issues_done(repo, urls, ""))

    def _keep_repo(self, repo):
        self.settings["issue_repo"] = repo
        store.save(self.settings)

    def _issues_done(self, repo, urls, title):
        self.tasks.refresh()
        one = len(urls) == 1
        look = lambda: ui.open_url(urls[0] if one else f"https://github.com/{repo}/issues")
        copy = lambda: QApplication.clipboard().setText(issues.for_claude(repo, urls))
        self.toast = ui.Toast(f"Issue {issues.number(urls[0])} ist auf GitHub" if one else f"{len(urls)} Issues sind auf GitHub",
                              "\n".join(filter(None, (title, repo))), on_click=look, buttons=[("Für Claude kopieren", copy), ("Ansehen", look)])

    # --- Programm

    def show_window(self, page=None, tray=False):
        """Öffnet das Menü, auf Wunsch gleich auf einer bestimmten Seite. tray: über das Symbol, nicht über die Taste."""
        self._tick()
        kind = self.settings["menu_kind"]
        framed = kind == "fenster" or kind == "beides" and tray
        if page is not None and self.window.isVisible() and not self.window.leaving:
            framed = self.window.framed  # nur die Seite wechseln
        self.window.open(self.recorder.target if self.recorder else self.active, page, bool(self.recorder), framed)
        self._tick()

    def _without_menu(self, action):
        """Blendet das Menü aus und macht dann weiter, damit es nicht mit im Bild ist."""
        self.window.vanish()
        QTimer.singleShot(250, action)

    def _record_from_window(self):
        if self.recorder:
            self.stop()
        else:
            self._without_menu(lambda: self.toggle(self.active))

    def quit(self):
        if self.window.cut.unsaved():  # im Overlay liegt noch eine angefangene Bearbeitung
            self.show_window(overlay.CUT)
            self.window.cut.editor.leave()
            if self.window.cut.editor or self.jobs:
                return
        self.quitting = True
        if self.recorder:
            self.stop()  # erst fertig speichern, _saved beendet dann
            return
        if self.saving:
            return
        for job in list(self.jobs):
            job.cancel()
        for job in list(self.jobs):
            job.wait(5000)
        self.keys.close()
        self.tray.hide()
        QApplication.exit()  # quit() bricht ab, weil das offene Fenster sich beim Schließen nur versteckt


def main():
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName(NAME)
    app.setWindowIcon(ui.app_icon())
    app.setStyle("Fusion")
    app.setPalette(ui.dark_palette())
    app.setStyleSheet(ui.STYLE)

    probe = QLocalSocket()
    probe.connectToServer(NAME)
    if probe.waitForConnected(300):  # läuft schon: nur dessen Fenster zeigen
        return 0
    server = QLocalServer()
    QLocalServer.removeServer(NAME)
    server.listen(NAME)

    first = not store.FILE.exists()  # allererster Start: App() legt die Datei an
    tool_app = App()
    server.newConnection.connect(lambda: (server.nextPendingConnection().close(), tool_app.show_window(tray=True)))
    if "--hintergrund" not in sys.argv:
        if first or not tool_app.settings["start_hidden"]:
            tool_app.show_window(tray=True)
        QTimer.singleShot(900, lambda: (tool_app._show_tray_hint("Das Aufnahmetool läuft"), tool_app.ask_autostart()))
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
