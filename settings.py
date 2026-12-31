"""Einstellungen als JSON unter %APPDATA%\\Aufnahmetool."""
import json
import os
import re
import sys
import winreg
from pathlib import Path

from PySide6.QtCore import QStandardPaths

from hotkeys import ALT, CTRL

VERSION = "1.0"
FOLDER = Path(os.environ["APPDATA"]) / "Aufnahmetool"
FILE = FOLDER / "einstellungen.json"


def _shadowplay_folder():
    """Der Ordner, in den ShadowPlay gerade speichert; sonst Videos\\NVIDIA."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\NVIDIA Corporation\Global\ShadowPlay\NVSPCAPS") as key:
            path = winreg.QueryValueEx(key, "DefaultPathW")[0].decode("utf-16-le").rstrip("\0")
        if Path(path).is_dir():
            return path
    except (OSError, UnicodeDecodeError, AttributeError):
        pass
    return str(Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.MoviesLocation)) / "NVIDIA")


def load():
    pictures = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.PicturesLocation)
    movies = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.MoviesLocation)
    data = {
        "source": "fenster", "chrome": "bild", "fps": 60,
        "sound": True, "mic_on": True, "beep": True, "snip_beep": True, "frame": True, "auto_compress": True, "mic": "auto",
        "corner": "oben rechts", "toast_place": "unten mitte", "toast_seconds": 15, "tray_hint": True, "start_hidden": True,
        "menu_kind": "overlay",  # overlay, fenster oder beides
        "deck_sizes": {},  # selbst gezogene Größe des Overlays je Seite
        "window_size": [1240, 860],
        "autostart": None,  # None = noch nicht gefragt
        "video_dir": _shadowplay_folder(), "picture_dir": str(Path(pictures) / "Aufnahmetool"),
        "task_dir": str(Path(movies) / "Aufgaben"),
        "projects": {},  # Teil eines Fenstertitels -> Projekt, damit Spiele und Webseiten erkannt werden
        # je Funktion bis zu zwei Shortcuts
        "key_record": [[CTRL, 0x78], None], "key_screen": [[CTRL, 0x77], None], "key_sound": [[CTRL, 0x79], None], "key_mic": [[CTRL, 0x7A], None], "key_snip": [None, None],
        "key_note": [[CTRL, 0x76], None],
        "key_issue": [[CTRL, 0x75], None],
        "issue_repo": "",  # zuletzt gewähltes GitHub-Repo
        "key_menu": [[ALT, 0x5A], None],
        "two_keys": True,  # key_record nimmt immer das Fenster, key_screen immer den ganzen Bildschirm
        "replace_snipping": True, "snip_mode": 0, "snip_level": 0,
        "privacy": "private", "category": "Gaming",
    }
    try:
        saved = json.loads(FILE.read_text("utf-8"))
        data.update({k: v for k, v in saved.items() if k in data})
    except (OSError, ValueError):
        pass
    for key in ("key_record", "key_screen", "key_sound", "key_mic", "key_snip", "key_note", "key_issue", "key_menu"):
        if not data[key] or isinstance(data[key][0], int):  # früher gab es nur einen Shortcut je Funktion
            data[key] = [data[key], None]
    return data


def save(data):
    FOLDER.mkdir(parents=True, exist_ok=True)
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), "utf-8")
    tmp.replace(FILE)


def window_name(title):
    """Fenstertitel ohne den Namen des Browsers und ohne Zähler wie „(3)“."""
    title = re.sub(r"\s[-–—]\s(Google Chrome|Mozilla Firefox|Microsoft\S* Edge).*$", "", title)
    return re.sub(r"^\(\d+\)\s*", "", title).strip()


def project_of(data, title):
    """Das Projekt, zu dem ein Fenster gehört, sonst leer."""
    return next((name for part, name in data["projects"].items() if re.search(rf"(?<!\w){re.escape(part)}(?!\w)", title, re.I)), "")


def set_autostart(on):
    """Trägt das Programm beim Benutzer in den Windows-Start ein oder aus. Es startet dann still, nur als Symbol neben der Uhr."""
    if getattr(sys, "frozen", False):
        command = f'"{sys.executable}" --hintergrund'
    else:
        command = f'"{sys.executable.replace("python.exe", "pythonw.exe")}" "{Path(__file__).with_name("main.py")}" --hintergrund'
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as key:
        if on:
            winreg.SetValueEx(key, "Aufnahmetool", 0, winreg.REG_SZ, command)
        else:
            try:
                winreg.DeleteValue(key, "Aufnahmetool")
            except FileNotFoundError:
                pass
