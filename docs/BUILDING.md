# Building PS3Stream yourself

The **PC server** is Python and does not need to be compiled (see the [README](../README.md#installation)). This guide covers the **PS3 app**.

## What you need

- Linux x86_64, e.g. Debian 12, Ubuntu 20.04–24.04, **WSL2** on Windows, or a container
- about 2 GB of space, `curl`, `tar`, `make`, `python3`, `binutils` (`ar`)

```bash
sudo apt install curl tar make python3 binutils
```

## Quick start

```bash
git clone https://github.com/Aaron-Sauter/ps3stream.git
cd ps3stream

# once: set up the toolchain (downloads ~500 MB)
sudo ./ps3/scripts/setup-toolchain.sh             # into /usr/local/ps3dev
#   or without root:  PS3DEV=$HOME/ps3dev ./ps3/scripts/setup-toolchain.sh

# build
./ps3/scripts/build.sh                            # or PS3DEV=$HOME/ps3dev ./ps3/scripts/build.sh
```

Result in `ps3/dist/`:

| File | Use |
|---|---|
| `PS3Stream.pkg` | install on the PS3 with the Package Manager |
| `EBOOT.BIN` | replace directly in an already installed app: `/dev_hdd0/game/PSTM00001/USRDIR/EBOOT.BIN` (e.g. over FTP with webMAN). Quick for testing |

## What the setup script does

[`ps3/scripts/setup-toolchain.sh`](../ps3/scripts/setup-toolchain.sh) uses the prebuilt toolchain from [bucanero/ps3toolchain](https://github.com/bucanero/ps3toolchain) (GCC 7.2, PSL1GHT, portlibs) and fixes three problems it has on current systems:

1. **Python 2:** the toolchain's `pkg.py`, `sfo.py`, `fself.py` and `Struct.py` are Python 2. The script replaces them with the Python 3 versions from [PSL1GHT](https://github.com/ps3dev/PSL1GHT), pinned to commit `dd4e8c9`.
2. **`pkgcrypt`:** this C module would have to be compiled for each Python version. [`tools/pkgcrypt.py`](../tools/pkgcrypt.py) is a pure Python version with identical output.
3. **OpenSSL 1.1:** `make_self`, `make_self_npdrm` and `package_finalize` are linked against OpenSSL 1.1, which new distributions no longer ship. The script puts `libssl.so.1.1` and `libcrypto.so.1.1` from Debian 11 **only into the toolchain** (`$PS3DEV/compat`) and adds small wrappers. The system stays untouched.

More options:

| Variable / argument | Effect |
|---|---|
| `PS3DEV=/path` | target directory (default `/usr/local/ps3dev`) |
| first argument | an already downloaded toolchain archive instead of downloading |
| `FORCE=1` | overwrite an existing toolchain |
| `FORCE_COMPAT_SSL=1` | put OpenSSL 1.1 next to the toolchain even if the system has it |

## Building manually

```bash
export PS3DEV=/usr/local/ps3dev PSL1GHT=/usr/local/ps3dev
export PATH=$PATH:$PS3DEV/bin:$PS3DEV/ppu/bin:$PS3DEV/spu/bin
cd ps3
make          # compile only (ps3stream.elf / .self)
make pkg      # + packages: ps3stream.pkg (debug) and ps3stream.gnpdrm.pkg (for CFW/HEN)
make clean
```

## On Windows with WSL2

```powershell
wsl --install -d Ubuntu
```

Then run the quick start commands in Ubuntu. Keep the repository in the Linux file system (e.g. `~/ps3stream`), not under `/mnt/c`.

## Automatic build (GitHub Actions)

Every push builds the app with the same scripts ([`.github/workflows/build.yml`](../.github/workflows/build.yml)). The resulting files are attached to the workflow run as an artifact. For a `v*` tag, `PS3Stream.pkg` and `EBOOT.BIN` automatically end up in a GitHub release; the release notes are taken from the matching section of `CHANGELOG.md`.

## Helper tools

| Tool | Purpose |
|---|---|
| `tools/make_font.py` | generates `ps3/source/font_aa.h` (anti-aliased font in 6 sizes, with accented characters and PS button symbols) from DejaVu Sans |
| `tools/make_ui_assets.py` | generates the background `bg.jpg`, `ICON0.PNG`, `PIC1.PNG`, the TEdev logo (`te_logo.h`) and the logos for the PC window and the docs |
| `tools/render_ps3_ui.py` | builds `tools/ui_preview.c` with the app's real drawing code (`ui.c`, `screens.c`) for the PC and renders the screens as PNGs. Needs a C compiler (`CC=gcc` or `pip install ziglang`) |
| `tools/fake_ps3.py` | simulates the PS3 (same protocol) to test the server without a console: `python tools/fake_ps3.py 127.0.0.1 10`. Start the server with `--no-bigpicture` for this. |

## App identity

| | |
|---|---|
| Title ID | `PSTM00001` |
| Content ID | `UP0001-PSTM00001_00-0000000000000000` |
| Install location | `/dev_hdd0/game/PSTM00001/` |
| Settings | `/dev_hdd0/game/PSTM00001/USRDIR/config.txt` |
