# Fremdkomponenten und Lizenzen

PS3Stream selbst steht unter der [MIT-Lizenz](LICENSE). Diese Datei listet alle Komponenten anderer Projekte, die PS3Stream enthält, von denen es abgeleitet ist oder die es zum Bauen und Ausführen braucht.

PS3Stream enthält **keinen** Code und keine Werkzeuge von Sony (kein offizielles PS3-SDK), **keine** Schlüssel und **keine** Custom Firmware. Die PS3-App wird ausschließlich mit dem freien Open-Source-SDK PSL1GHT gebaut.

## Im Repository enthalten oder davon abgeleitet

| Datei | Herkunft | Lizenz |
|---|---|---|
| `tools/pkgcrypt.py` | Python-Portierung von `tools/ps3py/crypt.c` aus [PSL1GHT](https://github.com/ps3dev/PSL1GHT) (enthält nur den Algorithmus, keine Schlüssel) | MIT (PSL1GHT), siehe unten |
| `ps3/Makefile`, `ps3/sfo.xml` | auf Basis der Vorlagen aus den PSL1GHT-Beispielen | MIT (PSL1GHT), siehe unten |
| `ps3/source/main.c` | eigener Code. Die Nutzung der PSL1GHT-APIs (RSX, jpgdec, audio, pad, net) orientiert sich an den PSL1GHT-Beispielen | MIT |
| `ps3/source/font_aa.h`, `ps3/pkgfiles/USRDIR/bg.jpg`, `ps3/ICON0.PNG`, `ps3/pkgfiles/PIC1.PNG`, `docs/img/*` | Texte gerendert mit den Schriften [DejaVu Sans](https://dejavu-fonts.github.io/) | [DejaVu-Lizenz](https://dejavu-fonts.github.io/License.html) (frei, auf Bitstream-Vera-Lizenz basierend); die Schriftdateien selbst sind nicht enthalten |
| TEgame-/TE-Logo (`ps3/source/te_logo.h`, `server/assets/te-mark.png`, `docs/img/te-mark.png`, `docs/img/tegame.png` und in den App-Grafiken) | Kennzeichen des Autors | **nicht** von der MIT-Lizenz umfasst; Nutzung nur als Teil dieses Projekts |

## In der fertigen PS3-App (Release-Dateien `PS3Stream.pkg` / `EBOOT.BIN`)

Die App ist statisch gegen Bibliotheken der Toolchain gelinkt:

| Komponente | Lizenz |
|---|---|
| [PSL1GHT](https://github.com/ps3dev/PSL1GHT) (librt, liblv2, libsysutil, libgcm_sys, librsx, libio, libaudio, libnet, libnetctl, libjpgdec, libsysmodule) | MIT, siehe unten |
| [newlib](https://sourceware.org/newlib/) (C-Standardbibliothek der Toolchain) | Sammlung freier BSD-artiger Lizenzen, siehe [COPYING.NEWLIB](https://sourceware.org/git/?p=newlib-cygwin.git;a=blob;f=COPYING.NEWLIB) |
| libgcc (GCC-Laufzeit) | GPLv3 mit **GCC Runtime Library Exception** (erlaubt die Weitergabe gelinkter Programme unter beliebiger Lizenz) |

## Zum Bauen benötigt (nicht enthalten, wird von `ps3/scripts/setup-toolchain.sh` geladen)

| Komponente | Zweck | Lizenz |
|---|---|---|
| [bucanero/ps3toolchain](https://github.com/bucanero/ps3toolchain), Build von [ps3dev/ps3toolchain](https://github.com/ps3dev/ps3toolchain) | GCC/Binutils für PPU und SPU, PSL1GHT, portlibs (vorgebaut) | GPL (Compiler/Binutils), MIT (PSL1GHT), weitere siehe Projekte |
| [PSL1GHT](https://github.com/ps3dev/PSL1GHT) `tools/ps3py` | Python-3-Paketwerkzeuge | MIT |
| OpenSSL 1.1 (`libssl1.1` aus Debian 11) | wird von `make_self` benötigt, nur lokal in der Toolchain abgelegt | OpenSSL-Lizenz / SSLeay-Lizenz |

## Vom PC-Server genutzt (nicht enthalten, Installation über `server/requirements.txt`)

| Komponente | Zweck | Lizenz |
|---|---|---|
| [dxcam](https://github.com/ra1nty/DXcam) | Bildschirmaufnahme (DXGI) | MIT |
| [simplejpeg](https://gitlab.com/jfolz/simplejpeg) (mit libjpeg-turbo) | JPEG-Kodierung | MIT; libjpeg-turbo: BSD-3-Clause / IJG |
| [OpenCV](https://opencv.org/) (`opencv-python-headless`) | Skalierung | Apache-2.0 |
| [NumPy](https://numpy.org/) | Bilddaten | BSD-3-Clause |
| [vgamepad](https://github.com/yannbouteiller/vgamepad) | virtueller Xbox-360-Controller | MIT |
| [ViGEmBus](https://github.com/nefarius/ViGEmBus) (separat zu installieren) | Treiber für virtuelle Controller | BSD-3-Clause |
| [PyAudioWPatch](https://github.com/s0d3s/PyAudioWPatch) | Ton per WASAPI-Loopback | Apache-2.0 |
| Python-Standardbibliothek inkl. Tkinter | Oberfläche | PSF-Lizenz |

## Lizenztext PSL1GHT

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

## Marken

„PlayStation“, „PS3“, „DualShock“ und „Cell“ sind Marken von Sony Interactive Entertainment Inc. bzw. der jeweiligen Inhaber. „Steam“ und „Steam Link“ sind Marken der Valve Corporation, „Xbox“ ist eine Marke der Microsoft Corporation. Die Namen werden nur beschreibend verwendet, um die Kompatibilität zu benennen. PS3Stream steht in keiner Verbindung zu diesen Unternehmen und wird von ihnen weder unterstützt noch geprüft.
