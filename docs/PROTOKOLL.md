# Netzwerkprotokoll

Die gemeinsame Definition steht in [`ps3/source/protocol.h`](../ps3/source/protocol.h). Der Server in [`server/ps3stream_server.py`](../server/ps3stream_server.py) muss dazu passen. Alle Zahlen sind **Big-Endian**, wie die PS3 sie nativ verwendet.

## Ports

| Port | Protokoll | Seite | Zweck |
|---|---|---|---|
| 48100 | UDP | PC | Suche (Discovery) |
| 48101 | UDP | PC | Steuerdaten von der PS3 (HELLO, INPUT, ACK, STAT, BYE) |
| 48101 | TCP | PC | Bilddaten (die PS3 verbindet sich) |
| 48102 | UDP | PS3 | Ton, Einstellungen und Suchantworten vom PC (fester Port, siehe [Architektur](ARCHITEKTUR.md#was-wir-über-die-ps3-gelernt-haben)) |

## UDP-Pakete

Jedes UDP-Paket beginnt mit 4 Bytes Kopf:

| Byte | Inhalt |
|---|---|
| 0–1 | `'P' '3'` |
| 2 | Typ |
| 3 | Protokollversion (1) |

| Typ | Name | Richtung | Inhalt nach dem Kopf |
|---|---|---|---|
| 1 | `DISC_REQ` | PS3 → Broadcast:48100 | – |
| 2 | `DISC_RESP` | PC → PS3 | IPv4 des PCs (4 Bytes), Name (UTF-8) |
| 3 | `HELLO` | PS3 → PC:48101 | `w u16, h u16, fps u8, quality u8, audio u8, pad u8`. Gewünschte Einstellungen, jede Sekunde wiederholt |
| 4 | `INPUT` | PS3 → PC:48101 | `seq u32, buttons u32, lx ly rx ry l2 r2 u8, pad u16` |
| 6 | `AUDIO` | PC → PS3:48102 | `seq u32`, dann 256 Frames Stereo, `s16` (1024 Bytes) |
| 7 | `BYE` | PS3 → PC | – (App wird beendet) |
| 8 | `ACK` | PS3 → PC:48101 | `sendtime u32`, Zeitstempel des dekodierten Bildes |
| 9 | `STAT` | PS3 → PC:48101 | Diagnosezähler, siehe `pkt_stat` in `protocol.h` (jede Sekunde) |
| 10 | `CONFIG` | PC → PS3:48102 | `w u16, h u16, strips u8, spu u8, quality u8, fps u8`. Einstellungen live setzen (`spu = 255`: nicht ändern) |

Typ 5 war in frühen Versionen das Bild per UDP und wird nicht mehr benutzt.

### Tastenbits (`INPUT.buttons`)

| Bit | Taste | | Bit | Taste |
|---|---|---|---|---|
| 0 | Hoch | | 8 | L1 |
| 1 | Runter | | 9 | R1 |
| 2 | Links | | 10 | L3 |
| 3 | Rechts | | 11 | R3 |
| 4 | Kreuz | | 12 | START |
| 5 | Kreis | | 13 | SELECT |
| 6 | Viereck | | 14 | Guide (SELECT + Dreieck) |
| 7 | Dreieck | | | |

Sticks: 0–255, Mitte 128. L2/R2: Druckwert 0–255.

## TCP: Bilddaten

Die PS3 verbindet sich zu `PC:48101/TCP`. Der PC schickt Bild für Bild:

| Feld | Typ | Bedeutung |
|---|---|---|
| `len` | u32 | Länge der folgenden Bilddaten |
| `frame` | u32 | fortlaufende Bildnummer |
| `sendtime` | u32 | Zeitstempel des PCs in ms (kommt im ACK zurück) |
| Bilddaten | `len` Bytes | siehe unten |

### Bilddaten

```
frame_hdr:  nstrips u8, pad u8, pad u16
strip_hdr:  size u32, y u16, h u16        (nstrips mal)
JPEG 0, JPEG 1, ...                       (direkt hintereinander)
```

Jeder Streifen ist ein eigenständiges JPEG (Baseline, 4:2:0) mit voller Bildbreite. Er wird bei Zeile `y` in die Fläche geschrieben. Die Streifenhöhen sind Vielfache von 16, nur der letzte Streifen nimmt den Rest.

## Ablauf

```mermaid
sequenceDiagram
  participant PS3
  participant PC
  PS3->>PC: DISC_REQ (Broadcast :48100)
  PC-->>PS3: DISC_RESP (IP + Name)
  PS3->>PC: HELLO (1920x1080, 60 fps, Qualität, Ton)
  PC-->>PS3: CONFIG (Streifen, SPU)
  PS3->>PC: TCP-Verbindung :48101
  loop jedes Bild
    PC->>PS3: Bild (TCP)
    PS3-->>PC: ACK (sendtime)
  end
  loop alle 5,3 ms
    PC->>PS3: AUDIO
  end
  loop bei jeder Änderung / alle 50 ms
    PS3->>PC: INPUT
  end
  PS3->>PC: STAT (jede Sekunde), HELLO (jede Sekunde)
```

Hört der PC 3 Sekunden lang nichts von der PS3, beendet er die Sitzung. Die PS3 sucht bzw. verbindet sich dann von selbst neu.
