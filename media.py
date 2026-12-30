"""Nachbearbeitung: verkleinern ohne sichtbaren Verlust, Short erstellen, Tonspuren für YouTube mischen.

Alle Funktionen bekommen ein job-Objekt mit job.progress(anteil, text), job.cancelled und job.attach(prozess).
"""
import json
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path

from capture import MIX, NO_WINDOW, tool

SHORT_MAX = 180.0


class Cancelled(Exception):
    pass


def probe(path):
    out = subprocess.run([tool("ffprobe"), "-v", "error", "-show_entries",
                          "format=duration,size:stream=codec_type,codec_name,pix_fmt,color_space,nb_frames,width,height,avg_frame_rate",
                          "-of", "json", str(path)],
                         capture_output=True, text=True, encoding="utf-8", creationflags=NO_WINDOW).stdout
    data = json.loads(out or "{}")
    video = next((s for s in data.get("streams", []) if s["codec_type"] == "video"), None)
    if not video:
        raise RuntimeError("Die Datei enthält kein Video.")
    num, den = map(int, video["avg_frame_rate"].split("/"))
    return {"duration": float(data["format"].get("duration", 0)), "size": int(data["format"]["size"]),
            "width": video["width"], "height": video["height"], "fps": num / den if den else 60,
            "codec": video["codec_name"], "pix_fmt": video.get("pix_fmt"), "matrix": video.get("color_space", "unknown"),
            "frames": int(video.get("nb_frames", 0)),
            "audio": sum(s["codec_type"] == "audio" for s in data["streams"])}


def run(args, job, duration=0.0, span=(0.0, 1.0), text=""):
    """ffmpeg ausführen, Fortschritt melden, Abbruch beachten. Liefert die Meldungen von ffmpeg."""
    cmd = [tool("ffmpeg"), "-hide_banner", "-y", "-nostdin", "-stats_period", "0.3", *map(str, args)]
    proc = subprocess.Popen(cmd, stderr=subprocess.PIPE, stdout=subprocess.DEVNULL, text=True, encoding="utf-8",
                            errors="replace", creationflags=NO_WINDOW)
    job.attach(proc)
    log = []
    for line in proc.stderr:  # Zeilenenden "\r" werden im Textmodus mit getrennt
        if job.cancelled:
            proc.kill()
            proc.wait()
            raise Cancelled
        m = re.search(r"time=(\d+):(\d+):([\d.]+)", line)
        if m and duration:
            done = (int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3])) / duration
            job.progress(span[0] + (span[1] - span[0]) * min(done, 1.0), text)
        elif not m:
            log = log[-40:] + [line]
    failed = proc.wait()
    job.attach(None)
    if job.cancelled:
        raise Cancelled
    if failed:
        raise RuntimeError("ffmpeg meldet: " + "".join(log)[-400:])
    return "".join(log)


def av1(cq):
    """Schnellste Stufe ohne sichtbaren Verlust. Ohne maxrate deckelt der Treiber bei 60 Mbit/s."""
    return ["-c:v", "av1_nvenc", "-preset", "p3", "-rc", "vbr", "-cq", cq, "-b:v", "0", "-maxrate", "400M", "-bufsize", "400M", "-g", "120"]


def put_in_place(new, path, job):
    """Setzt das neue Video an die Stelle des alten. Wartet, solange das alte noch irgendwo geöffnet ist."""
    while True:
        if job.cancelled or not path.exists():  # inzwischen vom Nutzer gelöscht oder verschoben
            raise Cancelled
        try:
            old = path.stat()
            os.utime(new, (old.st_atime, old.st_mtime))
            os.replace(new, path)
            return
        except PermissionError:
            job.progress(0.99, "Wartet, bis das Video nirgends mehr geöffnet ist")
            time.sleep(0.5)


def sibling(path, suffix):
    path = Path(path)
    out, n = path.with_name(f"{path.stem}{suffix}.mp4"), 2
    while out.exists():
        out, n = path.with_name(f"{path.stem}{suffix} {n}.mp4"), n + 1
    return out


def compress(path, job):
    """Wandelt ein großes Video in ein kleines um. Neue Aufnahmen sind schon klein und brauchen das nicht."""
    path = Path(path)
    info = probe(path)
    on_gpu = info["codec"] in ("h264", "hevc", "av1") and info["pix_fmt"] in ("yuv420p", "yuv420p10le")
    decode = ["-hwaccel", "cuda", "-hwaccel_output_format", "cuda"] if on_gpu else []
    convert = ["-vf", "scale_cuda=format=p010le"] if on_gpu else ["-pix_fmt", "p010le"]
    out = sibling(path, " klein")
    try:
        run([*decode, "-i", path, "-map", "0:v:0", "-map", "0:a?", *convert, *av1(30), "-c:a", "copy", "-fps_mode", "passthrough",
             "-movflags", "+faststart", out], job, info["duration"], (0.0, 1.0), "Verkleinere …")
        size = out.stat().st_size
        if size > info["size"] * 0.95:
            raise RuntimeError("Das Video ist schon so klein, wie es ohne sichtbaren Verlust geht.")
        new = probe(out)
        if abs(new["duration"] - info["duration"]) > 0.5 or new["audio"] != info["audio"] or abs(new["frames"] - info["frames"]) > 2:
            raise RuntimeError("Das verkleinerte Video ist unvollständig. Das Original ist unverändert.")  # danach darf es gelöscht werden
    except BaseException:
        out.unlink(missing_ok=True)
        raise
    return {"path": out, "before": info["size"], "after": size}


