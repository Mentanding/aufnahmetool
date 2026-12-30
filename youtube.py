"""Google-Anmeldung und YouTube-Upload über die offizielle YouTube-Schnittstelle.

Angemeldet wird im normalen Browser bei Google. Das Tool sieht nie ein Passwort, es bekommt nur einen
Zugangsschlüssel, den Windows verschlüsselt für dieses Benutzerkonto ablegt.
"""
import base64
import ctypes
import hashlib
import json
import secrets
import time
import webbrowser
from ctypes import wintypes
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse

import requests

from media import Cancelled, for_upload

SCOPES = "https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.readonly"
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://www.googleapis.com/youtube/v3"
UPLOAD = "https://www.googleapis.com/upload/youtube/v3"
CHUNK = 16 * 1024 * 1024  # Vielfaches von 256 KB, so verlangt es YouTube

CATEGORIES = {"Gaming": "20", "Unterhaltung": "24", "Menschen & Blogs": "22", "Comedy": "23", "Film & Animation": "1",
              "Musik": "10", "Sport": "17", "Tipps & Tricks": "26", "Bildung": "27", "Wissenschaft & Technik": "28",
              "Autos & Fahrzeuge": "2"}


class NotLoggedIn(Exception):
    pass


class _Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.c_void_p)]


def _dpapi(data, protect):
    buf = ctypes.create_string_buffer(data, len(data))
    src, dst = _Blob(len(data), ctypes.cast(buf, ctypes.c_void_p)), _Blob()
    fn = ctypes.windll.crypt32.CryptProtectData if protect else ctypes.windll.crypt32.CryptUnprotectData
    if not fn(ctypes.byref(src), None, None, None, None, 1, ctypes.byref(dst)):
        raise OSError("Windows konnte die Anmeldedaten nicht ver- oder entschlüsseln.")
    out = ctypes.string_at(dst.data, dst.size)
    ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(dst.data))
    return out


