"""Nachbearbeitung: verkleinern ohne sichtbaren Verlust, Short erstellen, Tonspuren für YouTube mischen.

Alle Funktionen bekommen ein job-Objekt mit job.progress(anteil, text) und job.cancelled.
"""
import json
import re
import subprocess
import tempfile
from pathlib import Path

from capture import NO_WINDOW, tool

BELOW_NORMAL = 0x00004000
TARGET_VMAF = 95.0  # ab hier ist im direkten Vergleich kein Unterschied mehr zu sehen
CQ_RANGE = (22, 46)
SHORT_MAX = 180.0


class Cancelled(Exception):
    pass


def probe(path):
    out = subprocess.run([tool("ffprobe"), "-v", "error", "-show_entries",
                          "format=duration,size:stream=codec_type,codec_name,width,height,avg_frame_rate",
                          "-of", "json", str(path)],
                         capture_output=True, text=True, encoding="utf-8", creationflags=NO_WINDOW).stdout
    data = json.loads(out or "{}")
    video = next((s for s in data.get("streams", []) if s["codec_type"] == "video"), None)
    if not video:
        raise RuntimeError("Die Datei enthält kein Video.")
    num, den = map(int, video["avg_frame_rate"].split("/"))
    return {"duration": float(data["format"].get("duration", 0)), "size": int(data["format"]["size"]),
            "width": video["width"], "height": video["height"], "fps": num / den if den else 60,
            "codec": video["codec_name"],
            "audio": sum(s["codec_type"] == "audio" for s in data["streams"])}


def _run(args, job, duration=0.0, span=(0.0, 1.0), text=""):
    """ffmpeg ausführen, Fortschritt melden, Abbruch beachten. Liefert die Meldungen von ffmpeg."""
    cmd = [tool("ffmpeg"), "-hide_banner", "-y", "-nostdin", "-stats_period", "0.3", *map(str, args)]
    proc = subprocess.Popen(cmd, stderr=subprocess.PIPE, stdout=subprocess.DEVNULL, text=True, encoding="utf-8",
                            errors="replace", creationflags=NO_WINDOW | BELOW_NORMAL)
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
    if proc.wait():
        raise RuntimeError("ffmpeg meldet: " + "".join(log)[-400:])
    return "".join(log)


def _av1(cq):
    return ["-c:v", "av1_nvenc", "-preset", "p7", "-tune", "uhq", "-rc", "vbr", "-cq", cq, "-b:v", "0", "-pix_fmt", "p010le"]


def _sibling(path, suffix):
    path = Path(path)
    out, n = path.with_name(f"{path.stem}{suffix}.mp4"), 2
    while out.exists():
        out, n = path.with_name(f"{path.stem}{suffix} {n}.mp4"), n + 1
    return out


