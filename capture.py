"""Bildaufnahme: aktives Fenster erkennen, Chrome-Bereiche bestimmen, ffmpeg steuern, Datei fertigstellen."""
import ctypes
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from ctypes import byref, wintypes
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from pathlib import Path

import comtypes
import comtypes.client

from audio import FRAME, RATE, AudioRecorder

user32 = ctypes.windll.user32
user32.MonitorFromWindow.restype = wintypes.HMONITOR
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetShellWindow.restype = wintypes.HWND

NO_WINDOW = 0x08000000
ABOVE_NORMAL = 0x00008000


def tool(name):
    """ffmpeg/ffprobe: zuerst neben dem Programm, sonst aus dem PATH."""
    base = Path(sys.executable if getattr(sys, "frozen", False) else __file__).parent
    local = base / "ffmpeg" / f"{name}.exe"
    return str(local) if local.exists() else (shutil.which(name) or name)


# ---------------------------------------------------------------- Fenster

@dataclass
class Window:
    hwnd: int
    pid: int
    exe: str       # z. B. "chrome.exe"
    title: str

    @property
    def is_chrome(self):
        return self.exe.lower() == "chrome.exe"

    @property
    def app(self):
        name = "Chrome" if self.is_chrome else Path(self.exe).stem
        return re.sub(r'[<>:"/\\|?*]', "", name).strip(" .") or "Fenster"


def _class_name(hwnd):
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    return buf.value


def window_info(hwnd):
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, byref(pid))
    exe = ""
    k32 = ctypes.windll.kernel32
    k32.OpenProcess.restype = wintypes.HANDLE
    handle = k32.OpenProcess(0x1000, False, pid.value)
    if handle:
        buf, size = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
        if k32.QueryFullProcessImageNameW(wintypes.HANDLE(handle), 0, buf, byref(size)):
            exe = Path(buf.value).name
        k32.CloseHandle(wintypes.HANDLE(handle))
    title = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(hwnd, title, 512)
    return Window(hwnd, pid.value, exe, title.value)


def foreground_window():
    """Aktives Fenster, oder None bei Desktop, Taskleiste und eigenen Fenstern."""
    hwnd = user32.GetForegroundWindow()
    if not hwnd or hwnd == user32.GetShellWindow():
        return None
    if _class_name(hwnd) in ("WorkerW", "Progman", "Shell_TrayWnd", "Shell_SecondaryTrayWnd",
                             "XamlExplorerHostIslandWindow", "ForegroundStaging"):
        return None
    win = window_info(hwnd)
    return None if win.pid == os.getpid() else win


def monitor_of(hwnd):
    return user32.MonitorFromWindow(wintypes.HWND(hwnd or 0), 1 if not hwnd else 2)


class _MONITORINFOEX(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("monitor", wintypes.RECT), ("work", wintypes.RECT),
                ("flags", wintypes.DWORD), ("device", wintypes.WCHAR * 32)]


def refresh_rate(hmonitor):
    mi = _MONITORINFOEX(size=ctypes.sizeof(_MONITORINFOEX))
    user32.GetMonitorInfoW(wintypes.HMONITOR(hmonitor), byref(mi))
    dm = wintypes.DWORD * 55  # DEVMODEW: 220 Bytes, dmDisplayFrequency ab Byte 184
    mode = dm()
    ctypes.cast(mode, ctypes.POINTER(wintypes.WORD))[34] = 220
    user32.EnumDisplaySettingsW(mi.device, -1, byref(mode))
    return mode[46] or 60


# ---------------------------------------------------------------- Chrome-Bereiche

def _rect(hwnd):
    r = wintypes.RECT()
    user32.GetWindowRect(wintypes.HWND(hwnd), byref(r))
    return r.left, r.top, r.right, r.bottom


def _client_rect(hwnd):
    r, p = wintypes.RECT(), wintypes.POINT(0, 0)
    user32.GetClientRect(wintypes.HWND(hwnd), byref(r))
    user32.ClientToScreen(wintypes.HWND(hwnd), byref(p))
    return p.x, p.y, p.x + r.right, p.y + r.bottom


