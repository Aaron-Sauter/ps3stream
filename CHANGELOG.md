# Änderungen

## v1.1.1

- **Automatische Qualität:** Der Server senkt die JPEG-Qualität, wenn die PS3 die eingestellte Bildrate nicht schafft (z. B. bei detailreichem Desktop in 1080p: vorher 18 fps, jetzt 60 fps), und hebt sie danach langsam wieder an. Abschaltbar mit `--no-auto-quality`. Die PC-Oberfläche zeigt die aktuelle Qualität.
- **Fehler behoben:** Mit eingeblendeter Statistik oder offenem Menü sank die Bildrate. Das Zeichnen der Oberfläche ist jetzt deutlich schneller (Farbmischung ohne Division, Kantenglättung nur in den Ecken, deckendes Menü-Panel). Die Statistik zeigt die Zeichenzeit als „UI x ms“.
- **Fehler behoben:** Nach einem Neustart des PC-Servers baute die PS3 die Bildverbindung nicht neu auf. Jetzt verbindet sie sich nach ca. 4 s von selbst.

## v1.1.0

**PS3-App: neue Oberfläche**
- gestalteter Hintergrund (Farbverläufe, Leuchteffekte, Tastenleiste) mit TEdev-Logo, geladen per JPEG-Decoder
- geglättete Proportionalschrift in 6 Größen mit echten Umlauten und PS-Tastensymbolen
- neues Einstellungsmenü: halbtransparentes Panel, TEdev-Logo, Auswahl-Hervorhebung, Schalter für Ton und Statistik, Tastenhinweise
- animierter Lade-Kreisel, Einblendung „Verbunden mit …“, neue Statistik-Leiste
- neues XMB-Icon und XMB-Hintergrund

**PC**
- TEdev-Logo in der Oberfläche (Kopfzeile, Fenstersymbol)

**Projekt**
- Doku-Bilder werden mit dem echten Zeichen-Code der App gerendert (`tools/ui_preview.c`)
- CI: Windows-Prüfung ohne `vgamepad` (dessen Installer wartet sonst auf Eingaben)

## v1.0.0

Erste öffentliche Version.

**PS3-App**
- Bild bis 1920×1080 bei 60 fps, Dekodierung von 4 JPEG-Streifen parallel auf den SPUs (1080p ~11,7 ms)
- Ausgabe in der XMB-Auflösung, Skalierung und VSync-Flip über den RSX, doppelt gepufferte Dekodierung
- Bilder per TCP mit Flusskontrolle, Ton und Controller per UDP
- Einstellungsmenü (SELECT + R3): 720p/1080p, 30/60 fps, Qualität, Ton, Statistik
- automatische Suche des PCs im Netzwerk (Broadcast, Subnetz, notfalls jede Adresse)
- größerer Netzwerkspeicher über `netInitializeNetworkEx` (statt 128 KB aus `netInitialize`)

**PC**
- Oberfläche mit Monitorauswahl (alle Monitore/Grafikkarten), Optionen und Live-Status
- DXGI-Aufnahme, JPEG-Kodierung mit libjpeg-turbo, virtueller Xbox-360-Controller (ViGEmBus)
- Ton per WASAPI-Loopback: richtige Kanalzahl auch bei 7.1-Headsets, folgt dem Wechsel der Windows-Ausgabe
- startet Steam Big Picture automatisch, `--bench` zum Durchmessen der PS3

**Bauen**
- `ps3/scripts/setup-toolchain.sh` und `build.sh`: reproduzierbarer Build auf aktuellem Linux (Python-3-Paketwerkzeuge, OpenSSL 1.1 nur lokal)
- GitHub-Actions-Workflow baut die App und hängt sie an Releases an
