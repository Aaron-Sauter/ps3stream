"""Erzeugt ps3/ICON0.PNG (320x176) und ps3/PIC1.PNG (1920x1080 Hintergrund)."""
from PIL import Image, ImageDraw, ImageFont
import os
root = os.path.join(os.path.dirname(__file__), "..", "ps3")

def grad(w, h, a, b):
    im = Image.new("RGB", (w, h))
    d = ImageDraw.Draw(im)
    for y in range(h):
        t = y / (h - 1)
        d.line([(0, y), (w, y)], fill=tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3)))
    return im

def tv(d, cx, cy, s, col):
    # Bildschirm mit Play-Dreieck = Streaming
    d.rounded_rectangle([cx - 60 * s, cy - 38 * s, cx + 60 * s, cy + 34 * s], radius=8 * s, outline=col, width=int(6 * s))
    d.polygon([(cx - 14 * s, cy - 18 * s), (cx - 14 * s, cy + 14 * s), (cx + 18 * s, cy - 2 * s)], fill=col)
    d.line([(cx - 30 * s, cy + 48 * s), (cx + 30 * s, cy + 48 * s)], fill=col, width=int(6 * s))

ic = grad(320, 176, (20, 40, 80), (8, 12, 28))
d = ImageDraw.Draw(ic)
tv(d, 80, 82, 0.9, (102, 179, 255))
f = ImageFont.truetype(os.environ.get("PS3STREAM_FONT_BOLD", r"C:\Windows\Fonts\DejaVuSans-Bold.ttf"), 38)
d.text((150, 52), "PS3", font=f, fill=(255, 255, 255))
d.text((150, 92), "Stream", font=f, fill=(102, 179, 255))
ic.save(os.path.join(root, "ICON0.PNG"))

bg = grad(1920, 1080, (16, 28, 56), (4, 6, 14))
d = ImageDraw.Draw(bg)
tv(d, 1500, 520, 3.2, (30, 60, 110))
bg.save(os.path.join(root, "PIC1.PNG"))
print("ok")
