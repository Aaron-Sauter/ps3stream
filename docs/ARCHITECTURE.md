# PS3Stream architecture

This document explains how PS3Stream works internally, why it is built the way it is and which PS3 quirks matter along the way. The numbers come from measurements on a real PS3 (CFW) over LAN; the PC was a Windows machine with an RTX 3060.

## Overview

```
┌──────────────────────────── PC (Windows) ────────────────────────────┐        ┌──────────────────────── PS3 (Cell + RSX) ─────────────────────────┐
│ DXGI capture ─► scale ─► 4 JPEG strips (libjpeg-turbo) ──────────────┼─ TCP ─►│ video thread ─► triple buffer ─► 4 decoders (SPU) ─► RSX blit ─► TV│
│ WASAPI loopback ─► 48 kHz, 256-sample blocks ────────────────────────┼─ UDP ─►│ audio thread ─► ring buffer (~10 ms) ─► audio port                 │
│ virtual Xbox 360 controller (ViGEmBus) ◄─────────────────────────────┼─ UDP ──│ controller thread (every 4 ms) ◄─ DualShock 3                      │
│ flow control (max. 2 frames in flight) ◄─────────────────────────────┼─ UDP ──│ ACK after every displayed frame                                    │
└──────────────────────────────────────────────────────────────────────┘        └────────────────────────────────────────────────────────────────────┘
```

## The path of a frame

| Step | Where | Time (1080p) |
|---|---|---|
| 1. grab the frame from the graphics card (DXGI Desktop Duplication via `dxcam`) | PC, GPU | < 1 ms |
| 2. scale to the stream size (OpenCV `INTER_AREA`), keeping the aspect ratio | PC, CPU | ~1–2 ms |
| 3. split into 4 horizontal strips, encode each as JPEG (4:2:0) | PC, CPU (libjpeg-turbo) | ~3–4 ms |
| 4. send over TCP (`TCP_NODELAY`) | network | ~1–2 ms at 1 Gbit/s |
| 5. receive, store in the triple buffer | PS3, PPU thread | – |
| 6. decode the 4 strips in parallel | PS3, **SPUs** | **~11.7 ms** |
| 7. copy/scale into the frame buffer via DMA, flip with VSync | PS3, **RSX** | until the next refresh |
| 8. acknowledgement (ACK) to the PC | PS3 → PC | < 1 ms |

Measured from sending until the acknowledgement: about **24 ms at 1080p** and **8 ms at 720p**.

### Why JPEG and not H.264?

H.264 compresses much better, but the PS3's decoder hardware and decoding libraries are barely usable with the free homebrew tools (PSL1GHT), and H.264 in software would be too slow on the Cell for 1080p60. JPEG has advantages:
- Every frame stands on its own. There is no dependency on previous frames, so an error affects only one frame.
- The PS3 has a fast JPEG decoder, `libjpgdec`, which can use the SPUs.
- On the PC, libjpeg-turbo is extremely fast (a few ms per frame).

The price is a high data rate (1080p60: about 140 Mbit/s), which is no problem on a wired home network.

## The PS3's processors

The PS3 has a **Cell Broadband Engine** processor and the **RSX** graphics chip:

| Unit | Design | Job in PS3Stream |
|---|---|---|
| **PPU** | 1 PowerPC core, 3.2 GHz, 2 hardware threads | control: network threads, controller, audio, menu, distributing the strips |
| **SPUs** | 6 cores usable by applications, 256 KB local store each | **JPEG decoding** via `libjpgdec` in SPU mode |
| **RSX** | graphics chip (based on NVIDIA G70), 256 MB GDDR3 | fetch the frame from main memory via DMA, scale it bilinearly to the TV resolution, flip with VSync |

### Why strips?

A decoder processes a single JPEG sequentially. With **4 strips** there are 4 independent JPEGs that 4 decoder instances work on at the same time. One strip runs in the main thread, three in worker threads that are triggered via semaphores. With SPU support, `libjpgdec` spreads the actual computation across the SPUs.

| Decoder | 720p | 1080p |
|---|---|---|
| PPU, 1 strip | ~16–22 ms | – |
| PPU, 3–4 strips | ~12–20 ms | ~43 ms |
| **SPU, 4 strips** | **~5 ms** | **~11.7 ms** |

### Double buffering

The PS3 decodes into two alternating buffers in main memory that are mapped for the RSX (in the `rsxInit` host area behind the command buffer). That way the next frame can already be decoded while the RSX is still waiting for the previous frame's flip (VSync). Without this overlap only about 36 fps were possible, because decoding and waiting happened one after the other.

The RSX pulls the finished frame into the frame buffer with `rsxSetTransferScaleSurface` (`GCM_TRANSFER_MAIN_TO_LOCAL`) and scales it on the way. The CPU copies nothing.

## Network

| Data | Path | Port (PC) | Why |
|---|---|---|---|
| finding the PC | UDP broadcast, subnet broadcast, if needed every address in the subnet one by one | 48100 | the app finds the PC without any setup |
| video | **TCP** (the PS3 opens the connection) | 48101 | lossless, flow control, few large `recv` calls |
| audio | UDP, 256 samples per packet (5.3 ms) | 48101 → PS3:48102 | better to lose a packet than to lag behind |
| controller | UDP, immediately on change, otherwise every 50 ms | 48101 | minimal delay |
| status, acknowledgements, settings | UDP | 48101 | |

The exact packet format is in **[PROTOCOL.md](PROTOCOL.md)**.

### Flow control

