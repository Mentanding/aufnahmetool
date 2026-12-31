"""Baut das fertige Programm nach dist/Aufnahmetool. Aufruf: .venv\\Scripts\\python build.py [Zielordner]"""
import shutil
import sys
from pathlib import Path

import PyInstaller.__main__
from PySide6.QtCore import QSize
from PySide6.QtGui import QGuiApplication

HERE = Path(__file__).parent
DIST = HERE / (sys.argv[1] if len(sys.argv) > 1 else "dist")  # anderer Ordner, falls das Programm gerade läuft
app = QGuiApplication(sys.argv)
import comtypes.client

import issues
import ui

comtypes.client.GetModule("UIAutomationCore.dll")  # erzeugt comtypes.gen, damit es mit eingepackt wird
icon = HERE / "build" / "icon.ico"
icon.parent.mkdir(exist_ok=True)
ui.app_icon().pixmap(QSize(64, 64)).save(str(icon))
PyInstaller.__main__.run([
    str(HERE / "main.py"), "--name=Aufnahmetool", "--noconsole", "--noconfirm", f"--icon={icon}",
    f"--distpath={DIST}", f"--workpath={HERE / 'build'}", f"--specpath={HERE / 'build'}",
    "--collect-submodules=comtypes.gen", "--exclude-module=tkinter", "--exclude-module=PySide6.QtWebEngineCore",
    "--exclude-module=PySide6.QtQml", "--exclude-module=PySide6.QtQuick", "--exclude-module=PySide6.QtPdf"])
target = DIST / "Aufnahmetool" / "ffmpeg"
target.mkdir(exist_ok=True)
for name in ("ffmpeg", "ffprobe"):  # mitliefern, damit das Programm nicht von der installierten Fassung abhängt
    shutil.copy2(Path(shutil.which(name)).resolve(), target / f"{name}.exe")
(DIST / "Aufnahmetool" / "gh").mkdir(exist_ok=True)
shutil.copy2(issues._exe(), DIST / "Aufnahmetool" / "gh" / "gh.exe")
