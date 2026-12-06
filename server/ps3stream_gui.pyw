"""PS3Stream - Oberflaeche fuer den PC-Server.

Startet ps3stream_server.py im Hintergrund, laesst den Monitor auswaehlen und zeigt
Verbindung, Bildrate und Verzoegerung live an. Einstellungen in gui_settings.json.
"""
import json
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import ttk

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.join(HERE, "ps3stream_server.py")
SETTINGS = os.path.join(HERE, "gui_settings.json")
PYTHON = os.path.join(HERE, ".venv", "Scripts", "python.exe")
if not os.path.exists(PYTHON):
    PYTHON = sys.executable.replace("pythonw.exe", "python.exe")
NO_WINDOW = 0x08000000  # CREATE_NO_WINDOW

BG, PANEL, PANEL2, FG, DIM = "#0f1220", "#171b2e", "#1f2440", "#e8eaf6", "#8a90b4"
ACCENT, OK, WARN, BAD = "#7c6cff", "#3ddc84", "#ffcc4d", "#ff5c7a"
TE_GREEN = "#3ddc97"  # TEdev-Akzentfarbe

DEFAULTS = {"device": 0, "monitor": 0, "bigpicture": True, "audio": True, "stretch": False, "autostart": True}


def load_settings():
    try:
        with open(SETTINGS, encoding="utf-8") as f:
            return {**DEFAULTS, **json.load(f)}
    except (OSError, ValueError):
        return dict(DEFAULTS)


def save_settings(s):
    try:
        with open(SETTINGS, "w", encoding="utf-8") as f:
            json.dump(s, f, indent=2)
    except OSError:
        pass


def list_monitors():
    try:
        out = subprocess.run([PYTHON, SERVER, "--list-monitors"], capture_output=True, text=True,
                             timeout=20, creationflags=NO_WINDOW).stdout
        return json.loads(out.strip().splitlines()[-1])
    except Exception:
        return [{"device": 0, "output": 0, "w": 0, "h": 0, "primary": True, "gpu": ""}]


