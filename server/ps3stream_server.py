"""PS3Stream-Server: streamt den PC-Bildschirm (z. B. Steam Big Picture) an die PS3-App.

Auf niedrige Latenz ausgelegt:
- Bild: DXGI-Desktop-Duplication (dxcam) -> skalieren -> 1-4 JPEG-Streifen (libjpeg-turbo via simplejpeg)
  -> TCP. Flusskontrolle: hoechstens 2 Bilder unterwegs, bis die PS3 die Anzeige bestaetigt,
  damit sich keine alten Bilder stauen. Die PS3 dekodiert die Streifen parallel (SPUs).
- Ton: WASAPI-Loopback, 256-Sample-Bloecke (5,3 ms) per UDP.
- Controller: Eingaben der PS3 gehen sofort an einen virtuellen Xbox-360-Controller (ViGEmBus),
  Steam erkennt ihn ganz normal.

Protokoll (alle Zahlen Big-Endian, wie die PS3):
  Kopf: b'P3' + typ (u8) + version (u8)
  1 DISC_REQ   PS3 -> Broadcast :48100
  2 DISC_RESP  PC  -> PS3        ip (4 Bytes) + name (utf-8)
  3 HELLO      PS3 -> PC  :48101  w u16, h u16, fps u8, quality u8, audio u8, pad u8
  4 INPUT      PS3 -> PC  :48101  seq u32, buttons u32, lx ly rx ry l2 r2 u8, pad u16
  Bilder: per TCP (PS3 verbindet sich zu PC:48101), je Bild len u32, frame u32, sendtime u32, Daten
  6 AUDIO      PC  -> PS3         seq u32, 256 Frames s16 stereo
  7 BYE        PS3 -> PC
  8 ACK        PS3 -> PC  :48101  sendtime u32 (Bild wurde angezeigt -> Latenzmessung)
  9 STAT       PS3 -> PC  :48101  Diagnosezaehler (siehe ps3/source/protocol.h)
 10 CONFIG     PC  -> PS3         w u16, h u16, strips u8, spu u8, quality u8, fps u8 (live umschalten)
Bilddaten: nstrips u8 + 3 pad, je Streifen (size u32, y u16, h u16), dann die JPEGs hintereinander.
"""

import argparse
import json
import ctypes
import os
import socket
import struct
import sys
import threading
import time

import numpy as np

VERSION = 1
PORT_DISCOVERY = 48100
PORT_STREAM = 48101
AUDIO_FRAMES = 256

T_DISC_REQ, T_DISC_RESP, T_HELLO, T_INPUT, T_AUDIO, T_BYE, T_ACK, T_STAT, T_CONFIG = 1, 2, 3, 4, 6, 7, 8, 9, 10

STAGES = {0: "frei", 1: "wartet auf Flip", 2: "JPEG oeffnen", 3: "JPEG-Kopf", 4: "JPEG-Parameter",
          5: "JPEG dekodieren", 6: "Blit/Flip", 7: "Statusbild"}

# Tastenbits, identisch mit ps3/source/protocol.h
B_UP, B_DOWN, B_LEFT, B_RIGHT = 1 << 0, 1 << 1, 1 << 2, 1 << 3
B_CROSS, B_CIRCLE, B_SQUARE, B_TRIANGLE = 1 << 4, 1 << 5, 1 << 6, 1 << 7
B_L1, B_R1, B_L3, B_R3 = 1 << 8, 1 << 9, 1 << 10, 1 << 11
B_START, B_SELECT, B_GUIDE = 1 << 12, 1 << 13, 1 << 14


def hdr(t):
    return b"P3" + bytes((t, VERSION))


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def ms():
    return int(time.perf_counter() * 1000) & 0xFFFFFFFF


class Session:
    def __init__(self, addr, w, h, fps, quality, audio):
        self.addr = addr
        self.w, self.h, self.fps, self.quality, self.audio = w, h, fps, quality, audio
        self.strips, self.spu = 1, 0
        self.eq = quality          # tatsaechlich genutzte JPEG-Qualitaet (automatische Anpassung)
        self.config_time = 0.0
        self.last_seen = time.monotonic()
        self.alive = True


