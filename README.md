<div align="center">

<img src="docs/img/icon.png" width="320" alt="PS3Stream">

# PS3Stream

**Spiele deine PC-Spiele auf der PlayStation 3, ähnlich wie mit Steam Link.**
Der PC streamt Bild und Ton an eine gejailbreakte PS3, und der DualShock 3 steuert den PC als Xbox-Controller.

[![Release](https://img.shields.io/github/v/release/Aaron-Sauter/ps3stream?label=Release&color=7c6cff)](https://github.com/Aaron-Sauter/ps3stream/releases/latest)
[![Build](https://img.shields.io/github/actions/workflow/status/Aaron-Sauter/ps3stream/build.yml?label=PS3-Build)](https://github.com/Aaron-Sauter/ps3stream/actions/workflows/build.yml)
[![Lizenz: MIT](https://img.shields.io/badge/Lizenz-MIT-3ddc84)](LICENSE)
![Plattform](https://img.shields.io/badge/PC-Windows%2010%2F11-0078d4)
![Plattform](https://img.shields.io/badge/PS3-CFW%20%2F%20HEN-003791)

**[Projektseite](https://aaron-sauter.github.io/ps3stream/)** · **[Download](https://github.com/Aaron-Sauter/ps3stream/releases/latest)** · [Wie es funktioniert](docs/ARCHITEKTUR.md) · [Selbst bauen](docs/BAUEN.md) · [Protokoll](docs/PROTOKOLL.md)

</div>

---

## Was ist PS3Stream?

Steam Link läuft auf Handys, Fernsehern und dem Raspberry Pi, aber nicht auf der PS3. Valves Programm ist Closed Source, für PowerPC gibt es keine Version, und das Protokoll ist nicht offen. PS3Stream baut das Prinzip mit einem eigenen, offenen Protokoll nach:

- **Am PC** läuft ein kleines Programm. Es nimmt den Bildschirm auf, zum Beispiel Steam Big Picture, und schickt Bild und Ton an die PS3.
- **Auf der PS3** läuft eine Homebrew-App. Sie zeigt das Bild an, spielt den Ton ab und schickt jede Controller-Eingabe sofort zurück.
- **Steam** sieht einen ganz normalen **Xbox-360-Controller**. Jedes Spiel mit Controller-Unterstützung funktioniert also ohne Einrichtung.

| | |
|---|---|
| **Bild** | bis **1920×1080 bei 60 fps** |
| **Verzögerung** | ca. **8 ms** (720p) bis **25 ms** (1080p), vom PC bis zur Bestätigung durch die PS3 |
| **Ton** | Stereo, 48 kHz, ca. 10 ms Puffer |
| **Controller** | DualShock 3 → virtueller Xbox-360-Controller, Abfrage alle 4 ms, Trigger druckempfindlich |
| **Bedienung** | Einstellungsmenü direkt auf der PS3, Oberfläche mit Monitorauswahl am PC |

<table>
<tr>
<td width="50%"><img src="docs/img/pc-gui.png" alt="PC-Oberfläche"><br><sub>PC-Oberfläche: Monitorauswahl, Optionen und Live-Status</sub></td>
<td width="50%"><img src="docs/img/ps3-menu.png" alt="Menü auf der PS3"><br><sub>Einstellungsmenü auf der PS3 (gerendert mit dem Zeichen-Code der App, <code>tools/render_ps3_ui.py</code>)</sub></td>
</tr>
<tr>
<td width="50%"><img src="docs/img/ps3-status.png" alt="Startbildschirm der PS3-App"><br><sub>Start: Die App sucht den PC automatisch im Netzwerk.</sub></td>
<td width="50%"><img src="docs/img/ps3-overlay.png" alt="Einblendungen über dem Stream"><br><sub>Über dem Stream: „Verbunden mit …“ und die Statistik-Leiste (SELECT + L3)</sub></td>
</tr>
</table>

## Wie es funktioniert (kurz)

```mermaid
flowchart LR
  subgraph PC["PC (Windows)"]
    A[Bildschirm<br>DXGI-Aufnahme] --> B[skalieren auf<br>720p/1080p]
    B --> C[4 JPEG-Streifen<br>libjpeg-turbo ~4 ms]
    T[Ton<br>WASAPI-Loopback]
    X[virtueller<br>Xbox-360-Controller]
  end
  subgraph PS3["PlayStation 3 (Cell)"]
    D[Empfang<br>TCP-Thread] --> E[SPUs dekodieren<br>4 Streifen parallel]
    E --> F[RSX skaliert<br>+ VSync-Flip]
    G[DualShock 3<br>alle 4 ms]
    H[Tonausgabe]
  end
  C -- "Bild (TCP)" --> D
  T -- "Ton (UDP)" --> H
  G -- "Eingaben (UDP)" --> X
  F -. "Bestätigung (Flusskontrolle)" .-> C
```

1. Der PC holt das fertige Bild direkt von der Grafikkarte, verkleinert es und schneidet es in **4 waagerechte Streifen**. Jeder Streifen wird einzeln als JPEG komprimiert.
2. Die Streifen gehen per **TCP** an die PS3. Die PS3 dekodiert sie **gleichzeitig auf ihren SPUs**, den Spezialkernen des Cell-Prozessors. Ein 1080p-Bild dauert so nur ca. 11,7 ms.
3. Der Grafikchip **RSX** skaliert das Bild auf die Fernseher-Auflösung und zeigt es an.
4. Die PS3 bestätigt jedes angezeigte Bild. Der PC schickt nur so viele Bilder, wie die PS3 schafft. Dadurch stauen sich keine alten Bilder, und die Verzögerung bleibt klein.

Ausführlich mit allen Messwerten und PS3-Eigenheiten: **[docs/ARCHITEKTUR.md](docs/ARCHITEKTUR.md)**

## Voraussetzungen

| | |
|---|---|
| **PS3** | mit Custom Firmware (CFW) oder HEN, um Homebrew-.pkg-Dateien zu installieren. Getestet mit CFW und webMAN MOD. |
| **Netzwerk** | **PS3 per LAN-Kabel**. 720p60 braucht ca. 35–70 Mbit/s, 1080p60 ca. 140 Mbit/s. Das WLAN der PS3 (802.11g) reicht dafür nicht. |
| **PC** | Windows 10/11, Python 3.10 oder neuer, eine Grafikkarte mit DXGI Desktop Duplication (praktisch jede) |
| **Controller-Treiber** | [ViGEmBus](https://github.com/nefarius/ViGEmBus/releases) (für den virtuellen Xbox-Controller) |

## Installation

### 1. PC

1. [Python](https://www.python.org/downloads/) installieren (beim Installieren „Add python.exe to PATH“ anhaken).
2. [ViGEmBus](https://github.com/nefarius/ViGEmBus/releases) installieren.
3. Dieses Repository herunterladen (grüner Button „Code“ → „Download ZIP“ oder `git clone`).
4. **`server\setup.bat`** ausführen. Das legt eine Python-Umgebung an und installiert die Abhängigkeiten. Falls ViGEmBus noch fehlt, öffnet die Installation von `vgamepad` dabei den ViGEmBus-Installer. Einfach durchklicken.
5. **`server\start_server.bat`** starten. Die Oberfläche öffnet sich und der Server läuft.
6. Beim ersten Start fragt die Windows-Firewall nach: Zugriff im **privaten Netzwerk** erlauben (UDP 48100/48101, TCP 48101).

### 2. PS3

1. `PS3Stream.pkg` aus den **[Releases](https://github.com/Aaron-Sauter/ps3stream/releases/latest)** laden.
2. Auf die PS3 kopieren (USB-Stick oder FTP) und mit dem Package Manager installieren. Mit webMAN MOD geht das auch per FTP nach `/dev_hdd0/packages/`.
3. Im XMB unter **Spiel → PS3Stream** starten.

Die App findet den PC automatisch im Netzwerk. Sobald sie verbunden ist, öffnet der PC Steam Big Picture.

## Bedienung

### Controller (DualShock 3)

| Taste | Wirkung |
|---|---|
| alle Tasten und Sticks | Xbox-360-Controller am PC: Kreuz = A, Kreis = B, Viereck = X, Dreieck = Y, L1/R1 = LB/RB, START, SELECT = Back |
| L2 / R2 | analoge Trigger (druckempfindlich) |
| **SELECT + Dreieck** | Steam-/Guide-Taste (Steam-Overlay) |
| **SELECT + R3** | **Einstellungsmenü** öffnen/schließen |
| SELECT + L3 | Statistik einblenden (fps, Dekodierzeit, verlorene Bilder) |
| **SELECT + START + L1 + R1** (kurz halten) | App beenden |

Im Menü: **Hoch/Runter** wählen, **Links/Rechts** oder **Kreuz** ändern, **Kreis** schließen. Solange das Menü offen ist, gehen keine Eingaben an den PC.

### Einstellungen auf der PS3

| Einstellung | Werte | Hinweis |
|---|---|---|
| Auflösung | **720p** / **1080p** | Ausgegeben wird immer in der XMB-Auflösung. Ein 720p-Stream wird vom Grafikchip hochskaliert. |
| Bildrate | **30** / **60** fps | |
| Qualität | Niedrig / Mittel / Hoch | JPEG-Qualität 60 / 75 / 90 |
| Ton | An / Aus | |
| Statistik | An / Aus | |

Die Werte gelten sofort und werden in `/dev_hdd0/game/PSTM00001/USRDIR/config.txt` gespeichert:

```ini
server=            # IP des PCs; leer = automatisch suchen
res=720            # 720 oder 1080
fps=60             # 30 oder 60
quality=75         # 20-95
audio=1
stats=0
tv=auto            # Fernseher-Ausgabe: auto (wie XMB), 720 oder 1080
jpgspu=0           # wird vom PC-Server überschrieben (Standard: SPU an)
```

### PC-Oberfläche

- **Bildschirm wählen:** Es werden alle Monitore aller Grafikkarten angezeigt. Ein **16:9-Monitor** füllt den Fernseher ohne schwarze Balken aus. Bei anderen Seitenverhältnissen (z. B. 21:9) gibt es Balken, außer „Bild auf volle Fernseherfläche ziehen“ ist an.
- **Optionen:** Big Picture automatisch öffnen, Ton übertragen, Bild strecken, Server beim Öffnen starten
- **Live-Status:** Verbindung, Auflösung, Bildrate auf der PS3, Verzögerung, Datenrate, Dekodier- und Kodierzeit

Die Einstellungen werden in `server\gui_settings.json` gespeichert.

### Server ohne Oberfläche

`server\start_server_konsole.bat` oder direkt:

```powershell
server\.venv\Scripts\python server\ps3stream_server.py -v
```

| Option | Wirkung |
|---|---|
| `-v` | fps, Datenrate, Kodierzeit, Verzögerung und Diagnosewerte der PS3 ausgeben |
| `--list-monitors` | alle Monitore als JSON auflisten |
| `--monitor N` / `--device N` | Monitor bzw. Grafikkarte wählen (Standard 0 = Hauptmonitor) |
| `--res 1280x720` | Stream-Auflösung erzwingen (sonst gilt die Einstellung der PS3) |
| `--strips 1-4` | Anzahl JPEG-Streifen (Standard 4) |
| `--spu 0/1` | PS3 dekodiert mit SPUs (Standard 1, am schnellsten) oder nur mit der PPU |
| `--quality 20-95` | JPEG-Qualität erzwingen |
| `--stretch` | auf volle Fernseherfläche ziehen statt schwarzer Balken |
| `--no-bigpicture` / `--no-audio` | Big Picture nicht öffnen / keinen Ton übertragen |
| `--bench` | misst Auflösungen, Streifen und Dekoder auf der PS3 durch (ca. 75 s, dabei nichts drücken) |
| `--no-auto-quality` | Qualität nicht automatisch absenken (Standard: automatisch, siehe unten) |
| `--min-quality N` | Untergrenze der automatischen Qualität (Standard 35) |
| `--inflight N` | höchstens N Bilder unterwegs, bevor die PS3 bestätigt (Standard 2) |

## Leistung

Gemessen auf einer PS3 (CFW) per LAN, PC mit RTX 3060, `--bench`:

| Stream | Dekoder | Dekodieren pro Bild | fps | PC → Anzeige → Bestätigung |
|---|---|---|---|---|
| 1280×720 | PPU, 3 Streifen | 12–20 ms | 52–60 | 39–46 ms |
| 1280×720 | **SPU, 4 Streifen** | **5,1 ms** | 30¹ | **~8 ms** |
| 1920×1080 | PPU, 4 Streifen | 43 ms | 23 | 81 ms |
| 1920×1080 | **SPU, 4 Streifen** | **11,7 ms** | **60** | **~24 ms** |

Zum Vergleich: Bei 60 fps bleiben pro Bild 16,7 ms Zeit.

**Automatische Qualität:** Wie groß ein JPEG wird, hängt stark vom Bildinhalt ab. Ein detailreicher Desktop kann mehr als doppelt so groß sein wie Big Picture. Bei 1080p schafft die Leitung zur PS3 dann nicht mehr alle Bilder. Der Server misst deshalb jede Sekunde, wie viele Bilder die PS3 tatsächlich anzeigt. Liegt das deutlich unter der eingestellten Bildrate, senkt er die JPEG-Qualität schrittweise. Läuft es wieder flüssig, hebt er sie langsam bis zur Einstellung im PS3-Menü an. Die PC-Oberfläche zeigt die aktuelle Qualität an („Q72 auto“).
¹ Diese Messung lief mit der Einstellung 30 fps. Da 1080p mit SPUs 60 fps schafft, gilt das für 720p erst recht.

## Fehlerbehebung

| Problem | Lösung |
|---|---|
| PS3 bleibt bei „Suche PC im Netzwerk …“ | Läuft der Server? Firewall-Freigabe für Python im privaten Netzwerk erteilen. Notfalls die PC-IP in `config.txt` bei `server=` eintragen. |
| „Verbindung unterbrochen“ | Server neu starten. Hängt das Netzwerk der PS3, die PS3 einmal neu starten. |
| Ruckeln / niedrige fps | LAN-Kabel statt WLAN. Die automatische Qualität gleicht große Bilder aus. Hilft das nicht, im Menü 720p wählen. Mit SELECT + L3 die Statistik prüfen. |
| Kein Controller in Steam | ViGEmBus installieren und den Server neu starten |
| Kein Ton | Läuft am PC gerade Ton? WASAPI liefert bei Stille keine Daten. Im Protokoll der Oberfläche steht das genutzte Gerät. |
| Schwarze Balken | 16:9-Monitor wählen oder „Bild auf volle Fernseherfläche ziehen“ aktivieren |
| „Netzwerkfehler (-2)“ | Netzwerk der PS3 prüfen. Die App kann keinen Socket öffnen. |

## Selbst bauen

- **PC-Server:** Python-Quellcode, kein Kompilieren nötig (siehe Installation).
- **PS3-App:** braucht die PSL1GHT-Toolchain unter Linux (x86_64). Zwei Skripte erledigen alles:

```bash
./ps3/scripts/setup-toolchain.sh      # Toolchain nach /usr/local/ps3dev (einmalig, ~500 MB)
./ps3/scripts/build.sh                # -> ps3/dist/PS3Stream.pkg und ps3/dist/EBOOT.BIN
```

Details, Windows (WSL) und die nötigen Anpassungen der Toolchain: **[docs/BAUEN.md](docs/BAUEN.md)**

## Projektaufbau

```
server/
  ps3stream_server.py   PC-Server: Aufnahme, Kodierung, Netzwerk, Controller, Ton
  ps3stream_gui.pyw     Oberfläche (Tkinter), startet den Server im Hintergrund
  setup.bat             Python-Umgebung einrichten
  start_server.bat      Oberfläche starten
ps3/
  source/main.c         PS3-App (PSL1GHT): Netzwerk, Dekodierung, Anzeige, Controller, Ton, Menü
  source/protocol.h     Netzwerkprotokoll (gemeinsame Definition)
  source/ui.c           2D-Zeichenfunktionen (geglättete Schrift, Panels, Logo, Schalter)
  source/screens.c      Bildschirme: Statusbild, Menü, Statistik, Einblendungen
  source/font_aa.h      geglättete Schrift (erzeugt von tools/make_font.py)
  pkgfiles/USRDIR/bg.jpg Hintergrund der App (erzeugt von tools/make_ui_assets.py)
  scripts/              Toolchain einrichten und bauen
tools/
  fake_ps3.py           simuliert die PS3 zum Testen des Servers ohne Konsole
  render_ps3_ui.py      rendert die PS3-Bildschirme mit dem echten App-Code (ui_preview.c) für die Doku
  make_font.py, make_ui_assets.py, pkgcrypt.py
docs/                   Projektseite (GitHub Pages) und ausführliche Doku
```

## Rechtliches

- PS3Stream ist ein inoffizielles Hobbyprojekt und steht in keiner Verbindung zu Sony Interactive Entertainment, Valve oder Microsoft. „PlayStation“, „PS3“ und „DualShock“ sind Marken von Sony Interactive Entertainment, „Steam“ ist eine Marke der Valve Corporation, „Xbox“ eine Marke von Microsoft. Die Namen dienen nur der Beschreibung der Kompatibilität.
- Das Projekt enthält **keinen Code und keine Werkzeuge von Sony** (kein offizielles SDK), **keine Schlüssel** und **keine Custom Firmware**. Die PS3-App wird ausschließlich mit dem freien SDK [PSL1GHT](https://github.com/ps3dev/PSL1GHT) gebaut.
- Homebrew auf der PS3 setzt eine modifizierte Firmware voraus. Diese ist nicht Teil dieses Projekts, Einrichtung und Nutzung liegen in deiner Verantwortung. Die Software wird ohne Gewährleistung bereitgestellt (siehe Lizenz).

## Lizenz

[MIT](LICENSE). Ausgenommen ist das **TEdev-/TE-Logo**: Es ist das Kennzeichen des Autors und nicht von der MIT-Lizenz umfasst. Verwendete Fremdkomponenten und ihre Lizenzen: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)

<p align="center"><img src="docs/img/tedev.png" height="40" alt="TEdev"><br><sub>Ein TEdev-Projekt</sub></p>

---

<details>
<summary><b>English summary</b></summary>

**PS3Stream** streams your Windows PC (e.g. Steam Big Picture) to a jailbroken PlayStation 3 – like Steam Link, but for the PS3. A Python server captures the screen via DXGI, encodes it into four JPEG strips (libjpeg-turbo) and sends them over TCP. The PS3 homebrew app (PSL1GHT) decodes the strips in parallel on the Cell's **SPUs** (1080p in ~11.7 ms), lets the RSX scale and flip the frame, plays WASAPI loopback audio and sends DualShock 3 input back, which appears on the PC as a virtual **Xbox 360 controller** (ViGEmBus). Measured: **1080p60 at ~24 ms** and 720p60 at ~8 ms round trip over wired LAN.

Install: run `server\setup.bat` and `server\start_server.bat` on the PC, install `PS3Stream.pkg` from the releases on a CFW/HEN PS3. Build the PS3 app yourself with `ps3/scripts/setup-toolchain.sh` and `ps3/scripts/build.sh`. Documentation is in German; the code is MIT-licensed.

</details>
