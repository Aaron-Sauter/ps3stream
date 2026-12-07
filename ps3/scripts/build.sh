#!/usr/bin/env bash
# Builds the PS3 app: ps3/dist/PS3Stream.pkg (installable) and ps3/dist/EBOOT.BIN (for direct replacement).
#   PS3DEV=/usr/local/ps3dev ./ps3/scripts/build.sh
set -euo pipefail
cd "$(dirname "$0")/.."

export PS3DEV="${PS3DEV:-/usr/local/ps3dev}"
export PSL1GHT="${PSL1GHT:-$PS3DEV}"
export PATH="$PATH:$PS3DEV/bin:$PS3DEV/ppu/bin:$PS3DEV/spu/bin"
[ -x "$PS3DEV/ppu/bin/ppu-gcc" ] || { echo "Toolchain missing in $PS3DEV - run ps3/scripts/setup-toolchain.sh first" >&2; exit 1; }

make pkg
mkdir -p dist
cp ps3stream.gnpdrm.pkg dist/PS3Stream.pkg
cp build/pkg/USRDIR/EBOOT.BIN dist/EBOOT.BIN
ls -l dist
