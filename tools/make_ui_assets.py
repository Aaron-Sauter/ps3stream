"""Erzeugt alle Grafiken der PS3-App und des Projekts.

    python tools/make_ui_assets.py

Ausgabe:
  ps3/pkgfiles/USRDIR/bg.jpg   Hintergrund der App (1920x1080), wird zur Laufzeit geladen
  ps3/source/te_logo.h         TEdev-Logo als RGBA fuer das Menue (48/72 px)
  ps3/ICON0.PNG                XMB-Icon (320x176)
  ps3/pkgfiles/PIC1.PNG        XMB-Hintergrund (1920x1080)
  server/assets/te-mark.png    Logo fuer die PC-Oberflaeche
  docs/img/te-mark.png, docs/img/tedev.png, docs/img/icon.png

Schriften: DejaVu (freie Lizenz). Das TEdev-Logo wird aus seinen Vektordaten gezeichnet.
"""
import math
import os

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
FONT_DIR = os.environ.get("PS3STREAM_FONT_DIR", r"C:\Windows\Fonts")
BOLD = os.path.join(FONT_DIR, "DejaVuSans-Bold.ttf")
REG = os.path.join(FONT_DIR, "DejaVuSans.ttf")

BG0, BG1 = (10, 12, 24), (20, 24, 52)
VIOLET, BLUE = (124, 108, 255), (95, 180, 255)
TE_ACCENT = (61, 220, 151)   # TEdev-Gruen (#3DDC97)
DIM, LINE = (154, 160, 198), (42, 49, 96)
TE_DARK = (16, 19, 26)
PS_GREEN, PS_RED, PS_BLUE, PS_PINK = (79, 209, 165), (255, 107, 107), (127, 178, 255), (255, 127, 208)


def out(*p):
    path = os.path.join(ROOT, *p)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    return path


# ----------------------------------------------------------------- TE-Logo
def te_mark(size, accent=TE_ACCENT, bg=True):
    """TE-Zeichen aus den SVG-Koordinaten (Raster 64x64), 4x ueberabgetastet."""
    ss = 4
    s = size * ss
    k = s / 64.0
    im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    if bg:
        d.rounded_rectangle([0, 0, s - 1, s - 1], radius=14 * k, fill=TE_DARK + (255,))
    white = (255, 255, 255, 255)

    def r(x0, y0, x1, y1, c):
        d.rectangle([x0 * k, y0 * k, x1 * k - 1, y1 * k - 1], fill=c)

    r(9, 12, 51, 19, white)        # T-Balken
    r(17, 15.5, 24, 52, white)     # T-Stamm
    r(30, 24, 51, 31, white)       # E oben
    r(30, 24, 37, 52, white)       # E links
    r(30, 45, 51, 52, white)       # E unten
    r(30, 34.5, 47, 41.5, accent + (255,))  # Mittelstrich in Abteilungsfarbe
    return im.resize((size, size), Image.LANCZOS)


def te_wordmark(height, div="dev", accent=TE_ACCENT, text_color=(255, 255, 255)):
    """TE-Zeichen + Schriftzug 'TEdev'."""
    mark = te_mark(height, accent)
    fb = ImageFont.truetype(BOLD, int(height * 0.62))
    fr = ImageFont.truetype(REG, int(height * 0.62))
    w1, w2 = fb.getlength("TE"), fr.getlength(div)
    W = int(height * 1.25 + w1 + w2 + 4)
    im = Image.new("RGBA", (W, height), (0, 0, 0, 0))
    im.alpha_composite(mark, (0, 0))
    d = ImageDraw.Draw(im)
    x, y = int(height * 1.25), height // 2
    d.text((x, y), "TE", font=fb, fill=text_color + (255,), anchor="lm")
    d.text((x + w1, y), div, font=fr, fill=accent + (255,), anchor="lm")
    return im


# ----------------------------------------------------------------- Bausteine
def gradient(w, h, top, bottom):
    g = Image.new("RGB", (1, h))
    for y in range(h):
        t = y / (h - 1)
        g.putpixel((0, y), tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3)))
    return g.resize((w, h)).convert("RGBA")


def glow(img, cx, cy, radius, color, strength):
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(layer).ellipse([cx - radius, cy - radius, cx + radius, cy + radius],
                                  fill=color + (int(255 * strength),))
    img.alpha_composite(layer.filter(ImageFilter.GaussianBlur(radius * 0.55)))