class App:
    def __init__(self, root):
        self.root = root
        self.cfg = load_settings()
        self.proc = None
        self.lines = queue.Queue()
        self.last_status = None

        root.title("PS3Stream")
        root.configure(bg=BG)
        root.minsize(560, 640)
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.build()
        self.refresh_monitors()
        if self.cfg["autostart"]:
            self.start()
        self.root.after(100, self.pump)

    # ------------------------------------------------------------ Aufbau
    def card(self, parent, title):
        f = tk.Frame(parent, bg=PANEL, padx=16, pady=12)
        f.pack(fill="x", padx=16, pady=(0, 12))
        tk.Label(f, text=title, bg=PANEL, fg=DIM, font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(0, 6))
        return f

    def build(self):
        head = tk.Frame(self.root, bg=BG, padx=16, pady=14)
        head.pack(fill="x")
        logo = os.path.join(HERE, "assets", "te-mark.png")
        if os.path.exists(logo):
            self.logo_img = tk.PhotoImage(file=logo)          # 64 px
            self.logo_small = self.logo_img.subsample(2)       # 32 px
            self.root.iconphoto(True, self.logo_img)
            tk.Label(head, image=self.logo_small, bg=BG).pack(side="left", padx=(0, 10))
        tk.Label(head, text="PS3Stream", bg=BG, fg=FG, font=("Segoe UI Semibold", 20)).pack(side="left")
        brand = tk.Frame(head, bg=BG)
        brand.pack(side="left", padx=(12, 0), pady=(8, 0))
        tk.Label(brand, text="TE", bg=BG, fg=FG, font=("Segoe UI", 10, "bold"), padx=0, bd=0).pack(side="left")
        tk.Label(brand, text="dev", bg=BG, fg=TE_GREEN, font=("Segoe UI", 10), padx=0, bd=0).pack(side="left")
        self.btn = tk.Button(head, text="Stoppen", command=self.toggle, bg=ACCENT, fg="white", relief="flat",
                             activebackground="#6a5ae0", activeforeground="white", font=("Segoe UI", 10, "bold"),
                             padx=16, pady=4, cursor="hand2")
        self.btn.pack(side="right")

        # Status
        st = self.card(self.root, "STATUS")
        row = tk.Frame(st, bg=PANEL)
        row.pack(fill="x")
        self.dot = tk.Canvas(row, width=14, height=14, bg=PANEL, highlightthickness=0)
        self.dot_id = self.dot.create_oval(2, 2, 12, 12, fill=DIM, outline="")
        self.dot.pack(side="left", padx=(0, 8))
        self.status = tk.Label(row, text="Gestoppt", bg=PANEL, fg=FG, font=("Segoe UI", 12, "bold"))
        self.status.pack(side="left")
        grid = tk.Frame(st, bg=PANEL)
        grid.pack(fill="x", pady=(10, 0))
        self.metrics = {}
        items = [("res", "Auflösung"), ("fps", "Bildrate (PS3)"), ("rtt", "Verzögerung"),
                 ("mbit", "Datenrate"), ("dec", "PS3 dekodiert"), ("enc", "PC kodiert · Qualität")]
        for i, (k, label) in enumerate(items):
            cell = tk.Frame(grid, bg=PANEL2, padx=10, pady=8)
            cell.grid(row=i // 3, column=i % 3, sticky="nsew", padx=3, pady=3)
            tk.Label(cell, text=label, bg=PANEL2, fg=DIM, font=("Segoe UI", 8)).pack(anchor="w")
            v = tk.Label(cell, text="–", bg=PANEL2, fg=FG, font=("Segoe UI Semibold", 13))
            v.pack(anchor="w")
            self.metrics[k] = v
        for c in range(3):
            grid.columnconfigure(c, weight=1)

        # Bildschirm
        mon = self.card(self.root, "BILDSCHIRM, DER GESTREAMT WIRD")
        self.mon_frame = tk.Frame(mon, bg=PANEL)
        self.mon_frame.pack(fill="x")
        self.mon_var = tk.StringVar()
        self.mon_hint = tk.Label(mon, text="", bg=PANEL, fg=DIM, font=("Segoe UI", 8), justify="left", wraplength=480)
        self.mon_hint.pack(anchor="w", pady=(6, 0))

        # Optionen
        opt = self.card(self.root, "OPTIONEN")
        self.vars = {}
        for key, text in [("bigpicture", "Steam Big Picture automatisch öffnen, wenn die PS3 verbindet"),
                          ("audio", "Ton übertragen"),
                          ("stretch", "Bild auf volle Fernseherfläche ziehen (statt schwarzer Balken)"),
                          ("autostart", "Server beim Öffnen dieses Fensters sofort starten")]:
            v = tk.BooleanVar(value=self.cfg[key])
            cb = tk.Checkbutton(opt, text=text, variable=v, bg=PANEL, fg=FG, selectcolor=PANEL2,
                                activebackground=PANEL, activeforeground=FG, font=("Segoe UI", 10),
                                anchor="w", command=lambda k=key: self.option_changed(k))
            cb.pack(fill="x")
            self.vars[key] = v
        tk.Button(opt, text="Steam Big Picture jetzt öffnen", command=lambda: os.startfile("steam://open/bigpicture"),
                  bg=PANEL2, fg=FG, relief="flat", activebackground=ACCENT, activeforeground="white",
                  font=("Segoe UI", 9), padx=10, pady=3, cursor="hand2").pack(anchor="w", pady=(8, 0))

        # Protokoll
        lg = self.card(self.root, "PROTOKOLL")
        self.log = tk.Text(lg, height=7, bg=PANEL2, fg=DIM, relief="flat", font=("Consolas", 9), wrap="word")
        self.log.pack(fill="both", expand=True)
        self.log.configure(state="disabled")

        tk.Label(self.root, text="PS3: SELECT + R3 = Einstellungen  ·  SELECT + Dreieck = Steam-Taste  ·  "
                                 "SELECT + START + L1 + R1 = Beenden",
                 bg=BG, fg=DIM, font=("Segoe UI", 8)).pack(pady=(0, 10))

    def refresh_monitors(self):
        mons = list_monitors()
        for w in self.mon_frame.winfo_children():
            w.destroy()
        multi_gpu = len({m["device"] for m in mons}) > 1
        current = f'{self.cfg["device"]}:{self.cfg["monitor"]}'
        if not any(f'{m["device"]}:{m["output"]}' == current for m in mons) and mons:
            current = f'{mons[0]["device"]}:{mons[0]["output"]}'
        self.mon_var.set(current)
        for i, m in enumerate(mons):
            key = f'{m["device"]}:{m["output"]}'
            ratio = m["w"] / m["h"] if m["h"] else 0
            form = "16:9" if abs(ratio - 16 / 9) < 0.05 else "21:9" if ratio > 2.2 else f"{ratio:.2f}:1"
            text = f'Monitor {i + 1}   {m["w"]}×{m["h"]}  ({form})'
            if m["primary"]:
                text += "   · Hauptmonitor"
            if multi_gpu:
                text += f'   · {m["gpu"]}'
            tk.Radiobutton(self.mon_frame, text=text, value=key, variable=self.mon_var, bg=PANEL, fg=FG,
                           selectcolor=PANEL2, activebackground=PANEL, activeforeground=FG,
                           font=("Segoe UI", 10), anchor="w", command=self.monitor_changed).pack(fill="x")
        self.mons = mons
        self.update_hint()

    def update_hint(self):
        d, o = (int(x) for x in self.mon_var.get().split(":"))
        m = next((m for m in self.mons if m["device"] == d and m["output"] == o), None)
        if m and m["h"] and abs(m["w"] / m["h"] - 16 / 9) > 0.05:
            self.mon_hint.config(text="Tipp: Dieser Monitor ist nicht 16:9. Auf dem Fernseher gibt es schwarze Balken, "
                                      "außer du aktivierst unten „Bild auf volle Fernseherfläche ziehen“.")
        else:
            self.mon_hint.config(text="Passt genau auf den Fernseher (16:9), ohne Balken.")

    # ------------------------------------------------------------ Server
    def args(self):
        a = [PYTHON, "-u", SERVER, "--status", "--device", str(self.cfg["device"]),
             "--monitor", str(self.cfg["monitor"])]
        if not self.cfg["bigpicture"]:
            a.append("--no-bigpicture")
        if not self.cfg["audio"]:
            a.append("--no-audio")
        if self.cfg["stretch"]:
            a.append("--stretch")
        return a

    def start(self):
        if self.proc:
            return
        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        self.proc = subprocess.Popen(self.args(), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                     encoding="utf-8", errors="replace", bufsize=1, cwd=HERE, env=env,
                                     creationflags=NO_WINDOW)
        threading.Thread(target=self.reader, args=(self.proc,), daemon=True).start()
        self.btn.config(text="Stoppen")
        self.set_status("Warte auf die PS3 …", WARN)

    def stop(self):
        p, self.proc = self.proc, None
        if p:
            p.terminate()
            try:
                p.wait(3)
            except subprocess.TimeoutExpired:
                p.kill()
        self.btn.config(text="Starten")
        self.set_status("Gestoppt", DIM)
        self.clear_metrics()

    def restart(self):
        if self.proc:
            self.stop()
            self.start()

    def toggle(self):
        self.stop() if self.proc else self.start()

    def reader(self, proc):
        for line in proc.stdout:
            self.lines.put((proc, line.rstrip()))
        self.lines.put((proc, None))

    # ------------------------------------------------------------ Ereignisse
    def monitor_changed(self):
        d, o = (int(x) for x in self.mon_var.get().split(":"))
        self.cfg["device"], self.cfg["monitor"] = d, o
        save_settings(self.cfg)
        self.update_hint()
        self.restart()   # PS3 verbindet sich von selbst neu

    def option_changed(self, key):
        self.cfg[key] = self.vars[key].get()
        save_settings(self.cfg)
        if key in ("audio", "stretch", "bigpicture"):
            self.restart()

    def on_close(self):
        self.stop()
        self.root.destroy()

    # ------------------------------------------------------------ Anzeige
    def set_status(self, text, color):
        self.status.config(text=text)
        self.dot.itemconfig(self.dot_id, fill=color)

    def clear_metrics(self):
        for v in self.metrics.values():
            v.config(text="–", fg=FG)

    def add_log(self, line):
        self.log.configure(state="normal")
        self.log.insert("end", line + "\n")
        if int(self.log.index("end-1c").split(".")[0]) > 300:
            self.log.delete("1.0", "50.0")
        self.log.see("end")
        self.log.configure(state="disabled")

    def show_status(self, s):
        if not s["connected"]:
            self.set_status("Warte auf die PS3 …  (PS3Stream auf der PS3 starten)", WARN)
            self.clear_metrics()
            return
        if not s["tcp"]:
            self.set_status(f'PS3 {s["ps3"]} verbunden, Bildverbindung wird aufgebaut …', WARN)
        else:
            self.set_status(f'Streamt zur PS3 ({s["ps3"]})', OK)
        pv = s.get("ps3_view") or {}
        m = self.metrics
        m["res"].config(text=f'{s["w"]}×{s["h"]}' + (f' @ {s["fps"]}' if s["fps"] else ""))
        fps = pv.get("fps")
        if fps is not None:
            col = OK if fps >= s["fps"] * 0.9 else WARN if fps >= s["fps"] * 0.6 else BAD
            m["fps"].config(text=f"{fps} fps", fg=col)
        rtt = s.get("rtt_ms")
        if rtt is not None:
            m["rtt"].config(text=f"{rtt} ms", fg=OK if rtt < 40 else WARN if rtt < 80 else BAD)
        m["mbit"].config(text=f'{s["mbit"]:.0f} Mbit/s')
        if pv.get("dec_ms") is not None:
            m["dec"].config(text=f'{pv["dec_ms"]} ms  {pv.get("decoder", "")}')
        q, qe = s.get("quality", 0), s.get("quality_eff", 0)
        if qe and qe < q:
            m["enc"].config(text=f'{s["enc_ms"]} ms · Q{qe} auto', fg=WARN)
        else:
            m["enc"].config(text=f'{s["enc_ms"]} ms · Q{q}', fg=FG)

    def pump(self):
        try:
            while True:
                proc, line = self.lines.get_nowait()
                if proc is not self.proc:
                    continue
                if line is None:
                    self.proc = None
                    self.btn.config(text="Starten")
                    self.set_status("Server beendet (siehe Protokoll)", BAD)
                    continue
                if line.startswith("STATUS "):
                    try:
                        self.show_status(json.loads(line[7:]))
                    except ValueError:
                        pass
                else:
                    self.add_log(line)
        except queue.Empty:
            pass
        self.root.after(100, self.pump)


def main():
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