def _page_rect(hwnd):
    """Rechteck der eigentlichen Webseite (größtes sichtbares Seitenfenster in Chrome)."""
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(child, _):
        if user32.IsWindowVisible(wintypes.HWND(child)) and _class_name(child) == "Chrome_RenderWidgetHostHWND":
            found.append(_rect(child))
        return True

    user32.EnumChildWindows(wintypes.HWND(hwnd), each, 0)
    return max(found, key=lambda r: (r[2] - r[0]) * (r[3] - r[1]), default=None)


_local = threading.local()  # jeder Thread braucht seinen eigenen Zugang zur Oberflächenabfrage


def _find_bars(hwnd):
    """(Tableiste, URL-Leiste) als Oberflächenelemente, sofern sichtbar."""
    if not hasattr(_local, "uia"):
        comtypes.client.GetModule("UIAutomationCore.dll")
        from comtypes.gen import UIAutomationClient as U
        _local.uia = comtypes.client.CreateObject(U.CUIAutomation, interface=U.IUIAutomation)
    walker = _local.uia.RawViewWalker
    tabs = bar = None

    def walk(el, depth):
        nonlocal tabs, bar
        child = walker.GetFirstChildElement(el)
        while child:
            name = child.CurrentClassName or ""
            if "TabStripRegionView" in name or name == "ToolbarView":
                if _bar_rect(child):
                    if name == "ToolbarView":
                        bar = child
                    else:
                        tabs = child
            elif depth < 6 and name in ("BrowserRootView", "NonClientView", "BrowserView", "TopContainerView") \
                    or name.startswith("BrowserFrameView"):
                walk(child, depth + 1)
            child = walker.GetNextSiblingElement(child)

    walk(_local.uia.ElementFromHandle(hwnd), 0)
    return tabs, bar


def _bar_rect(element):
    r = element.CurrentBoundingRectangle
    return (r.left, r.top, r.right, r.bottom) if r.right > r.left and r.bottom > r.top else None


def _chrome_bars(hwnd):
    """(Tableiste, URL-Leiste) als Rechtecke; None, wenn gerade nicht sichtbar."""
    return tuple(el and _bar_rect(el) for el in _find_bars(hwnd))


def chrome_regions(hwnd, mode):
    """Aufzunehmende Bereiche relativ zum Fensterinhalt als [(x, y, breite, höhe)]; [] = alles.

    None = gerade nicht feststellbar, z. B. weil Chrome vollständig verdeckt ist und nichts zeichnet.
    mode: "alles", "bild", "tabs" (Bild + Tabs ohne URL) oder "url" (Bild + URL ohne Tabs).
    """
    if mode == "alles":
        return []
    page = _page_rect(hwnd)
    if not page:
        return None
    client = _client_rect(hwnd)
    tabs = bar = None
    if mode != "bild":
        try:
            tabs, bar = _chrome_bars(hwnd)
        except Exception:  # Fenster wird gerade umgebaut oder geschlossen: nur das Bild nehmen
            pass
    left, top, right, bottom = page
    areas = [page]
    if mode == "url" and bar:
        areas = [(left, min(top, bar[1]), right, bottom)]
    elif mode == "tabs" and tabs:
        if tabs[3] - tabs[1] > tabs[2] - tabs[0]:  # senkrechte Tabs neben der Seite
            areas = [(min(left, tabs[0]), top, max(right, tabs[2]), bottom)]
        else:
            tabs_bottom = min(tabs[3], bar[1]) if bar else tabs[3]
            areas = [(left, tabs[1], right, tabs_bottom), page]
    result = []
    for l, t, r, b in areas:
        l, t, r, b = max(l, client[0]), max(t, client[1]), min(r, client[2]), min(b, client[3])
        if r - l >= 2 and b - t >= 2:
            result.append((l - client[0], t - client[1], (r - l) & ~1, (b - t) & ~1))
    if result == [(0, 0, (client[2] - client[0]) & ~1, (client[3] - client[1]) & ~1)]:
        return []
    return result


# ---------------------------------------------------------------- Aufnahme

@lru_cache(1)
def small_works():
    """Ob die Grafikkarte AV1 aufnehmen kann (ab der RTX-40-Reihe)."""
    return not subprocess.run([tool("ffmpeg"), "-v", "error", "-f", "lavfi", "-i", "color=s=256x256:d=0.1", "-c:v", "av1_nvenc", "-f", "null", "-"],
                              capture_output=True, creationflags=NO_WINDOW).returncode


