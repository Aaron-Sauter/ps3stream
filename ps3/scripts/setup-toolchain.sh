#!/usr/bin/env bash
# Sets up the PS3 toolchain (PSL1GHT) for building PS3Stream.
#
#   ./ps3/scripts/setup-toolchain.sh                 # into /usr/local/ps3dev (needs write access)
#   PS3DEV=$HOME/ps3dev ./ps3/scripts/setup-toolchain.sh
#   ./ps3/scripts/setup-toolchain.sh /path/ps3dev.tar.gz   # use an already downloaded archive
#
# Tested on Debian 12 and Ubuntu (x86_64). Requires: curl, tar, make, python3, ar (binutils).
#
# What the script does:
#  1. unpack the prebuilt toolchain from bucanero/ps3toolchain (gcc 7.2, PSL1GHT, portlibs)
#  2. replace the packaging tools (pkg.py, sfo.py, ...) with the Python 3 versions from PSL1GHT
#     and the pkgcrypt C module with a pure Python version (tools/pkgcrypt.py)
#  3. make_self / make_self_npdrm / package_finalize need OpenSSL 1.1, which current
#     distributions no longer ship -> put libssl1.1 from Debian 11 ONLY next to the toolchain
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
die() { printf '\033[1;31mError:\033[0m %s\n' "$*" >&2; exit 1; }

for cmd in curl tar make python3 ar; do
  command -v "$cmd" >/dev/null || die "'$cmd' is missing (Debian/Ubuntu: apt install curl tar make python3 binutils)"
done
[ "$(uname -m)" = "x86_64" ] || die "the prebuilt toolchain is only available for x86_64 Linux"

if [ -e "$PS3DEV/ppu/bin/ppu-gcc" ] && [ "${FORCE:-0}" != 1 ]; then
  die "$PS3DEV already contains a toolchain (FORCE=1 to overwrite)"
fi

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

# ---------------------------------------------------------------- 1. toolchain
if [ -z "$TARBALL" ]; then
  say "Downloading toolchain (~500 MB) ..."
  curl -fL --retry 5 -C - -o "$TMP/ps3dev.tar.gz" "$TOOLCHAIN_URL"
  TARBALL="$TMP/ps3dev.tar.gz"
fi
say "Unpacking to $PS3DEV ..."
mkdir -p "$TMP/x"
tar xzf "$TARBALL" -C "$TMP/x"
mkdir -p "$PS3DEV"
cp -a "$TMP/x/ps3dev/." "$PS3DEV/"
rm -rf "$TMP/x"

# ---------------------------------------------------------------- 2. Python 3 packaging tools
say "Switching packaging tools to Python 3 (PSL1GHT ${PSL1GHT_REV:0:8}) ..."
BIN="$PS3DEV/bin"
mkdir -p "$BIN/py2"
for f in pkg.py sfo.py fself.py Struct.py; do
  [ -f "$BIN/$f" ] && mv -f "$BIN/$f" "$BIN/py2/$f"
  curl -fsSL "https://raw.githubusercontent.com/ps3dev/PSL1GHT/${PSL1GHT_REV}/tools/ps3py/$f" -o "$TMP/$f"
  sed '1s|.*python.*|#!/usr/bin/env python3|' "$TMP/$f" > "$BIN/$f"
  chmod +x "$BIN/$f"
done
# remove the old Python 2 C module, add the pure Python version
for so in "$BIN"/pkgcrypt*.so; do [ -e "$so" ] && mv -f "$so" "$BIN/py2/"; done
cp "$REPO/tools/pkgcrypt.py" "$BIN/pkgcrypt.py"

# ---------------------------------------------------------------- 3. local OpenSSL 1.1
if ldconfig -p 2>/dev/null | grep -q 'libcrypto.so.1.1' && [ "${FORCE_COMPAT_SSL:-0}" != 1 ]; then
  say "libssl1.1 is available on the system"
else
  say "Putting libssl1.1 next to the toolchain ..."
  ok=0
  for u in "${LIBSSL_URLS[@]}"; do
    if curl -fsSL -o "$TMP/$LIBSSL_DEB" "$u"; then ok=1; break; fi
  done
  [ "$ok" = 1 ] || die "could not download libssl1.1"
  (cd "$TMP" && ar x "$LIBSSL_DEB" && mkdir -p ssl && tar xf data.tar.* -C ssl)
  mkdir -p "$PS3DEV/compat"
  cp -a "$TMP"/ssl/usr/lib/x86_64-linux-gnu/lib{ssl,crypto}.so.1.1 "$PS3DEV/compat/"
  for b in make_self make_self_npdrm package_finalize; do
    [ -f "$BIN/$b.bin" ] || mv "$BIN/$b" "$BIN/$b.bin"
    cat > "$BIN/$b" <<EOF
#!/bin/sh
# wrapper: $b needs OpenSSL 1.1 (located in \$PS3DEV/compat)
DIR="\$(cd "\$(dirname "\$0")" && pwd)"
LD_LIBRARY_PATH="\$DIR/../compat\${LD_LIBRARY_PATH:+:\$LD_LIBRARY_PATH}" exec "\$DIR/$b.bin" "\$@"
EOF
    chmod +x "$BIN/$b"
  done
fi

"$PS3DEV/ppu/bin/ppu-gcc" --version | head -1
say "Done. To build:"
cat <<EOF

  export PS3DEV=$PS3DEV PSL1GHT=$PS3DEV
  export PATH=\$PATH:\$PS3DEV/bin:\$PS3DEV/ppu/bin:\$PS3DEV/spu/bin
  ./ps3/scripts/build.sh

EOF