class Server:
    def __init__(self, args):
        self.args = args
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 4 * 1024 * 1024)
        self.sock.bind(("0.0.0.0", PORT_STREAM))
        self.session = None
        self.lock = threading.Lock()
        self.pad = None
        self.last_input_seq = -1
        self.acked = None      # sendtime des zuletzt von der PS3 angezeigten Bildes
        self.ack_seen = False
        self.video_conn = None
        self.ps3_view = {}
        self.benching = False
        self.capture = None
        self.bench_buf = None
        self.stats = {"frames": 0, "bytes": 0, "enc_ms": 0.0, "lat_sum": 0.0, "lat_n": 0}

    # ---------- Netzwerk ----------
    def discovery_loop(self):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(("0.0.0.0", PORT_DISCOVERY))
        name = (self.args.name or socket.gethostname()).encode("utf-8")[:60]
        while True:
            data, addr = s.recvfrom(64)
            if len(data) >= 4 and data[:2] == b"P3" and data[2] == T_DISC_REQ:
                # eigene IP mitschicken (die PS3 kann die Absenderadresse nicht zuverlaessig lesen)
                try:
                    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                    probe.connect((addr[0], 9))
                    my_ip = probe.getsockname()[0]
                    probe.close()
                except OSError:
                    continue
                s.sendto(hdr(T_DISC_RESP) + socket.inet_aton(my_ip) + name, addr)
                log(f"Suchanfrage von {addr[0]} beantwortet ({my_ip})")

    def recv_loop(self):
        while True:
            try:
                data, addr = self.sock.recvfrom(256)
            except OSError:
                continue  # Windows meldet ICMP "Port unreachable" als Fehler
            if len(data) < 4 or data[:2] != b"P3":
                continue
            t = data[2]
            if t == T_HELLO and len(data) >= 12:
                w, h, fps, q, audio = struct.unpack(">HHBBB", data[4:11])
                with self.lock:
                    s = self.session
                    if s and s.addr == addr:
                        s.last_seen = time.monotonic()
                        # Kurz nach einer Umschaltung meldet die PS3 evtl. noch alte Werte -> ignorieren
                        if time.monotonic() - s.config_time > 3:
                            new = (w, h, fps, q, bool(audio))
                            old = (s.w, s.h, s.fps, s.quality, bool(s.audio))
                            if new != old:
                                s.w, s.h, s.fps, s.quality = w, h, fps, q
                                s.eq = q
                                if not self.args.strips:
                                    s.strips = self.auto_strips(h)
                                if audio and not s.audio:
                                    s.audio = audio
                                    self.start_audio(s)
                                s.audio = audio
                                log(f"PS3-Einstellungen: {w}x{h} @ {fps} fps, Qualitaet {q}, "
                                    f"Ton {'an' if audio else 'aus'}, {s.strips} Streifen")
                        continue
                    if s:
                        s.alive = False
                    self.session = Session(addr, w, h, fps, q, audio)
                    self.last_input_seq = -1
                log(f"PS3 verbunden: {addr[0]}:{addr[1]}  {w}x{h} @ {fps} fps, Qualitaet {q}, Ton {'an' if audio else 'aus'}")
                self.start_session_threads(self.session)
                self.apply_defaults(self.session)
            elif t == T_INPUT and len(data) >= 20:
                s = self.session
                if s and s.addr == addr:
                    s.last_seen = time.monotonic()
                    seq, buttons, lx, ly, rx, ry, l2, r2 = struct.unpack(">IIBBBBBB", data[4:18])
                    # alte/verdrehte Pakete verwerfen (Wrap bei 2^32 erlaubt)
                    if self.last_input_seq >= 0 and ((seq - self.last_input_seq) & 0xFFFFFFFF) > 0x7FFFFFFF:
                        continue
                    self.last_input_seq = seq
                    self.apply_input(buttons, lx, ly, rx, ry, l2, r2)
            elif t == T_ACK and len(data) >= 8:
                # PS3 hat ein Bild angezeigt: Zeit seit dem Absenden = Netz hin + Dekodieren + Netz zurueck
                (sent,) = struct.unpack(">I", data[4:8])
                rtt = (ms() - sent) & 0xFFFFFFFF
                if self.acked is None or ((sent - self.acked) & 0xFFFFFFFF) < 0x7FFFFFFF:
                    self.acked = sent
                self.ack_seen = True
                if rtt < 5000 and self.bench_buf is not None:
                    self.bench_buf["rtt"].append(rtt)
                if rtt < 5000:
                    self.stats["lat_sum"] += rtt
                    self.stats["lat_n"] += 1
            elif t == T_STAT and len(data) >= 40:
                v = struct.unpack(">IIIIIIiII", data[4:40])
                prev = getattr(self, "_last_stat", None)
                self._last_stat = v
                if prev:
                    self.ps3_view = {"fps": v[2] - prev[2], "dec_ms": round(v[7] / 1000, 1),
                                     "decoder": "SPU" if v[8] & 1 else "PPU", "strips": (v[8] >> 16) & 0xFF,
                                     "dropped": v[4] - prev[4], "errors": v[3] - prev[3]}
                if prev and self.bench_buf is not None:
                    self.bench_buf["shown"].append(v[2] - prev[2])
                    self.bench_buf["dec"].append(v[7] / 1000)
                    self.bench_buf["err"] += v[3] - prev[3]
                    self.bench_buf["inc"] += v[4] - prev[4]
                if self.args.verbose and prev:
                    d = [v[i] - prev[i] for i in range(6)]
                    log(f"  PS3: {d[0]} Bildpakete/s, {d[1]} Bilder komplett, {d[2]} angezeigt, "
                        f"{d[3]} Dekodierfehler (letzter {v[6]:#x}), {d[4]} unvollst., {d[5]} Tonpakete, "
                        f"Dekodieren {v[7] / 1000:.1f} ms, {'SPU' if v[8] & 1 else 'PPU'} x{(v[8] >> 16) & 0xff}"
                        f"{', Umweg RAM' if v[8] & 2 else ''}, Hauptthread: {STAGES.get(v[8] >> 8, v[8] >> 8)}")
                    if len(data) >= 64:
                        n = struct.unpack(">IIIIii", data[40:64])
                        log(f"       Empfang: recvfrom {n[0]}x, Fehler {n[1]} (errno {n[2]}), ok {n[3]}, "
                            f"Netzspeicher {n[4]} KB, Port {n[5]}")
            elif t == T_BYE:
                with self.lock:
                    if self.session and self.session.addr == addr:
                        self.session.alive = False
                        self.session = None
                        log("PS3 hat die Verbindung beendet")
                self.release_pad()

    def watchdog_loop(self):
        while True:
            time.sleep(0.5)
            with self.lock:
                s = self.session
                if s and time.monotonic() - s.last_seen > 3.0:
                    s.alive = False
                    self.session = None
                    log("PS3 antwortet nicht mehr - Stream gestoppt")
                    self.release_pad()
            st = self.stats
            if self.args.status:
                s = self.session
                status = {
                    "connected": bool(s),
                    "ps3": s.addr[0] if s else None,
                    "tcp": self.video_conn is not None,
                    "w": s.w if s else 0, "h": s.h if s else 0, "fps": s.fps if s else 0,
                    "quality": s.quality if s else 0,
                    "quality_eff": s.eq if s else 0,
                    "send_fps": st["frames"] * 2, "mbit": round(st["bytes"] * 16 / 1e6, 1),
                    "enc_ms": round(st["enc_ms"] / st["frames"], 1) if st["frames"] else 0,
                    "rtt_ms": round(st["lat_sum"] / st["lat_n"]) if st["lat_n"] else None,
                    "capture": self.capture,
                    "ps3_view": self.ps3_view if s else {},
                }
                print("STATUS " + json.dumps(status), flush=True)
            if self.args.verbose and st["frames"]:
                lat = f", PS3 angezeigt nach {st['lat_sum'] / st['lat_n']:.0f} ms (inkl. Rueckweg)" if st["lat_n"] else ""
                log(f"{st['frames'] * 2} fps, {st['bytes'] * 2 * 8 / 1e6:.1f} Mbit/s, "
                    f"Kodieren {st['enc_ms'] / st['frames']:.1f} ms/Bild{lat}")
            st["frames"] = st["bytes"] = st["lat_n"] = 0
            st["enc_ms"] = st["lat_sum"] = 0.0

    def start_audio(self, s):
        if self.args.no_audio or getattr(s, "audio_running", False):
            return
        s.audio_running = True
        threading.Thread(target=self.audio_loop, args=(s,), daemon=True).start()

    @staticmethod
    def auto_strips(h):
        # gemessen auf der PS3 (SPU-Dekodierung): 4 Streifen sind bei 720p und 1080p am schnellsten
        return 4

    def start_session_threads(self, s):
        threading.Thread(target=self.video_loop, args=(s,), daemon=True).start()
        if s.audio:
            self.start_audio(s)
        if not self.args.no_bigpicture:
            try:
                os.startfile("steam://open/bigpicture")
            except OSError as e:
                log("Steam Big Picture konnte nicht gestartet werden:", e)

    # ---------- automatische Qualitaet ----------
    def adapt_quality(self, s):
        """Haelt die Bildrate: Zeigt die PS3 deutlich weniger Bilder als eingestellt (meist weil
        detailreiche Bilder zu gross fuer die Leitung sind), sinkt die JPEG-Qualitaet; laeuft es
        wieder fluessig, steigt sie langsam bis zur eingestellten Qualitaet."""
        pv = self.ps3_view or {}
        fps = pv.get("fps")
        if fps is None or not self.ack_seen or self.benching:
            return
        target = s.fps
        now = time.monotonic()
        old = s.eq
        if fps < target * 0.85:
            step = 12 if fps < target * 0.5 else 6
            s.eq = max(self.args.min_quality, s.eq - step)
            s.q_down = now
        elif fps >= target * 0.95 and s.eq < s.quality and now - getattr(s, "q_down", 0) > 4:
            s.eq = min(s.quality, s.eq + 3)
        if s.eq != old and self.args.verbose:
            log(f"Qualitaet {old} -> {s.eq} (PS3 zeigt {fps} von {target} fps)")

    # ---------- Einstellungen / Benchmark ----------
    def push_config(self, s, w, h, strips, spu, quality=None):
        s.w, s.h, s.strips, s.spu = w, h, strips, spu
        if quality:
            s.quality = quality
            s.eq = quality
        s.config_time = time.monotonic()
        pkt = hdr(T_CONFIG) + struct.pack(">HHBBBB", w, h, strips, spu, s.quality, s.fps)
        for _ in range(3):
            try:
                self.sock.sendto(pkt, s.addr)
            except OSError:
                pass

    def apply_defaults(self, s):
        a = self.args
        w, h = s.w, s.h
        if a.res:
            w, h = (int(x) for x in a.res.lower().split("x"))
        strips = a.strips or self.auto_strips(h)
        s.strips = strips
        if a.res or a.strips or a.spu is not None or a.quality:
            # 255 = SPU-Einstellung der PS3 nicht anfassen
            self.push_config(s, w, h, strips, 255 if a.spu is None else a.spu, a.quality)
        log(f"Stream: {w}x{h}, {strips} Streifen"
            f"{'' if a.spu is None else (', Dekoder SPU' if a.spu else ', Dekoder PPU')}"
            f"{f', Qualitaet {a.quality}' if a.quality else ''}")
        if a.bench:
            threading.Thread(target=self.bench_loop, args=(s,), daemon=True).start()
            a.bench = False

    def bench_loop(self, s):
        configs = [
            (1280, 720, 3, 0), (1280, 720, 4, 0), (1280, 720, 2, 1), (1280, 720, 4, 1),
            (1920, 1080, 3, 0), (1920, 1080, 4, 0), (1920, 1080, 2, 1), (1920, 1080, 3, 1), (1920, 1080, 4, 1),
        ]
        orig = (s.w, s.h)
        for _ in range(100):
            if self.ack_seen:
                break
            time.sleep(0.1)
        self.benching = True
        log("BENCHMARK startet (je Einstellung ca. 8 s) ...")
        results = []
        for (w, h, n, spu) in configs:
            if not s.alive:
                self.benching = False
                return
            self.push_config(s, w, h, n, spu)
            time.sleep(2.5)
            self.bench_buf = {"shown": [], "dec": [], "rtt": [], "err": 0, "inc": 0}
            time.sleep(5.5)
            b, self.bench_buf = self.bench_buf, None
            fps = sum(b["shown"]) / max(1, len(b["shown"]))
            dec = sum(b["dec"]) / max(1, len(b["dec"]))
            rtt = sum(b["rtt"]) / max(1, len(b["rtt"]))
            results.append((w, h, n, spu, fps, dec, rtt, b["err"]))
            log(f"BENCH {w}x{h} x{n} {'SPU' if spu else 'PPU'}: {fps:.0f} fps, Dekodieren {dec:.1f} ms, "
                f"RTT {rtt:.0f} ms, Fehler {b['err']}, unvollst. {b['inc']}")
        log("BENCHMARK Ergebnis:")
        for r in results:
            log(f"  {r[0]}x{r[1]} x{r[2]} {'SPU' if r[3] else 'PPU'}: {r[4]:.0f} fps, {r[5]:.1f} ms, RTT {r[6]:.0f} ms, Fehler {r[7]}")
        ok = [r for r in results if r[4] >= 55 and r[7] == 0] or results
        best = max(ok, key=lambda r: (r[0] * r[1], -r[6]))
        self.benching = False
        log(f"BESTE: {best[0]}x{best[1]} x{best[2]} {'SPU' if best[3] else 'PPU'}")
        self.push_config(s, orig[0], orig[1], self.auto_strips(orig[1]), 1)

    # ---------- Controller ----------
    def ensure_pad(self):
        if self.pad is None:
            import vgamepad as vg
            self.vg = vg
            self.pad = vg.VX360Gamepad()
            log("Virtueller Xbox-360-Controller angeschlossen")
        return self.pad

    def release_pad(self):
        if self.pad is not None:
            try:
                self.pad.reset()
                self.pad.update()
            except Exception:
                pass

    def apply_input(self, buttons, lx, ly, rx, ry, l2, r2):
        try:
            pad = self.ensure_pad()
        except Exception as e:
            log("Controller nicht verfuegbar (ViGEmBus installiert?):", e)
            self.pad = False
            return
        if pad is False:
            return
        X = self.vg.XUSB_BUTTON
        mapping = (
            (B_UP, X.XUSB_GAMEPAD_DPAD_UP), (B_DOWN, X.XUSB_GAMEPAD_DPAD_DOWN),
            (B_LEFT, X.XUSB_GAMEPAD_DPAD_LEFT), (B_RIGHT, X.XUSB_GAMEPAD_DPAD_RIGHT),
            (B_CROSS, X.XUSB_GAMEPAD_A), (B_CIRCLE, X.XUSB_GAMEPAD_B),
            (B_SQUARE, X.XUSB_GAMEPAD_X), (B_TRIANGLE, X.XUSB_GAMEPAD_Y),
            (B_L1, X.XUSB_GAMEPAD_LEFT_SHOULDER), (B_R1, X.XUSB_GAMEPAD_RIGHT_SHOULDER),
            (B_L3, X.XUSB_GAMEPAD_LEFT_THUMB), (B_R3, X.XUSB_GAMEPAD_RIGHT_THUMB),
            (B_START, X.XUSB_GAMEPAD_START), (B_SELECT, X.XUSB_GAMEPAD_BACK),
            (B_GUIDE, X.XUSB_GAMEPAD_GUIDE),
        )
        mask = 0
        for bit, xb in mapping:
            if buttons & bit:
                mask |= int(xb)
        pad.report.wButtons = mask

        def axis(v, invert=False):
            f = (v - 128) * 258 if v >= 128 else (v - 128) * 256
            f = max(-32768, min(32767, f))
            return max(-32768, min(32767, -f - 1)) if invert else f

        pad.report.sThumbLX = axis(lx)
        pad.report.sThumbLY = axis(ly, True)
        pad.report.sThumbRX = axis(rx)
        pad.report.sThumbRY = axis(ry, True)
        pad.report.bLeftTrigger = l2
        pad.report.bRightTrigger = r2
        pad.update()

    # ---------- Bild ----------
    def video_loop(self, s):
        import dxcam
        import simplejpeg
        cv2 = None
        canvas = None
        cam = dxcam.create(device_idx=self.args.device, output_idx=self.args.monitor,
                           output_color="BGRA", max_buffer_len=2)
        cam.start(target_fps=60, video_mode=True)
        next_q = time.monotonic() + 3.0   # erst nach dem Anlaufen regeln
        next_t = time.perf_counter()
        self.capture = f"{cam.width}x{cam.height}"
        log(f"Bildschirm {cam.width}x{cam.height} wird aufgenommen (Grafikkarte {self.args.device}, Monitor {self.args.monitor})")
        frame_id = 0
        addr = s.addr
        sock = self.sock
        self.ack_seen = False
        self.acked = None
        pending = []  # sendtimes der Bilder, die die PS3 noch nicht angezeigt hat
        try:
            while s.alive:
                # Flusskontrolle: nur neues Bild schicken, wenn die PS3 hinterherkommt.
                # So stauen sich keine alten Bilder (Latenz) und der PS3-Empfang laeuft nicht ueber.
                if self.ack_seen and self.args.inflight > 0:
                    deadline = time.perf_counter() + 0.5
                    while s.alive:
                        a = self.acked
                        if a is not None:
                            pending = [p for p in pending if 0 < ((p - a) & 0xFFFFFFFF) < 0x80000000]
                        if len(pending) < self.args.inflight:
                            break
                        if time.perf_counter() > deadline:  # PS3 haengt/Bild verloren -> weiter
                            pending.clear()
                            break
                        time.sleep(0.0005)
                if s.fps < 60:
                    wait = next_t - time.perf_counter()
                    if wait > 0:
                        time.sleep(wait)
                    next_t = max(next_t + 1.0 / s.fps, time.perf_counter() - 0.5 / s.fps)
                if not self.args.no_auto_quality and time.monotonic() >= next_q:
                    next_q = time.monotonic() + 1.0
                    self.adapt_quality(s)
                img = cam.get_latest_frame()
                if img is None:
                    continue
                t0 = time.perf_counter()
                if img.shape[1] != s.w or img.shape[0] != s.h:
                    if cv2 is None:
                        import cv2 as _cv2
                        cv2 = _cv2
                    if self.args.stretch:
                        img = cv2.resize(img, (s.w, s.h), interpolation=cv2.INTER_LINEAR)
                    else:
                        # Seitenverhaeltnis behalten, Rest schwarz (z. B. 21:9-Monitor auf 16:9-TV)
                        sh, sw = img.shape[:2]
                        k = min(s.w / sw, s.h / sh)
                        tw, th = max(2, int(sw * k)) & ~1, max(2, int(sh * k)) & ~1
                        if canvas is None or canvas.shape[:2] != (s.h, s.w):
                            canvas = np.zeros((s.h, s.w, 4), dtype=np.uint8)
                        ox, oy = (s.w - tw) // 2, (s.h - th) // 2
                        canvas[oy:oy + th, ox:ox + tw] = cv2.resize(img, (tw, th), interpolation=cv2.INTER_AREA)
                        img = canvas
                ns = max(1, min(4, s.strips))
                H = img.shape[0]
                base = max(16, (H // ns) // 16 * 16)
                parts, heads = [], b""
                for k in range(ns):
                    y0 = k * base
                    y1 = H if k == ns - 1 else (k + 1) * base
                    if y0 >= H:
                        break
                    jp = simplejpeg.encode_jpeg(np.ascontiguousarray(img[y0:y1]), quality=s.eq,
                                                colorspace="BGRA", colorsubsampling="420", fastdct=True)
                    parts.append(jp)
                    heads += struct.pack(">IHH", len(jp), y0, y1 - y0)
                jpg = bytes((len(parts), 0, 0, 0)) + heads + b"".join(parts)
                enc = (time.perf_counter() - t0) * 1000
                frame_id = (frame_id + 1) & 0xFFFFFFFF
                size = len(jpg)
                now = ms()
                conn = self.video_conn
                if conn is None:
                    time.sleep(0.01)   # PS3 hat die TCP-Verbindung (noch) nicht aufgebaut
                    continue
                try:
                    conn.sendall(struct.pack(">III", size, frame_id, now) + jpg)
                except OSError:
                    log("TCP-Verbindung zur PS3 getrennt")
                    self.close_video_conn(conn)
                    continue
                pending.append(now)
                st = self.stats
                st["frames"] += 1
                st["bytes"] += size
                st["enc_ms"] += enc
        finally:
            self.capture = None
            cam.stop()
            del cam

    # ---------- Ton ----------
    def audio_loop(self, s):
        """WASAPI-Loopback der aktuellen Windows-Ausgabe. Probiert bei Fehlern andere Loopback-Geraete
        und oeffnet neu, wenn die Standardausgabe gewechselt wird (z. B. Headset an/aus)."""
        try:
            import pyaudiowpatch as pyaudio
        except ImportError:
            log("pyaudiowpatch fehlt - kein Ton")
            s.audio_running = False
            return
        warned = False
        try:
            while s.alive and s.audio:
                pa = pyaudio.PyAudio()
                try:
                    stream, dev, ch, rate, in_block = self.open_loopback(pa, pyaudio)
                    if stream is None:
                        if not warned:
                            log("Ton: kein nutzbares Loopback-Geraet - neuer Versuch alle 3 s")
                            warned = True
                        time.sleep(3)
                        continue
                    warned = False
                    log(f"Ton: {dev['name']} ({rate} Hz, {ch} Kanaele)")
                    self.pump_audio(s, pa, pyaudio, stream, dev, ch, rate, in_block)
                    stream.close()
                except Exception as e:
                    log("Tonfehler:", e)
                    time.sleep(2)
                finally:
                    pa.terminate()
        finally:
            s.audio_running = False

    @staticmethod
    def open_loopback(pa, pyaudio):
        cands = []
        try:
            cands.append(pa.get_default_wasapi_loopback())
        except Exception:
            pass
        try:
            for lb in pa.get_loopback_device_info_generator():
                if all(lb["index"] != c["index"] for c in cands):
                    cands.append(lb)
        except Exception:
            pass
        for dev in cands:
            rate = int(dev["defaultSampleRate"])
            ch = max(1, int(dev["maxInputChannels"]))   # Loopback muss mit der echten Kanalzahl geoeffnet werden
            in_block = max(64, round(AUDIO_FRAMES * rate / 48000))
            try:
                st = pa.open(format=pyaudio.paInt16, channels=ch, rate=rate, input=True,
                             input_device_index=dev["index"], frames_per_buffer=in_block)
                return st, dev, ch, rate, in_block
            except Exception:
                continue
        return None, None, 0, 0, 0

    def pump_audio(self, s, pa, pyaudio, stream, dev, ch, rate, in_block):
        seq = 0
        pending = np.zeros((0, 2), dtype=np.int16)
        head = hdr(T_AUDIO)
        wasapi = pa.get_host_api_info_by_type(pyaudio.paWASAPI)
        default_out = wasapi["defaultOutputDevice"]
        next_check = time.monotonic() + 2
        while s.alive and s.audio:
            if time.monotonic() > next_check:
                next_check = time.monotonic() + 2
                # Standardausgabe gewechselt? (PortAudio sieht das nur mit neuer Instanz)
                p2 = pyaudio.PyAudio()
                try:
                    now_out = p2.get_device_info_by_index(
                        p2.get_host_api_info_by_type(pyaudio.paWASAPI)["defaultOutputDevice"])["name"]
                finally:
                    p2.terminate()
                if now_out not in dev["name"]:
                    log(f"Ton: Windows-Ausgabe gewechselt zu {now_out}")
                    return
            raw = stream.read(in_block, exception_on_overflow=False)
            a = np.frombuffer(raw, dtype=np.int16).reshape(-1, ch)
            a = np.repeat(a, 2, axis=1) if ch == 1 else a[:, :2]
            if rate != 48000:
                n_out = int(round(len(a) * 48000 / rate))
                x = np.linspace(0, len(a) - 1, n_out)
                a = np.stack([np.interp(x, np.arange(len(a)), a[:, c]) for c in (0, 1)], axis=1).astype(np.int16)
            pending = np.concatenate([pending, a])
            while len(pending) >= AUDIO_FRAMES:
                blk, pending = pending[:AUDIO_FRAMES], pending[AUDIO_FRAMES:]
                seq = (seq + 1) & 0xFFFFFFFF
                try:
                    self.sock.sendto(head + struct.pack(">I", seq) + blk.astype(">i2").tobytes(), s.addr)
                except OSError:
                    pass
            # zu viel Rueckstand -> verwerfen statt Latenz aufbauen
            if len(pending) > AUDIO_FRAMES * 4:
                pending = pending[-AUDIO_FRAMES:]

    # ---------- Bilder per TCP ----------
    def tcp_accept_loop(self):
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("0.0.0.0", PORT_STREAM))
        srv.listen(2)
        while True:
            conn, addr = srv.accept()
            conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            # kleiner Sendepuffer: keine Bilder im Puffer stauen (Latenz)
            conn.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 512 * 1024)
            old, self.video_conn = self.video_conn, conn
            if old:
                self.close_video_conn(old)
            log(f"Bild-Verbindung (TCP) von {addr[0]}")

    def close_video_conn(self, conn):
        if self.video_conn is conn:
            self.video_conn = None
        try:
            conn.close()
        except OSError:
            pass

    def run(self):
        threading.Thread(target=self.tcp_accept_loop, daemon=True).start()
        threading.Thread(target=self.discovery_loop, daemon=True).start()
        threading.Thread(target=self.watchdog_loop, daemon=True).start()
        log(f"PS3Stream-Server laeuft. Ports UDP {PORT_DISCOVERY}/{PORT_STREAM}, TCP {PORT_STREAM}. Warte auf die PS3 ...")
        for ip in local_ips():
            log("  PC-Adresse:", ip)
        self.recv_loop()


