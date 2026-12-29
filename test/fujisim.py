"""fujisim.py -- a FujiNet for tests: DriveWire disks and the N: device's HTTP, as the CoCo's fujinet-lib uses them,
and Coco, an emulated CoCo 2 with HDB-DOS plugged into it whose hi-res text screen can be read."""
import os, re, socket, subprocess, sys, threading, time, urllib.error, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
PROFILES = os.path.expanduser("~/CoCo Nano profiles"); ROMS = os.environ.get("COCO_ROMS", PROFILES + "/ROMS/COCO2")
DISKROM = os.environ.get("HDBDOS_ROM", PROFILES + "/CARTS/FUJIDOS.CCC")

class FujiNet:
    def __init__(self, disks, log=False):
        self.disks = [bytearray(open(d, "rb").read()) if d else None for d in disks]; self.log = log; self.ops = []; self.garble = 0; self.protect = set()
        self.ls = socket.create_server(("127.0.0.1", 0)); self.port = self.ls.getsockname()[1]; threading.Thread(target=self.serve, daemon=True).start()
    def serve(self):
        while True:
            c, _ = self.ls.accept(); c.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            try: self.session(c)
            except (OSError, EOFError): pass
    def session(self, c):
        def rd(n):
            b = b""
            while len(b) < n:
                x = c.recv(n - len(b))
                if not x: raise EOFError
                b += x
            return b
        url = mode = None; post = b""; body = None; reply = b""; err = 1; chan = 0
        def fetch():
            nonlocal body, err
            try:
                u = url.split(":", 1)[1].rstrip("\0").replace("HTTP://", "http://"); body = urllib.request.urlopen(urllib.request.Request(u, post if mode == 13 else None), timeout=15).read(); err = 1
            except urllib.error.HTTPError as e: body = b""; err = {404: 170}.get(e.code, 214 if e.code < 500 else 215)
            except OSError: body = b""; err = 207
        while True:
            op = rd(1)[0]
            if self.log and op < 0xE0: print("DW %02x" % op, flush=True)
            if op in (0xD2, 0x52):
                d, l = rd(1)[0], int.from_bytes(rd(3), "big"); d, l = (l // 630, l % 630) if d == 0 else (d, l); disk = self.disks[d] if d < len(self.disks) else None
                s = bytes(disk[l * 256:l * 256 + 256]) if disk and l < 630 else bytes(256); c.sendall(s); k = int.from_bytes(rd(2), "big"); c.sendall(bytes([0 if disk and k == sum(s) & 0xffff else 0xF4 if disk else 0xF6]))
            elif op in (0x57, 0x77):
                d, l = rd(1)[0], int.from_bytes(rd(3), "big"); d, l = (l // 630, l % 630) if d == 0 else (d, l); s = rd(256); k = int.from_bytes(rd(2), "big"); disk = self.disks[d] if d < len(self.disks) else None
                if d in self.protect: c.sendall(b"\xF2"); continue
                if disk and k == sum(s) & 0xffff: disk[l * 256:l * 256 + 256] = s; c.sendall(b"\0")
                else: c.sendall(b"\xF3")
            elif self.log and print("OP %02x" % op, flush=True): pass
            elif op == 0x5A: rd(1); c.sendall(b"\0")
            elif op == 0x23: c.sendall(bytes(6))
            elif op in (0x47, 0x53): rd(2)
            elif op == 0xE2:
                if rd(1)[0] == 0: c.sendall(b"\x01")
            elif op == 0xE3:
                unit, cmd, a, b = rd(4); n = a << 8 | b; k = chr(cmd) if cmd > 31 else cmd
                if self.log: print("FUJI", k, n, flush=True)
                self.ops.append(k)
                if k == "O": url = rd(256).split(b"\0")[0].decode("latin-1"); mode = a; post = b""; body = None; err = 1; chan = 0; self.ops[-1] = "O " + url
                elif k == "M": chan = b
                elif k == "W":
                    d = rd(n); 
                    if chan == 4: post += d
                elif k == "S":
                    if body is None: fetch()
                    reply = min(len(body), 65535).to_bytes(2, "big") + bytes([1 if body else 0, err if body or err != 1 else 136])
                elif k == "R":
                    reply, body = body[:n], body[n:]
                    if self.garble and n > 8: self.garble -= 1; reply = reply[:-3]
                elif k == 1: c.sendall(reply[:n])
                elif k == 2: c.sendall(bytes([err if err != 136 else 1]))
                elif k == "C": body = None

FONT = {}
def font():
    if not FONT:
        t = open(ROOT + "/coco/hirestxt/font5x8.c").read(); v = [int(x, 16) for x in re.findall(r"0x[0-9a-f]{2}(?=,)", t)]
        for i in range(95): g = tuple(b >> 3 for b in v[i * 8:i * 8 + 8]); FONT.setdefault(g, chr(32 + i)); FONT.setdefault(tuple(b ^ 31 for b in g), chr(32 + i))
    return FONT

class Coco:
    def __init__(self, fuji):
        self.p = subprocess.Popen([ROOT + "/build/cocofuji", ROMS], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=dict(os.environ, DISKROM=DISKROM, DWPORT=str(fuji.port)))
    def cmd(self, *l): self.p.stdin.write("\n".join(l) + "\n"); self.p.stdin.flush()
    def dump(self, a, n):
        self.cmd(f"dump {a:x} {n:x}"); l = self.p.stdout.readline()
        if not l: raise SystemExit("the emulator stopped")
        return bytes.fromhex(l.split(":")[1])
    def run(self, s): self.cmd(f"run {s}")
    def type(self, t): self.cmd("type " + re.sub(r"\\.|[a-z]", lambda m: m[0] if m[0][0] == "\\" else m[0].upper(), t))
    def text(self):
        b = self.dump(0x400, 512); return "\n".join("".join(chr(c - 64 if c >= 96 else c + 64 if c < 32 else c) if c < 128 else "#" for c in b[i:i + 32]).rstrip() for i in range(0, 512, 32))
    def screen(self):
        """the 42 by 24 screen as text"""
        b = self.dump(0xE00, 6144); f = font(); out = []
        for r in range(24):
            rows = [int.from_bytes(b[(r * 8 + y) * 32:(r * 8 + y) * 32 + 32], "big") for y in range(8)]
            out.append("".join(f.get(tuple(v >> (256 - 6 * x - 5 - Coco.X0) & 31 for v in rows), "\x7f") for x in range(42)).rstrip())
        return "\n".join(out).rstrip()
    X0 = 0
    def wait(self, want, secs=60, hires=True):
        """until want is on the screen; secs are real ones"""
        end = time.time() + secs
        while True:
            self.run(.3); s = self.screen() if hires else self.text()
            if want in s: return s
            if time.time() > end: raise AssertionError("never saw " + want)
    def close(self): self.p.stdin.close(); self.p.wait()
