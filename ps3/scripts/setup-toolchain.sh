#!/usr/bin/env bash
# Richtet die PS3-Toolchain (PSL1GHT) zum Bauen von PS3Stream ein.
#
#   ./ps3/scripts/setup-toolchain.sh                 # nach /usr/local/ps3dev (braucht Schreibrechte)
#   PS3DEV=$HOME/ps3dev ./ps3/scripts/setup-toolchain.sh
#   ./ps3/scripts/setup-toolchain.sh /pfad/ps3dev.tar.gz   # bereits heruntergeladenes Archiv nutzen
#
# Getestet unter Debian 12 und Ubuntu (x86_64). Benoetigt: curl, tar, make, python3, ar (binutils).
#
# Was das Skript macht:
#  1. vorgebaute Toolchain von bucanero/ps3toolchain entpacken (gcc 7.2, PSL1GHT, portlibs)
#  2. die Paket-Werkzeuge (pkg.py, sfo.py, ...) durch die Python-3-Versionen aus PSL1GHT ersetzen
#     und das C-Modul pkgcrypt durch eine reine Python-Version (tools/pkgcrypt.py)
#  3. make_self / make_self_npdrm / package_finalize brauchen OpenSSL 1.1, das aktuelle
#     Distributionen nicht mehr haben -> libssl1.1 aus Debian 11 NUR neben die Toolchain legen
set -euo pipefail

PS3DEV="${PS3DEV:-/usr/local/ps3dev}"
TOOLCHAIN_URL="https://github.com/bucanero/ps3toolchain/releases/download/ubuntu-latest-fad3b5fb/ps3dev-ubuntu-latest-2020-08-31.tar.gz"
PSL1GHT_REV="dd4e8c9be744e3273d665c393fa6d97a87402e2e"
LIBSSL_DEB="libssl1.1_1.1.1w-0+deb11u1_amd64.deb"
LIBSSL_URLS=(
  "https://deb.debian.org/debian/pool/main/o/openssl/${LIBSSL_DEB}"
  "https://security.debian.org/debian-security/pool/updates/main/o/openssl/${LIBSSL_DEB}"
)
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
TARBALL="${1:-}"

say() { printf '\033[1;35m==>\033[0m %s\n' "$*"; }
die() { printf '\033[1;31mFehler:\033[0m %s\n' "$*" >&2; exit 1; }

for cmd in curl tar make python3 ar; do
  command -v "$cmd" >/dev/null || die "'$cmd' fehlt (Debian/Ubuntu: apt install curl tar make python3 binutils)"
done
[ "$(uname -m)" = "x86_64" ] || die "die vorgebaute Toolchain gibt es nur fuer x86_64-Linux"

if [ -e "$PS3DEV/ppu/bin/ppu-gcc" ] && [ "${FORCE:-0}" != 1 ]; then
  die "$PS3DEV enthaelt schon eine Toolchain (FORCE=1 zum Ueberschreiben)"
fi

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

# ---------------------------------------------------------------- 1. Toolchain
if [ -z "$TARBALL" ]; then
  say "Lade Toolchain (~500 MB) ..."
  curl -fL --retry 5 -C - -o "$TMP/ps3dev.tar.gz" "$TOOLCHAIN_URL"
  TARBALL="$TMP/ps3dev.tar.gz"
fi
say "Entpacke nach $PS3DEV ..."
mkdir -p "$TMP/x"
tar xzf "$TARBALL" -C "$TMP/x"
mkdir -p "$PS3DEV"
cp -a "$TMP/x/ps3dev/." "$PS3DEV/"
rm -rf "$TMP/x"

# ---------------------------------------------------------------- 2. Python-3-Paketwerkzeuge
say "Paket-Werkzeuge auf Python 3 umstellen (PSL1GHT ${PSL1GHT_REV:0:8}) ..."
BIN="$PS3DEV/bin"
mkdir -p "$BIN/py2"
for f in pkg.py sfo.py fself.py Struct.py; do
  [ -f "$BIN/$f" ] && mv -f "$BIN/$f" "$BIN/py2/$f"
  curl -fsSL "https://raw.githubusercontent.com/ps3dev/PSL1GHT/${PSL1GHT_REV}/tools/ps3py/$f" -o "$TMP/$f"
  sed '1s|.*python.*|#!/usr/bin/env python3|' "$TMP/$f" > "$BIN/$f"
  chmod +x "$BIN/$f"
done
# altes Python-2-C-Modul weg, reine Python-Version rein
for so in "$BIN"/pkgcrypt*.so; do [ -e "$so" ] && mv -f "$so" "$BIN/py2/"; done
cp "$REPO/tools/pkgcrypt.py" "$BIN/pkgcrypt.py"

# ---------------------------------------------------------------- 3. OpenSSL 1.1 lokal
if ldconfig -p 2>/dev/null | grep -q 'libcrypto.so.1.1' && [ "${FORCE_COMPAT_SSL:-0}" != 1 ]; then
  say "libssl1.1 ist im System vorhanden"
else
  say "libssl1.1 neben die Toolchain legen ..."
  ok=0
  for u in "${LIBSSL_URLS[@]}"; do
    if curl -fsSL -o "$TMP/$LIBSSL_DEB" "$u"; then ok=1; break; fi
  done
  [ "$ok" = 1 ] || die "libssl1.1 konnte nicht geladen werden"
  (cd "$TMP" && ar x "$LIBSSL_DEB" && mkdir -p ssl && tar xf data.tar.* -C ssl)
  mkdir -p "$PS3DEV/compat"
  cp -a "$TMP"/ssl/usr/lib/x86_64-linux-gnu/lib{ssl,crypto}.so.1.1 "$PS3DEV/compat/"
  for b in make_self make_self_npdrm package_finalize; do
    [ -f "$BIN/$b.bin" ] || mv "$BIN/$b" "$BIN/$b.bin"
    cat > "$BIN/$b" <<EOF
#!/bin/sh
# Wrapper: $b braucht OpenSSL 1.1 (liegt in \$PS3DEV/compat)
DIR="\$(cd "\$(dirname "\$0")" && pwd)"
LD_LIBRARY_PATH="\$DIR/../compat\${LD_LIBRARY_PATH:+:\$LD_LIBRARY_PATH}" exec "\$DIR/$b.bin" "\$@"
EOF
    chmod +x "$BIN/$b"
  done
fi

"$PS3DEV/ppu/bin/ppu-gcc" --version | head -1
say "Fertig. Zum Bauen:"
cat <<EOF

  export PS3DEV=$PS3DEV PSL1GHT=$PS3DEV
  export PATH=\$PATH:\$PS3DEV/bin:\$PS3DEV/ppu/bin:\$PS3DEV/spu/bin
  ./ps3/scripts/build.sh

EOF
