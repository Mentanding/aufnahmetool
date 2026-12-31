# Aufnahmetool

Bildschirm aufnehmen, Screenshots und Videos bearbeiten, verkleinern, Shorts bauen und auf YouTube hochladen. Alles in einem kleinen Programm für Windows, das unauffällig neben der Uhr läuft. **Alt+Z** legt das Menü über den Bildschirm, oder du nimmst ein normales Fenster.

*English: a small Windows screen recorder and snipping tool in the spirit of ShadowPlay. The interface and this documentation are in German. Requires an NVIDIA graphics card.*

<img src="docs/bilder/aufnahme.png" width="800" alt="Das Menü über dem Bildschirm, Seite Aufnahme">

Die Bilder zeigen die echte Oberfläche mit Beispielinhalten.

## Inhalt

[Voraussetzungen](#voraussetzungen) · [Installation](#installation) · [Shortcuts](#shortcuts) · [Menü](#menü) · [Aufnehmen](#aufnehmen) · [Screenshots](#screenshots) · [Aufgaben](#aufgaben) · [GitHub-Issues](#github-issues) · [Bild bearbeiten](#bild-bearbeiten) · [Videos bearbeiten](#videos-bearbeiten) · [Videos verkleinern](#videos-verkleinern) · [Short erstellen](#short-erstellen) · [YouTube](#auf-youtube-hochladen) · [Einstellungen](#einstellungen) · [Fehler melden](#fehler-melden) · [Datenschutz](#datenschutz) · [Technik](#so-funktioniert-es) · [Grenzen](#bekannte-grenzen)

## Voraussetzungen

- Windows 11. Nur dort ist das Programm getestet.
- NVIDIA-Grafikkarte. Aufgenommen wird mit ihrem Videochip (NVENC). Kleine Dateien und die Videobearbeitung brauchen AV1, also eine Karte ab der RTX-40-Reihe. Ältere nehmen in H.264 auf.
- Nur für den Quellcode: Python 3.13
- Nur für den Quellcode: [ffmpeg](https://www.gyan.dev/ffmpeg/builds/) ab Version 8 in der „full“-Fassung, erreichbar über den `PATH`. Benötigt werden unter anderem `gfxcapture`, `h264_nvenc` und `av1_nvenc`.
- Nur für den Quellcode: [gh](https://cli.github.com) ab Version 2.108, für GitHub-Issues

## Installation

**Fertiges Programm:** Unter [Releases](https://github.com/Mentanding/aufnahmetool/releases) das ZIP herunterladen, vollständig entpacken und `Aufnahmetool.exe` starten. Python und ffmpeg braucht man dafür nicht. Das Programm ist nicht signiert, deshalb kann Windows beim ersten Start warnen: „Weitere Informationen“ und „Trotzdem ausführen“.

**Aus dem Quellcode**, in PowerShell im Projektordner:

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python main.py
```

Als eigenständiges Programm bauen, das danach ohne Python und mit eigenem ffmpeg läuft:

```powershell
.venv\Scripts\python build.py
```

Das Ergebnis liegt in `dist\Aufnahmetool\Aufnahmetool.exe`. Läuft das Programm gerade, baut `build.py dist_neu` in einen anderen Ordner. Mit `Aufnahmetool.exe --hintergrund` startet es ohne Fenster, so ruft es auch Windows beim Hochfahren auf.

## Shortcuts

| Taste | Wirkung |
|---|---|
| Alt+Z | Menü öffnen und schließen |
| Strg+F9 | Aktives Fenster aufnehmen, noch einmal stoppt |
| Strg+F8 | Ganzen Bildschirm aufnehmen, noch einmal stoppt |
| Strg+F10 | Computer-Ton stumm, auch während der Aufnahme |
| Strg+F11 | Mikro stumm, auch während der Aufnahme |
| Strg+F7 | Aufgabe zur letzten Aufnahme oder zum letzten Screenshot schreiben |
| Strg+F6 | GitHub-Issue zur letzten Aufnahme oder zum letzten Screenshot schreiben |
| Win+Shift+S oder Druck | Screenshot (ersetzt das Snipping-Tool von Windows, abschaltbar) |

Jede Funktion kann bis zu zwei eigene Shortcuts haben. In den Einstellungen den Shortcut anklicken und die neuen Tasten drücken. Rücktaste entfernt ihn, Esc bricht ab.

Wer nur einen Shortcut für beides will, schaltet „Zwei Shortcuts“ aus. Dann gilt, was im Menü gewählt ist.

## Menü

**Alt+Z** öffnet das Menü über allem, was gerade läuft, noch einmal Alt+Z schließt es. Esc oder ein Klick daneben geht auch, danach ist das vorige Fenster wieder vorn. Ein Doppelklick auf das Symbol neben der Uhr öffnet dasselbe Menü.

Es liegt immer in der Mitte, damit die Wege auf breiten Bildschirmen kurz bleiben. Videos und Screenshots nutzen mehr Breite, Schneiden auch die volle Höhe. Startest du von hier eine Aufnahme oder einen Screenshot, verschwindet es vorher.

**Größe ändern:** am Rand oder an einer Ecke ziehen. Das Menü wächst nach beiden Seiten und bleibt in der Mitte. Jede Seite merkt sich ihre Größe, ein Doppelklick auf den Rand stellt die übliche wieder her.

**Lieber ein normales Fenster?** In den Einstellungen unter „Menü“ hast du die Wahl:

| Auswahl | Alt+Z | Doppelklick aufs Symbol |
|---|---|---|
| Overlay | Overlay | Overlay |
| Fenster | Fenster | Fenster |
| Beides | Overlay | Fenster |

<img src="docs/bilder/fenster.png" width="640" alt="Das Menü als normales Fenster">

<img src="docs/bilder/videos.png" width="800" alt="Seite Videos">

Ein Klick auf ein Video öffnet es unter „Schneiden“. Liegt die Maus darauf, erscheinen die übrigen Möglichkeiten: Aufgabe, YouTube, Short, Verkleinern und Ordner.

## Aufnehmen

<img src="docs/bilder/aufnahme-laeuft.png" width="640" alt="Laufende Aufnahme">

**Was aufgenommen wird.** Entweder das Fenster, das beim Start aktiv ist, oder der ganze Bildschirm. Beides hat einen eigenen Shortcut, der rote Knopf nimmt, was im Menü gewählt ist. Der Sucher im Menü zeigt live, was im Video landet.

**Chrome.** Für Chrome lässt sich wählen, was im Video landet. Das funktioniert mit Tabs oben und mit Tabs an der Seite:

| Auswahl | Im Video |
|---|---|
| Nur das Bild | nur die Webseite |
| Mit Tabs | Webseite und Tabs |
| Mit Adresse | Webseite und Adressleiste |
| Alles | alles |

Klappt eine seitliche Tableiste über die Seite aus, obwohl Tabs abgewählt sind, erscheint sie nicht im Video. An ihrer Stelle steht solange das letzte Bild ohne Leiste.

**Bilder pro Sekunde.** 24, 30, 50, 60, 90, 120, 144, 165, 240 oder „Unbegrenzt“.

**Ton.** War auf dem Mikro etwas zu hören, enthält das Video drei Spuren: zuerst alles zusammen, denn die spielt jeder Player ab, danach Computer-Ton und Mikro einzeln zum Bearbeiten. Neu angeschlossene oder deaktivierte Mikros erkennt das Programm von selbst.

**Bluetooth-Kopfhörer.** Öffnet ein Programm deren Mikro, schaltet Windows in den Telefonmodus, und der Ton klingt schlechter oder plötzlich lauter. Die Einstellung „Automatisch“ nimmt ein Bluetooth-Mikro deshalb nur mit, solange ein anderes Programm es ohnehin benutzt, zum Beispiel Discord.

**F11 und Größenänderungen.** Die Aufnahme läuft weiter. Das Video bekommt die größte vorgekommene Auflösung.

**Anzeige.** Während der Aufnahme zeigt eine kleine Einblendung Laufzeit, Ton und Mikro. Sie sitzt in der Ecke des aufgenommenen Fensters, bleibt im Vordergrund, lässt Klicks durch und ist im Video nicht zu sehen. Ein dünner roter Rahmen umgibt den aufgenommenen Bereich, auch er fehlt im Video. Das Symbol neben der Uhr blinkt rot, und Start und Ende meldet ein kurzer Ton, der nicht mit aufgenommen wird.

<img src="docs/bilder/anzeige.png" width="150" alt="Anzeige während der Aufnahme">

**Danach.** Das Video ist nach ein, zwei Sekunden fertig und schon [klein](#videos-verkleinern). Eine Meldung bietet die nächsten Schritte an. Liegt die Maus darauf, wartet sie.

<img src="docs/bilder/meldung-aufnahme.png" width="390" alt="Meldung nach der Aufnahme">

Gespeichert wird im Videoordner von ShadowPlay, falls vorhanden, sonst unter `Videos\NVIDIA`, sortiert nach Programm. Wird das Aufnahmetool mitten in einer Aufnahme beendet, etwa durch einen Absturz, versucht es sie beim nächsten Start zu retten.

## Screenshots

Der Bildschirm wird eingefroren, dann wählst du mit einer Taste oder per Klick:

- **1 Vollbild** macht sofort ein Foto.
- **2 Rechteck** ziehst du mit der Maus auf. Kommst du dabei der Auswahl zu nahe, weicht sie aus.
- **3 Fenster** fotografiert das Fenster unter der Maus, auch wenn ein anderes davorliegt.

Esc oder Rechtsklick bricht ab. Beim nächsten Mal startet der Screenshot gleich im zuletzt benutzten Modus.

<img src="docs/bilder/screenshot-rechteck.png" width="700" alt="Rechteck aufziehen">

**Chrome ohne Tabs und Adressleiste.** Im Fenster-Modus lässt das Mausrad nach unten zuerst die Tabs weg, dann auch die Adressleiste. Was nicht aufs Foto kommt, ist rot markiert. Die Stufe wird gemerkt.

<img src="docs/bilder/screenshot-nur-seite.png" width="700" alt="Nur die Webseite fotografieren">

Zur Meldung nach dem Screenshot gibt es Tasten: **Leertaste** bearbeitet, **Entf** verschiebt das Bild in den Papierkorb, **P** zeigt es im Ordner. Sie gelten nur, bis du etwas anderes tippst oder woanders hinklickst.

Jedes Bild landet in der Zwischenablage und als PNG unter `Bilder\Aufnahmetool`. Das Programm prüft, ob es wirklich in der Zwischenablage angekommen ist, und sagt Bescheid, falls nicht.

**Alle Screenshots** findest du im Menü unter „Screenshots“. Ein Klick öffnet die Bearbeitung. Kopieren, Aufgabe schreiben, Ordner und Papierkorb erscheinen unter der Maus.

<img src="docs/bilder/bilder.png" width="800" alt="Seite Screenshots">

## Aufgaben

Eine Todo-Liste mit Videos und Bildern, zum Beispiel für Fehler in einem Spiel, an dem du gerade baust.

1. Aufnehmen oder einen Screenshot machen.
2. **Strg+F7** drücken. Läuft die Aufnahme noch, stoppt sie dabei.
3. Aufschreiben, was zu tun ist, und mit **Strg+Enter** speichern.

<img src="docs/bilder/aufgabe-schreiben.png" width="640" alt="Aufgabe zur Aufnahme schreiben">

Die erste Zeile wird der Titel. Ob es ein Bug, eine Änderung oder eine Anpassung ist, erkennt das Programm an deinen Worten, ein Klick stellt es um.

<img src="docs/bilder/aufgaben.png" width="640" alt="Seite Aufgaben">

**Projekt.** Trägst du zu einem Spiel oder einer Webseite einmal ein Projekt ein, erkennt das Programm es beim nächsten Mal am Fenstertitel, auch im Browser. Die Meldung nach der Aufnahme zeigt dann gleich einen Knopf dafür.

**Ablage.** Jede Aufgabe bekommt unter `Videos\Aufgaben\Projekt` einen eigenen Ordner. Darin liegen das Video oder Bild und eine `aufgabe.md` mit dem Text. Die Aufnahme wird dorthin verschoben, nicht kopiert.

**Weitergeben.** „Für Claude kopieren“ legt den Auftrag mit den Ordnern in die Zwischenablage. Steht in der `aufgabe.md` „Status: erledigt“, wandert die Aufgabe in der Liste von selbst unter „Erledigt“.

## GitHub-Issues

Ein Issue ist ein Eintrag in der Fehlerliste eines GitHub-Projekts. Du legst es direkt aus dem Aufnahmetool an, samt Video oder Bild:

1. Aufnehmen oder einen Screenshot machen.
2. **Strg+F6** drücken. Läuft die Aufnahme noch, stoppt sie dabei.
3. Aufschreiben, was los ist, das Repo wählen und mit **Strg+Enter** absenden.

<img src="docs/bilder/github-issue.png" width="640" alt="GitHub-Issue zur Aufnahme schreiben">

**Anmelden.** Beim ersten Mal bekommst du einen kurzen Code, den du auf GitHub eingibst. Danach siehst du alle Repos, in die du schreiben darfst. Das zuletzt gewählte ist beim nächsten Mal wieder eingestellt. Unter dem Repo steht, ob es öffentlich ist, denn dort kann jeder Text und Aufnahme sehen.

**Video.** GitHub nimmt überall mindestens 10 MB an. Größere Videos bekommen deshalb eine kleinere Kopie, dein Original bleibt unverändert, wo es ist. Das reicht für Videos bis etwa 4 Minuten.

**Aus Aufgaben Issues machen.** Unter „Aufgaben“ schickt der runde Knopf eine einzelne Aufgabe zu GitHub, „Alle offenen zu GitHub“ alle auf einmal. Die Aufgaben bleiben in der Liste und merken sich ihre Nummer, so entsteht nichts doppelt.

**Weitergeben.** Nach dem Absenden legt „Für Claude kopieren“ den fertigen Auftrag mit den Links in die Zwischenablage.

## Bild bearbeiten

<img src="docs/bilder/editor.png" width="700" alt="Bildbearbeitung">

- Stift, Pfeil, Kasten und Text in sechs Farben. Am Mauszeiger siehst du vorher Größe und Farbe.
- Zuschneiden an Ecken und Kanten, jederzeit wieder änderbar
- Unkenntlich machen mit einstellbarer Stärke. Bei niedrigen Werten kann Text lesbar bleiben.
- Schwärzen. Für Passwörter und andere wirklich geheime Angaben die sichere Wahl.
- Alles steht rechts im Verlauf und lässt sich dort anklicken, verschieben, in der Größe ändern oder löschen.
- Zoom mit Strg + Mausrad, mit dem Hand-Werkzeug auch ohne Strg
- Jedes Werkzeug hat eine Taste, sie steht auf dem Knopf.
- Zurück mit Strg+Z, vor mit Strg+Y

„Anwenden und Kopieren“ oder Enter speichert neben dem Original als `… bearbeitet.png` und kopiert das Ergebnis. Das Original bleibt unverändert.

## Videos bearbeiten

Unter „Schneiden“ ist das neueste Video gleich offen, die anderen stehen links daneben.

<img src="docs/bilder/schneiden.png" width="800" alt="Seite Schneiden mit Zeitleiste und Tonspuren">

- **Zeitleiste:** Beim Ziehen ist das Bild sofort da.
- **Ton:** Computer-Ton und Mikro sind als Wellen zu sehen. Jede Spur lässt sich stumm schalten oder mit +, − und Mausrad lauter und leiser machen. Was stumm ist, kommt nicht ins gespeicherte Video.
- **Schneiden:** Anfang und Ende an den weißen Griffen ziehen. „Hier teilen“ zerlegt das Video, ein angeklickter Teil lässt sich löschen.
- **Bereich:** nur einen Teil des Bildes behalten, frei oder in festen Formaten wie 16:9 und 9:16
- **Zeichnen:** Stift, Pfeil, Kasten und Text, auch während das Video läuft. Striche entstehen im fertigen Video so, wie du sie gezeichnet hast. Wie lange etwas zu sehen ist, stellst du ein, ziehst es am Balken oder drehst das Mausrad über Balken oder Zeichnung. Die Sekunden stehen dabei.

Gespeichert wird als neues Video oder anstelle des Originals. Schließt du das Menü mittendrin, ist die angefangene Bearbeitung beim nächsten Alt+Z noch da.

## Videos verkleinern

**Neue Aufnahmen** sind von Anfang an klein, weil das Programm gleich in AV1 aufnimmt. In einem Spiel in 3440 × 1440 waren das gut 40 % weniger als mit H.264, bei einer Bildtreue von 96 von 100 nach [VMAF](https://github.com/Netflix/vmaf). Streng genommen geht dabei etwas verloren, nur nicht sichtbar. Wer H.264 braucht, etwa für ältere Programme, schaltet „Kleine Dateien“ in den Einstellungen aus.

**Ältere Videos** verkleinerst du unter „Videos“ von Hand. Danach fragt das Programm, ob das Original weg soll.

<img src="docs/bilder/meldung-original.png" width="390" alt="Frage nach dem Original">

## Short erstellen

<img src="docs/bilder/short.png" width="800" alt="Short unter Schneiden">

„Short“ öffnet das Video unter „Schneiden“. Schneiden, Zeichnen und Ton gehen wie sonst, daneben zeigt ein Handy das fertige Short. Heraus kommt ein Hochkant-Video mit 1080 × 1920 Pixeln und höchstens 3 Minuten.

- **Ausschnitt:** Den Rahmen im Video oder das Bild im Handy ziehen. Das Mausrad macht ihn größer oder kleiner.
- **Zwei Ansichten:** oben das ganze Bild, darunter ein großer Ausschnitt. Voreingestellt bei breiten Videos.
- **Eine Ansicht:** ein Bild, das fast alles zeigt, der Rest wird unscharf gefüllt. Voreingestellt bei Videos, die nicht viel breiter als hoch sind.

## Auf YouTube hochladen

<img src="docs/bilder/youtube-upload.png" width="700" alt="Formular zum Hochladen">

Titel, Beschreibung, Tags, Sichtbarkeit, geplanter Termin, Kategorie, Kinder-Angabe und Vorschaubild gibst du direkt im Programm ein. Voreingestellt ist „Privat“. YouTube spielt nur die erste Tonspur. Bei älteren Aufnahmen mit zwei Spuren mischt das Programm Ton und Mikro deshalb vorher. Bricht die Verbindung ab, setzt der Upload fort.

Hochkant-Videos bis 3 Minuten ordnet YouTube [von selbst als Short ein](https://support.google.com/youtube/answer/15424877?hl=de). Solange YouTube das Video noch verarbeitet, kann es in Studio unter „Videos“ stehen.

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

Jede Einstellung zeigt ein Bild, was sie bewirkt. Liegt die Maus darauf, spielt es den Effekt vor.

<img src="docs/bilder/einstellungen.png" width="720" alt="Seite Einstellungen">

- Menü als Overlay, als Fenster oder beides
- Shortcuts, und ob das Snipping-Tool von Windows ersetzt wird. Öffnet es sich doch einmal, etwa bei ausgelastetem PC, schließt das Programm es und zeigt die eigene Auswahl
- Ecke für die Aufnahme-Anzeige, roter Rahmen
- Töne bei Start und Ende der Aufnahme und beim Screenshot
- Kleine Dateien
- Platz und Dauer der Meldungen, auf Wunsch bis man sie schließt
- Mit Windows starten
- Speicherorte für Videos, Screenshots und Aufgaben
- YouTube und GitHub an- und abmelden

Schließt du das Menü, läuft das Programm neben der Uhr weiter, sonst gäbe es keine Shortcuts mehr. Ganz beenden: Rechtsklick auf das Symbol → „Beenden“ oder „Programm beenden“ in den Einstellungen.

Beim allerersten Start geht das Menü von selbst auf. Danach startet das Programm nur als Symbol neben der Uhr, das lässt sich in den Einstellungen abschalten.

**Mit Windows starten.** Beim ersten Öffnen fragt das Programm, ob es beim Hochfahren mitstarten soll. Es liegt dann still neben der Uhr, die Shortcuts gehen sofort. Ändern lässt sich das jederzeit in den Einstellungen unter „Mit Windows starten“. Verschiebst du den Programmordner, starte es dort einmal von Hand, dann stimmt der Eintrag wieder.

<img src="docs/bilder/frage-autostart.png" width="390" alt="Frage, ob das Programm mit Windows starten soll">

<img src="docs/bilder/hinweis-symbol.png" width="370" alt="Hinweis auf das Symbol neben der Uhr">

## Fehler melden

Etwas geht nicht? Im Overlay sitzt „Fehler melden“ unten rechts in der Ecke, im Fenster oben neben den Reitern. Schreib auf, was passiert ist, und klick auf „Auf GitHub melden“. Der Browser öffnet eine fertig ausgefüllte Meldung, die du nur noch abschickst. „Noch nie gemacht? So geht’s“ zeigt jeden Schritt als Bild.

<img src="docs/bilder/fehler-melden.png" width="700" alt="Seite Fehler melden mit Anleitung">

Ohne das Programm geht es [hier](https://github.com/Mentanding/aufnahmetool/issues/new). Du brauchst ein kostenloses GitHub-Konto. Meldungen kann jeder lesen, also nichts Privates hineinschreiben.

## Datenschutz

- Keine Werbung, keine Statistik, kein eigener Server. Ins Internet geht das Programm nur für YouTube und GitHub, und nur wenn du dich anmeldest, etwas hochlädst oder die Seite mit deinen Konten öffnest.
- „Fehler melden“ öffnet GitHub im Browser. Eingetragen sind nur dein Text und die Versionen von Programm und Windows. Abgeschickt wird erst, wenn du es dort tust.
- Dein Google-Passwort gibst du im Browser bei Google ein, das Programm sieht es nie.
- Den Zugang zu YouTube verschlüsselt Windows für dein Benutzerkonto. Er liegt mit den Einstellungen unter `%APPDATA%\Aufnahmetool`, nicht im Projektordner. „Abmelden“ widerruft ihn bei Google.
- Die Anmeldung bei GitHub macht [gh](https://cli.github.com), GitHubs eigenes Programm. Es liegt bei und verwahrt den Zugang in der Anmeldeinformationsverwaltung von Windows. Hast du gh schon benutzt, gilt dieselbe Anmeldung, „Abmelden“ meldet dann auch dort ab.
- Für die Shortcuts liest das Programm Tastendrücke mit, vergleicht sie aber nur mit den eingestellten Kombinationen und speichert sie nicht.

## So funktioniert es

| Datei | Aufgabe |
|---|---|
| `main.py` | Ablauf, Symbol neben der Uhr, verbindet alles |
| `overlay.py` | das Menü mit allen Seiten |
| `bugs.py` | Seite „Fehler melden“ |
| `ui.py` | Meldungen, Dialoge, Bedienteile |
| `capture.py` | Aufnahme und Erkennung der Chrome-Bereiche |
| `audio.py` | Computer-Ton und Mikro |
| `videoeditor.py` | Videos bearbeiten |
| `cards.py` | Bilder und Schalter der Einstellungen |
| `marks.py` | Zeichnungen und Bedienteile für beide Editoren |
| `media.py` | Verkleinern, Shorts, Ton mischen |
| `snip.py` | Screenshots und Zwischenablage |
| `editor.py` | Bildbearbeitung |
| `tasks.py` | Aufgabenliste |
| `issues.py` | GitHub-Anmeldung und Issues |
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
- Das Overlay der NVIDIA-App liegt ab Werk ebenfalls auf Alt+Z. Läuft beides, muss der Shortcut in einem der beiden Programme geändert werden.
- Über Spielen im exklusiven Vollbild erscheint das Menü womöglich nicht. Randloses Fenster ist die sichere Wahl.
- Die Oberfläche gibt es nur auf Deutsch.
- Die Bereiche von Chrome hängen von dessen Aufbau ab. Nach einem großen Chrome-Update kann eine Anpassung nötig sein.

## Lizenz

[MIT](LICENSE): Du darfst das Programm frei benutzen, verändern und weitergeben, solange der Lizenztext mit dem Namen dabei bleibt. Ohne Gewähr. ffmpeg, Qt und die anderen verwendeten Bibliotheken haben eigene Lizenzen.