def short_start(base):
    """Womit ein Short anfängt: (Ansichten, Mitte x, Mitte y, Breite des Ausschnitts). Ist das Bild nicht breit, zeigt eine
    Ansicht schon fast alles. Sonst oben das ganze Bild und darunter ein großer Ausschnitt."""
    x, y, w, h = base
    return (1, x + w / 2, y + h / 2, w * 0.85) if w / h < 1.5 else (2, x + w / 2, y + h / 2, w)


def short_plan(base, short):
    """Was wohin kommt: [(Ausschnitt im Video, Platz im 1080x1920-Short)], der verschiebbare Ausschnitt zuletzt."""
    x, y, w, h = base
    views, cx, cy, width = short
    top = min(960, round(1080 * h / w / 2) * 2) if views == 2 else 0
    ratio = 1080 / (1920 - top)
    widest = min(w, h * ratio) if views == 2 else w
    width = min(max(width, widest * 0.25), widest)
    height = min(h, width / ratio)
    part = min(max(cx - width / 2, x), x + w - width), min(max(cy - height / 2, y), y + h - height), width, height
    if views == 2:
        s = min(1080 / w, top / h)
        return [(tuple(base), ((1080 - w * s) / 2, (top - h * s) / 2, w * s, h * s)), (part, (0, top, 1080, 1920 - top))]
    tall = 1080 * height / width
    return [(part, (0, (1920 - tall) / 2, 1080, tall))]


def short_graph(base, short, fps):
    """ffmpeg-Filter von [v], dem schon auf base zugeschnittenen Video, zum fertigen Short [short]."""
    even = lambda *values: [round(v / 2) * 2 for v in values]
    plan = short_plan(base, short)
    x, y, w, h = plan[-1][0]
    x, y, w, h = even(x - base[0], y - base[1], w, h)
    _, down, _, tall = even(*plan[-1][1])
    part = f"crop={w}:{h}:{x}:{y},scale=1080:{tall}:flags=lanczos,setsar=1"
    if len(plan) == 2:
        graph = (f"split[x][y];[x]scale=1080:{down}:force_original_aspect_ratio=decrease:flags=lanczos,pad=1080:{down}:-1:-1,setsar=1[t];"
                 f"[y]{part}[b];[t][b]vstack")
    elif tall >= 1918:
        graph = part.replace(f"1080:{tall}", "1080:1920")
    else:  # der Rest wird mit dem unscharfen, dunkleren Bild gefüllt
        graph = (f"split[x][y];[x]scale=54:96:force_original_aspect_ratio=increase,crop=54:96,gblur=2,lutyuv=y=16+(val-16)*0.45,"
                 f"scale=1080:1920:flags=bicubic,setsar=1[t];[y]{part}[b];[t][b]overlay=0:{down}")
    return f"[v]format=yuv420p,fps={min(60, round(fps) or 60)},{graph},scale=out_color_matrix=bt709:out_range=tv,format=yuv420p[short]"


def separate(count):
    """Nummern der einzelnen Tonspuren. Bei dreien ist die erste die Mischung der anderen, ältere Aufnahmen haben keine."""
    return [1, 2] if count == 3 else list(range(count))


def _mix(count):
    """Mischung für ältere Aufnahmen mit zwei getrennten Spuren, sonst enthält schon die erste alles."""
    return f"[0:a:0][0:a:1]{MIX}[a]" if count == 2 else ""


SHORT_CODEC = ["-c:v", "h264_nvenc", "-preset", "p6", "-rc", "vbr", "-cq", "18", "-b:v", "0",
               "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709"]


def is_short(info):
    """Hochkant oder quadratisch und höchstens drei Minuten: Das ordnet YouTube von selbst als Short ein."""
    return info["height"] >= info["width"] and info["duration"] <= SHORT_MAX + 0.5


def for_upload(path, job):
    """YouTube spielt nur die erste Tonspur ab. Ältere Aufnahmen mit zwei Spuren werden deshalb gemischt (Bild unverändert).

    Liefert (Pfad, ist_temporär).
    """
    info = probe(path)
    if info["audio"] != 2:
        return Path(path), False
    out = Path(path).with_name(f".upload-{Path(path).stem}.mp4")
    try:
        run(["-i", path, "-filter_complex", _mix(2), "-map", "0:v:0", "-map", "[a]", "-c:v", "copy",
              "-c:a", "aac", "-b:a", "256k", out], job, info["duration"], (0.0, 0.1), "Mische Ton und Mikro …")
    except BaseException:
        out.unlink(missing_ok=True)
        raise
    return out, True