class Account:
    """Zugangsdaten: client (aus der Google-Cloud-Datei), refresh-Schlüssel und Kanalname."""

    def __init__(self, folder):
        self.file = Path(folder) / "youtube.dat"
        self.data = {}
        self._access = ("", 0.0)
        if self.file.exists():
            try:
                self.data = json.loads(_dpapi(self.file.read_bytes(), False))
            except (OSError, ValueError):
                pass

    def _save(self):
        self.file.parent.mkdir(parents=True, exist_ok=True)
        self.file.write_bytes(_dpapi(json.dumps(self.data).encode(), True))

    @property
    def has_client(self):
        return "client_id" in self.data

    @property
    def logged_in(self):
        return "refresh" in self.data

    @property
    def channel(self):
        return self.data.get("channel", "")

    def load_client(self, path):
        try:
            entry = json.loads(Path(path).read_text("utf-8"))["installed"]
            self.data = {"client_id": entry["client_id"], "client_secret": entry["client_secret"]}
        except (ValueError, KeyError, TypeError):
            raise RuntimeError("Das ist nicht die richtige Datei. Der Client muss vom Typ „Desktop-App“ sein.") from None
        self._save()

    def logout(self):
        token = self.data.pop("refresh", None)
        self.data.pop("channel", None)
        self._access = ("", 0.0)
        self._save()
        if token:
            try:
                requests.post("https://oauth2.googleapis.com/revoke", data={"token": token}, timeout=10)
            except requests.RequestException:
                pass

    def login(self, job):
        """Öffnet die Google-Anmeldung im Browser und wartet auf die Rückmeldung."""
        verifier, state = secrets.token_urlsafe(64), secrets.token_urlsafe(24)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        answer = {}

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                query = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
                ok = query.get("state") == state and ("code" in query or "error" in query)
                if ok:
                    answer.update(query)
                text = "Fertig. Du kannst dieses Fenster schließen." if ok and "code" in query else "Anmeldung nicht abgeschlossen."
                self.send_response(200 if ok else 400)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(f"<!doctype html><title>Aufnahmetool</title><body style='font:18px Segoe UI;"
                                 f"background:#16181d;color:#eee;padding:60px;text-align:center'>{text}".encode())

            def log_message(self, *_):
                pass

        server = HTTPServer(("127.0.0.1", 0), Handler)
        server.timeout = 0.5
        redirect = f"http://127.0.0.1:{server.server_port}"
        try:
            webbrowser.open(AUTH_URL + "?" + urlencode({
                "client_id": self.data["client_id"], "redirect_uri": redirect, "response_type": "code", "scope": SCOPES,
                "code_challenge": challenge, "code_challenge_method": "S256", "state": state,
                "access_type": "offline", "prompt": "consent"}))
            deadline = time.time() + 300
            while not answer:
                if job.cancelled:
                    raise Cancelled
                if time.time() > deadline:
                    raise RuntimeError("Die Anmeldung hat zu lange gedauert.")
                server.handle_request()
        finally:
            server.server_close()
        if "code" not in answer:
            raise RuntimeError("Google hat die Anmeldung abgelehnt: " + answer.get("error", ""))
        reply = requests.post(TOKEN_URL, timeout=30, data={
            "client_id": self.data["client_id"], "client_secret": self.data["client_secret"], "code": answer["code"],
            "code_verifier": verifier, "grant_type": "authorization_code", "redirect_uri": redirect})
        if not reply.ok:
            raise RuntimeError(_error(reply))
        token = reply.json()
        if "youtube.upload" not in token.get("scope", "") or "refresh_token" not in token:
            raise RuntimeError("Bitte bei der Anmeldung alle Häkchen setzen, sonst darf das Tool nicht hochladen.")
        self._access = (token["access_token"], time.time() + token["expires_in"] - 60)
        self.data["refresh"] = token["refresh_token"]
        items = requests.get(f"{API}/channels", params={"part": "snippet", "mine": "true"}, headers=self.headers(),
                             timeout=30).json().get("items", [])
        self.data["channel"] = items[0]["snippet"]["title"] if items else "YouTube"
        self._save()
        return self.channel

    def headers(self):
        token, until = self._access
        if time.time() > until:
            if not self.logged_in:
                raise NotLoggedIn("Bitte zuerst bei YouTube anmelden.")
            reply = requests.post(TOKEN_URL, timeout=30, data={
                "client_id": self.data["client_id"], "client_secret": self.data["client_secret"],
                "refresh_token": self.data["refresh"], "grant_type": "refresh_token"})
            if reply.status_code == 400:  # abgelaufen oder widerrufen
                self.data.pop("refresh")
                self._save()
                raise NotLoggedIn("Die YouTube-Anmeldung ist abgelaufen. Bitte in den Einstellungen neu anmelden.")
            reply.raise_for_status()
            token = reply.json()["access_token"]
            self._access = (token, time.time() + reply.json()["expires_in"] - 60)
        return {"Authorization": f"Bearer {token}"}


def _error(reply):
    try:
        err = reply.json()["error"]
        if isinstance(err, dict):
            reason = (err.get("errors") or [{}])[0].get("reason", "")
            known = {"quotaExceeded": "Das Tageslimit für Uploads ist erreicht. Morgen geht es wieder.",
                     "uploadLimitExceeded": "YouTube erlaubt diesem Kanal heute keine weiteren Uploads.",
                     "youtubeSignupRequired": "Dieses Google-Konto hat noch keinen YouTube-Kanal.",
                     "accessNotConfigured": "Im Google-Projekt ist die „YouTube Data API v3“ noch nicht aktiviert."}
            return known.get(reason) or err.get("message", str(err))
        return reply.json().get("error_description", err)
    except (ValueError, KeyError, TypeError):
        return f"Fehler {reply.status_code} von Google"


