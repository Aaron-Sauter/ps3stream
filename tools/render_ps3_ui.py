"""Rendert die Bildschirme der PS3-App (Statusbild, Einstellungsmenue) als PNG - fuer die Doku.

Nutzt dieselbe Bitmapschrift (ps3/source/font.h) und dieselben Layoutformeln wie
draw_status()/draw_menu() in ps3/source/main.c, damit die Bilder der App entsprechen.

    python tools/render_ps3_ui.py docs/img
"""
import os
import re
import sys

from PIL import Image

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
src = open(os.path.join(ROOT, "ps3", "source", "font.h"), encoding="utf-8").read()
FONT_W = int(re.search(r"#define FONT_W (\d+)", src).group(1))
FONT_H = int(re.search(r"#define FONT_H (\d+)", src).group(1))
GLYPHS = [[int(x, 16) for x in g.split(",")] for g in re.findall(r"\{(0x[0-9a-f,x]+)\}", src)]


def rgb(c):
    return ((c >> 16) & 255, (c >> 8) & 255, c & 255)


class Screen:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.img = Image.new("RGB", (w, h))
        self.px = self.img.load()

    def fill_rect(self, x, y, w, h, color):
        c = rgb(color)
        for j in range(max(0, y), min(self.h, y + h)):
            for i in range(max(0, x), min(self.w, x + w)):
                self.px[i, j] = c

    def text(self, x, y, scale, color, s):
        c = rgb(color)
        for ch in s:
            o = ord(ch)
            g = GLYPHS[(o if 32 <= o <= 126 else ord("?")) - 32]
            for row, bits in enumerate(g):
                for col in range(FONT_W):
                    if bits & (0x8000 >> col):
                        for dy in range(scale):
                            for dx in range(scale):
                                px, py = x + col * scale + dx, y + row * scale + dy
                                if 0 <= px < self.w and 0 <= py < self.h:
                                    self.px[px, py] = c
            x += (FONT_W - 3) * scale

    def width(self, s, scale):
        return len(s) * (FONT_W - 3) * scale

    def center(self, y, scale, color, s):
        self.text((self.w - self.width(s, scale)) // 2, y, scale, color, s)


def status(scr, line1, line2):
    w, h = scr.w, scr.h
    k = h / 720.0
    s1, s2 = (3, 2) if k >= 1.4 else (2, 1)
    for y in range(h):
        v = 16 + y * 24 // h
        c = (v, v, v + 10)
        for x in range(w):
            scr.px[x, y] = c
    y = h // 4
    scr.center(y, s1 + 1, 0x66b3ff, "PS3Stream")
    y += int(FONT_H * (s1 + 1) + 30 * k)
    scr.center(y, s1, 0xffffff, line1)
    y += int(FONT_H * s1 + 12 * k)
    scr.center(y, s2, 0xb0b0b0, line2)
    by = int(h - (FONT_H * s2 + 8) * 4 - 30 * k)
    for t in ["SELECT + Dreieck  =  Steam-Taste (Guide)", "SELECT + R3       =  Einstellungen",
              "SELECT + START + L1 + R1  =  Beenden"]:
        scr.center(by, s2, 0x8090a0, t)
        by += FONT_H * s2 + 8


def menu(scr, sel, values):
    labels = ["Aufloesung", "Bildrate", "Qualitaet", "Ton", "Statistik", "PS3Stream beenden"]
    sc = 2 if scr.h >= 1000 else 1
    cw, lh = (FONT_W - 3) * sc, (FONT_H + 10) * sc
    bw, bh = 36 * cw, lh * (len(labels) + 3)
    x0, y0 = (scr.w - bw) // 2, (scr.h - bh) // 2
    scr.fill_rect(x0 - 3 * sc, y0 - 3 * sc, bw + 6 * sc, bh + 6 * sc, 0x66b3ff)
    scr.fill_rect(x0, y0, bw, bh, 0x101828)
    scr.text(x0 + cw, y0 + 6 * sc, sc, 0x66b3ff, "Einstellungen")
    y = y0 + lh + 8 * sc
    for i, lab in enumerate(labels):
        if i == sel:
            scr.fill_rect(x0 + cw // 2, y - 3 * sc, bw - cw, lh - 4 * sc, 0x2a4a7a)
        scr.text(x0 + cw, y, sc, 0xff8080 if i == len(labels) - 1 else 0xffffff, lab)
        v = values[i] if i < len(values) else ""
        scr.text(x0 + bw - cw - scr.width(v, sc), y, sc, 0xffe080, v)
        y += lh
    scr.text(x0 + cw, y + 6 * sc, sc, 0x8090a0, "Links/Rechts aendern, O schliessen")


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "docs", "img")
    os.makedirs(out, exist_ok=True)
    a = Screen(1280, 720)
    status(a, "Suche PC im Netzwerk ...", "Laeuft ps3stream_server auf dem PC?")
    a.img.save(os.path.join(out, "ps3-status.png"))
    b = Screen(1280, 720)
    status(b, "Verbinde mit GAMING-PC ...", "Steam Big Picture startet automatisch auf dem PC")
    menu(b, 0, ["< 1080p >", "< 60 fps >", "< Mittel >", "< An >", "< Aus >"])
    b.img.save(os.path.join(out, "ps3-menu.png"))
    print("ok", out)


if __name__ == "__main__":
    main()
