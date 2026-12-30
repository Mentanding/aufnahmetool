"""Aufnahmetool: Bildschirm aufnehmen, Screenshots machen, Videos verkleinern, Shorts erstellen, auf YouTube hochladen."""
import ctypes
import ctypes.wintypes
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Aufnahmetool")

from PySide6.QtCore import QObject, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication, QImage
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

import capture
import media
import settings as store
import ui
import youtube
from capture import NO_WINDOW, Recorder, tool
from editor import Editor
from hotkeys import PRINT, SHIFT, WIN, Hotkeys
from snip import SnipOverlay, copy_image, save_original

NAME = "Aufnahmetool"


def first_frame(path):
    """Vorschaubild eines Videos."""
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "bild.png"
        subprocess.run([tool("ffmpeg"), "-v", "error", "-i", str(path), "-frames:v", "1", "-vf", "scale=320:-2", str(out)],
                       creationflags=NO_WINDOW, stdin=subprocess.DEVNULL)
        return QImage(str(out))


class App(QObject):
    def __init__(self):
        super().__init__()
        self.settings = store.load()
        self.account = youtube.Account(store.FOLDER)
        self.keys = Hotkeys()
        self.window = ui.MainWindow(self.settings, self.keys, self.account)
        self.badge = ui.RecordingBadge()
        self.snipper = SnipOverlay(self.keys, self.settings)
        self.recorder = None
        self.saving = False
        self.quitting = False
        self.active = None      # zuletzt aktives fremdes Fenster
        self.jobs = set()
        self.editors = set()
        self.dialogs = set()    # offene Dialoge

        self.keys.triggered.connect(self._hotkey)
        self.snipper.done.connect(self._snipped)
        w = self.window
        w.record_clicked.connect(lambda: self.toggle(self.active))
        w.snip_clicked.connect(self._snip_from_window)
        w.settings_changed.connect(self._apply)
        w.video_action.connect(self.video_action)
        w.youtube_clicked.connect(self._youtube_button)
        w.toast_preview.connect(self._toast_preview)
        w.quit_requested.connect(self.quit)

        self.tray = QSystemTrayIcon(ui.app_icon(), toolTip=NAME)
        menu = QMenu()
        menu.addAction("Öffnen", self.show_window)
        self.tray_record = menu.addAction("Aufnahme starten", lambda: self.toggle(self.active))
        menu.addAction("Screenshot", self.snipper.start)
        menu.addSeparator()
        menu.addAction("Beenden", self.quit)
        self.menu = menu
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(lambda why: why == QSystemTrayIcon.ActivationReason.Trigger and self.show_window())
        self.tray.show()

        self.tray_hint = None
        w.closed.connect(lambda: self._show_tray_hint("Läuft im Hintergrund weiter"))

        self.timer = QTimer(self, interval=200, timeout=self._tick)
        self.timer.start()
        self._apply()
        for tmp in capture.unfinished(self.settings["video_dir"]):
            self.run_job("Rette abgebrochene Aufnahme", lambda job, t=tmp: capture.finish(t), self._recorded)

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

    def _error(self, title, text):
        self.toast = ui.Toast(f"{title}: das hat nicht geklappt", text)

    def _toast_preview(self):
        self.toast = ui.Toast("So sehen deine Meldungen aus", "Zum Beispiel nach einer Aufnahme oder einem Screenshot.")

    def _show_tray_hint(self, title):
        """Zeigt mit einem Pfeil, wo das Programm nach dem Schließen des Fensters zu finden ist."""
        if self.tray_hint:
            self.tray_hint.close()
        if self.settings["tray_hint"]:
            self.tray_hint = ui.TrayHint(self.tray, title, "Das Symbol sitzt hier unten rechts neben der Uhr, auch wenn du das Fenster "
                                         "schließt. Siehst du es nicht, klick auf den kleinen Pfeil ⌃ und zieh es neben die Uhr.\n"
                                         "Klick darauf = öffnen, Rechtsklick = beenden.", self._no_tray_hint)

    def _no_tray_hint(self):
        self.window.hint.setChecked(False)

    # --- Einstellungen und Shortcuts

    def _apply(self):
        store.save(self.settings)
        s = self.settings
        ui.Toast.place, ui.Toast.seconds = s["toast_place"], s["toast_seconds"]
        bindings = [(name, combo) for name in ("record", "sound", "mic", "snip") for combo in s[f"key_{name}"]]
        if s["replace_snipping"]:
            bindings += [("snip", (WIN | SHIFT, 0x53)), ("snip", (0, PRINT))]
        self.keys.set_bindings(bindings)
        if self.recorder:
            self.recorder.audio.sys.muted = not s["sound"]
            self.recorder.audio.micro.muted = not s["mic_on"]
        self._tick()

    def _hotkey(self, name):
        if name == "record":
            self.toggle(capture.foreground_window())
        elif name == "snip":
            self.snipper.start()
        else:
            key = {"sound": "sound", "mic": "mic_on"}[name]
            self.settings[key] = not self.settings[key]
            self._apply()

    # --- Aufnahme

    def toggle(self, window):
        if self.saving:
            return
        if self.recorder:
            self.stop()
            return
        s = self.settings
        if window and not ctypes.windll.user32.IsWindow(ctypes.wintypes.HWND(window.hwnd)):
            window = None
        try:
            self.recorder = Recorder(window if s["source"] == "fenster" else None, s["chrome"], s["fps"], s["video_dir"], s["mic"],
                                     not s["sound"], not s["mic_on"])
        except OSError as e:
            self._error("Aufnahme starten", str(e))
            return
        self.badge.begin(QGuiApplication.primaryScreen() if not window else self._screen_of(window.hwnd), s["corner"])
        self.tray.setIcon(ui.app_icon(True))
        self.tray_record.setText("Aufnahme stoppen")
        self.timer.setInterval(50)  # Größenwechsel wie F11 schnell bemerken
        self._tick()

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
        self.badge.end()
        self.tray.setIcon(ui.app_icon())
        self.tray_record.setText("Aufnahme starten")
        self.timer.setInterval(200)

        def work(job):
            job.progress(0.2, "wird gespeichert")
            recorder.stop()
            job.progress(0.5, "wird gespeichert")
            return capture.finish(recorder.tmp, lambda share: job.progress(0.3 + 0.6 * share, "wird gespeichert"))

        job = self.run_job("Aufnahme", work, self._recorded)
        job.finished.connect(self._saved)
        self._tick()

    def _saved(self):
        self.saving = False
        self._tick()
        if self.quitting:
            self.quit()

    def _recorded(self, path):
        info = media.probe(path)
        self.window.refresh_videos()
        self.toast = ui.Toast("Aufnahme gespeichert", f"{path.name}\n{ui.clock(info['duration'])}  ·  {ui.human_size(info['size'])}",
                              first_frame(path), on_click=lambda: ui.open_path(path),
                              buttons=[(text, lambda a=a: self.video_action(a, str(path))) for text, a in
                                       (("YouTube", "youtube"), ("Verkleinern", "compress"), ("Short", "short"), ("Ordner", "folder"))])

    def _tick(self):
        seconds = 0
        if self.recorder:
            seconds = time.time() - self.recorder.started
            self.badge.time = ui.clock(seconds)
            self.badge.sound = self.settings["sound"]
            self.badge.mic = self.recorder.audio.mic_open and self.settings["mic_on"]
            if not self.recorder.tick():
                self.stop()  # aufgenommenes Fenster wurde geschlossen
                return
        else:
            self.active = capture.foreground_window() or self.active
        if self.window.isVisible():
            self.window.update_state(bool(self.recorder), self.saving, seconds, self.recorder.target if self.recorder else self.active)

    # --- Videos

    def video_action(self, action, path):
        name = Path(path).name
        if action == "play":
            ui.open_path(path)
        elif action == "folder":
            ui.show_in_folder(path)
        elif action == "compress":
            self.run_job("Verkleinern", lambda job: media.compress(path, job), lambda r: self._compressed(path, r))
        elif action == "short":
            try:
                dialog = ui.ShortDialog(path)
            except RuntimeError as e:
                self._error(name, str(e))
                return
            self._open(dialog, lambda: self.run_job(
                "Short", lambda job, start=dialog.bar.start, end=dialog.bar.end: media.make_short(path, start, end, job), self._short_done))
        elif action == "youtube":
            self.upload(path)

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
                                 f"Verkleinert: {saved}\nKein sichtbarer Unterschied (Bildtreue {r['quality']:.0f} von 100). Löschen ist endgültig.",
                                 first_frame(r["path"]), on_click=lambda: ui.open_path(r["path"]), question=True,
                                 buttons=[("Original löschen", delete), ("Original behalten", lambda: done("Das Original bleibt erhalten."))])

    def _compress_done(self, path, text):
        self.toast = ui.Toast("Video verkleinert", text, first_frame(path), on_click=lambda: ui.open_path(path),
                              buttons=[("YouTube", lambda: self.upload(path)), ("Ordner", lambda: ui.show_in_folder(path))])

    def _short_done(self, path):
        self.window.refresh_videos()
        self.toast = ui.Toast("Short fertig", path.name, first_frame(path), on_click=lambda: ui.open_path(path),
                              buttons=[("YouTube", lambda: self.upload(path)), ("Ordner", lambda: ui.show_in_folder(path))])

    def _open(self, dialog, on_accept):
        """Zeigt einen Dialog, ohne den Rest zu sperren: Screenshots, Meldungen und Aufnahme gehen weiter."""
        dialog.setStyleSheet(ui.STYLE)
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
        dialog = ui.UploadDialog(path, self.settings)
        self._open(dialog, lambda: self._start_upload(path, dialog))

    def _start_upload(self, path, dialog):
        self._apply()
        meta, thumbnail = dialog.result_data
        self.run_job("YouTube", lambda job: youtube.upload(self.account, path, meta, thumbnail, job),
                     lambda r: self._uploaded(meta["snippet"]["title"], *r))

    def _uploaded(self, title, video, note):
        url = QUrl(f"https://youtu.be/{video}")
        studio = QUrl(f"https://studio.youtube.com/video/{video}/edit")
        self.toast = ui.Toast("Auf YouTube hochgeladen", title + (f"\n{note}" if note else ""),
                              buttons=[("Ansehen", lambda: QDesktopServices.openUrl(url)),
                                       ("Link kopieren", lambda: QGuiApplication.clipboard().setText(url.toString())),
                                       ("In Studio öffnen", lambda: QDesktopServices.openUrl(studio))])

    # --- Screenshots

    def _snip_from_window(self):
        self.window.hide()
        QTimer.singleShot(250, self.snipper.start)

    def _snipped(self, image, app):
        store.save(self.settings)  # Modus und Mausrad-Stufe fürs nächste Mal
        copied = copy_image(image)
        try:
            path = save_original(image, self.settings["picture_dir"], app)
        except OSError as e:
            self._error("Screenshot speichern", str(e))
            return
        self._picture_toast("Screenshot", path, image, copied)

    def _picture_toast(self, title, path, image, copied):
        state = "✓ In der Zwischenablage, einfügen mit Strg+V" if copied else "✗ Nicht in der Zwischenablage! Ein anderes Programm blockiert sie."
        buttons = [("Bearbeiten", lambda: self.edit(path)), ("Ordner", lambda: ui.show_in_folder(path))]
        if not copied:
            buttons.insert(0, ("Nochmal kopieren", lambda: self._picture_toast(title, path, image, copy_image(image))))
        self.toast = ui.Toast(f"{title}  ·  {image.width()} × {image.height()}", state, image, buttons,
                              on_click=lambda: self.edit(path))

    def edit(self, path):
        editor = Editor(path)
        editor.setStyleSheet(ui.STYLE + "Editor{background:#16181d}")
        editor.setWindowIcon(ui.app_icon())
        self.editors.add(editor)
        editor.destroyed.connect(lambda: self.editors.discard(editor))
        editor.finished.connect(lambda out, ok: self._picture_toast("Bearbeitet", out, QImage(str(out)), ok))
        editor.show()
        editor.activateWindow()

    # --- Programm

    def show_window(self):
        self.window.show()
        self.window.setWindowState(self.window.windowState() & ~ui.Qt.WindowState.WindowMinimized)
        self.window.activateWindow()
        self._tick()

    def quit(self):
        self.quitting = True
        if self.recorder:
            self.stop()  # erst fertig speichern, _saved beendet dann
            return
        if self.saving:
            return
        for job in list(self.jobs):
            job.cancelled = True
        for job in list(self.jobs):
            job.wait(5000)
        self.keys.close()
        self.tray.hide()
        QApplication.quit()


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

    tool_app = App()
    server.newConnection.connect(lambda: (server.nextPendingConnection().close(), tool_app.show_window()))
    if "--hintergrund" not in sys.argv:
        tool_app.show_window()
        QTimer.singleShot(900, lambda: tool_app._show_tray_hint("Das Aufnahmetool läuft"))
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
