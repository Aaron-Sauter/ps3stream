# Third-party components and licenses

PS3Stream itself is licensed under the [MIT license](LICENSE). This file lists all components from other projects that PS3Stream contains, is derived from, or needs for building and running.

PS3Stream contains **no** code or tools from Sony (no official PS3 SDK), **no** keys and **no** custom firmware. The PS3 app is built exclusively with the free open-source SDK PSL1GHT.

## Contained in or derived from in this repository

| File | Origin | License |
|---|---|---|
| `tools/pkgcrypt.py` | Python port of `tools/ps3py/crypt.c` from [PSL1GHT](https://github.com/ps3dev/PSL1GHT) (contains only the algorithm, no keys) | MIT (PSL1GHT), see below |
| `ps3/Makefile`, `ps3/sfo.xml` | based on the templates from the PSL1GHT samples | MIT (PSL1GHT), see below |
| `ps3/source/main.c` | own code; the use of the PSL1GHT APIs (RSX, jpgdec, audio, pad, net) follows the PSL1GHT samples | MIT |
| `ps3/source/font_aa.h`, `ps3/pkgfiles/USRDIR/bg.jpg`, `ps3/ICON0.PNG`, `ps3/pkgfiles/PIC1.PNG`, `docs/img/*` | text rendered with the [DejaVu Sans](https://dejavu-fonts.github.io/) fonts | [DejaVu license](https://dejavu-fonts.github.io/License.html) (free, based on the Bitstream Vera license); the font files themselves are not included |
| TEdev / TE logo (`ps3/source/te_logo.h`, `server/assets/te-mark.png`, `docs/img/te-mark.png`, `docs/img/tedev.png` and in the app graphics) | the author's mark | **not** covered by the MIT license; use only as part of this project |

## In the finished PS3 app (release files `PS3Stream.pkg` / `EBOOT.BIN`)

The app is statically linked against libraries of the toolchain:

| Component | License |
|---|---|
| [PSL1GHT](https://github.com/ps3dev/PSL1GHT) (librt, liblv2, libsysutil, libgcm_sys, librsx, libio, libaudio, libnet, libnetctl, libjpgdec, libsysmodule) | MIT, see below |
| [newlib](https://sourceware.org/newlib/) (C standard library of the toolchain) | collection of free BSD-style licenses, see [COPYING.NEWLIB](https://sourceware.org/git/?p=newlib-cygwin.git;a=blob;f=COPYING.NEWLIB) |
| libgcc (GCC runtime) | GPLv3 with the **GCC Runtime Library Exception** (allows distributing linked programs under any license) |

## Needed for building (not included, downloaded by `ps3/scripts/setup-toolchain.sh`)

| Component | Purpose | License |
|---|---|---|
| [bucanero/ps3toolchain](https://github.com/bucanero/ps3toolchain), a build of [ps3dev/ps3toolchain](https://github.com/ps3dev/ps3toolchain) | GCC/binutils for PPU and SPU, PSL1GHT, portlibs (prebuilt) | GPL (compiler/binutils), MIT (PSL1GHT), others see the projects |
| [PSL1GHT](https://github.com/ps3dev/PSL1GHT) `tools/ps3py` | Python 3 packaging tools | MIT |
| OpenSSL 1.1 (`libssl1.1` from Debian 11) | needed by `make_self`, stored only locally inside the toolchain | OpenSSL license / SSLeay license |

## Used by the PC server (not included, installed via `server/requirements.txt`)

| Component | Purpose | License |
|---|---|---|
| [dxcam](https://github.com/ra1nty/DXcam) | screen capture (DXGI) | MIT |
| [simplejpeg](https://gitlab.com/jfolz/simplejpeg) (with libjpeg-turbo) | JPEG encoding | MIT; libjpeg-turbo: BSD-3-Clause / IJG |
| [OpenCV](https://opencv.org/) (`opencv-python-headless`) | scaling | Apache-2.0 |
| [NumPy](https://numpy.org/) | image data | BSD-3-Clause |
| [vgamepad](https://github.com/yannbouteiller/vgamepad) | virtual Xbox 360 controller | MIT |
| [ViGEmBus](https://github.com/nefarius/ViGEmBus) (installed separately) | driver for virtual controllers | BSD-3-Clause |
| [PyAudioWPatch](https://github.com/s0d3s/PyAudioWPatch) | audio via WASAPI loopback | Apache-2.0 |
| Python standard library incl. Tkinter | window | PSF license |

## PSL1GHT license text

```
Copyright (c) 2011 PSL1GHT Development Team

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in
all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN
THE SOFTWARE.
```

## Trademarks

"PlayStation", "PS3", "DualShock" and "Cell" are trademarks of Sony Interactive Entertainment Inc. or their respective owners. "Steam" and "Steam Link" are trademarks of Valve Corporation, "Xbox" is a trademark of Microsoft Corporation. The names are used only descriptively to state compatibility. PS3Stream is not affiliated with these companies and is neither endorsed nor reviewed by them.