def compress(path, job):
    """Sucht an drei Ausschnitten die stärkste Stufe ohne sichtbaren Unterschied und wandelt damit alles um."""
    info = probe(path)
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        length = min(2.0, info["duration"])
        starts = sorted({max(0.0, info["duration"] * p - length / 2) for p in (0.2, 0.5, 0.8)}) if info["duration"] > 8 else [0.0]
        samples = []
        for i, start in enumerate(starts):
            ref = tmp / f"ref{i}.mkv"
            _run(["-ss", f"{start:.3f}", "-i", path, "-t", length, "-map", "0:v:0", "-c", "copy", "-avoid_negative_ts", "make_zero", ref], job)
            samples.append(ref)

        def quality(cq):
            worst = 100.0
            for ref in samples:
                small = tmp / "test.mkv"
                _run(["-i", ref, *_av1(cq), "-fps_mode", "passthrough", small], job)
                log = _run(["-i", small, "-i", ref, "-lavfi",
                            "[0:v]format=yuv420p,setpts=N/60/TB[a];[1:v]format=yuv420p,setpts=N/60/TB[b];"
                            "[a][b]libvmaf=n_threads=6:n_subsample=4", "-f", "null", "-"], job)
                worst = min(worst, float(re.search(r"VMAF score: ([\d.]+)", log)[1]))
                if worst < TARGET_VMAF:
                    break
            return worst

        low, high = CQ_RANGE
        best, score = None, 0.0
        step = 0
        while low <= high:
            job.progress(0.03 * step, "Suche beste Einstellung …")
            step += 1
            cq = (low + high) // 2
            q = quality(cq)
            if q >= TARGET_VMAF:
                best, score, low = cq, q, cq + 1
            else:
                high = cq - 1
        if best is None:
            raise RuntimeError("Dieses Video lässt sich nicht ohne sichtbaren Verlust verkleinern.")
    out = _sibling(path, " klein")
    try:
        _run(["-i", path, "-map", "0:v:0", "-map", "0:a?", *_av1(best), "-c:a", "copy", "-fps_mode", "passthrough",
              "-movflags", "+faststart", out], job, info["duration"], (0.15, 1.0), "Verkleinere …")
        size = out.stat().st_size
        if size > info["size"] * 0.95:
            raise RuntimeError("Das Video ist schon so klein, wie es ohne sichtbaren Verlust geht.")
        if abs(probe(out)["duration"] - info["duration"]) > 0.5:  # danach darf das Original gelöscht werden
            raise RuntimeError("Das verkleinerte Video ist unvollständig. Das Original ist unverändert.")
    except BaseException:
        out.unlink(missing_ok=True)
        raise
    return {"path": out, "before": info["size"], "after": size, "quality": score}


def short_layout(width, height):
    """Höhe des oberen Bereichs im 1080x1920-Short; darunter liegt die Handy-Ansicht."""
    return min(960, round(1080 * height / width / 2) * 2)


def _mix(count):
    return f"[0:a:0][0:a:1]amix=inputs=2:normalize=0:duration=longest,alimiter=limit=0.95:level=0[a]" if count > 1 else ""


def make_short(path, start, end, job):
    """Oben das ganze Bild, direkt darunter die mittige Handy-Ansicht, zusammen 1080x1920."""
    info = probe(path)
    length = min(end - start, SHORT_MAX)
    top = short_layout(info["width"], info["height"])
    bottom = 1920 - top
    graph = (f"[0:v]split[x][y];"
             f"[x]scale=1080:{top}:force_original_aspect_ratio=decrease:flags=lanczos,pad=1080:{top}:-1:-1,setsar=1[t];"
             f"[y]scale=1080:{bottom}:force_original_aspect_ratio=increase:flags=lanczos,crop=1080:{bottom},setsar=1[b];"
             f"[t][b]vstack,fps={min(60, round(info['fps']) or 60)},"
             f"scale=out_color_matrix=bt709:out_range=tv,format=yuv420p[v]")
    mix = _mix(info["audio"])
    audio = ["-map", "[a]"] if mix else ["-map", "0:a?"]
    out = _sibling(path, " Short")
    try:
        _run(["-ss", f"{start:.3f}", "-i", path, "-t", f"{length:.3f}", "-filter_complex", graph + (";" + mix if mix else ""),
              "-map", "[v]", *audio, "-c:v", "h264_nvenc", "-preset", "p6", "-rc", "vbr", "-cq", "18", "-b:v", "0",
              "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
              "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", out],
             job, length, text="Erstelle Short …")
    except BaseException:
        out.unlink(missing_ok=True)
        raise
    return out


def for_upload(path, job):
    """YouTube spielt nur die erste Tonspur ab. Bei zwei Spuren entsteht deshalb eine Mischfassung (Bild unverändert).

    Liefert (Pfad, ist_temporär).
    """
    info = probe(path)
    if info["audio"] < 2:
        return Path(path), False
    out = Path(path).with_name(f".upload-{Path(path).stem}.mp4")
    try:
        _run(["-i", path, "-filter_complex", _mix(2), "-map", "0:v:0", "-map", "[a]", "-c:v", "copy",
              "-c:a", "aac", "-b:a", "256k", out], job, info["duration"], (0.0, 0.1), "Mische Ton und Mikro …")
    except BaseException:
        out.unlink(missing_ok=True)
        raise
    return out, True
