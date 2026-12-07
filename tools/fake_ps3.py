"""Simulates the PS3 app (same protocol) to test the server on the PC.

    python tools/fake_ps3.py [server-ip] [seconds]

Start the server with --no-bigpicture, otherwise it opens Steam Big Picture.
"""
import socket, struct, time, sys, simplejpeg
srv = sys.argv[1] if len(sys.argv) > 1 else None
dur = float(sys.argv[2]) if len(sys.argv) > 2 else 5
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4 << 20)
s.bind(("0.0.0.0", 48102)); s.settimeout(0.05)
H = lambda t: b"P3" + bytes((t, 1))
if not srv:
    s.sendto(H(1), ("255.255.255.255", 48100))
    d, a = s.recvfrom(100); srv = socket.inet_ntoa(d[4:8]); print("gefunden:", d[8:].decode(), srv)
dst = (srv, 48101)
s.sendto(H(3) + struct.pack(">HHBBBB", 1920, 1080, 30, 75, 1, 0), dst)
import threading
vs = socket.create_connection((srv, 48101)); vs.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
vq = []
def vrecv():
    def rd(n):
        b = b""
        while len(b) < n:
            c = vs.recv(n - len(b))
            if not c: raise OSError
            b += c
        return b
    try:
        while True:
            ln, fid, st = struct.unpack(">III", rd(12)); vq.append((st, rd(ln)))
    except OSError:
        pass
threading.Thread(target=vrecv, daemon=True).start()
frames = {}; done = 0; audio = 0; bad = 0; t0 = time.time(); seq = 0; lastin = 0; shape = None
while time.time() - t0 < dur:
    if time.time() - lastin > 0.05:
        seq += 1
        btn = (1 << 4) if int(time.time() * 2) % 2 else 0  # cross button blinks
        s.sendto(H(4) + struct.pack(">IIBBBBBBH", seq, btn, 128, 128, 128, 128, 0, 0, 0), dst); lastin = time.time()
    while vq:
        st, jpg = vq.pop(0)
        try:
            ns = jpg[0]; off = 4 + 8 * ns; hs = 0
            for k in range(ns):
                sz, y, hh = struct.unpack(">IHH", jpg[4 + 8 * k:12 + 8 * k])
                img = simplejpeg.decode_jpeg(jpg[off:off + sz]); off += sz; hs += img.shape[0]
            shape = (hs, img.shape[1], ns); done += 1
            s.sendto(H(8) + struct.pack(">I", st), dst)
        except Exception: bad += 1
    try: d, a = s.recvfrom(65536)
    except socket.timeout: continue
    if d[2] == 5:
        fid, ch, n, size, st, off = struct.unpack(">IHHIII", d[4:24])
        f = frames.setdefault(fid, {})
        f[ch] = d[24:]
        if len(f) == n:
            jpg = b"".join(f[i] for i in range(n)); del frames[fid]
            try:
                ns = jpg[0]; off = 4 + 8 * ns; hs = 0
                for k in range(ns):
                    sz, y, hh = struct.unpack(">IHH", jpg[4 + 8 * k:12 + 8 * k])
                    img = simplejpeg.decode_jpeg(jpg[off:off + sz]); off += sz; hs += img.shape[0]
                shape = (hs, img.shape[1], ns); done += 1
                s.sendto(H(8) + struct.pack(">I", st), dst)
            except Exception: bad += 1
    elif d[2] == 6: audio += 1
s.sendto(H(7), dst)
el = time.time() - t0
print(f"frames {done/el:.1f} fps ({shape}), broken {bad}, incomplete {len(frames)}, audio {audio/el:.0f} blocks/s (expected 187.5)")
