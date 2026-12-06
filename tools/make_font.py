"""Erzeugt ps3/source/font.h: 16x24-Bitmapschrift (ASCII 32-126) fuer die Bildschirmtexte der PS3-App.

Quelle ist DejaVu Sans Mono Bold (freie Bitstream-Vera-/DejaVu-Lizenz).
Pfad zur Schriftdatei ueber die Umgebungsvariable PS3STREAM_FONT aenderbar.

    python tools/make_font.py
"""
import os

from PIL import Image, ImageDraw, ImageFont

W, H = 16, 24
FONT = os.environ.get("PS3STREAM_FONT", r"C:\Windows\Fonts\DejaVuSansMono-Bold.ttf")

f = ImageFont.truetype(FONT, 21)
out = ["/* automatisch erzeugt von tools/make_font.py aus DejaVu Sans Mono Bold (DejaVu-Lizenz) */",
       "#pragma once", "#include <stdint.h>",
       f"#define FONT_W {W}", f"#define FONT_H {H}", "static const uint16_t font_data[95][%d] = {" % H]
for c in range(32, 127):
    im = Image.new("L", (W, H), 0)
    ImageDraw.Draw(im).text((W // 2, H // 2 + 1), chr(c), font=f, fill=255, anchor="mm")
    rows = []
    for y in range(H):
        v = 0
        for x in range(W):
            if im.getpixel((x, y)) > 110:
                v |= 0x8000 >> x
        rows.append("0x%04x" % v)
    out.append("  {" + ",".join(rows) + "}, /* %r */" % chr(c))
out.append("};")
p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "ps3", "source", "font.h")
with open(p, "w", newline="\n") as fh:
    fh.write("\n".join(out) + "\n")
print("ok", os.path.normpath(p))