def _encoder(width, fps, gop, small):
    """Gleiche Einstellungen für Aufnahme und Ausbesserung, damit sich alles ohne Neukodierung aneinanderhängen lässt.

    small: AV1. Gemessen an einem Spiel in 3440x1440 gut 40 % kleiner als H.264, dabei sogar schneller (VMAF 96).
    """
    if small:  # ohne maxrate deckelt der Treiber bei 60 Mbit/s
        codec = ["-c:v", "av1_nvenc", "-preset", "p3", "-cq", "34", "-maxrate", "400M", "-bufsize", "400M"]
    else:
        codec = ["-c:v", "hevc_nvenc" if width > 4096 else "h264_nvenc", "-preset", "p4", "-cq", "19"]
    return [*codec, "-rc", "vbr", "-b:v", "0",
            "-bf", "0", "-delay", "0", "-g", str(gop), "-enc_time_base", "1:90000",
            "-bsf:v", "dump_extra=freq=keyframe"]  # Bildformat bei jedem Schlüsselbild mitschreiben


MIX = "amix=inputs=2:normalize=0:duration=longest,alimiter=limit=0.95:level=0"  # Computer-Ton und Mikro zusammen
SOUNDS = ["Computer-Ton", "Mikrofon"]


COLORS = "setparams=range=tv:colorspace=bt470bg:color_primaries=bt709:color_trc=bt709"


