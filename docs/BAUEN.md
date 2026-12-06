# PS3Stream selbst bauen

Der **PC-Server** ist Python und muss nicht kompiliert werden (siehe [README](../README.md#installation)). Diese Anleitung betrifft die **PS3-App**.

## Was man braucht

- Linux x86_64, z. B. Debian 12, Ubuntu 20.04–24.04, **WSL2** unter Windows oder ein Container
- ca. 2 GB Platz, `curl`, `tar`, `make`, `python3`, `binutils` (`ar`)

```bash
sudo apt install curl tar make python3 binutils
```

## Schnellstart

```bash
git clone https://github.com/Aaron-Sauter/ps3stream.git
cd ps3stream

# einmalig: Toolchain einrichten (lädt ~500 MB)
sudo ./ps3/scripts/setup-toolchain.sh             # nach /usr/local/ps3dev
#   oder ohne root:  PS3DEV=$HOME/ps3dev ./ps3/scripts/setup-toolchain.sh

# bauen
./ps3/scripts/build.sh                            # bzw. PS3DEV=$HOME/ps3dev ./ps3/scripts/build.sh
```

Ergebnis in `ps3/dist/`:

| Datei | Verwendung |
|---|---|
| `PS3Stream.pkg` | auf der PS3 mit dem Package Manager installieren |
| `EBOOT.BIN` | bei einer bereits installierten App direkt ersetzen: `/dev_hdd0/game/PSTM00001/USRDIR/EBOOT.BIN` (z. B. per FTP mit webMAN). Schnell zum Testen |

## Was das Setup-Skript macht

[`ps3/scripts/setup-toolchain.sh`](../ps3/scripts/setup-toolchain.sh) nutzt die vorgebaute Toolchain von [bucanero/ps3toolchain](https://github.com/bucanero/ps3toolchain) (GCC 7.2, PSL1GHT, portlibs) und behebt drei Probleme, die sie auf aktuellen Systemen hat:

1. **Python 2:** `pkg.py`, `sfo.py`, `fself.py` und `Struct.py` der Toolchain sind Python 2. Das Skript ersetzt sie durch die Python-3-Versionen aus [PSL1GHT](https://github.com/ps3dev/PSL1GHT), gepinnt auf Commit `dd4e8c9`.
2. **`pkgcrypt`:** Dieses C-Modul müsste für die jeweilige Python-Version kompiliert werden. [`tools/pkgcrypt.py`](../tools/pkgcrypt.py) ist eine reine Python-Version mit identischem Ergebnis.
3. **OpenSSL 1.1:** `make_self`, `make_self_npdrm` und `package_finalize` sind gegen OpenSSL 1.1 gelinkt, das neue Distributionen nicht mehr haben. Das Skript legt `libssl.so.1.1` und `libcrypto.so.1.1` aus Debian 11 **nur in die Toolchain** (`$PS3DEV/compat`) und setzt kleine Wrapper davor. Das System bleibt unverändert.

Weitere Optionen:

| Variable / Argument | Wirkung |
|---|---|
| `PS3DEV=/pfad` | Zielverzeichnis (Standard `/usr/local/ps3dev`) |
| erstes Argument | bereits heruntergeladenes Toolchain-Archiv statt Download |
| `FORCE=1` | vorhandene Toolchain überschreiben |
| `FORCE_COMPAT_SSL=1` | OpenSSL 1.1 auch dann lokal ablegen, wenn das System es hat |

## Manuell bauen

```bash
export PS3DEV=/usr/local/ps3dev PSL1GHT=/usr/local/ps3dev
export PATH=$PATH:$PS3DEV/bin:$PS3DEV/ppu/bin:$PS3DEV/spu/bin
cd ps3
make          # nur kompilieren (ps3stream.elf / .self)
make pkg      # + Pakete: ps3stream.pkg (Debug) und ps3stream.gnpdrm.pkg (für CFW/HEN)
make clean
```

## Unter Windows mit WSL2

```powershell
wsl --install -d Ubuntu
```

Danach in Ubuntu die Befehle aus dem Schnellstart ausführen. Das Repo liegt dabei am besten im Linux-Dateisystem (z. B. `~/ps3stream`), nicht unter `/mnt/c`.

## Automatischer Build (GitHub Actions)

Jeder Push baut die App mit denselben Skripten ([`.github/workflows/build.yml`](../.github/workflows/build.yml)). Die fertigen Dateien stehen als Artefakt am Workflow-Lauf. Bei einem Tag `v*` landen `PS3Stream.pkg` und `EBOOT.BIN` automatisch in einem GitHub-Release.

## Hilfswerkzeuge

| Werkzeug | Zweck |
|---|---|
| `tools/make_font.py` | erzeugt `ps3/source/font_aa.h` (geglättete Schrift in 6 Größen, mit Umlauten und PS-Tastensymbolen) aus DejaVu Sans |
| `tools/make_ui_assets.py` | erzeugt Hintergrund `bg.jpg`, `ICON0.PNG`, `PIC1.PNG`, das TEgame-Logo (`te_logo.h`) und die Logos für PC-Oberfläche und Doku |
| `tools/render_ps3_ui.py` | baut `tools/ui_preview.c` mit dem echten Zeichen-Code der App (`ui.c`, `screens.c`) für den PC und rendert die Bildschirme als PNG. Braucht einen C-Compiler (`CC=gcc` oder `pip install ziglang`) |
| `tools/fake_ps3.py` | simuliert die PS3 (gleiches Protokoll), um den Server ohne Konsole zu testen: `python tools/fake_ps3.py 127.0.0.1 10`. Den Server dabei mit `--no-bigpicture` starten. |

## App-Kennung

| | |
|---|---|
| Title-ID | `PSTM00001` |
| Content-ID | `UP0001-PSTM00001_00-0000000000000000` |
| Installationsort | `/dev_hdd0/game/PSTM00001/` |
| Einstellungen | `/dev_hdd0/game/PSTM00001/USRDIR/config.txt` |
