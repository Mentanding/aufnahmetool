# Aufnahmetool

Bildschirm aufnehmen, Screenshots machen und bearbeiten, Videos verkleinern, Shorts bauen und auf YouTube hochladen. Alles in einem kleinen Programm für Windows, das unauffällig neben der Uhr läuft.

*English: a small Windows screen recorder and snipping tool in the spirit of ShadowPlay. The interface and this documentation are in German. Requires an NVIDIA graphics card.*

<p>
<img src="docs/bilder/aufnahme.png" width="260" alt="Seite Aufnahme">
<img src="docs/bilder/videos.png" width="260" alt="Seite Videos">
<img src="docs/bilder/einstellungen.png" width="260" alt="Seite Einstellungen">
</p>

Die Bilder zeigen die echte Oberfläche mit Beispielinhalten.

## Inhalt

[Voraussetzungen](#voraussetzungen) · [Installation](#installation) · [Shortcuts](#shortcuts) · [Aufnehmen](#aufnehmen) · [Screenshots](#screenshots) · [Bild bearbeiten](#bild-bearbeiten) · [Videos verkleinern](#videos-verkleinern) · [Short erstellen](#short-erstellen) · [YouTube](#auf-youtube-hochladen) · [Einstellungen](#einstellungen) · [Datenschutz](#datenschutz) · [Technik](#so-funktioniert-es) · [Grenzen](#bekannte-grenzen)

## Voraussetzungen

- Windows 11. Nur dort ist das Programm getestet.
- NVIDIA-Grafikkarte. Aufgenommen wird mit ihrem Videochip (NVENC). Zum Verkleinern muss die Karte AV1 beherrschen, also ab der RTX-40-Reihe.
- Python 3.13
- [ffmpeg](https://www.gyan.dev/ffmpeg/builds/) ab Version 8 in der „full“-Fassung, erreichbar über den `PATH`. Benötigt werden unter anderem `gfxcapture`, `h264_nvenc`, `av1_nvenc` und `libvmaf`.

## Installation

In PowerShell im Projektordner:

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python main.py
```

Als eigenständiges Programm bauen, das danach ohne Python und mit eigenem ffmpeg läuft:

```powershell
.venv\Scripts\python build.py
```

Das Ergebnis liegt in `dist\Aufnahmetool\Aufnahmetool.exe`. Läuft das Programm gerade, baut `build.py dist_neu` in einen anderen Ordner. Mit `Aufnahmetool.exe --hintergrund` startet es ohne Fenster, praktisch für den Autostart.

## Shortcuts

| Taste | Wirkung |
|---|---|
| Strg+F9 | Aufnahme starten und stoppen |
| Strg+F10 | Computer-Ton stumm, auch während der Aufnahme |
| Strg+F11 | Mikro stumm, auch während der Aufnahme |
| Win+Shift+S oder Druck | Screenshot (ersetzt das Snipping-Tool von Windows, abschaltbar) |

Jede Funktion kann bis zu zwei eigene Shortcuts haben. In den Einstellungen den Shortcut anklicken und die neuen Tasten drücken. Rücktaste entfernt ihn, Esc bricht ab.

## Aufnehmen

<img src="docs/bilder/aufnahme-laeuft.png" width="300" alt="Laufende Aufnahme">

**Was aufgenommen wird.** Entweder das Fenster, das beim Start aktiv ist, oder der ganze Bildschirm. Welches Fenster erkannt wurde, steht unter dem roten Knopf.

**Chrome.** Für Chrome lässt sich wählen, was im Video landet. Das funktioniert mit Tabs oben und mit Tabs an der Seite:

| Auswahl | Im Video |
|---|---|
| Nur das Bild | nur die Webseite |
| Bild + Tabs (ohne URL) | Webseite und Tabs |
| Bild + URL (ohne Tabs) | Webseite und Adressleiste |
| Ganzes Chrome-Fenster | alles |

Klappt eine seitliche Tableiste über die Seite aus, obwohl Tabs abgewählt sind, erscheint sie nicht im Video. An ihrer Stelle steht solange das letzte Bild ohne Leiste.

**Bilder pro Sekunde.** 24, 30, 50, 60, 90, 120, 144, 165, 240 oder „Unbegrenzt“.

**Ton.** Computer-Ton und Mikro landen auf zwei getrennten Spuren, das Mikro nur dann, wenn darauf etwas zu hören war. Neu angeschlossene oder deaktivierte Mikros erkennt das Programm von selbst.

**Bluetooth-Kopfhörer.** Öffnet ein Programm deren Mikro, schaltet Windows in den Telefonmodus, und der Ton klingt schlechter oder plötzlich lauter. Die Einstellung „Automatisch“ nimmt ein Bluetooth-Mikro deshalb nur mit, solange ein anderes Programm es ohnehin benutzt, zum Beispiel Discord.

**F11 und Größenänderungen.** Die Aufnahme läuft weiter. Das Video bekommt die größte vorgekommene Auflösung.

**Anzeige.** Während der Aufnahme zeigt eine kleine Einblendung Laufzeit, Ton und Mikro. Sie sitzt in der Ecke des aufgenommenen Fensters, bleibt im Vordergrund, lässt Klicks durch und ist im Video nicht zu sehen. Das Symbol neben der Uhr blinkt rot, und Start und Ende meldet ein kurzer Ton, der nicht mit aufgenommen wird.

<img src="docs/bilder/anzeige.png" width="150" alt="Anzeige während der Aufnahme">

**Danach.** Eine Meldung bietet die nächsten Schritte an. Liegt die Maus darauf, wartet sie.

<img src="docs/bilder/meldung-aufnahme.png" width="390" alt="Meldung nach der Aufnahme">

Gespeichert wird im Videoordner von ShadowPlay, falls vorhanden, sonst unter `Videos\NVIDIA`, sortiert nach Programm. Wird das Aufnahmetool mitten in einer Aufnahme beendet, etwa durch einen Absturz, versucht es sie beim nächsten Start zu retten.

## Screenshots

Der Bildschirm wird eingefroren, dann wählst du mit einer Taste oder per Klick:

- **1 Vollbild** macht sofort ein Foto.
- **2 Rechteck** ziehst du mit der Maus auf.
- **3 Fenster** fotografiert das Fenster unter der Maus, auch wenn ein anderes davorliegt.

Esc oder Rechtsklick bricht ab. Beim nächsten Mal startet der Screenshot gleich im zuletzt benutzten Modus.

<img src="docs/bilder/screenshot-rechteck.png" width="700" alt="Rechteck aufziehen">

**Chrome ohne Tabs und Adressleiste.** Im Fenster-Modus lässt das Mausrad nach unten zuerst die Tabs weg, dann auch die Adressleiste. Was nicht aufs Foto kommt, ist rot markiert. Die Stufe wird gemerkt.

<img src="docs/bilder/screenshot-nur-seite.png" width="700" alt="Nur die Webseite fotografieren">

Jedes Bild landet in der Zwischenablage und als PNG unter `Bilder\Aufnahmetool`. Das Programm prüft, ob es wirklich in der Zwischenablage angekommen ist, und sagt Bescheid, falls nicht.

## Bild bearbeiten

<img src="docs/bilder/editor.png" width="700" alt="Bildbearbeitung">

- Zeichnen in sechs Farben mit einstellbarer Strichstärke
- Zuschneiden
- Unkenntlich machen
- Schwärzen. Für Passwörter und andere wirklich geheime Angaben die sichere Wahl.
- Zurück mit Strg+Z, vor mit Strg+Y

„Fertig“ oder Strg+S speichert neben dem Original als `… bearbeitet.png` und kopiert das Ergebnis. Das Original bleibt unverändert.

## Videos verkleinern

Das Programm testet an bis zu drei Ausschnitten, wie stark sich das Video verkleinern lässt, ohne dass man es sieht. Maßstab ist die Bildtreue nach [VMAF](https://github.com/Netflix/vmaf) von mindestens 95 von 100. Mit der gefundenen Stufe wandelt es das ganze Video in AV1 um. Streng genommen geht dabei etwas verloren, nur nicht sichtbar. In einem Test wurden aus 151 MB 46 MB. Wie viel es bringt, hängt vom Video ab.

Danach fragt es, ob das Original weg soll. Ohne deinen Klick wird nichts gelöscht.

<img src="docs/bilder/meldung-original.png" width="390" alt="Frage nach dem Original">

## Short erstellen

<img src="docs/bilder/short.png" width="600" alt="Short erstellen">

Aus einem Bereich von höchstens 3 Minuten entsteht ein Hochkant-Video mit 1080 × 1920 Pixeln: oben das ganze Bild, darunter die vergrößerte Bildmitte. Die Vorschau zeigt schon die fertige Aufteilung.

## Auf YouTube hochladen

<img src="docs/bilder/youtube-upload.png" width="440" alt="Formular zum Hochladen">

Titel, Beschreibung, Tags, Sichtbarkeit, geplanter Termin, Kategorie, Kinder-Angabe und Vorschaubild gibst du direkt im Programm ein. Voreingestellt ist „Privat“. Ton und Mikro werden für YouTube gemischt, weil dort nur die erste Tonspur zu hören ist. Bricht die Verbindung ab, setzt der Upload fort.

### Einmalig einrichten

Google verlangt für Uploads einen eigenen, kostenlosen Zugang:

1. [Projekt anlegen](https://console.cloud.google.com/projectcreate), der Name ist egal.
2. [YouTube Data API v3](https://console.cloud.google.com/apis/library/youtube.googleapis.com) für dieses Projekt aktivieren.
3. In der [Google Auth Platform](https://console.cloud.google.com/auth/overview) auf „Erste Schritte“ klicken. Name und E-Mail eintragen, als Zielgruppe **Extern** wählen, erstellen.
4. Unter [Zielgruppe](https://console.cloud.google.com/auth/audience) bei „Testnutzer“ die eigene Google-Adresse hinzufügen.
5. Unter [Clients](https://console.cloud.google.com/auth/clients) einen Client vom Typ **Desktop-App** erstellen und sofort die **JSON-Datei herunterladen**.
6. Im Aufnahmetool unter Einstellungen → YouTube → „Anmelden …“ diese Datei auswählen und bei Google anmelden. Bei mehreren Einträgen den nehmen, zu dem der Kanal gehört. Die Warnung „Google hat diese App nicht überprüft“ gilt deinem eigenen Zugang. Danach alle Häkchen setzen.

Die JSON-Datei ist wie ein Schlüssel: nicht weitergeben und nicht hochladen.

**Anmeldung nach 7 Tagen abgelaufen?** Das ist im Testmodus von Google normal, dann einfach neu anmelden. Dauerhaft bleibt sie erst, wenn man die App unter „Zielgruppe“ veröffentlicht. Ist der Knopf dort grau, verlangt Google auf der Seite „Branding“ offenbar noch Angaben wie Startseite und Datenschutzerklärung.

**„Personal“-Modus:** Er vermeidet beides, funktioniert aber nicht, wenn der Kanal zu einem Brand-Konto gehört (Fehler `client_user_mismatch`).

## Einstellungen

- Shortcuts, und ob das Snipping-Tool von Windows ersetzt wird
- Ecke für die Aufnahme-Anzeige, Ton bei Start und Ende
- Platz und Dauer der Meldungen, auf Wunsch bis man sie schließt
- Speicherorte für Videos und Screenshots
- YouTube an- und abmelden

Schließt du das Fenster, läuft das Programm neben der Uhr weiter, sonst gäbe es keine Shortcuts mehr. Ein Klick auf das Symbol öffnet es, Rechtsklick → „Beenden“ schließt es ganz.

<img src="docs/bilder/hinweis-symbol.png" width="370" alt="Hinweis auf das Symbol neben der Uhr">

## Datenschutz

- Keine Werbung, keine Statistik, kein eigener Server. Ins Internet geht das Programm nur für YouTube, und nur wenn du dich anmeldest oder hochlädst.
- Dein Google-Passwort gibst du im Browser bei Google ein, das Programm sieht es nie.
- Den Zugang zu YouTube verschlüsselt Windows für dein Benutzerkonto. Er liegt mit den Einstellungen unter `%APPDATA%\Aufnahmetool`, nicht im Projektordner. „Abmelden“ widerruft ihn bei Google.
- Für die Shortcuts liest das Programm Tastendrücke mit, vergleicht sie aber nur mit den eingestellten Kombinationen und speichert sie nicht.

## So funktioniert es

| Datei | Aufgabe |
|---|---|
| `main.py` | Ablauf, Symbol neben der Uhr, verbindet alles |
| `ui.py` | Fenster, Meldungen, Dialoge |
| `capture.py` | Aufnahme und Erkennung der Chrome-Bereiche |
| `audio.py` | Computer-Ton und Mikro |
| `media.py` | Verkleinern, Shorts, Ton mischen |
| `snip.py` | Screenshots und Zwischenablage |
| `editor.py` | Bildbearbeitung |
| `hotkeys.py` | Shortcuts |
| `youtube.py` | Anmeldung und Upload |
| `settings.py` | Einstellungen laden und speichern |
| `build.py` | baut das eigenständige Programm |

- **Bild:** ffmpeg nimmt über die Windows-Schnittstelle „Windows Graphics Capture“ auf und kodiert auf der Grafikkarte. Ändert sich die Fenstergröße, beginnt ein neuer Abschnitt. Am Ende werden die Abschnitte zusammengefügt, neu kodiert wird nur, wo es nötig ist.
- **Ton:** kommt direkt aus der Windows-Tonschnittstelle WASAPI und wird anhand von Zeitstempeln an das Bild angelegt.
- **Chrome:** Tableiste und Adressleiste findet das Programm über die Bedienungshilfen-Schnittstelle von Windows. Es braucht keine Browser-Erweiterung.
- **YouTube:** offizielle YouTube Data API v3 mit Anmeldung im Browser (OAuth mit PKCE).

## Bekannte Grenzen

- Ohne NVIDIA-Karte funktionieren Aufnahme, Verkleinern und Shorts nicht.
- Spiele im exklusiven Vollbild und Programme mit Administratorrechten sind nicht getestet.
- Nutzt die NVIDIA-App denselben Shortcut, muss er in einem der beiden Programme geändert werden.
- Die Oberfläche gibt es nur auf Deutsch.
- Die Bereiche von Chrome hängen von dessen Aufbau ab. Nach einem großen Chrome-Update kann eine Anpassung nötig sein.

## Lizenz

[MIT](LICENSE): Du darfst das Programm frei benutzen, verändern und weitergeben, solange der Lizenztext mit dem Namen dabei bleibt. Ohne Gewähr. ffmpeg, Qt und die anderen verwendeten Bibliotheken haben eigene Lizenzen.
