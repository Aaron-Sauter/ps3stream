# Architektur von PS3Stream

Hier steht, wie PS3Stream intern arbeitet, warum es so gebaut ist und welche Eigenheiten der PS3 dabei eine Rolle spielen. Die Zahlen stammen aus Messungen auf einer echten PS3 (CFW) per LAN. Der PC war ein Windows-Rechner mit RTX 3060.

## Überblick

```
┌──────────────────────────── PC (Windows) ────────────────────────────┐        ┌──────────────────────── PS3 (Cell + RSX) ─────────────────────────┐
│ DXGI-Aufnahme ─► skalieren ─► 4 JPEG-Streifen (libjpeg-turbo) ───────┼─ TCP ─►│ Video-Thread ─► Dreifachpuffer ─► 4 Decoder (SPU) ─► RSX-Blit ─► TV │
│ WASAPI-Loopback ─► 48 kHz, 256er-Blöcke ─────────────────────────────┼─ UDP ─►│ Ton-Thread ─► Ringpuffer (~10 ms) ─► Audio-Port                    │
│ virtueller Xbox-360-Controller (ViGEmBus) ◄──────────────────────────┼─ UDP ──│ Controller-Thread (alle 4 ms) ◄─ DualShock 3                      │
│ Flusskontrolle (max. 2 Bilder unterwegs) ◄───────────────────────────┼─ UDP ──│ ACK nach jedem angezeigten Bild                                    │
└──────────────────────────────────────────────────────────────────────┘        └────────────────────────────────────────────────────────────────────┘
```

## Der Weg eines Bildes

| Schritt | Wo | Dauer (1080p) |
|---|---|---|
| 1. Bild von der Grafikkarte holen (DXGI Desktop Duplication über `dxcam`) | PC, GPU | < 1 ms |
| 2. Auf Stream-Größe skalieren (OpenCV `INTER_AREA`), Seitenverhältnis halten | PC, CPU | ~1–2 ms |
| 3. In 4 waagerechte Streifen teilen, jeden als JPEG (4:2:0) kodieren | PC, CPU (libjpeg-turbo) | ~3–4 ms |
| 4. Über TCP senden (`TCP_NODELAY`) | Netzwerk | ~1–2 ms bei 1 Gbit/s |
| 5. Empfangen, im Dreifachpuffer ablegen | PS3, PPU-Thread | – |
| 6. 4 Streifen parallel dekodieren | PS3, **SPUs** | **~11,7 ms** |
| 7. Per DMA in den Bildspeicher kopieren/skalieren, Flip mit VSync | PS3, **RSX** | bis zum nächsten Bildwechsel |
| 8. Bestätigung (ACK) an den PC | PS3 → PC | < 1 ms |

Gemessen vom Absenden bis zur Bestätigung: ca. **24 ms bei 1080p** und **8 ms bei 720p**.

### Warum JPEG und nicht H.264?

H.264 komprimiert viel stärker, aber die Decoder-Hardware bzw. die Dekodier-Bibliotheken der PS3 sind mit den freien Homebrew-Werkzeugen (PSL1GHT) kaum nutzbar. In Software wäre H.264 auf der Cell für 1080p60 zu langsam. JPEG hat Vorteile:
- Jedes Bild steht für sich. Es gibt keine Abhängigkeit von Vorgängerbildern, ein Fehler wirkt also nur auf ein Bild.
- Die PS3 hat mit `libjpgdec` einen schnellen JPEG-Decoder, der die SPUs nutzen kann.
- Am PC ist libjpeg-turbo extrem schnell (wenige ms pro Bild).

Der Preis ist eine hohe Datenrate (1080p60: ca. 140 Mbit/s). Im Heimnetz mit Kabel ist das kein Problem.

## Die Prozessoren der PS3

Die PS3 hat einen **Cell Broadband Engine**-Prozessor und den Grafikchip **RSX**:

| Einheit | Aufbau | Aufgabe in PS3Stream |
|---|---|---|
| **PPU** | 1 PowerPC-Kern, 3,2 GHz, 2 Hardware-Threads | Steuerung: Netzwerk-Threads, Controller, Ton, Menü, Verteilen der Streifen |
| **SPUs** | 6 für Programme nutzbare Rechenkerne mit je 256 KB Local Store | **JPEG-Dekodierung** über `libjpgdec` im SPU-Modus |
| **RSX** | Grafikchip (NVIDIA G70-Basis), 256 MB GDDR3 | Bild per DMA aus dem Hauptspeicher holen, bilinear auf die Fernseher-Auflösung skalieren, Flip mit VSync |

### Warum Streifen?

Ein einzelnes JPEG wird von einem Decoder nacheinander abgearbeitet. Mit **4 Streifen** gibt es 4 unabhängige JPEGs, die 4 Decoder-Instanzen gleichzeitig bearbeiten. Ein Streifen läuft im Hauptthread, drei in eigenen Worker-Threads, die über Semaphore angestoßen werden. Mit SPU-Unterstützung verteilt `libjpgdec` die eigentliche Rechenarbeit auf die SPUs.