class Recorder:
    """Eine laufende Aufnahme.

    Ändert sich die Größe des Fensters (F11, Vollbild) oder in Chrome die Anordnung, beginnt nahtlos ein neuer
    Abschnitt in voller Auflösung. finish() fügt die Abschnitte zusammen.
    """

    def __init__(self, target, chrome_mode, fps, out_dir, mic, sys_muted, mic_muted, small=True):
        """target: Window oder None (ganzer Bildschirm). fps: Zahl oder 0 (unbegrenzt). small: kleine Dateien (AV1)."""
        self.target = target
        self.mode = chrome_mode if target and target.is_chrome else "alles"
        self.fps = fps
        self.monitor = monitor_of(target.hwnd if target else user32.GetForegroundWindow())
        self.max_fps = max(60, round(refresh_rate(self.monitor) * 1.5))
        self.small = small and small_works()
        # Jede Sekunde ein Schlüsselbild: So springt der Player schnell, und aufgeklappte Tabs lassen sich gezielt ausbessern.
        self.gop = fps or (60 if self.mode != "alles" else 120)
        app = target.app if target else "Desktop"
        now = datetime.now()
        folder = Path(out_dir) / app
        self.out = folder / f"{app} {now:%Y.%m.%d - %H.%M.%S}.mp4"
        self.tmp = folder / f".aufnahme-{now:%Y%m%d-%H%M%S}"
        self.tmp.mkdir(parents=True)
        ctypes.windll.kernel32.SetFileAttributesW(str(self.tmp), 2)  # versteckt
        self.segments = []  # laufende ffmpeg-Prozesse; nur der letzte ist aktuell
        self.old = []
        self.audio = AudioRecorder(self.tmp / "ton.pcm", self.tmp / "mikro.pcm", mic, sys_muted, mic_muted)
        self.started = time.time()
        # audio_start: Anfang der Tonspuren als Uhrzeit, passend zu den Zeitstempeln im Bild.
        # covers: Zeiten, in denen aufgeklappte Tabs über der Seite lagen. cuts: letzter sauberer Moment eines Abschnitts.
        self.info = {"out": str(self.out), "audio_start": time.time() - (time.perf_counter() - self.audio.t0),
                     "fps": fps, "gop": self.gop, "small": self.small, "covers": [], "cuts": {}}
        self._growth = (0, time.time())
        self._new_layout = (None, 0.0)
        self._clean = time.time()
        self._gone = 0.0
        self._failures = 0
        self._known = self._app_windows() if target else set()
        self._stopping = threading.Event()
        self._saving = threading.Lock()
        self._adopt_layout()
        self._save_info()
        self._start_segment()
        self._watcher = threading.Thread(target=self._watch, daemon=True)
        if self.mode != "alles":
            self._watcher.start()

    def _save_info(self):
        part = self.tmp / "info.neu"
        with self._saving:
            part.write_text(json.dumps(self.info), "utf-8")
            for _ in range(20):
                try:
                    part.replace(self.tmp / "info.json")
                    return
                except PermissionError:  # z. B. vom Virenscanner kurz gesperrt
                    time.sleep(0.02)

    # --- Fenster beobachten

    def _layout(self):
        """Größe des Fensters und in Chrome die Lage der Seite darin; None, wenn gerade nicht feststellbar."""
        if not self.target:
            return ()
        l, t, r, b = _client_rect(self.target.hwnd)
        if r - l < 16 or b - t < 16 or user32.IsIconic(wintypes.HWND(self.target.hwnd)):
            return None
        page = _page_rect(self.target.hwnd) if self.mode != "alles" else (l, t, r, b)
        return page and (r - l, b - t, page[0] - l, page[1] - t, page[2] - l, page[3] - t)

    def _adopt_layout(self):
        self.regions = (chrome_regions(self.target.hwnd, self.mode) or []) if self.mode != "alles" else []
        self.layout = self._layout()

    def _app_windows(self):
        found = set()

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def each(hwnd, _):
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), byref(pid))
            if pid.value == self.target.pid and user32.IsWindowVisible(wintypes.HWND(hwnd)):
                l, t, r, b = _client_rect(hwnd)
                if r - l > 200 and b - t > 150:
                    found.add(hwnd)
            return True

        user32.EnumWindows(each, 0)
        return found

    def _watch(self):
        """Läuft bei Chrome mit: merkt sich, wann die Anordnung zuletzt stimmte und wann Tabs über der Seite lagen."""
        comtypes.CoInitializeEx(0)
        strip, search_at, cover = None, 0.0, None
        clean = time.time()
        while not self._stopping.wait(0.03):
            now = time.time()
            layout = self._layout()
            same = layout is None or layout == self.layout
            if same:
                self._clean = now
            over = None
            if same and layout and self.mode in ("bild", "url"):
                try:
                    if strip is None and now > search_at:
                        search_at = now + 1.0
                        strip = _find_bars(self.target.hwnd)[0]
                    over = strip and self._overlap(_bar_rect(strip))
                except Exception:  # Leiste wurde umgebaut: neu suchen
                    strip = None
            if over:
                if cover is None:
                    cover = {"start": clean - 0.02, "end": None, "rect": over}
                    self.info["covers"].append(cover)
                else:
                    old = cover["rect"]
                    cover["rect"] = [min(old[0], over[0]), 0, max(old[2], over[2]), over[3]]
                self._save_info()
            else:
                if cover:
                    cover["end"] = now + 0.12
                    cover = None
                    self._save_info()
                clean = now

    def _overlap(self, bar):
        """Teil des aufgenommenen Bereichs unter der Leiste, relativ zum Bild und samt Schatten."""
        if not bar:
            return None
        cx, cy, *_ = _client_rect(self.target.hwnd)
        x, y, w, h = self.regions[0] if self.regions else (0, 0, self.layout[0] & ~1, self.layout[1] & ~1)
        left, right = max(0, bar[0] - cx - x), min(w, bar[2] - cx - x)
        if right - left < 3 or bar[3] <= cy + y or bar[1] >= cy + y + h:
            return None
        return [max(0, left - 16) & ~1, 0, min(w, right + 17) & ~1, h]

    # --- ffmpeg

    def _filter(self, single):
        src = f"hwnd={self.target.hwnd}" if self.target else f"hmonitor={self.monitor}"
        grab = f"gfxcapture={src}:max_framerate={self.max_fps}:resize_mode=scale_aspect:width=-2:height=-2"
        # Das erste Bild kurz vorziehen, sonst hält der fps-Filter es bei stehendem Fensterinhalt zurück.
        pre = 1 + -(-self.max_fps // self.fps) if self.fps and not single else 1
        tail = (f"tpad=start={pre}:start_mode=clone,"
                f"setpts='PTS+if(eq(N,0),st(0,(RTCTIME/1000000-{pre / self.max_fps:.6f})/TB-PTS),ld(0))',{COLORS}")
        if self.fps and not single:
            tail += f",fps={self.fps}"
        if len(self.regions) == 2:  # Tabs und Seite ohne die URL dazwischen: zwei Streifen übereinander
            w = min(r[2] for r in self.regions)
            crops = [f"crop={w}:{r[3]}:{r[0]}:{r[1]}" for r in self.regions]
            return f"{grab},hwdownload,format=bgra,split[a][b];[a]{crops[0]}[t];[b]{crops[1]}[s];[t][s]vstack,{tail}"
        if self.regions:
            l, t, r, b = _client_rect(self.target.hwnd)
            x, y, w, h = self.regions[0]
            grab += f":crop_left={x}:crop_top={y}:crop_right={max(0, r - l - x - w)}:crop_bottom={max(0, b - t - y - h)}"
        return f"{grab},{tail}"

    def _start_segment(self, single=False):
        path = self.tmp / f"bild{len(self.segments) + len(self.old):04d}.nut"
        cmd = [tool("ffmpeg"), "-hide_banner", "-loglevel", "warning", "-y", "-filter_complex", self._filter(single),
               "-copyts", *_encoder(_width(self), self.fps, self.gop, self.small)]
        if single or not self.fps:
            cmd += ["-fps_mode", "passthrough"]
        cmd += ["-flush_packets", "1", "-f", "nut", str(path)]
        log = open(self.tmp / "ffmpeg.log", "ab")
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=log, stderr=log,
                                creationflags=NO_WINDOW | ABOVE_NORMAL)
        log.close()
        proc.path = path
        self.segments.append(proc)
        self._growth = (0, time.time())

    @staticmethod
    def _quit(proc):
        if not proc.stdin.closed:
            try:
                proc.stdin.write(b"q")
                proc.stdin.close()
            except OSError:
                pass

    @staticmethod
    def _end(proc, deadline):
        # Bei stehendem Fensterinhalt reagiert ffmpeg nicht auf "q". Jedes Bild ist schon auf der Platte,
        # deshalb geht beim harten Beenden nichts verloren.
        try:
            proc.wait(max(0.05, deadline - time.time()))
        except subprocess.TimeoutExpired:
            proc.kill()  # nicht darauf warten: der Grafiktreiber räumt unter Last sekundenlang auf

    @staticmethod
    def _bytes(proc):
        return proc.path.stat().st_size if proc.path.exists() else 0

    def _window_alive(self):
        return not self.target or bool(user32.IsWindow(wintypes.HWND(self.target.hwnd)))

    def tick(self):
        """Regelmäßig aufrufen. Liefert False, wenn es nichts mehr aufzunehmen gibt (Fenster geschlossen)."""
        now = time.time()
        current = self.segments[-1]
        if not self._window_alive():
            return self._find_successor(now)
        if current.poll() is not None:  # Aufnahme ausgefallen, z. B. beim Wechsel ins Vollbild: sofort weitermachen
            self._failures = 0 if self._bytes(current) else self._failures + 1
            if self._failures > 10:
                return False
            self._adopt_layout()
            self._start_segment()
            return True
        size = self._bytes(current)
        if size != self._growth[0]:
            self._growth = (size, now)
        if len(self.segments) > 1 and size:  # neuer Abschnitt läuft: alte beenden
            for proc in self.segments[:-1]:
                self._quit(proc)
            self.old += self.segments[:-1]
            self.segments = self.segments[-1:]
        if self.target and len(self.segments) == 1:
            if self.mode == "alles" and not self.target.is_chrome:
                self._known |= self._app_windows()
            layout = self._layout()
            if layout is None or layout == self.layout:
                self._new_layout = (None, 0.0)
            elif layout != self._new_layout[0]:
                self._new_layout = (layout, now)
            elif now - self._new_layout[1] > 0.06:  # erst wenn die neue Anordnung steht
                self._new_layout = (None, 0.0)
                if self.mode != "alles":  # bis der neue Zuschnitt läuft, bleibt das letzte saubere Bild stehen
                    self.info["cuts"][current.path.name] = self._clean - 0.02
                    self._save_info()
                self._adopt_layout()
                self._start_segment()
        return True

    def _find_successor(self, now):
        """Manche Spiele ersetzen ihr Fenster beim Wechsel ins Vollbild durch ein neues. Darauf kurz warten."""
        self._gone = self._gone or now
        if self.target.is_chrome or now - self._gone > 4:
            self.info["end"] = self._gone
            return False
        new = self._app_windows() - self._known
        if new:
            hwnd = max(new, key=lambda h: (lambda r: (r[2] - r[0]) * (r[3] - r[1]))(_client_rect(h)))
            self.target = window_info(hwnd)
            self._known.add(hwnd)
            self._gone = 0.0
            self._adopt_layout()
            self._start_segment()
        return True

    def stop(self, on_silent=lambda: None):
        """Beendet Bild und Ton. Danach finish(self.tmp) aufrufen. on_silent: sobald kein Ton mehr aufgenommen wird."""
        current = self.segments[-1]
        # Bei stehendem Bild liefert Windows keine neuen Bilder. Ein letztes Einzelbild hält das Video so lang wie den Ton.
        if current.poll() is None and self._window_alive() and time.time() - self._growth[1] > 0.4:
            self._start_segment(single=True)
            deadline = time.time() + 4
            while not self._bytes(self.segments[-1]) and time.time() < deadline and self.segments[-1].poll() is None:
                time.sleep(0.02)
        for proc in self.segments:
            self._quit(proc)
        self.audio.stop()
        on_silent()
        self._stopping.set()
        if self._watcher.is_alive():
            self._watcher.join(3)
        deadline = time.time() + 1
        for proc in self.segments + self.old:
            self._end(proc, deadline)
        self.info["mic"] = self.audio.mic_used
        self._save_info()


