"""Rendert die Bildschirme der PS3-App als PNG fuer die Doku - mit dem echten Zeichen-Code der App.

Baut tools/ui_preview.c zusammen mit ps3/source/ui.c und screens.c fuer den PC und rechnet
das Ergebnis in PNGs um. Benoetigt einen C-Compiler: Umgebungsvariable CC (z. B. "gcc"),
sonst wird "python -m ziglang cc" versucht (pip install ziglang).

    python tools/render_ps3_ui.py [ausgabeordner]      (Standard: docs/img)
"""
import os
import shlex
import subprocess
import sys
import tempfile

from PIL import Image

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
SRC = os.path.join(ROOT, "ps3", "source")
W, H = 1920, 1080


def compiler():
    cc = os.environ.get("CC")
    if cc:
        return shlex.split(cc)
    return [sys.executable, "-m", "ziglang", "cc"]


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "docs", "img")
    os.makedirs(out, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        exe = os.path.join(tmp, "ui_preview.exe" if os.name == "nt" else "ui_preview")
        cmd = compiler() + ["-O2", "-I", os.path.join(ROOT, "tools", "host"), "-I", SRC,
                            os.path.join(ROOT, "tools", "ui_preview.c"),
                            os.path.join(SRC, "ui.c"), os.path.join(SRC, "screens.c"), "-lm", "-o", exe]
        subprocess.run(cmd, check=True)
        bg = Image.open(os.path.join(ROOT, "ps3", "pkgfiles", "USRDIR", "bg.jpg")).convert("RGB").resize((W, H))
        raw = os.path.join(tmp, "bg.raw")
        # u32 0x00RRGGBB im Speicher des PCs (Little Endian) = Bytes B, G, R, X
        with open(raw, "wb") as f:
            f.write(bg.convert("RGBX").tobytes("raw", "BGRX"))
        subprocess.run([exe, raw, tmp], check=True)
        for name, w, h in (("status", W, H), ("menu", W, H), ("overlay", W, H), ("menu720", 1280, 720)):
            data = open(os.path.join(tmp, f"{name}_{w}x{h}.raw"), "rb").read()
            img = Image.frombytes("RGB", (w, h), data, "raw", "BGRX")
            if w != 1280:
                img = img.resize((1280, 720), Image.LANCZOS)
            img.save(os.path.join(out, f"ps3-{name}.png"), optimize=True)
    print("ok", out)


if __name__ == "__main__":
    main()