| Dekoder | 720p | 1080p |
|---|---|---|
| PPU, 1 Streifen | ~16–22 ms | – |
| PPU, 3–4 Streifen | ~12–20 ms | ~43 ms |
| **SPU, 4 Streifen** | **~5 ms** | **~11,7 ms** |

### Doppelte Pufferung

Die PS3 dekodiert in zwei abwechselnde Puffer im Hauptspeicher. Diese sind für den RSX gemappt, also im `rsxInit`-Hostbereich hinter dem Kommandopuffer. So kann das nächste Bild schon dekodiert werden, während der RSX noch auf den Bildwechsel (VSync) des vorherigen wartet. Ohne diese Überlappung waren nur ca. 36 fps möglich, weil Dekodieren und Warten aufeinander folgten.

Der RSX holt das fertige Bild per `rsxSetTransferScaleSurface` (`GCM_TRANSFER_MAIN_TO_LOCAL`) in den Bildspeicher und skaliert es dabei. Die CPU kopiert nichts.

## Netzwerk

| Daten | Weg | Port (PC) | Warum |
|---|---|---|---|
| Suche nach dem PC | UDP-Broadcast, Subnetz-Broadcast, notfalls jede Adresse im Subnetz einzeln | 48100 | Die App findet den PC ohne Einrichtung |
| Bild | **TCP** (PS3 baut die Verbindung auf) | 48101 | verlustfrei, Flusskontrolle, wenige große `recv`-Aufrufe |
| Ton | UDP, 256 Samples pro Paket (5,3 ms) | 48101 → PS3:48102 | lieber ein Paket verlieren als nachhinken |
| Controller | UDP, sofort bei Änderung, sonst alle 50 ms | 48101 | minimale Verzögerung |
| Status, Bestätigungen, Einstellungen | UDP | 48101 | |

Das genaue Paketformat steht in **[PROTOKOLL.md](PROTOKOLL.md)**.

### Flusskontrolle

Nach jedem dekodierten Bild schickt die PS3 ein ACK mit dem Sendezeitpunkt des Bildes. Der PC schickt ein neues Bild nur, solange höchstens **2 Bilder** unbestätigt sind (`--inflight`). Kommt die PS3 nicht hinterher, wartet der PC, statt Bilder in den TCP-Puffer zu stopfen, die dort veralten würden. Das ist der Hauptgrund für die niedrige Verzögerung. Aus dem ACK berechnet der PC außerdem die angezeigte Latenz.

Die PS3 nimmt aus dem Dreifachpuffer immer das **neueste** vollständige Bild. Ältere werden übersprungen.

### Automatische Qualität

Die Datenmenge pro Bild hängt vom Inhalt ab. Gemessen bei 1080p: ca. 290 KB für Big Picture, über 650 KB für einen detailreichen Desktop bei Qualität 90. Bei großen Bildern begrenzt die Übertragung zur PS3 die Bildrate (gemessen: 18 statt 60 fps). Der Server regelt deshalb einmal pro Sekunde anhand der STAT-Pakete der PS3:
- Angezeigte fps unter 85 % des Ziels: Qualität −6, unter 50 %: −12 (Untergrenze `--min-quality`, Standard 35)
- fps mindestens 95 % des Ziels und 4 s seit dem letzten Absenken: Qualität +3, höchstens bis zur Einstellung im PS3-Menü

Im Beispiel oben brachte das bei Qualität 72–84 wieder volle 60 fps bei ca. 25 ms.

### Hängende Bildverbindung

Wird der PC-Server neu gestartet, bekommt die PS3 das Ende der alten TCP-Verbindung nicht immer mit. Ihr `recv()` würde dann ewig warten. Kommt 3 Sekunden lang kein Bild, schließt der Hauptthread den Socket deshalb selbst, und der Bild-Thread verbindet sich neu (gemessen: nach ca. 4 s wieder Bild).

## Was wir über die PS3 gelernt haben

Diese Punkte haben bei der Entwicklung am meisten Zeit gekostet. Sie sind für andere PS3-Homebrew-Projekte vermutlich genauso nützlich:

