"""PS3Stream server: streams the PC screen (e.g. Steam Big Picture) to the PS3 app.

Built for low latency:
- Video: DXGI Desktop Duplication (dxcam) -> scale -> 1-4 JPEG strips (libjpeg-turbo via simplejpeg)
  -> TCP. Flow control: at most 2 frames in flight until the PS3 confirms it displayed them,
  so old frames never pile up. The PS3 decodes the strips in parallel (SPUs).
- Audio: WASAPI loopback, 256-sample blocks (5.3 ms) over UDP.
- Controller: input from the PS3 goes straight to a virtual Xbox 360 controller (ViGEmBus),
  which Steam recognizes like a normal one.
- Quality: lowered automatically when the PS3 cannot keep up with the frame rate.

Protocol (all numbers big-endian, like the PS3):
  header: b'P3' + type (u8) + version (u8)
  1 DISC_REQ   PS3 -> broadcast :48100
  2 DISC_RESP  PC  -> PS3        ip (4 bytes) + name (utf-8)
  3 HELLO      PS3 -> PC  :48101  w u16, h u16, fps u8, quality u8, audio u8, pad u8
  4 INPUT      PS3 -> PC  :48101  seq u32, buttons u32, lx ly rx ry l2 r2 u8, pad u16
  frames: over TCP (the PS3 connects to PC:48101), per frame len u32, frame u32, sendtime u32, data
  6 AUDIO      PC  -> PS3         seq u32, 256 frames s16 stereo
  7 BYE        PS3 -> PC
  8 ACK        PS3 -> PC  :48101  sendtime u32 (frame was displayed -> latency measurement)
  9 STAT       PS3 -> PC  :48101  diagnostic counters (see ps3/source/protocol.h)
 10 CONFIG     PC  -> PS3         w u16, h u16, strips u8, spu u8, quality u8, fps u8 (change live)
frame data: nstrips u8 + 3 pad, per strip (size u32, y u16, h u16), then the JPEGs back to back.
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

STAGES = {0: "idle", 1: "waiting for flip", 2: "JPEG open", 3: "JPEG header", 4: "JPEG parameters",
          5: "decoding JPEG", 6: "blit/flip", 7: "status screen"}

# button bits, identical to ps3/source/protocol.h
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
        self.eq = quality          # JPEG quality actually used (automatic adjustment)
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
        self.acked = None      # sendtime of the frame the PS3 displayed last
        self.ack_seen = False
        self.video_conn = None
        self.ps3_view = {}
        self.benching = False
        self.capture = None
        self.bench_buf = None
        self.stats = {"frames": 0, "bytes": 0, "enc_ms": 0.0, "lat_sum": 0.0, "lat_n": 0}

    # ---------- network ----------
    def discovery_loop(self):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(("0.0.0.0", PORT_DISCOVERY))
        name = (self.args.name or socket.gethostname()).encode("utf-8")[:60]
        while True:
            data, addr = s.recvfrom(64)
            if len(data) >= 4 and data[:2] == b"P3" and data[2] == T_DISC_REQ:
                # include our own IP (the PS3 cannot read the sender address reliably)
                try:
                    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                    probe.connect((addr[0], 9))
                    my_ip = probe.getsockname()[0]
                    probe.close()
                except OSError:
                    continue
                s.sendto(hdr(T_DISC_RESP) + socket.inet_aton(my_ip) + name, addr)
                log(f"Answered discovery request from {addr[0]} ({my_ip})")

    def recv_loop(self):
        while True:
            try:
                data, addr = self.sock.recvfrom(256)
            except OSError:
                continue  # Windows reports ICMP "port unreachable" as an error
            if len(data) < 4 or data[:2] != b"P3":
                continue
            t = data[2]
            if t == T_HELLO and len(data) >= 12:
                w, h, fps, q, audio = struct.unpack(">HHBBB", data[4:11])
                with self.lock:
                    s = self.session
                    if s and s.addr == addr:
                        s.last_seen = time.monotonic()
                        # right after a change the PS3 may still report old values -> ignore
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
                                log(f"PS3 settings: {w}x{h} @ {fps} fps, quality {q}, "
                                    f"audio {'on' if audio else 'off'}, {s.strips} strips")
                        continue
                    if s:
                        s.alive = False
                    self.session = Session(addr, w, h, fps, q, audio)
                    self.last_input_seq = -1
                log(f"PS3 connected: {addr[0]}:{addr[1]}  {w}x{h} @ {fps} fps, quality {q}, audio {'on' if audio else 'off'}")
                self.start_session_threads(self.session)
                self.apply_defaults(self.session)
            elif t == T_INPUT and len(data) >= 20:
                s = self.session
                if s and s.addr == addr:
                    s.last_seen = time.monotonic()
                    seq, buttons, lx, ly, rx, ry, l2, r2 = struct.unpack(">IIBBBBBB", data[4:18])
                    # drop old/reordered packets (wrap at 2^32 allowed)
                    if self.last_input_seq >= 0 and ((seq - self.last_input_seq) & 0xFFFFFFFF) > 0x7FFFFFFF:
                        continue
                    self.last_input_seq = seq
                    self.apply_input(buttons, lx, ly, rx, ry, l2, r2)
            elif t == T_ACK and len(data) >= 8:
                # PS3 displayed a frame: time since sending = network there + decoding + network back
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
                    log(f"  PS3: {d[0]} frames received/s, {d[1]} complete, {d[2]} shown, "
                        f"{d[3]} decode errors (last {v[6]:#x}), {d[4]} dropped, {d[5]} audio packets, "
                        f"decode {v[7] / 1000:.1f} ms, {'SPU' if v[8] & 1 else 'PPU'} x{(v[8] >> 16) & 0xff}, "
                        f"main thread: {STAGES.get((v[8] >> 8) & 0xff, (v[8] >> 8) & 0xff)}")
                    if len(data) >= 64:
                        n = struct.unpack(">IIIIii", data[40:64])
                        log(f"       receive: {n[0]} calls, errors {n[1]} (errno {n[2]}), ok {n[3]}, "
                            f"network memory {n[4]} KB, port {n[5]}")
            elif t == T_BYE:
                with self.lock:
                    if self.session and self.session.addr == addr:
                        self.session.alive = False
                        self.session = None
                        log("PS3 closed the connection")
                self.release_pad()

    def watchdog_loop(self):
        while True:
            time.sleep(0.5)
            with self.lock:
                s = self.session
                if s and time.monotonic() - s.last_seen > 3.0:
                    s.alive = False
                    self.session = None
                    log("PS3 stopped responding - stream stopped")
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
                lat = f", shown on the PS3 after {st['lat_sum'] / st['lat_n']:.0f} ms (round trip)" if st["lat_n"] else ""
                log(f"{st['frames'] * 2} fps, {st['bytes'] * 2 * 8 / 1e6:.1f} Mbit/s, "
                    f"encode {st['enc_ms'] / st['frames']:.1f} ms/frame{lat}")
            st["frames"] = st["bytes"] = st["lat_n"] = 0
            st["enc_ms"] = st["lat_sum"] = 0.0

    def start_audio(self, s):
        if self.args.no_audio or getattr(s, "audio_running", False):
            return
        s.audio_running = True
        threading.Thread(target=self.audio_loop, args=(s,), daemon=True).start()

    @staticmethod
    def auto_strips(h):
        # measured on the PS3 (SPU decoding): 4 strips are fastest at 720p and 1080p
        return 4

    def start_session_threads(self, s):
        threading.Thread(target=self.video_loop, args=(s,), daemon=True).start()
        if s.audio:
            self.start_audio(s)
        if not self.args.no_bigpicture:
            try:
                os.startfile("steam://open/bigpicture")
            except OSError as e:
                log("Could not start Steam Big Picture:", e)

    # ---------- automatic quality ----------
    def adapt_quality(self, s):
        """Keeps the frame rate: if the PS3 shows clearly fewer frames than configured (usually
        because detailed images are too large for the link), the JPEG quality drops; once it runs
        smoothly again, it slowly rises back up to the configured quality."""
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
            log(f"Quality {old} -> {s.eq} (PS3 shows {fps} of {target} fps)")

    # ---------- settings / benchmark ----------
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
            # 255 = leave the PS3 SPU setting unchanged
            self.push_config(s, w, h, strips, 255 if a.spu is None else a.spu, a.quality)
        log(f"Stream: {w}x{h}, {strips} strips"
            f"{'' if a.spu is None else (', decoder SPU' if a.spu else ', decoder PPU')}"
            f"{f', quality {a.quality}' if a.quality else ''}")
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
        log("BENCHMARK starting (about 8 s per setting) ...")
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
            log(f"BENCH {w}x{h} x{n} {'SPU' if spu else 'PPU'}: {fps:.0f} fps, decode {dec:.1f} ms, "
                f"RTT {rtt:.0f} ms, errors {b['err']}, dropped {b['inc']}")
        log("BENCHMARK result:")
        for r in results:
            log(f"  {r[0]}x{r[1]} x{r[2]} {'SPU' if r[3] else 'PPU'}: {r[4]:.0f} fps, {r[5]:.1f} ms, RTT {r[6]:.0f} ms, errors {r[7]}")
        ok = [r for r in results if r[4] >= 55 and r[7] == 0] or results
        best = max(ok, key=lambda r: (r[0] * r[1], -r[6]))
        self.benching = False
        log(f"BEST: {best[0]}x{best[1]} x{best[2]} {'SPU' if best[3] else 'PPU'}")
        self.push_config(s, orig[0], orig[1], self.auto_strips(orig[1]), 1)

    # ---------- Controller ----------
    def ensure_pad(self):
        if self.pad is None:
            import vgamepad as vg
            self.vg = vg
            self.pad = vg.VX360Gamepad()
            log("Virtual Xbox 360 controller connected")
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
            log("Controller not available (is ViGEmBus installed?):", e)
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

    # ---------- video ----------
    def video_loop(self, s):
        import dxcam
        import simplejpeg
        cv2 = None
        canvas = None
        cam = dxcam.create(device_idx=self.args.device, output_idx=self.args.monitor,
                           output_color="BGRA", max_buffer_len=2)
        cam.start(target_fps=60, video_mode=True)
        next_q = time.monotonic() + 3.0   # only regulate after start-up
        next_t = time.perf_counter()
        self.capture = f"{cam.width}x{cam.height}"
        log(f"Capturing screen {cam.width}x{cam.height} (GPU {self.args.device}, monitor {self.args.monitor})")
        frame_id = 0
        addr = s.addr
        sock = self.sock
        self.ack_seen = False
        self.acked = None
        pending = []  # sendtimes of frames the PS3 has not displayed yet
        try:
            while s.alive:
                # flow control: only send a new frame when the PS3 keeps up,
                # so no old frames pile up (latency) and the PS3 receive side never overflows.
                if self.ack_seen and self.args.inflight > 0:
                    deadline = time.perf_counter() + 0.5
                    while s.alive:
                        a = self.acked
                        if a is not None:
                            pending = [p for p in pending if 0 < ((p - a) & 0xFFFFFFFF) < 0x80000000]
                        if len(pending) < self.args.inflight:
                            break
                        if time.perf_counter() > deadline:  # PS3 stalled / frame lost -> continue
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
                        # keep the aspect ratio, rest black (e.g. 21:9 monitor on a 16:9 TV)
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
                    time.sleep(0.01)   # the PS3 has not opened the TCP connection (yet)
                    continue
                try:
                    conn.sendall(struct.pack(">III", size, frame_id, now) + jpg)
                except OSError:
                    log("TCP connection to the PS3 closed")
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

    # ---------- audio ----------
    def audio_loop(self, s):
        """WASAPI loopback of the current Windows output. Tries other loopback devices on errors
        and reopens when the default output changes (e.g. headset on/off)."""
        try:
            import pyaudiowpatch as pyaudio
        except ImportError:
            log("pyaudiowpatch missing - no audio")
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
                            log("Audio: no usable loopback device - retrying every 3 s")
                            warned = True
                        time.sleep(3)
                        continue
                    warned = False
                    log(f"Audio: {dev['name']} ({rate} Hz, {ch} channels)")
                    self.pump_audio(s, pa, pyaudio, stream, dev, ch, rate, in_block)
                    stream.close()
                except Exception as e:
                    log("Audio error:", e)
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
            ch = max(1, int(dev["maxInputChannels"]))   # loopback must be opened with the real channel count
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
                # default output changed? (PortAudio only sees that with a new instance)
                p2 = pyaudio.PyAudio()
                try:
                    now_out = p2.get_device_info_by_index(
                        p2.get_host_api_info_by_type(pyaudio.paWASAPI)["defaultOutputDevice"])["name"]
                finally:
                    p2.terminate()
                if now_out not in dev["name"]:
                    log(f"Audio: Windows output changed to {now_out}")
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
            # too much backlog -> drop instead of building up latency
            if len(pending) > AUDIO_FRAMES * 4:
                pending = pending[-AUDIO_FRAMES:]

    # ---------- frames over TCP ----------
    def tcp_accept_loop(self):
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("0.0.0.0", PORT_STREAM))
        srv.listen(2)
        while True:
            conn, addr = srv.accept()
            conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            # small send buffer: do not let frames pile up in the buffer (latency)
            conn.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 512 * 1024)
            old, self.video_conn = self.video_conn, conn
            if old:
                self.close_video_conn(old)
            log(f"Video connection (TCP) from {addr[0]}")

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
        log(f"PS3Stream server running. Ports UDP {PORT_DISCOVERY}/{PORT_STREAM}, TCP {PORT_STREAM}. Waiting for the PS3 ...")
        for ip in local_ips():
            log("  PC address:", ip)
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
    """Monitors as dxcam numbers them (device_idx/output_idx)."""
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
    ap = argparse.ArgumentParser(description="PS3Stream server")
    ap.add_argument("--monitor", type=int, default=0, help="monitor number (0 = primary monitor, see --list-monitors)")
    ap.add_argument("--device", type=int, default=0, help="GPU (if there are several, see --list-monitors)")
    ap.add_argument("--list-monitors", action="store_true", help="print the monitors as JSON and exit")
    ap.add_argument("--status", action="store_true", help="print a STATUS JSON line every half second (for the GUI)")
    ap.add_argument("--name", default=None, help="name shown on the PS3")
    ap.add_argument("--stretch", action="store_true", help="stretch the image to the full TV area instead of black bars")
    ap.add_argument("--no-audio", action="store_true", help="do not stream audio")
    ap.add_argument("--no-bigpicture", action="store_true", help="do not start Steam Big Picture automatically")
    ap.add_argument("--res", default=None, help="force the stream resolution, e.g. 1280x720 (otherwise the PS3 menu decides)")
    ap.add_argument("--strips", type=int, default=None, help="JPEG strips per frame 1-4 (otherwise automatic)")
    ap.add_argument("--spu", type=int, default=1, help="1 = PS3 decodes with SPU support (fastest), 0 = PPU only")
    ap.add_argument("--quality", type=int, default=None, help="JPEG quality 20-95 (otherwise from the PS3)")
    ap.add_argument("--bench", action="store_true", help="benchmark resolutions/strips/SPU on the PS3")
    ap.add_argument("--no-auto-quality", action="store_true",
                    help="do not lower the JPEG quality automatically when the PS3 cannot keep up")
    ap.add_argument("--min-quality", type=int, default=35, help="lower limit of the automatic quality")
    ap.add_argument("--inflight", type=int, default=2,
                    help="max. frames in flight before the PS3 confirms (0 = no flow control)")
    ap.add_argument("-v", "--verbose", action="store_true", help="show fps/bitrate/encode time")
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
