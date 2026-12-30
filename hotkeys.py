"""Shortcuts, die überall gelten, auch in Spielen.

Ein Tastatur-Haken in einem eigenen Thread fängt die Tasten ab, bevor Windows sie auswertet. Nur so lässt sich
Win+Shift+S übernehmen, ohne in Windows etwas umzustellen. Läuft vorne ein Programm mit Administratorrechten,
sieht der Haken nichts; dann greift die zusätzliche normale Anmeldung der Shortcuts bei Windows.

Ist der PC ausgelastet, wartet Windows nicht lange auf den Haken und gibt die Taste selbst weiter. Deshalb läuft der
Thread mit höchster Priorität, und geht das Snipping-Tool von Windows trotzdem auf, wird es gegen unseres getauscht.
"""
import ctypes
import threading
import time
from ctypes import wintypes

from PySide6.QtCore import QObject, Qt, Signal

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.windll.kernel32
LRESULT = ctypes.c_ssize_t
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
user32.SetWindowsHookExW.restype = wintypes.HHOOK
user32.CallNextHookEx.argtypes = [wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
user32.CallNextHookEx.restype = LRESULT
user32.UnhookWindowsHookEx.argtypes = [wintypes.HHOOK]
user32.FindWindowW.restype = wintypes.HWND
kernel32.GetCurrentThread.restype = kernel32.GetCurrentProcess.restype = wintypes.HANDLE
kernel32.SetThreadPriority.argtypes = [wintypes.HANDLE, ctypes.c_int]
kernel32.SetPriorityClass.argtypes = [wintypes.HANDLE, wintypes.DWORD]
kernel32.GetModuleHandleW.restype = wintypes.HMODULE

ALT, CTRL, SHIFT, WIN = 1, 2, 4, 8
MOD_NAMES = [(CTRL, "Strg"), (ALT, "Alt"), (SHIFT, "Shift"), (WIN, "Win")]
MOD_KEYS = {0x10, 0x11, 0x12, 0x5B, 0x5C, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5}
ESC, PRINT, BACKSPACE, SPACE, DELETE = 0x1B, 0x2C, 0x08, 0x20, 0x2E
KEY_NAMES = {0x08: "Rück", 0x09: "Tab", 0x0D: "Enter", 0x13: "Pause", 0x20: "Leertaste", 0x21: "Bild auf", 0x22: "Bild ab",
             0x23: "Ende", 0x24: "Pos1", 0x25: "Links", 0x26: "Hoch", 0x27: "Rechts", 0x28: "Runter", PRINT: "Druck",
             0x2D: "Einfg", 0x2E: "Entf", 0x6A: "Num *", 0x6B: "Num +", 0x6D: "Num -", 0x6E: "Num ,", 0x6F: "Num /",
             **{0x60 + i: f"Num {i}" for i in range(10)}, **{0x70 + i: f"F{i + 1}" for i in range(24)}}
PICK_KEYS = {0x31: 1, 0x32: 2, 0x33: 3, 0x61: 1, 0x62: 2, 0x63: 3, ESC: 0}


def label(combo):
    if not combo:
        return "keiner"
    mods, vk = combo
    name = KEY_NAMES.get(vk) or chr(user32.MapVirtualKeyW(vk, 2) & 0x7FFF or 63)
    return "+".join([n for m, n in MOD_NAMES if mods & m] + [name])


def labels(combos):
    return " / ".join(label(c) for c in combos if c) or "keiner"


class _KBD(ctypes.Structure):
    _fields_ = [("vk", wintypes.DWORD), ("scan", wintypes.DWORD), ("flags", wintypes.DWORD), ("time", wintypes.DWORD),
                ("extra", ctypes.c_size_t)]


def _pressed(vk):
    return bool(user32.GetAsyncKeyState(vk) & 0x8000)


def _mods():
    return ((ALT if _pressed(0x12) else 0) | (CTRL if _pressed(0x11) else 0) | (SHIFT if _pressed(0x10) else 0)
            | (WIN if _pressed(0x5B) or _pressed(0x5C) else 0))


def _close_windows_snip():
    """Schließt die Auswahl des Snipping-Tools von Windows. True, wenn sie offen war."""
    root = user32.FindWindowW("SnipOverlayRootWindow", None)
    if not root or not user32.IsWindowVisible(wintypes.HWND(root)):
        return False
    title = ctypes.create_unicode_buffer(200)
    user32.GetWindowTextW(wintypes.HWND(root), title, 200)
    for h in (user32.FindWindowW("XamlWindow", title.value), root):
        if h:
            user32.ShowWindowAsync(wintypes.HWND(h), 0)  # sofort weg, das Schließen dauert einen Moment
            user32.PostMessageW(wintypes.HWND(h), 0x10, 0, 0)
    return True


class Hotkeys(QObject):
    triggered = Signal(str)   # Name des Shortcuts
    picked = Signal(int)      # 1, 2, 3 oder 0 (Esc), nur solange picking True ist
    quick_pressed = Signal(str)  # Taste einer Meldung gedrückt, "" = etwas anderes getippt
    recorded = Signal(object)  # (mods, vk) beim Festlegen eines neuen Shortcuts, None bei Esc

    def __init__(self):
        super().__init__()
        self.picking = False
        self.recording = False
        self.replace_windows = False  # das Snipping-Tool von Windows durch unseres ersetzen
        self.quick = {}       # {vk: Name}: gilt nur für den nächsten Tastendruck
        self._bindings = []   # [(name, mods, vk)]
        self._held = {}
        self._ready = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        self._ready.wait(5)

    def set_bindings(self, bindings):
        """bindings: Liste (name, (mods, vk))."""
        self._bindings = [(name, *combo) for name, combo in bindings if combo]
        user32.PostThreadMessageW(self._tid, 0x8001, 0, 0)

    def close(self):
        user32.PostThreadMessageW(self._tid, 0x0012, 0, 0)
        self._thread.join(2)

    def _on_key(self, code, wparam, lparam):
        if code == 0:
            vk = ctypes.cast(lparam, ctypes.POINTER(_KBD)).contents.vk
            if wparam in (0x100, 0x104):
                if self._down(vk):
                    return 1
            elif self._held.pop(vk, None):
                return 1
        return user32.CallNextHookEx(None, code, wparam, lparam)

    def _down(self, vk):
        """True, wenn die Taste uns gehört und Windows sie nicht sehen soll."""
        now = time.monotonic()
        if now - self._held.get(vk, -9) < 1.0:  # Wiederholung beim Gedrückthalten
            self._held[vk] = now
            return True
        if vk in MOD_KEYS:
            return False
        mods = _mods()
        if self.recording:
            self.recording = False
            self.recorded.emit(None if vk == ESC and not mods else (mods, vk))
        elif self.picking and vk in PICK_KEYS:
            self.picked.emit(PICK_KEYS[vk])
        elif self.quick and not mods and vk in self.quick:
            name, self.quick = self.quick[vk], {}
            self.quick_pressed.emit(name)
        else:
            if self.quick:  # der Nutzer tippt woanders weiter: Tasten sofort wieder freigeben
                self.quick = {}
                self.quick_pressed.emit("")
            name = next((n for n, m, v in self._bindings if v == vk and m == mods), None)
            if name is None:
                return False
            self.triggered.emit(name)
        self._held[vk] = now
        if mods & (WIN | ALT):  # sonst öffnet das Loslassen von Win das Startmenü
            user32.keybd_event(0xE8, 0, 0, 0)
            user32.keybd_event(0xE8, 0, 2, 0)
        return True

    def _run(self):
        self._tid = kernel32.GetCurrentThreadId()
        proc = HOOKPROC(self._on_key)
        module = kernel32.GetModuleHandleW(None)
        hook = None
        registered = []
        msg = wintypes.MSG()
        user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)
        kernel32.SetPriorityClass(kernel32.GetCurrentProcess(), 0x80)  # hoch; auch die Oberfläche, denn beide teilen sich Python
        kernel32.SetThreadPriority(kernel32.GetCurrentThread(), 15)
        user32.SetTimer(None, 0, 50, None)
        hooked = closed = due = 0.0
        user32.PostThreadMessageW(self._tid, 0x8001, 0, 0)
        self._ready.set()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            now = time.monotonic()
            if msg.message == 0x8001 or now - hooked > 2:  # Windows entfernt Haken nach Aussetzern still, deshalb auffrischen
                old, hook, hooked = hook, user32.SetWindowsHookExW(13, proc, module, 0), now
                if old:
                    user32.UnhookWindowsHookEx(old)
            if msg.message == 0x0113 and self.replace_windows and _close_windows_snip():
                if now - closed > 1:
                    due = now + 0.12  # erst wenn es vom Bildschirm verschwunden ist, sonst wäre es im Screenshot
                closed = now
            if due and now >= due:
                due = 0.0
                self.triggered.emit("snip")
            if msg.message == 0x8001:
                for i in range(len(registered)):
                    user32.UnregisterHotKey(None, i + 1)
                registered = list(self._bindings)
                for i, (_, mods, vk) in enumerate(registered):
                    user32.RegisterHotKey(None, i + 1, mods | 0x4000, vk)  # belegt ist kein Problem, der Haken reicht
            elif msg.message == 0x0312 and msg.wParam - 1 < len(registered):
                self.triggered.emit(registered[msg.wParam - 1][0])
        if hook:
            user32.UnhookWindowsHookEx(hook)
