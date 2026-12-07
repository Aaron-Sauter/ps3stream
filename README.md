<div align="center">

<img src="docs/img/icon.png" width="320" alt="PS3Stream">

# PS3Stream

**Play your PC games on the PlayStation 3, much like with Steam Link.**
The PC streams video and audio to a jailbroken PS3, and the DualShock 3 controls the PC as an Xbox controller.

[![Release](https://img.shields.io/github/v/release/Aaron-Sauter/ps3stream?label=Release&color=7c6cff)](https://github.com/Aaron-Sauter/ps3stream/releases/latest)
[![Build](https://img.shields.io/github/actions/workflow/status/Aaron-Sauter/ps3stream/build.yml?label=PS3%20build)](https://github.com/Aaron-Sauter/ps3stream/actions/workflows/build.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-3ddc84)](LICENSE)
![Platform](https://img.shields.io/badge/PC-Windows%2010%2F11-0078d4)
![Platform](https://img.shields.io/badge/PS3-CFW%20%2F%20HEN-003791)

**[Project page](https://aaron-sauter.github.io/ps3stream/)** · **[Download](https://github.com/Aaron-Sauter/ps3stream/releases/latest)** · [How it works](docs/ARCHITECTURE.md) · [Building](docs/BUILDING.md) · [Protocol](docs/PROTOCOL.md)

</div>

---

## What is PS3Stream?

Steam Link runs on phones, TVs and the Raspberry Pi, but not on the PS3: Valve's client is closed source, there is no PowerPC build, and the protocol is not open. PS3Stream recreates the idea with its own open protocol:

- **On the PC**, a small program captures the screen (for example Steam Big Picture) and sends video and audio to the PS3.
- **On the PS3**, a homebrew app shows the video, plays the audio and sends every controller input straight back.
- **Steam** sees an ordinary **Xbox 360 controller**, so every game with controller support works without any setup.

| | |
|---|---|
| **Video** | up to **1920×1080 at 60 fps** |
| **Latency** | about **8 ms** (720p) to **25 ms** (1080p), from the PC until the PS3 confirms the frame |
| **Audio** | stereo, 48 kHz, about 10 ms buffer |
| **Controller** | DualShock 3 → virtual Xbox 360 controller, polled every 4 ms, pressure-sensitive triggers |
| **Controls** | settings menu right on the PS3, a window with monitor selection on the PC |

<table>
<tr>
<td width="50%"><img src="docs/img/pc-gui.png" alt="PC window"><br><sub>PC window: monitor selection, options and live status</sub></td>
<td width="50%"><img src="docs/img/ps3-menu.png" alt="Menu on the PS3"><br><sub>Settings menu on the PS3 (rendered with the app's drawing code, <code>tools/render_ps3_ui.py</code>)</sub></td>
</tr>
<tr>
<td width="50%"><img src="docs/img/ps3-status.png" alt="Start screen of the PS3 app"><br><sub>Start: the app finds the PC on the network automatically.</sub></td>
<td width="50%"><img src="docs/img/ps3-overlay.png" alt="Overlays on top of the stream"><br><sub>On top of the stream: "Connected to …" and the statistics bar (SELECT + L3)</sub></td>
</tr>
</table>

## How it works (short version)

```mermaid
flowchart LR
  subgraph PC["PC (Windows)"]
    A[Screen<br>DXGI capture] --> B[scale to<br>720p/1080p]
    B --> C[4 JPEG strips<br>libjpeg-turbo ~4 ms]
    T[Audio<br>WASAPI loopback]
    X[virtual<br>Xbox 360 controller]
  end
  subgraph PS3["PlayStation 3 (Cell)"]
    D[Receive<br>TCP thread] --> E[SPUs decode<br>4 strips in parallel]
    E --> F[RSX scales<br>+ VSync flip]
    G[DualShock 3<br>every 4 ms]
    H[Audio output]
  end
  C -- "video (TCP)" --> D
  T -- "audio (UDP)" --> H
  G -- "input (UDP)" --> X
  F -. "acknowledgement (flow control)" .-> C
```

1. The PC grabs the finished frame straight from the graphics card, scales it down and cuts it into **4 horizontal strips**. Each strip is compressed as its own JPEG.
2. The strips travel to the PS3 over **TCP**. The PS3 decodes them **simultaneously on its SPUs**, the special-purpose cores of the Cell processor. A 1080p frame takes only about 11.7 ms.
3. The **RSX** graphics chip scales the frame to the TV resolution and displays it.
4. The PS3 acknowledges every displayed frame, and the PC only sends as many frames as the PS3 can handle. Old frames never pile up, so latency stays low.

In detail, with all measurements and PS3 quirks: **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)**

## Requirements

| | |
|---|---|
| **PS3** | with custom firmware (CFW) or HEN to install homebrew .pkg files. Tested with CFW and webMAN MOD. |
| **Network** | **PS3 on a LAN cable**. 720p60 needs about 35–70 Mbit/s, 1080p60 about 140 Mbit/s. The PS3's Wi-Fi (802.11g) cannot do that. |
| **PC** | Windows 10/11, Python 3.10 or newer, a GPU with DXGI Desktop Duplication (practically all of them) |
| **Controller driver** | [ViGEmBus](https://github.com/nefarius/ViGEmBus/releases) (for the virtual Xbox controller) |

## Installation

### 1. PC

1. Install [Python](https://www.python.org/downloads/) (tick "Add python.exe to PATH" during setup).
2. Install [ViGEmBus](https://github.com/nefarius/ViGEmBus/releases).
3. Download this repository (green "Code" button → "Download ZIP", or `git clone`).
4. Run **`server\setup.bat`**. It creates a Python environment and installs the dependencies. If ViGEmBus is still missing, installing `vgamepad` opens the ViGEmBus installer; just click through it.
5. Start **`server\start_server.bat`**. The window opens and the server is running.
6. On the first start the Windows firewall asks for permission: allow access on **private networks** (UDP 48100/48101, TCP 48101).

### 2. PS3

1. Download `PS3Stream.pkg` from the **[Releases](https://github.com/Aaron-Sauter/ps3stream/releases/latest)**.
2. Copy it to the PS3 (USB stick or FTP) and install it with the Package Manager. With webMAN MOD you can also upload it over FTP to `/dev_hdd0/packages/`.
3. Start it from the XMB under **Game → PS3Stream**.

The app finds the PC on the network automatically. As soon as it is connected, the PC opens Steam Big Picture.

## Usage

### Controller (DualShock 3)

| Button | Action |
|---|---|
| all buttons and sticks | Xbox 360 controller on the PC: cross = A, circle = B, square = X, triangle = Y, L1/R1 = LB/RB, START, SELECT = Back |
| L2 / R2 | analog triggers (pressure-sensitive) |
| **SELECT + triangle** | Steam/Guide button (Steam overlay) |
| **SELECT + R3** | open/close the **settings menu** |
| SELECT + L3 | show statistics (fps, decode time, UI draw time, dropped frames) |
| **SELECT + START + L1 + R1** (hold briefly) | quit the app |

In the menu: **up/down** to select, **left/right** or **cross** to change, **circle** to close. While the menu is open, no input is sent to the PC.

### Settings on the PS3

| Setting | Values | Note |
|---|---|---|
| Resolution | **720p** / **1080p** | Output always uses the XMB resolution; a 720p stream is upscaled by the graphics chip. |
| Frame rate | **30** / **60** fps | |
| Quality | Low / Medium / High | JPEG quality 60 / 75 / 90 (upper limit for the automatic quality) |
| Audio | on / off | |
| Statistics | on / off | |

Changes apply immediately and are saved in `/dev_hdd0/game/PSTM00001/USRDIR/config.txt`:

```ini
server=            # IP of the PC; empty = find automatically
res=720            # 720 or 1080
fps=60             # 30 or 60
quality=75         # 20-95
audio=1
stats=0
tv=auto            # TV output: auto (like the XMB), 720 or 1080
jpgspu=0           # overridden by the PC server (default: SPU on)
```

### PC window

- **Pick the screen:** all monitors of all GPUs are listed. A **16:9 monitor** fills the TV without black bars. Other aspect ratios (e.g. 21:9) get bars unless "Stretch the image to the full TV area" is enabled.
- **Options:** open Big Picture automatically, stream audio, stretch the image, start the server when the window opens
- **Live status:** connection, resolution, frame rate on the PS3, latency, data rate, decode and encode time, current JPEG quality

The settings are saved in `server\gui_settings.json`.

### Server without the window

`server\start_server_console.bat`, or directly:

```powershell
server\.venv\Scripts\python server\ps3stream_server.py -v
```

| Option | Effect |
|---|---|
| `-v` | print fps, data rate, encode time, latency and PS3 diagnostics |
| `--list-monitors` | list all monitors as JSON |
| `--monitor N` / `--device N` | pick the monitor / GPU (default 0 = primary monitor) |
| `--res 1280x720` | force the stream resolution (otherwise the PS3 setting applies) |
| `--strips 1-4` | number of JPEG strips (default 4) |
| `--spu 0/1` | PS3 decodes with the SPUs (default 1, fastest) or with the PPU only |
| `--quality 20-95` | force the JPEG quality |
| `--stretch` | stretch to the full TV area instead of black bars |
| `--no-bigpicture` / `--no-audio` | do not open Big Picture / do not stream audio |
| `--bench` | benchmark resolutions, strips and decoders on the PS3 (about 75 s, do not press anything) |
| `--no-auto-quality` | do not lower the quality automatically (default: automatic, see below) |
| `--min-quality N` | lower limit of the automatic quality (default 35) |
| `--inflight N` | at most N frames in flight before the PS3 confirms (default 2) |

## Performance

Measured on a PS3 (CFW) over LAN, PC with an RTX 3060, `--bench`:

| Stream | Decoder | Decode per frame | fps | PC → display → acknowledgement |
|---|---|---|---|---|
| 1280×720 | PPU, 3 strips | 12–20 ms | 52–60 | 39–46 ms |
| 1280×720 | **SPU, 4 strips** | **5.1 ms** | 30¹ | **~8 ms** |
| 1920×1080 | PPU, 4 strips | 43 ms | 23 | 81 ms |
| 1920×1080 | **SPU, 4 strips** | **11.7 ms** | **60** | **~24 ms** |

For comparison: at 60 fps there are 16.7 ms per frame.
¹ This measurement ran with the 30 fps setting. Since the SPUs handle 1080p at 60 fps, 720p is well within reach.

**Automatic quality:** how large a JPEG gets depends heavily on the picture. A detailed desktop can be more than twice the size of Big Picture, and at 1080p the link to the PS3 can then no longer carry every frame. The server therefore measures every second how many frames the PS3 actually displays. If that is clearly below the configured frame rate, it lowers the JPEG quality step by step; once it runs smoothly again, it slowly raises it back up to the setting in the PS3 menu. The PC window shows the current quality (e.g. "Q72 auto").

## Troubleshooting

| Problem | Solution |
|---|---|
| PS3 stays at "Looking for the PC …" | Is the server running? Allow Python through the firewall on private networks. If needed, enter the PC's IP in `config.txt` under `server=`. |
| "Connection lost" | Restart the server; the PS3 reconnects by itself within a few seconds. If the PS3 network hangs, restart the PS3. |
| Stutter / low fps | Use a LAN cable instead of Wi-Fi. The automatic quality compensates for large frames; if that is not enough, choose 720p in the menu. Check the statistics with SELECT + L3. |
| No controller in Steam | Install ViGEmBus and restart the server |
| No audio | Is anything playing on the PC? WASAPI delivers no data during silence. The log in the PC window shows which device is used. |
| Black bars | Pick a 16:9 monitor or enable "Stretch the image to the full TV area" |
| "Network error (-2)" | Check the PS3's network connection; the app cannot open a socket. |

## Building it yourself

- **PC server:** Python source code, nothing to compile (see Installation).
- **PS3 app:** needs the PSL1GHT toolchain on Linux (x86_64). Two scripts do everything:

```bash
./ps3/scripts/setup-toolchain.sh      # toolchain into /usr/local/ps3dev (once, ~500 MB)
./ps3/scripts/build.sh                # -> ps3/dist/PS3Stream.pkg and ps3/dist/EBOOT.BIN
```

Details, Windows (WSL) and the necessary toolchain fixes: **[docs/BUILDING.md](docs/BUILDING.md)**

## Project layout

```
server/
  ps3stream_server.py      PC server: capture, encoding, network, controller, audio
  ps3stream_gui.pyw        window (Tkinter), runs the server in the background
  setup.bat                set up the Python environment
  start_server.bat         start the window
ps3/
  source/main.c            PS3 app (PSL1GHT): network, decoding, display, controller, audio, menu
  source/protocol.h        network protocol (shared definition)
  source/ui.c              2D drawing functions (anti-aliased text, panels, logo, toggles)
  source/screens.c         screens: status screen, menu, statistics, toasts
  source/font_aa.h         anti-aliased font (generated by tools/make_font.py)
  pkgfiles/USRDIR/bg.jpg   app background (generated by tools/make_ui_assets.py)
  scripts/                 set up the toolchain and build
tools/
  fake_ps3.py              simulates the PS3 to test the server without a console
  render_ps3_ui.py         renders the PS3 screens with the real app code (ui_preview.c) for the docs
  make_font.py, make_ui_assets.py, pkgcrypt.py
docs/                      project page (GitHub Pages) and detailed documentation
```

## Legal

- PS3Stream is an unofficial hobby project and is not affiliated with Sony Interactive Entertainment, Valve or Microsoft. "PlayStation", "PS3" and "DualShock" are trademarks of Sony Interactive Entertainment, "Steam" is a trademark of Valve Corporation, "Xbox" a trademark of Microsoft. The names are only used to describe compatibility.
- The project contains **no code or tools from Sony** (no official SDK), **no keys** and **no custom firmware**. The PS3 app is built exclusively with the free SDK [PSL1GHT](https://github.com/ps3dev/PSL1GHT).
- Homebrew on the PS3 requires modified firmware. That is not part of this project; setting it up and using it is your responsibility. The software is provided without warranty (see the license).

## License

[MIT](LICENSE). Excluded is the **TEdev / TE logo**: it is the author's mark and not covered by the MIT license. Third-party components and their licenses: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)

<p align="center"><img src="docs/img/tedev.png" height="40" alt="TEdev"><br><sub>A TEdev project</sub></p>
