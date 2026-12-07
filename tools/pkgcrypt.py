"""Pure Python version of PSL1GHT's pkgcrypt (tools/ps3py/crypt.c), so no compiler/python3-dev is needed.

Ported from PSL1GHT - Copyright (c) 2011 PSL1GHT Development Team, MIT license
(full license text in THIRD_PARTY_NOTICES.md). Contains only the algorithm, no keys.
"""
import hashlib

_sha1 = None


def register_sha1_callback(cb):
    global _sha1
    _sha1 = cb


def pkgcrypt(key, inbuf, length):
    key = bytearray(key)
    out = bytearray(length)
    off = 0
    while off < length:
        n = min(16, length - off)
        h = hashlib.sha1(bytes(key[:0x40])).digest()
        for i in range(n):
            out[off + i] = h[i] ^ inbuf[off + i]
        off += n
        c = (int.from_bytes(key[0x38:0x40], "big") + 1) & 0xFFFFFFFFFFFFFFFF
        key[0x38:0x40] = c.to_bytes(8, "big")
    return bytes(out)