def _width(rec):
    if rec.regions:
        return rec.regions[0][2]
    if rec.target:
        l, _, r, _ = _client_rect(rec.target.hwnd)
        return r - l
    mi = _MONITORINFOEX(size=ctypes.sizeof(_MONITORINFOEX))
    user32.GetMonitorInfoW(wintypes.HMONITOR(rec.monitor), byref(mi))
    return mi.monitor.right - mi.monitor.left


def _probe(path, entries, *args):
    out = subprocess.run([tool("ffprobe"), "-v", "error", "-show_entries", entries, *args, "-of", "json", str(path)],
                         capture_output=True, text=True, encoding="utf-8", creationflags=NO_WINDOW).stdout
    return json.loads(out or "{}")


def _video_size(path):
    streams = _probe(path, "stream=width,height").get("streams") or [{}]
    return (streams[0]["width"], streams[0]["height"]) if "width" in streams[0] else None


def _ffmpeg(*args):
    run = subprocess.run([tool("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y", *map(str, args)], capture_output=True,
                         text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
    if run.returncode:
        raise RuntimeError("Die Aufnahme konnte nicht gespeichert werden: " + run.stderr[-300:])


def _keyframes(path, start, end):
    packets = _probe(path, "packet=pts_time,flags", "-read_intervals", f"{start:.6f}%{end:.6f}").get("packets", [])
    return [float(p["pts_time"]) for p in packets if "K" in p["flags"]]


def _clean_before(parts, moment, own, info):
    """(Datei, Zeitpunkt) des letzten Bildes gleicher Größe vor moment, auf dem keine Leiste über der Seite lag."""
    for i in reversed(range(len(parts))):
        start, path, size = parts[i]
        if size != own or start >= moment:
            continue
        end = min(moment, parts[i + 1][0] if i + 1 < len(parts) else moment, info["cuts"].get(path.name, moment))
        for c in reversed(info["covers"]):
            if c["start"] < end <= (c["end"] or 1e12):
                end = c["start"]
        if end > start:
            return path, end
    return None


def _render(source, out, start, end, covers, own, size, info, parts):
    """Einen Teil neu kodieren: verdeckte Stellen mit dem letzten sauberen Bild füllen und auf die Zielgröße bringen."""
    def seek(path, moment):  # springt zum Schlüsselbild davor
        return ["-copyts", "-noaccurate_seek", "-seek_timestamp", "1", "-ss", f"{moment:.6f}", "-i", path]

    window = f"trim=start={start - 1e-4:.6f}" + (f":end={end - 1e-4:.6f}" if end else "")
    raw = ["-pix_fmt", "yuv420p", "-c:v", "rawvideo", "-f", "image2", "-update", "1"]
    graph, last, inputs = f"[0:v]{window}[v0]", "v0", []
    count = 0
    for i, c in enumerate(covers):
        x0, y0, x1, y1 = c["rect"]
        crop = f"crop={x1 - x0}:{y1 - y0}:{x0}:{y0}"
        until = c["end"] or 1e12
        patch = out.with_suffix(f".{i}.yuv")  # unverändertes Videoformat, sonst weichen die Farben leicht ab
        clean = _clean_before(parts, c["start"], own, info)
        if clean:
            _ffmpeg(*seek(*clean), "-vf", f"trim=end={clean[1]:.6f},{crop}", "-fps_mode", "passthrough", *raw, patch)
        if not patch.exists() and c["end"] and (end is None or c["end"] < end):  # von Anfang an offen: erstes sauberes danach
            _ffmpeg(*seek(source, c["end"]), "-vf", f"trim=start={c['end']:.6f},{crop}", "-frames:v", "1", *raw, patch)
        if patch.exists():
            count += 1
            inputs += ["-f", "rawvideo", "-pix_fmt", "yuv420p", "-video_size", f"{x1 - x0}x{y1 - y0}", "-i", patch]
            graph += (f";[{count}:v]{COLORS}[p{i}];"
                      f"[{last}][p{i}]overlay={x0}:{y0}:eof_action=repeat:enable='between(t,{c['start']:.6f},{until:.6f})'[v{i + 1}]")
        else:  # nie ohne Leiste gesehen: den Seitenrand daneben über die Fläche ziehen
            edge = x1 if x1 + 2 <= own[0] else max(0, x0 - 2)
            graph += (f";[{last}]split[a{i}][b{i}];[b{i}]crop=2:{y1 - y0}:{edge}:{y0},scale={x1 - x0}:{y1 - y0}[p{i}];"
                      f"[a{i}][p{i}]overlay={x0}:{y0}:enable='between(t,{c['start']:.6f},{until:.6f})'[v{i + 1}]")
        last = f"v{i + 1}"
    w, h = size
    graph += f";[{last}]format=yuv420p,"
    if own != size:  # auf der Grafikkarte vergrößern, damit auch lange Aufnahmen schnell fertig sind
        graph += (f"hwupload_cuda,scale_cuda={w}:{h}:interp_algo=lanczos:force_original_aspect_ratio=decrease:force_divisible_by=2,"
                  f"pad_cuda={w}:{h}:-1:-1,")
    graph += f"setsar=1,{COLORS}[out]"
    _ffmpeg(*seek(source, start), *inputs, "-filter_complex", graph, "-map", "[out]", *_encoder(w, info["fps"], info["gop"], info.get("small", False)),
            "-fps_mode", "passthrough", "-f", "nut", out)


def _entries(parts, info, tmp, progress):
    """Zerlegt die Abschnitte in (Datei, Anfang, Ende): unverändert, wo möglich, sonst ausgebessert."""
    size = max((p[2] for p in parts), key=lambda s: s[0] * s[1])  # größte Auflösung gewinnt, z. B. das Vollbild nach F11
    result = []
    for i, (start, path, own) in enumerate(parts):
        progress(i / len(parts))
        following = parts[i + 1][0] if i + 1 < len(parts) else None
        end = min(following, max(start + 0.001, info["cuts"].get(path.name, following))) if following else None
        covers = [c for c in info["covers"] if (c["end"] or 1e12) > start and (end is None or c["start"] < end)]
        if own != size:
            out = tmp / f"neu{len(result):04d}.nut"
            _render(path, out, start, end, covers, own, size, info, parts)
            result.append((out, start, end))
            continue
        pos = start
        while covers:  # nur die Sekunden um eine aufgeklappte Leiste herum neu kodieren
            group = [covers.pop(0)]
            keys = _keyframes(path, group[0]["start"] - 5, (group[0]["end"] or group[0]["start"]) + 5)
            a = max([k for k in keys if k <= group[0]["start"]] + [pos])
            while True:
                b = next((k for k in keys if k > (group[-1]["end"] or 1e12)), None)
                if not covers or (b and covers[0]["start"] > b):
                    break
                group.append(covers.pop(0))
                keys = _keyframes(path, group[0]["start"] - 5, (group[-1]["end"] or group[-1]["start"]) + 5)
            if b and end and b >= end:
                b = None
            if a > pos:
                result.append((path, pos, a))
            out = tmp / f"neu{len(result):04d}.nut"
            _render(path, out, a, b or end, group, own, size, info, parts)
            result.append((out, a, b or end))
            pos = b
            if b is None:
                break
        if pos is not None:
            result.append((path, pos, end))
    return result


def finish(tmp, progress=lambda share: None):
    """Fügt Abschnitte und Tonspuren zur fertigen MP4 zusammen (Bild möglichst ohne Neukodierung). Liefert den Pfad."""
    tmp = Path(tmp)
    info = json.loads((tmp / "info.json").read_text("utf-8"))
    parts = []
    for path in sorted(tmp.glob("bild*.nut")):
        packets = _probe(path, "packet=pts_time", "-read_intervals", "%+#1").get("packets")
        if packets:
            parts.append((float(packets[0]["pts_time"]), path, _video_size(path)))
    if not parts:
        log = (tmp / "ffmpeg.log").read_text("utf-8", "replace") if (tmp / "ffmpeg.log").exists() else ""
        shutil.rmtree(tmp, ignore_errors=True)
        raise RuntimeError("Es kam kein Bild an. " + log[-300:])
    entries = _entries(parts, info, tmp, progress)
    lines = ["ffconcat version 1.0"]
    for i, (path, start, end) in enumerate(entries):
        lines += [f"file '{path.name}'", f"inpoint {start + 1e-6:.6f}"]
        if i + 1 < len(entries):
            lines += [f"outpoint {end:.6f}", f"duration {entries[i + 1][1] - start:.6f}"]
    (tmp / "liste.txt").write_text("\n".join(lines), "utf-8")

    skip = max(0.0, parts[0][0] - info["audio_start"])
    length = (tmp / "ton.pcm").stat().st_size / FRAME / RATE - skip
    if "end" in info:
        length = min(length, info["end"] - parts[0][0])
    cmd = ["-f", "concat", "-safe", "0", "-i", tmp / "liste.txt"]
    tracks = [("ton.pcm", SOUNDS[0])]
    if info.get("mic", True):  # nach einem Absturz unbekannt: Mikro lieber behalten
        tracks.append(("mikro.pcm", SOUNDS[1]))
    for name, _ in tracks:
        cmd += ["-ss", f"{skip:.6f}", "-f", "s16le", "-ar", RATE, "-ac", "2", "-i", tmp / name]
    cmd += ["-map", "0:v"]
    sounds = [(f"{i + 1}:a", label) for i, (_, label) in enumerate(tracks)]
    if len(tracks) > 1:  # Player spielen nur die erste Spur, dort muss also alles zu hören sein. Die einzelnen folgen danach.
        cmd += ["-filter_complex", f"[1:a][2:a]{MIX}[alles]"]
        sounds.insert(0, ("[alles]", "Alles zusammen"))
    for i, (source, label) in enumerate(sounds):
        cmd += ["-map", source, f"-metadata:s:a:{i}", f"title={label}", f"-metadata:s:a:{i}", f"handler_name={label}"]
    out = Path(info["out"])
    _ffmpeg(*cmd, "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-video_track_timescale", "90000", "-t", f"{length:.6f}", out)
    (tmp / "info.json").unlink()  # ab hier gilt die Aufnahme als fertig, auch wenn Reste noch gesperrt sind
    shutil.rmtree(tmp, ignore_errors=True)
    return out


def unfinished(out_dir):
    """Reste abgestürzter Aufnahmen, die sich noch fertigstellen lassen. Räumt nebenbei leere Reste weg."""
    for tmp in Path(out_dir).glob("*/.aufnahme-*"):
        if not (tmp / "info.json").exists():
            shutil.rmtree(tmp, ignore_errors=True)
    return [p.parent for p in Path(out_dir).glob("*/.aufnahme-*/info.json")]