def dots(img, step, alpha):
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for y in range(step // 2, img.size[1], step):
        for x in range(step // 2, img.size[0], step):
            d.ellipse([x - 1, y - 1, x + 1, y + 1], fill=(255, 255, 255, alpha))
    img.alpha_composite(layer)


def grad_text(img, xy, text, font, c0, c1, anchor="mm", glow_px=0):
    """Text mit waagerechtem Farbverlauf (und optionalem Leuchten)."""
    mask = Image.new("L", img.size, 0)
    ImageDraw.Draw(mask).text(xy, text, font=font, fill=255, anchor=anchor)
    box = mask.getbbox()
    grad = Image.new("RGBA", img.size, (0, 0, 0, 0))
    gd = ImageDraw.Draw(grad)
    for x in range(box[0], box[2]):
        t = (x - box[0]) / max(1, box[2] - box[0] - 1)
        gd.line([(x, box[1]), (x, box[3])], fill=tuple(int(c0[i] + (c1[i] - c0[i]) * t) for i in range(3)) + (255,))
    if glow_px:
        g = Image.new("RGBA", img.size, (0, 0, 0, 0))
        g.putalpha(mask.filter(ImageFilter.GaussianBlur(glow_px)).point(lambda v: int(v * 0.55)))
        tint = Image.new("RGBA", img.size, VIOLET + (0,))
        tint.putalpha(g.getchannel("A"))
        img.alpha_composite(tint)
    grad.putalpha(ImageChops.multiply(grad.getchannel("A"), mask))
    img.alpha_composite(grad)


def keycap(d, x, cy, label, font, color=(233, 235, 248), sym_color=None, h=46):
    w = int(font.getlength(label)) + 28
    d.rounded_rectangle([x, cy - h // 2, x + w, cy + h // 2], radius=10, fill=(28, 34, 68, 255),
                        outline=(58, 66, 120, 255), width=2)
    d.text((x + w // 2, cy), label, font=font, fill=(sym_color or color) + (255,), anchor="mm")
    return x + w


def hint_bar(img, y):
    d = ImageDraw.Draw(img)
    fk = ImageFont.truetype(BOLD, 22)
    fs = ImageFont.truetype(BOLD, 26)
    ft = ImageFont.truetype(REG, 24)
    plus = ImageFont.truetype(REG, 22)
    hints = [
        ([("SELECT", None), ("△", PS_GREEN)], "Steam-Taste"),
        ([("SELECT", None), ("R3", None)], "Einstellungen"),
        ([("SELECT", None), ("START", None), ("L1", None), ("R1", None)], "Beenden (halten)"),
    ]
    # Breite messen
    def measure(keys, text):
        w = 0
        for i, (k, _) in enumerate(keys):
            f = fs if k in "△✕○□" else fk
            w += int(f.getlength(k)) + 28 + (34 if i < len(keys) - 1 else 0)
        return w + 16 + int(ft.getlength(text))
    widths = [measure(k, t) for k, t in hints]
    gap = 70
    total = sum(widths) + gap * (len(hints) - 1) + 80
    x0 = (img.size[0] - total) // 2
    panel = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(panel).rounded_rectangle([x0, y - 44, x0 + total, y + 44], radius=22,
                                            fill=(18, 22, 46, 215), outline=LINE + (255,), width=2)
    img.alpha_composite(panel)
    x = x0 + 40
    for (keys, text), w in zip(hints, widths):
        for i, (k, col) in enumerate(keys):
            x = keycap(d, x, y, k, fs if k in "△✕○□" else fk, sym_color=col)
            if i < len(keys) - 1:
                d.text((x + 17, y), "+", font=plus, fill=DIM + (255,), anchor="mm")
                x += 34
        d.text((x + 16, y), text, font=ft, fill=(210, 214, 240, 255), anchor="lm")
        x += 16 + int(ft.getlength(text)) + gap


def tv_play(d, cx, cy, s, color, width):
    d.rounded_rectangle([cx - 60 * s, cy - 38 * s, cx + 60 * s, cy + 34 * s], radius=9 * s, outline=color, width=width)
    d.polygon([(cx - 14 * s, cy - 18 * s), (cx - 14 * s, cy + 14 * s), (cx + 18 * s, cy - 2 * s)], fill=color)
    d.line([(cx - 30 * s, cy + 50 * s), (cx + 30 * s, cy + 50 * s)], fill=color, width=width)


def base_bg(w=1920, h=1080):
    img = gradient(w, h, BG0, BG1)
    glow(img, int(w * 0.80), int(h * 0.12), int(h * 0.62), VIOLET, 0.42)
    glow(img, int(w * 0.12), int(h * 0.95), int(h * 0.55), BLUE, 0.26)
    glow(img, int(w * 0.50), int(h * 0.36), int(h * 0.30), VIOLET, 0.16)
    dots(img, 48, 14)
    return img


# ----------------------------------------------------------------- Bilder
def make_bg(version):
    img = base_bg()
    w, h = img.size
    grad_text(img, (w // 2, 330), "PS3Stream", ImageFont.truetype(BOLD, 150), BLUE, VIOLET, glow_px=26)
    d = ImageDraw.Draw(img)
    d.text((w // 2, 452), "PC-Spiele auf der PlayStation 3", font=ImageFont.truetype(REG, 36),
           fill=DIM + (255,), anchor="mm")
    line = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ld = ImageDraw.Draw(line)
    for x in range(-300, 301):
        a = int(200 * (1 - abs(x) / 300) ** 1.5)
        ld.point((w // 2 + x, 510), fill=VIOLET + (a,))
        ld.point((w // 2 + x, 511), fill=BLUE + (a // 2,))
    img.alpha_composite(line)
    hint_bar(img, 960)
    img.alpha_composite(te_wordmark(52), (60, 48))
    d.text((w - 60, 74), version, font=ImageFont.truetype(REG, 24), fill=(110, 116, 160, 255), anchor="rm")
    img.convert("RGB").save(out("ps3", "pkgfiles", "USRDIR", "bg.jpg"), quality=92, optimize=True)
    return img


def make_pic1():
    img = base_bg()
    w, h = img.size
    d = ImageDraw.Draw(img)
    tv_play(d, 1460, 520, 3.4, (60, 70, 140, 255), 14)
    grad_text(img, (150, 470), "PS3Stream", ImageFont.truetype(BOLD, 120), BLUE, VIOLET, anchor="lm", glow_px=20)
    d.text((156, 575), "PC-Spiele auf der PlayStation 3", font=ImageFont.truetype(REG, 40), fill=DIM + (255,), anchor="lm")
    img.alpha_composite(te_wordmark(60), (150, 900))
    img.convert("RGB").save(out("ps3", "pkgfiles", "PIC1.PNG"), optimize=True)


def make_icon0():
    img = gradient(320, 176, (22, 32, 70), (8, 10, 22))
    glow(img, 250, 20, 120, VIOLET, 0.35)
    d = ImageDraw.Draw(img)
    tv_play(d, 78, 82, 0.9, BLUE + (255,), 6)
    f = ImageFont.truetype(BOLD, 38)
    d.text((150, 62), "PS3", font=f, fill=(255, 255, 255, 255), anchor="lm")
    grad_text(img, (150, 104), "Stream", f, BLUE, VIOLET, anchor="lm")
    img.alpha_composite(te_mark(34), (320 - 34 - 8, 176 - 34 - 8))
    rgb = img.convert("RGB")
    rgb.save(out("ps3", "ICON0.PNG"), optimize=True)
    rgb.save(out("docs", "img", "icon.png"), optimize=True)


def make_logo_header():
    lines = ["/* automatisch erzeugt von tools/make_ui_assets.py: TEdev-Logo (RGBA, nicht vormultipliziert) */",
             "#pragma once", "#include <stdint.h>"]
    for size in (48, 72):
        im = te_mark(size)
        data = im.tobytes()
        lines.append(f"#define TE_LOGO_{size} {size}")
        lines.append(f"static const uint8_t te_logo_{size}[{len(data)}] = {{")
        for i in range(0, len(data), 48):
            lines.append("  " + ",".join(str(b) for b in data[i:i + 48]) + ",")
        lines.append("};")
    with open(out("ps3", "source", "te_logo.h"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")


def main():
    version = os.environ.get("PS3STREAM_VERSION", "v1.1.1")
    make_bg(version)
    make_pic1()
    make_icon0()
    make_logo_header()
    te_mark(64).save(out("server", "assets", "te-mark.png"))
    te_mark(128).save(out("docs", "img", "te-mark.png"))
    wm = te_wordmark(64)
    badge = Image.new("RGBA", (wm.size[0] + 36, wm.size[1] + 24), (0, 0, 0, 0))
    ImageDraw.Draw(badge).rounded_rectangle([0, 0, badge.size[0] - 1, badge.size[1] - 1], radius=18, fill=TE_DARK + (255,))
    badge.alpha_composite(wm, (12, 12))
    badge.save(out("docs", "img", "tedev.png"))   # mit dunklem Grund: lesbar in hellem und dunklem GitHub-Design
    print("ok")


if __name__ == "__main__":
    main()
