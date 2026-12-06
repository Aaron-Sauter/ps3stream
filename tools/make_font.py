"""Erzeugt ps3/source/font_aa.h: geglaettete Proportionalschrift (8-Bit-Alpha) fuer die PS3-App.

Mehrere Groessen/Schnitte aus DejaVu Sans (freie DejaVu-Lizenz), mit Umlauten und
PlayStation-Tastensymbolen. Schriftpfade ueber PS3STREAM_FONT_DIR aenderbar.

    python tools/make_font.py
"""
import os

from PIL import Image, ImageDraw, ImageFont

FONT_DIR = os.environ.get("PS3STREAM_FONT_DIR", r"C:\Windows\Fonts")
# (Name in C, Datei, Pixelgroesse)
FONTS = [
    ("F_SMALL", "DejaVuSans.ttf", 18),
    ("F_TEXT", "DejaVuSans.ttf", 24),
    ("F_TEXTB", "DejaVuSans-Bold.ttf", 24),
    ("F_BODY", "DejaVuSans.ttf", 30),
    ("F_BODYB", "DejaVuSans-Bold.ttf", 30),
    ("F_TITLE", "DejaVuSans-Bold.ttf", 40),
]
CHARS = [chr(c) for c in range(32, 127)] + list("äöüÄÖÜß°·…–—„“”é×") + list("✕○□△◀▶▲▼•✓→")


def build(path, size):
    f = ImageFont.truetype(path, size)
    asc, desc = f.getmetrics()
    glyphs, data = [], bytearray()
    for ch in CHARS:
        x0, y0, x1, y1 = f.getbbox(ch, anchor="ls")
        adv = int(round(f.getlength(ch)))
        w, h = max(0, x1 - x0), max(0, y1 - y0)
        off = len(data)
        if w and h:
            im = Image.new("L", (w, h), 0)
            ImageDraw.Draw(im).text((-x0, -y0), ch, font=f, fill=255, anchor="ls")
            data += im.tobytes()
        glyphs.append((ord(ch), w, h, x0, y0, adv, off))
    return asc, desc, glyphs, data


def main():
    out = ["/* automatisch erzeugt von tools/make_font.py aus DejaVu Sans (DejaVu-Lizenz) */",
           "#pragma once", "#include <stdint.h>", "",
           "typedef struct { uint16_t cp; uint8_t w, h; int8_t xo, yo; uint8_t adv; uint32_t off; } aa_glyph;",
           "typedef struct { uint8_t size, ascent, descent; uint16_t count; const aa_glyph *g; const uint8_t *a; } aa_font;",
           ""]
    names = []
    for name, file, size in FONTS:
        asc, desc, glyphs, data = build(os.path.join(FONT_DIR, file), size)
        low = name.lower()
        out.append(f"static const aa_glyph {low}_g[{len(glyphs)}] = {{")
        for cp, w, h, xo, yo, adv, off in sorted(glyphs):
            out.append(f"  {{{cp},{w},{h},{xo},{yo},{adv},{off}}},")
        out.append("};")
        out.append(f"static const uint8_t {low}_a[{max(1, len(data))}] = {{")
        for i in range(0, len(data), 32):
            out.append("  " + ",".join(str(b) for b in data[i:i + 32]) + ",")
        if not data:
            out.append("  0,")
        out.append("};")
        out.append("")
        names.append((name, low, size, asc, desc, len(glyphs)))
    ids = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "ps3", "source", "font_ids.h")
    with open(ids, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("/* automatisch erzeugt von tools/make_font.py */\n#pragma once\n"
                 "enum { " + ", ".join(n for n, *_ in names) + ", F_COUNT };\n")
    out.insert(3, '#include "font_ids.h"')
    out.append("static const aa_font aa_fonts[F_COUNT] = {")
    for name, low, size, asc, desc, cnt in names:
        out.append(f"  {{{size},{asc},{desc},{cnt},{low}_g,{low}_a}},  /* {name} */")
    out.append("};")
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "ps3", "source", "font_aa.h")
    with open(p, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(out) + "\n")
    print("ok", os.path.normpath(p), os.path.getsize(p) // 1024, "KB")


if __name__ == "__main__":
    main()