1. **UDP-Socket an Port 0 empfängt nichts.** Ein mit `bind(port 0)` gebundener UDP-Socket kann zwar senden, Antworten an den zugewiesenen Port kommen aber nicht an. Lösung: fester Port (48102).
2. **`recvfrom()` liefert keine brauchbare Absenderadresse.** Ein Vergleich mit der erwarteten Server-IP schlägt immer fehl. Darum enthält die Antwort auf die Suche die IP des PCs im Inhalt.
3. **`netInitialize()` aus PSL1GHT gibt dem Netzwerk nur 128 KB Speicher** für alle Socket-Puffer zusammen. Das führt zu Paketverlust, zu `ENOBUFS` (errno 55) bei großen Datagrammen und zu einem Durchsatz-Deckel von ca. 2 MB/s. PS3Stream initialisiert das Netzwerk deshalb mit `netInitializeNetworkEx()` und einem eigenen, größeren Speicherbereich. Vorsicht: Bei 4 MB wird die Initialisierung zwar angenommen, danach schlägt aber `socket()` fehl. Die App probiert deshalb Größen von 2 MB abwärts und prüft jede mit einem Test-Socket.
4. **UDP ab ca. 1.700 Paketen pro Sekunde:** Darüber verwirft die PS3 eingehende Pakete. Große, IP-fragmentierte Datagramme machen es schlimmer. Für die großen Bilddaten ist **TCP** die richtige Wahl.
5. **`libjpgdec` mit SPU funktioniert gut.** Ein früherer Verdacht, der SPU-Modus würde hängen, stellte sich als Folge des Netzwerkproblems heraus.
6. **`ioPadGetData()` meldet nur Änderungen** (`len == 0` = nichts Neues). Der zuletzt gelesene Tastenzustand muss also erhalten bleiben. Wird er verändert, erscheint eine gehaltene Taste beim nächsten Stick-Wackler als neuer Druck.
7. **`net_errno` ist in PSL1GHT ein Makro**, kein freier Bezeichner.
8. **Die Toolchain-Werkzeuge** (`make_self`, `package_finalize`) der verbreiteten vorgebauten Toolchain brauchen OpenSSL 1.1, und die Paketskripte brauchen Python 2. Das Setup-Skript löst beides (siehe [BAUEN.md](BAUEN.md)).

## Threads der PS3-App

| Thread | Priorität | Aufgabe |
|---|---|---|
| `video` | 400 | TCP-Verbindung zum PC, Bilder empfangen, in den Dreifachpuffer legen |
| `net` | 400 | UDP: Suche, Ton, Einstellungen vom PC |
| Hauptthread | 1000 | Einstellungen anwenden, dekodieren (Streifen 0), RSX-Blit und Flip, Statusbilder, Menü |
| `strip` ×3 | 1000 | Streifen 1–3 dekodieren |
| `audio` | 700 | Tonpuffer der PS3 nur 2 Blöcke (~10 ms) vor dem Lesezeiger füllen |
| `input` | 800 | DualShock 3 alle 4 ms abfragen, Menü bedienen, Eingaben und Statistik senden |

In LV2 bedeutet eine kleinere Zahl eine höhere Priorität. Die Netzwerk-Threads liegen über dem Decoder, damit der Empfang nie verhungert.

## PC-Seite

- **Aufnahme:** `dxcam` (DXGI Desktop Duplication) im Video-Modus mit 60 fps. Bei 30 fps drosselt der Server selbst, ohne die Aufnahme neu zu starten.
- **Kodierung:** `simplejpeg` (libjpeg-turbo, `fastdct`, 4:2:0)
- **Controller:** `vgamepad` → ViGEmBus → virtueller Xbox-360-Controller. PS3-Sticks (0–255) werden auf ±32767 umgerechnet, die Y-Achsen invertiert.
- **Ton:** `PyAudioWPatch` (WASAPI-Loopback) der aktuellen Windows-Ausgabe. Der Server öffnet das Gerät mit seiner echten Kanalzahl (z. B. 8 bei 7.1-Headsets) und nimmt vorne links/rechts. Er rechnet bei Bedarf auf 48 kHz um und folgt automatisch einem Wechsel der Standardausgabe.
- **Oberfläche:** Tkinter-Fenster, das den Server als Unterprozess mit `--status` startet und dessen JSON-Statuszeilen anzeigt.

## Oberfläche der PS3-App

- **Hintergrund:** `bg.jpg` (1920×1080) liegt in `USRDIR`. Es wird beim Start mit demselben JPEG-Decoder geladen wie die Streambilder.
- **Zeichnen:** `ui.c` zeichnet auf der CPU in Flächen im Hauptspeicher: geglättete Proportionalschrift (8-Bit-Alpha, 6 Größen), halbtransparente abgerundete Panels, Kreise, Schalter, Lade-Kreisel und das TEdev-Logo. Die Bildschirme selbst (Statusbild, Menü, Statistik, Einblendung „Verbunden mit …“) stehen in `screens.c`.
- **Anzeige:** Statusbilder werden in 1920×1080 gezeichnet, das Menü direkt in die Streamfläche (720p oder 1080p). Der RSX skaliert alles auf die Fernseher-Auflösung.
- **Vorschau am PC:** `tools/ui_preview.c` übersetzt `ui.c` und `screens.c` für Windows/Linux. Die Bilder in der Doku sind also mit dem echten App-Code gerendert.

## Ideen für später

- Bildwechsel ohne VSync als Option „Niedrige Latenz“ (spart bis zu ca. 16 ms, kann Bildrisse zeigen)
- automatische Qualitätsanpassung, damit 60 fps auch bei sehr detailreichen Bildern sicher gehalten werden
- Teilbild-Updates (nur geänderte Streifen senden) für Desktop-Nutzung
