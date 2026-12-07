# Network protocol

The shared definition lives in [`ps3/source/protocol.h`](../ps3/source/protocol.h); the server in [`server/ps3stream_server.py`](../server/ps3stream_server.py) must match it. All numbers are **big-endian**, as the PS3 uses them natively.

## Ports

| Port | Protocol | Side | Purpose |
|---|---|---|---|
| 48100 | UDP | PC | discovery |
| 48101 | UDP | PC | control data from the PS3 (HELLO, INPUT, ACK, STAT, BYE) |
| 48101 | TCP | PC | frame data (the PS3 connects) |
| 48102 | UDP | PS3 | audio, settings and discovery replies from the PC (fixed port, see [Architecture](ARCHITECTURE.md#what-we-learned-about-the-ps3)) |

## UDP packets

Every UDP packet starts with a 4-byte header:

| Byte | Content |
|---|---|
| 0–1 | `'P' '3'` |
| 2 | type |
| 3 | protocol version (1) |

| Type | Name | Direction | Content after the header |
|---|---|---|---|
| 1 | `DISC_REQ` | PS3 → broadcast:48100 | – |
| 2 | `DISC_RESP` | PC → PS3 | the PC's IPv4 (4 bytes), name (UTF-8) |
| 3 | `HELLO` | PS3 → PC:48101 | `w u16, h u16, fps u8, quality u8, audio u8, pad u8`. Requested settings, repeated every second |
| 4 | `INPUT` | PS3 → PC:48101 | `seq u32, buttons u32, lx ly rx ry l2 r2 u8, pad u16` |
| 6 | `AUDIO` | PC → PS3:48102 | `seq u32`, then 256 stereo frames, `s16` (1024 bytes) |
| 7 | `BYE` | PS3 → PC | – (app is quitting) |
| 8 | `ACK` | PS3 → PC:48101 | `sendtime u32`, timestamp of the decoded frame |
| 9 | `STAT` | PS3 → PC:48101 | diagnostic counters, see `pkt_stat` in `protocol.h` (every second) |
| 10 | `CONFIG` | PC → PS3:48102 | `w u16, h u16, strips u8, spu u8, quality u8, fps u8`. Change settings live (`spu = 255`: leave unchanged) |

Type 5 carried frames over UDP in early versions and is no longer used.

### Button bits (`INPUT.buttons`)

| Bit | Button | | Bit | Button |
|---|---|---|---|---|
| 0 | up | | 8 | L1 |
| 1 | down | | 9 | R1 |
| 2 | left | | 10 | L3 |
| 3 | right | | 11 | R3 |
| 4 | cross | | 12 | START |
| 5 | circle | | 13 | SELECT |
| 6 | square | | 14 | Guide (SELECT + triangle) |
| 7 | triangle | | | |

Sticks: 0–255, center 128. L2/R2: pressure value 0–255.

## TCP: frame data

The PS3 connects to `PC:48101/TCP`. The PC sends frame after frame:

| Field | Type | Meaning |
|---|---|---|
| `len` | u32 | length of the following frame data |
| `frame` | u32 | running frame number |
| `sendtime` | u32 | the PC's timestamp in ms (returned in the ACK) |
| frame data | `len` bytes | see below |

### Frame data

```
frame_hdr:  nstrips u8, pad u8, pad u16
strip_hdr:  size u32, y u16, h u16        (nstrips times)
JPEG 0, JPEG 1, ...                       (back to back)
```

Each strip is a standalone JPEG (baseline, 4:2:0) with the full frame width and is written into the surface at row `y`. Strip heights are multiples of 16; only the last strip takes the remainder.

## Sequence

```mermaid
sequenceDiagram
  participant PS3
  participant PC
  PS3->>PC: DISC_REQ (broadcast :48100)
  PC-->>PS3: DISC_RESP (IP + name)
  PS3->>PC: HELLO (1920x1080, 60 fps, quality, audio)
  PC-->>PS3: CONFIG (strips, SPU)
  PS3->>PC: TCP connection :48101
  loop every frame
    PC->>PS3: frame (TCP)
    PS3-->>PC: ACK (sendtime)
  end
  loop every 5.3 ms
    PC->>PS3: AUDIO
  end
  loop on every change / every 50 ms
    PS3->>PC: INPUT
  end
  PS3->>PC: STAT (every second), HELLO (every second)
```

If the PC hears nothing from the PS3 for 3 seconds, it ends the session. If the PS3 receives no frames for 3 seconds, it closes the TCP connection and reconnects. Either way, both sides find each other again on their own.