def local_ips():
    ips = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except OSError:
        pass
    return sorted(i for i in ips if not i.startswith("127."))


def list_monitors():
    """Monitore so, wie dxcam sie nummeriert (device_idx/output_idx)."""
    import re
    import dxcam
    gpus = {}
    for m in re.finditer(r"Device\[(\d+)\]:<Device Name:(.*?) Dedicated", dxcam.device_info()):
        gpus[int(m.group(1))] = m.group(2).strip()
    out = []
    for m in re.finditer(r"Device\[(\d+)\] Output\[(\d+)\]: Res:\((\d+), (\d+)\) Rot:(\d+) Primary:(\w+)",
                         dxcam.output_info()):
        d, o, w, h, rot, prim = m.groups()
        out.append({"device": int(d), "output": int(o), "w": int(w), "h": int(h),
                    "primary": prim == "True", "gpu": gpus.get(int(d), "")})
    return out


def main():
    ap = argparse.ArgumentParser(description="PS3Stream-Server")
    ap.add_argument("--monitor", type=int, default=0, help="Monitor-Nummer (0 = Hauptmonitor, siehe --list-monitors)")
    ap.add_argument("--device", type=int, default=0, help="Grafikkarte (bei mehreren, siehe --list-monitors)")
    ap.add_argument("--list-monitors", action="store_true", help="Monitore als JSON ausgeben und beenden")
    ap.add_argument("--status", action="store_true", help="jede halbe Sekunde eine STATUS-JSON-Zeile (fuer die Oberflaeche)")
    ap.add_argument("--name", default=None, help="Name, den die PS3 anzeigt")
    ap.add_argument("--stretch", action="store_true", help="Bild auf volle TV-Flaeche ziehen statt schwarzer Balken")
    ap.add_argument("--no-audio", action="store_true", help="Ton nicht streamen")
    ap.add_argument("--no-bigpicture", action="store_true", help="Steam Big Picture nicht automatisch starten")
    ap.add_argument("--res", default=None, help="Stream-Aufloesung erzwingen, z. B. 1280x720 (sonst Menue der PS3)")
    ap.add_argument("--strips", type=int, default=None, help="JPEG-Streifen pro Bild 1-4 (sonst automatisch)")
    ap.add_argument("--spu", type=int, default=1, help="1 = PS3 dekodiert mit SPU-Unterstuetzung (schnellste), 0 = nur PPU")
    ap.add_argument("--quality", type=int, default=None, help="JPEG-Qualitaet 20-95 (sonst von der PS3)")
    ap.add_argument("--bench", action="store_true", help="Aufloesung/Streifen/SPU auf der PS3 durchmessen")
    ap.add_argument("--no-auto-quality", action="store_true",
                    help="JPEG-Qualitaet nicht automatisch absenken, wenn die PS3 die Bildrate nicht schafft")
    ap.add_argument("--min-quality", type=int, default=35, help="Untergrenze der automatischen Qualitaet")
    ap.add_argument("--inflight", type=int, default=2,
                    help="max. Bilder unterwegs, bevor die PS3 bestaetigt (0 = keine Flusskontrolle)")
    ap.add_argument("-v", "--verbose", action="store_true", help="fps/Bitrate/Kodierzeit anzeigen")
    args = ap.parse_args()
    if args.list_monitors:
        print(json.dumps(list_monitors()))
        return 0
    try:
        ctypes.windll.winmm.timeBeginPeriod(1)
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass
    try:
        Server(args).run()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    sys.exit(main())
