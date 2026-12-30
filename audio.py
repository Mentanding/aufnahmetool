"""Tonaufnahme über WASAPI: Computer-Ton (Loopback) und Mikro als zwei getrennte Spuren.

Grundregeln gegen den "Ton wird plötzlich lauter"-Fehler:
- Das Tool verstellt nie eine Lautstärke und meldet sich nie als Telefonie-Programm an.
- Das Mikro eines Bluetooth-Kopfhörers wird im Modus "auto" nur mitgenommen, solange ein anderes
  Programm es ohnehin benutzt. Es selbst zu öffnen würde den Kopfhörer in den Telefonmodus schalten.
- Ändert sich die Lautstärke genau beim Öffnen der Tongeräte, wird sie zurückgestellt.
"""
import ctypes
import os
import threading
import time
from ctypes import POINTER, byref, c_float, c_int, c_int64, c_long, c_ubyte, c_uint32, c_uint64, c_void_p, c_wchar_p
from ctypes.wintypes import BOOL, DWORD, WORD

import comtypes
import comtypes.client
import numpy as np
from comtypes import COMMETHOD, GUID, HRESULT, IUnknown

RATE = 48000
FRAME = 4  # Bytes je Abtastwert: 2 Kanäle, 16 Bit
RENDER, CAPTURE = 0, 1


class PROPERTYKEY(ctypes.Structure):
    _fields_ = [("fmtid", GUID), ("pid", DWORD)]


class PROPVARIANT(ctypes.Structure):
    _fields_ = [("vt", WORD), ("r1", WORD), ("r2", WORD), ("r3", WORD), ("ptr", c_void_p), ("pad", c_void_p)]


class WAVEFORMATEX(ctypes.Structure):
    _pack_ = 1
    _layout_ = "ms"
    _fields_ = [("tag", WORD), ("channels", WORD), ("rate", DWORD), ("bytes_sec", DWORD),
                ("align", WORD), ("bits", WORD), ("extra", WORD)]


class IPropertyStore(IUnknown):
    _iid_ = GUID("{886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99}")
    _methods_ = [
        COMMETHOD([], HRESULT, "GetCount", (["out"], POINTER(DWORD))),
        COMMETHOD([], HRESULT, "GetAt", (["in"], DWORD), (["out"], POINTER(PROPERTYKEY))),
        COMMETHOD([], HRESULT, "GetValue", (["in"], POINTER(PROPERTYKEY)), (["in"], POINTER(PROPVARIANT))),
    ]


class IMMDevice(IUnknown):
    _iid_ = GUID("{D666063F-1587-4E43-81F1-B948E807363F}")
    _methods_ = [
        COMMETHOD([], HRESULT, "Activate", (["in"], POINTER(GUID)), (["in"], DWORD), (["in"], c_void_p),
                  (["out"], POINTER(POINTER(IUnknown)))),
        COMMETHOD([], HRESULT, "OpenPropertyStore", (["in"], DWORD), (["out"], POINTER(POINTER(IPropertyStore)))),
        COMMETHOD([], HRESULT, "GetId", (["out"], POINTER(c_wchar_p))),
        COMMETHOD([], HRESULT, "GetState", (["out"], POINTER(DWORD))),
    ]


class IMMDeviceCollection(IUnknown):
    _iid_ = GUID("{0BD7A1BE-7A1A-44DB-8397-CC5392387B5E}")
    _methods_ = [
        COMMETHOD([], HRESULT, "GetCount", (["out"], POINTER(c_uint32))),
        COMMETHOD([], HRESULT, "Item", (["in"], c_uint32), (["out"], POINTER(POINTER(IMMDevice)))),
    ]