After each decoded frame the PS3 sends an ACK carrying the frame's send time. The PC only sends a new frame while at most **2 frames** are unacknowledged (`--inflight`). If the PS3 falls behind, the PC waits instead of stuffing frames into the TCP buffer where they would go stale. This is the main reason for the low latency. The PC also calculates the displayed latency from the ACK.

From the triple buffer the PS3 always takes the **newest** complete frame; older ones are skipped.

### Automatic quality

The amount of data per frame depends on the content. Measured at 1080p: about 290 KB for Big Picture, more than 650 KB for a detailed desktop at quality 90. With large frames the transfer to the PS3 limits the frame rate (measured: 18 instead of 60 fps). The server therefore adjusts the quality once per second based on the PS3's STAT packets:
- displayed fps below 85 % of the target: quality −6, below 50 %: −12 (lower limit `--min-quality`, default 35)
- fps at least 95 % of the target and 4 s since the last decrease: quality +3, at most up to the setting in the PS3 menu

In the example above this brought back a full 60 fps at about 25 ms with quality 72–84.

### Stalled video connection

When the PC server restarts, the PS3 does not always notice that the old TCP connection has ended, and its `recv()` would wait forever. If no frame arrives for 3 seconds, the main thread therefore closes the socket itself and the video thread reconnects (measured: picture back after about 4 s).

## What we learned about the PS3

These points cost the most time during development. They are probably just as useful for other PS3 homebrew projects:

1. **A UDP socket bound to port 0 receives nothing.** A UDP socket bound with `bind(port 0)` can send, but replies to the assigned port never arrive. Solution: a fixed port (48102).
2. **`recvfrom()` does not return a usable sender address.** Comparing it with the expected server IP always fails, so the discovery reply carries the PC's IP in its payload.
3. **PSL1GHT's `netInitialize()` gives the network only 128 KB of memory** for all socket buffers together. That leads to packet loss, `ENOBUFS` (errno 55) with large datagrams and a throughput ceiling of about 2 MB/s. PS3Stream therefore initializes the network with `netInitializeNetworkEx()` and its own, larger memory area. Careful: with 4 MB the initialization is accepted, but `socket()` fails afterwards, so the app tries sizes from 2 MB downwards and verifies each one with a test socket.
4. **UDP above about 1,700 packets per second:** beyond that the PS3 drops incoming packets, and large IP-fragmented datagrams make it worse. **TCP** is the right choice for the large frame data.
5. **`libjpgdec` with SPU works well.** An earlier suspicion that SPU mode hangs turned out to be a consequence of the network problem.
6. **`ioPadGetData()` only reports changes** (`len == 0` = nothing new). The last button state must therefore be kept; if it is modified, a held button shows up as a new press at the next stick wobble.
7. **`net_errno` is a macro in PSL1GHT**, not a free identifier.
8. **Integer division is slow on the PPU.** Blending the UI overlays with three divisions per pixel noticeably cost frame rate at 1080p60. Blending with multiplications and shifts (two color channels at once) fixed it; the statistics bar shows the draw time as "UI x ms".
9. **The toolchain tools** (`make_self`, `package_finalize`) of the widely used prebuilt toolchain need OpenSSL 1.1, and the packaging scripts need Python 2. The setup script solves both (see [BUILDING.md](BUILDING.md)).

## Threads of the PS3 app

| Thread | Priority | Job |
|---|---|---|
| `video` | 400 | TCP connection to the PC, receive frames, put them into the triple buffer |
| `net` | 400 | UDP: discovery, audio, settings from the PC |
| main thread | 1000 | apply settings, decode (strip 0), RSX blit and flip, status screens, menu |
| `strip` ×3 | 1000 | decode strips 1–3 |
| `audio` | 700 | keep the PS3 audio buffer filled only 2 blocks (~10 ms) ahead of the read pointer |
| `input` | 800 | poll the DualShock 3 every 4 ms, handle the menu, send input and statistics |

In LV2 a lower number means a higher priority. The network threads sit above the decoders so receiving never starves.

## PC side

- **Capture:** `dxcam` (DXGI Desktop Duplication) in video mode at 60 fps. At 30 fps the server throttles itself without restarting the capture.
- **Encoding:** `simplejpeg` (libjpeg-turbo, `fastdct`, 4:2:0)
- **Controller:** `vgamepad` → ViGEmBus → virtual Xbox 360 controller. PS3 sticks (0–255) are converted to ±32767, the Y axes inverted.
- **Audio:** `PyAudioWPatch` (WASAPI loopback) of the current Windows output. The server opens the device with its real channel count (e.g. 8 for 7.1 headsets) and takes front left/right, resamples to 48 kHz if needed and automatically follows a change of the default output.
- **Window:** a Tkinter window that runs the server as a subprocess with `--status` and displays its JSON status lines.

## UI of the PS3 app

- **Background:** `bg.jpg` (1920×1080) lives in `USRDIR` and is loaded at startup with the same JPEG decoder as the stream frames.
- **Drawing:** `ui.c` draws on the CPU into surfaces in main memory: anti-aliased proportional font (8-bit alpha, 6 sizes), semi-transparent rounded panels, circles, toggles, a loading spinner and the TEdev logo. The screens themselves (status screen, menu, statistics, "Connected to …" toast) are in `screens.c`.
- **Display:** status screens are drawn at 1920×1080, the menu directly into the stream surface (720p or 1080p). The RSX scales everything to the TV resolution.
- **Preview on the PC:** `tools/ui_preview.c` compiles `ui.c` and `screens.c` for Windows/Linux, so the images in the documentation are rendered with the real app code.

## Ideas for later

- flip without VSync as a "low latency" option (saves up to about 16 ms, may show tearing)
- partial updates (only send changed strips) for desktop use
