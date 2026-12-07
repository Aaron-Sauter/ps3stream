# Changelog

## v1.2.0

- **English everywhere:** the PS3 app (menu, status screens, `config.txt`), the PC window, the server output, the documentation, the project page and all code comments are now in English.
- Documentation files renamed: `docs/ARCHITECTURE.md`, `docs/BUILDING.md`, `docs/PROTOCOL.md`; console start script renamed to `server/start_server_console.bat`.
- Fixed: the server's `-v` diagnostics showed a wrong main-thread stage.

## v1.1.1

- **Automatic quality:** the server lowers the JPEG quality when the PS3 cannot keep up with the configured frame rate (e.g. a detailed desktop at 1080p: 18 fps before, 60 fps now) and slowly raises it again afterwards. Can be turned off with `--no-auto-quality`. The PC window shows the current quality.
- **Fixed:** the frame rate dropped while the statistics bar or the menu was shown. Drawing the UI is now much faster (blending without division, anti-aliasing only in the corners, opaque menu panel). The statistics show the draw time as "UI x ms".
- **Fixed:** after a restart of the PC server, the PS3 did not reopen the video connection. It now reconnects by itself after about 4 s.

## v1.1.0

**PS3 app: new user interface**
- designed background (gradients, glow effects, button bar) with the TEdev logo, loaded via the JPEG decoder
- anti-aliased proportional font in 6 sizes with accented characters and PS button symbols
- new settings menu: semi-transparent panel, TEdev logo, selection highlight, toggles for audio and statistics, button hints
- animated loading spinner, "Connected to …" toast, new statistics bar
- new XMB icon and XMB background

**PC**
- TEdev logo in the window (header, window icon)

**Project**
- documentation images are rendered with the app's real drawing code (`tools/ui_preview.c`)
- CI: Windows check without `vgamepad` (its installer would otherwise wait for input)

## v1.0.0

First public version.

**PS3 app**
- video up to 1920×1080 at 60 fps, decoding of 4 JPEG strips in parallel on the SPUs (1080p ~11.7 ms)
- output at the XMB resolution, scaling and VSync flip via the RSX, double-buffered decoding
- video over TCP with flow control, audio and controller over UDP
- settings menu (SELECT + R3): 720p/1080p, 30/60 fps, quality, audio, statistics
- automatic discovery of the PC on the network (broadcast, subnet, every address if needed)
- larger network memory via `netInitializeNetworkEx` (instead of 128 KB from `netInitialize`)

**PC**
- window with monitor selection (all monitors/GPUs), options and live status
- DXGI capture, JPEG encoding with libjpeg-turbo, virtual Xbox 360 controller (ViGEmBus)
- audio via WASAPI loopback: correct channel count even with 7.1 headsets, follows changes of the Windows output
- starts Steam Big Picture automatically, `--bench` to benchmark the PS3

**Building**
- `ps3/scripts/setup-toolchain.sh` and `build.sh`: reproducible build on current Linux (Python 3 packaging tools, OpenSSL 1.1 only locally)
- GitHub Actions workflow builds the app and attaches it to releases