class IMMDeviceEnumerator(IUnknown):
    _iid_ = GUID("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
    _methods_ = [
        COMMETHOD([], HRESULT, "EnumAudioEndpoints", (["in"], c_int), (["in"], DWORD),
                  (["out"], POINTER(POINTER(IMMDeviceCollection)))),
        COMMETHOD([], HRESULT, "GetDefaultAudioEndpoint", (["in"], c_int), (["in"], c_int),
                  (["out"], POINTER(POINTER(IMMDevice)))),
        COMMETHOD([], HRESULT, "GetDevice", (["in"], c_wchar_p), (["out"], POINTER(POINTER(IMMDevice)))),
    ]


class IAudioClient(IUnknown):
    _iid_ = GUID("{1CB9AD4C-DBFA-4C32-B178-C2F568A703B2}")
    _methods_ = [
        COMMETHOD([], HRESULT, "Initialize", (["in"], c_int), (["in"], DWORD), (["in"], c_int64), (["in"], c_int64),
                  (["in"], POINTER(WAVEFORMATEX)), (["in"], c_void_p)),
        COMMETHOD([], HRESULT, "GetBufferSize", (["out"], POINTER(c_uint32))),
        COMMETHOD([], HRESULT, "GetStreamLatency", (["out"], POINTER(c_int64))),
        COMMETHOD([], HRESULT, "GetCurrentPadding", (["out"], POINTER(c_uint32))),
        COMMETHOD([], HRESULT, "IsFormatSupported", (["in"], c_int), (["in"], c_void_p), (["in"], c_void_p)),
        COMMETHOD([], HRESULT, "GetMixFormat", (["out"], POINTER(c_void_p))),
        COMMETHOD([], HRESULT, "GetDevicePeriod", (["out"], POINTER(c_int64)), (["out"], POINTER(c_int64))),
        COMMETHOD([], HRESULT, "Start"),
        COMMETHOD([], HRESULT, "Stop"),
        COMMETHOD([], HRESULT, "Reset"),
        COMMETHOD([], HRESULT, "SetEventHandle", (["in"], c_void_p)),
        COMMETHOD([], HRESULT, "GetService", (["in"], POINTER(GUID)), (["out"], POINTER(POINTER(IUnknown)))),
    ]


class IAudioCaptureClient(IUnknown):
    _iid_ = GUID("{C8ADBD64-E71E-48A0-A4DE-185C395CD317}")
    _methods_ = [
        COMMETHOD([], HRESULT, "GetBuffer", (["out"], POINTER(POINTER(c_ubyte))), (["out"], POINTER(c_uint32)),
                  (["out"], POINTER(DWORD)), (["out"], POINTER(c_uint64)), (["out"], POINTER(c_uint64))),
        COMMETHOD([], HRESULT, "ReleaseBuffer", (["in"], c_uint32)),
        COMMETHOD([], HRESULT, "GetNextPacketSize", (["out"], POINTER(c_uint32))),
    ]


class IAudioEndpointVolume(IUnknown):
    _iid_ = GUID("{5CDF2C82-841E-4546-9722-0CF74078229A}")
    _methods_ = [
        COMMETHOD([], HRESULT, "RegisterControlChangeNotify", (["in"], c_void_p)),
        COMMETHOD([], HRESULT, "UnregisterControlChangeNotify", (["in"], c_void_p)),
        COMMETHOD([], HRESULT, "GetChannelCount", (["out"], POINTER(c_uint32))),
        COMMETHOD([], HRESULT, "SetMasterVolumeLevel", (["in"], c_float), (["in"], c_void_p)),
        COMMETHOD([], HRESULT, "SetMasterVolumeLevelScalar", (["in"], c_float), (["in"], c_void_p)),
        COMMETHOD([], HRESULT, "GetMasterVolumeLevel", (["out"], POINTER(c_float))),
        COMMETHOD([], HRESULT, "GetMasterVolumeLevelScalar", (["out"], POINTER(c_float))),
    ]


class IAudioSessionControl2(IUnknown):
    # IAudioSessionControl und IAudioSessionControl2 zusammengefasst
    _iid_ = GUID("{BFB7FF88-7239-4FC9-8FA2-07C950BE9C6D}")
    _methods_ = [
        COMMETHOD([], HRESULT, "GetState", (["out"], POINTER(c_int))),
        COMMETHOD([], HRESULT, "GetDisplayName", (["out"], POINTER(c_void_p))),
        COMMETHOD([], HRESULT, "SetDisplayName", (["in"], c_wchar_p), (["in"], c_void_p)),
        COMMETHOD([], HRESULT, "GetIconPath", (["out"], POINTER(c_void_p))),
        COMMETHOD([], HRESULT, "SetIconPath", (["in"], c_wchar_p), (["in"], c_void_p)),
        COMMETHOD([], HRESULT, "GetGroupingParam", (["out"], POINTER(GUID))),
        COMMETHOD([], HRESULT, "SetGroupingParam", (["in"], c_void_p), (["in"], c_void_p)),
        COMMETHOD([], HRESULT, "RegisterAudioSessionNotification", (["in"], c_void_p)),
        COMMETHOD([], HRESULT, "UnregisterAudioSessionNotification", (["in"], c_void_p)),
        COMMETHOD([], HRESULT, "GetSessionIdentifier", (["out"], POINTER(c_void_p))),
        COMMETHOD([], HRESULT, "GetSessionInstanceIdentifier", (["out"], POINTER(c_void_p))),
        COMMETHOD([], HRESULT, "GetProcessId", (["out"], POINTER(DWORD))),
    ]


class IAudioSessionEnumerator(IUnknown):
    _iid_ = GUID("{E2F5BB11-0570-40CA-ACDD-3AA01277DEE8}")
    _methods_ = [
        COMMETHOD([], HRESULT, "GetCount", (["out"], POINTER(c_int))),
        COMMETHOD([], HRESULT, "GetSession", (["in"], c_int), (["out"], POINTER(POINTER(IUnknown)))),
    ]


class IAudioSessionManager2(IUnknown):
    _iid_ = GUID("{77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F}")
    _methods_ = [
        COMMETHOD([], HRESULT, "GetAudioSessionControl", (["in"], c_void_p), (["in"], DWORD), (["out"], POINTER(c_void_p))),
        COMMETHOD([], HRESULT, "GetSimpleAudioVolume", (["in"], c_void_p), (["in"], DWORD), (["out"], POINTER(c_void_p))),
        COMMETHOD([], HRESULT, "GetSessionEnumerator", (["out"], POINTER(POINTER(IAudioSessionEnumerator)))),
    ]


_NAME = PROPERTYKEY(GUID("{A45C254E-DF1C-4EFD-8020-67D146A850E0}"), 14)
_ENUMERATOR = PROPERTYKEY(GUID("{A45C254E-DF1C-4EFD-8020-67D146A850E0}"), 24)


def _enumerator():
    return comtypes.client.CreateObject(GUID("{BCDE0395-E52F-467C-8E3D-C4579291692E}"), interface=IMMDeviceEnumerator)


def _activate(dev, iface):
    return dev.Activate(byref(iface._iid_), 23, None).QueryInterface(iface)


def _prop(dev, key):
    pv = PROPVARIANT()
    dev.OpenPropertyStore(0).GetValue(byref(key), byref(pv))
    text = ctypes.wstring_at(pv.ptr) if pv.vt == 31 and pv.ptr else ""
    ctypes.windll.ole32.PropVariantClear(byref(pv))
    return text


def _default(flow):
    try:
        return _enumerator().GetDefaultAudioEndpoint(flow, 0)  # Rolle "Konsole", bewusst nicht "Kommunikation"
    except comtypes.COMError:
        return None


def is_bluetooth(dev):
    return _prop(dev, _ENUMERATOR).upper().startswith("BTH")


def microphones():
    """Liste (id, Name, ist_bluetooth) aller angeschlossenen Mikros."""
    col = _enumerator().EnumAudioEndpoints(CAPTURE, 1)
    devs = [col.Item(i) for i in range(col.GetCount())]
    return [(d.GetId(), _prop(d, _NAME), is_bluetooth(d)) for d in devs]


def _used_by_other_app(dev):
    sessions = _activate(dev, IAudioSessionManager2).GetSessionEnumerator()
    for i in range(sessions.GetCount()):
        s = sessions.GetSession(i).QueryInterface(IAudioSessionControl2)
        if s.GetState() == 1 and s.GetProcessId() not in (0, os.getpid()):
            return True
    return False


class _Stream:
    """Ein geöffnetes Tongerät."""

    def __init__(self, dev, loopback):
        self.id = dev.GetId()
        fmt = WAVEFORMATEX(1, 2, RATE, RATE * FRAME, FRAME, 16, 0)
        self.client = _activate(dev, IAudioClient)
        flags = 0x80000000 | 0x08000000 | (0x00020000 if loopback else 0)  # Windows rechnet auf 48 kHz Stereo um
        self.client.Initialize(0, flags, 10_000_000, 0, byref(fmt), None)
        self.capture = self.client.GetService(byref(IAudioCaptureClient._iid_)).QueryInterface(IAudioCaptureClient)
        self.client.Start()
        self.lead = self.end = 0.0

    def packets(self):
        # Bluetooth-Geräte puffern voraus, ihre Zeitstempel liegen dann bis zu 0,2 s in der Zukunft.
        # Dieser Vorlauf wird abgezogen, sonst käme der Ton später als das Bild.
        while self.capture.GetNextPacketSize():
            ptr, n, flags, _pos, qpc = self.capture.GetBuffer()
            data = bytes(n * FRAME) if flags & 2 else ctypes.string_at(ptr, n * FRAME)
            self.capture.ReleaseBuffer(n)
            when = None
            if not flags & 4:
                when = qpc / 1e7
                if when - self.end > 0.1:  # nach einer Pause beginnt der Vorlauf neu
                    self.lead = 0.0
                self.end = when + n / RATE
                self.lead = max(self.lead, when - time.perf_counter())
                when -= self.lead
            yield when, data

    def close(self):
        try:
            self.client.Stop()
        except comtypes.COMError:
            pass


class _Track:
    """Schreibt Ton lückenlos auf eine Zeitachse; Pausen werden mit Stille gefüllt."""

    TOLERANCE = RATE * 40 // 1000

    def __init__(self, path, t0):
        self.file = open(path, "wb")
        self.t0 = t0
        self.frames = 0
        self.peak = 0
        self.muted = False

    def write(self, when, data):
        if when is not None:
            gap = round((when - self.t0) * RATE) - self.frames
            if gap > self.TOLERANCE:
                self._silence(gap)
            elif gap < -self.TOLERANCE:
                data = data[-gap * FRAME:]
        if self.muted:
            data = bytes(len(data))
        elif data:
            self.peak = max(self.peak, int(np.abs(np.frombuffer(data, np.int16).astype(np.int32)).max()))
        self.file.write(data)
        self.frames += len(data) // FRAME

    def _silence(self, frames):
        while frames > 0:
            n = min(frames, RATE)
            self.file.write(bytes(n * FRAME))
            self.frames += n
            frames -= n

    def finish(self, end):
        self._silence(round((end - self.t0) * RATE) - self.frames)
        self.file.close()


class AudioRecorder:
    """Nimmt Computer-Ton und Mikro auf. mic: "auto", "aus" oder eine Geräte-ID."""

    def __init__(self, sys_path, mic_path, mic="auto", sys_muted=False, mic_muted=False):
        self.mic = mic
        self.t0 = time.perf_counter()
        self.sys = _Track(sys_path, self.t0)
        self.micro = _Track(mic_path, self.t0)
        self.sys.muted, self.micro.muted = sys_muted, mic_muted
        self.mic_open = False
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        self._thread.join(10)

    @property
    def mic_used(self):
        return self.micro.peak > 100  # rund -50 dB: darunter war nur Stille

    def _wanted_mic(self):
        if self.mic == "aus":
            return None
        if self.mic != "auto":
            dev = _enumerator().GetDevice(self.mic)
            if dev.GetState() == 1:  # sonst abgezogen oder deaktiviert: weiter wie bei "auto"
                return dev
        dev = _default(CAPTURE)
        if dev and is_bluetooth(dev) and not _used_by_other_app(dev):
            return None
        return dev

    def _run(self):
        comtypes.CoInitializeEx(0)
        try:
            self._loop()
        finally:
            end = time.perf_counter()
            self.sys.finish(end)
            self.micro.finish(end)

    def _loop(self):
        streams = {RENDER: None, CAPTURE: None}
        tracks = {RENDER: self.sys, CAPTURE: self.micro}
        volume, guard_until = None, 0.0
        next_check = 0.0
        while not self._stop.is_set():
            now = time.perf_counter()
            if now >= next_check:  # neue Kopfhörer, abgezogenes Mikro usw. laufend übernehmen
                next_check = now + 0.5
                for flow in (RENDER, CAPTURE):
                    try:
                        dev = _default(RENDER) if flow == RENDER else self._wanted_mic()
                        want = dev.GetId() if dev else None
                        have = streams[flow].id if streams[flow] else None
                        if want != have:
                            if streams[flow]:
                                streams[flow].close()
                                streams[flow] = None
                            if dev:
                                out = _default(RENDER)
                                if out:
                                    volume = _activate(out, IAudioEndpointVolume)
                                    level = volume.GetMasterVolumeLevelScalar()
                                    guard_until = now + 1.5
                                streams[flow] = _Stream(dev, flow == RENDER)
                    except comtypes.COMError:
                        streams[flow] = None
                self.mic_open = streams[CAPTURE] is not None
            if volume and now < guard_until:
                try:
                    if abs(volume.GetMasterVolumeLevelScalar() - level) > 0.005:
                        volume.SetMasterVolumeLevelScalar(level, None)
                except comtypes.COMError:
                    volume = None
            for flow, stream in streams.items():
                if stream:
                    try:
                        for when, data in stream.packets():
                            tracks[flow].write(when, data)
                    except comtypes.COMError:  # Gerät verschwunden, wird oben neu geöffnet
                        stream.close()
                        streams[flow] = None
            self._stop.wait(0.01)
        for stream in streams.values():
            if stream:
                stream.close()