def metadata(title, description, tags, privacy, category, for_kids, publish_at=None):
    """Baut die Angaben zum Video und prüft die Grenzen von YouTube."""
    title = title.strip()
    if not title:
        raise ValueError("Bitte einen Titel eingeben.")
    if len(title) > 100:
        raise ValueError("Der Titel darf höchstens 100 Zeichen haben.")
    if len(description) > 5000:
        raise ValueError("Die Beschreibung darf höchstens 5000 Zeichen haben.")
    if any(c in title + description for c in "<>"):
        raise ValueError("Titel und Beschreibung dürfen kein < oder > enthalten.")
    tags = [t.strip() for t in tags.split(",") if t.strip()]
    if sum(len(t) + (2 if " " in t else 0) + 1 for t in tags) > 500:
        raise ValueError("Die Tags sind zusammen zu lang (höchstens 500 Zeichen).")
    status = {"privacyStatus": privacy, "selfDeclaredMadeForKids": for_kids}
    if publish_at:  # geplante Videos müssen bis dahin privat sein
        status.update(privacyStatus="private", publishAt=publish_at)
    return {"snippet": {"title": title, "description": description, "tags": tags, "categoryId": category}, "status": status}


def upload(account, path, meta, thumbnail, job):
    """Lädt ein Video hoch und setzt nach Verbindungsabbrüchen fort. Liefert (Video-ID, Hinweis)."""
    account.headers()  # Anmeldung prüfen, bevor die Vorbereitung Zeit kostet
    path, temporary = for_upload(path, job)
    try:
        video = _send(account, path, meta, job)
    finally:
        if temporary:
            path.unlink(missing_ok=True)
    note = ""
    if thumbnail:
        kind = "image/png" if str(thumbnail).lower().endswith("png") else "image/jpeg"
        reply = requests.post(f"{UPLOAD}/thumbnails/set", params={"videoId": video}, data=Path(thumbnail).read_bytes(),
                              headers={**account.headers(), "Content-Type": kind}, timeout=120)
        if not reply.ok:
            note = "Das Vorschaubild wurde nicht angenommen: " + _error(reply)
    return video, note


def _send(account, path, meta, job):
    size = path.stat().st_size
    reply = requests.post(f"{UPLOAD}/videos", params={"uploadType": "resumable", "part": "snippet,status"}, json=meta,
                          headers={**account.headers(), "X-Upload-Content-Length": str(size),
                                   "X-Upload-Content-Type": "video/mp4"}, timeout=60)
    if not reply.ok:
        raise RuntimeError(_error(reply))
    session, sent, failures = reply.headers["Location"], 0, 0
    with open(path, "rb") as f:
        while True:
            if job.cancelled:
                raise Cancelled
            job.progress(0.1 + 0.9 * sent / size, f"Lade hoch … {sent / 1e6:.0f} von {size / 1e6:.0f} MB")
            f.seek(sent)
            chunk = f.read(CHUNK)
            span = f"bytes {sent}-{sent + len(chunk) - 1}/{size}" if chunk else f"bytes */{size}"
            try:
                reply = requests.put(session, data=chunk, timeout=300,
                                     headers={**account.headers(), "Content-Range": span})
                if reply.status_code >= 500:
                    raise requests.ConnectionError
            except (requests.ConnectionError, requests.Timeout):
                failures += 1
                if failures > 10:
                    raise RuntimeError("Die Verbindung zu YouTube ist immer wieder abgebrochen.") from None
                job.progress(0.1 + 0.9 * sent / size, "Verbindung unterbrochen, versuche es weiter …")
                time.sleep(min(60, 2 ** failures))
                try:  # nachfragen, wie viel schon angekommen ist
                    reply = requests.put(session, timeout=60, headers={**account.headers(), "Content-Range": f"bytes */{size}"})
                except requests.RequestException:
                    continue
            else:
                failures = 0
            if reply.status_code in (200, 201):
                return reply.json()["id"]
            if reply.status_code == 308:
                got = reply.headers.get("Range")
                sent = int(got.rsplit("-", 1)[1]) + 1 if got else 0
            elif reply.status_code < 500:
                raise RuntimeError(_error(reply))
