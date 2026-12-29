"""tnfs.py [FOLDER] [PORT] -- a TNFS server, for a FujiNet to mount disks from.  UDP and TCP, port 16384.

It shows one folder and nothing outside it, not even through links, and answers only the home network: TNFS has no
passwords.  Python's standard library only."""
import errno, fnmatch, ipaddress, os, select, socket, stat, struct, sys, threading, time
MAXREAD = 512; IDLE = 6 * 3600
CODES = {errno.EPERM: 1, errno.ENOENT: 2, errno.EIO: 3, errno.ENXIO: 4, errno.EBADF: 6, errno.EACCES: 9, errno.EBUSY: 0x0a, errno.EEXIST: 0x0b, errno.ENOTDIR: 0x0c, errno.EISDIR: 0x0d, errno.EINVAL: 0x0e, errno.ENFILE: 0x0f, errno.EMFILE: 0x10,
         errno.EFBIG: 0x11, errno.ENOSPC: 0x12, errno.ESPIPE: 0x13, errno.EROFS: 0x14, errno.ENAMETOOLONG: 0x15, errno.ENOSYS: 0x16, errno.ENOTEMPTY: 0x17}
OK, EOF, NOSESSION = b"\0", b"\x21", b"\xff"
HOME = [ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16", "100.64.0.0/10", "127.0.0.0/8")]
def at_home(ip): a = ipaddress.ip_address(ip); return any(a in n for n in HOME)
def bad(e): raise OSError(e, os.strerror(e))

class Session:
    def __init__(self, ip): self.ip = ip; self.files = {}; self.dirs = {}; self.last = None; self.t = time.time(); self.lock = threading.Lock()
    def handle(self, table, x):
        h = next((i for i in range(16) if i not in table), None)
        if h is None: bad(errno.EMFILE)
        table[h] = x; return bytes([h])
    def close(self):
        for f in self.files.values(): os.close(f)
        self.files = {}; self.dirs = {}

class Server:
    def __init__(self, root, port=16384, host="", log=lambda *a: None, everyone=False):
        self.root = os.path.realpath(root); self.log = log; self.everyone = everyone; self.sessions = {}; self.next = int(time.time()) & 0xffff; self.lock = threading.Lock(); self.stopping = False
        self.udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); self.tcp = socket.socket(socket.AF_INET, socket.SOCK_STREAM); self.tcp.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try: self.udp.bind((host, port)); self.port = self.udp.getsockname()[1]; self.tcp.bind((host, self.port)); self.tcp.listen(8)
        except OSError: self.udp.close(); self.tcp.close(); raise
    def path(self, name, last_link=True):
        """the real file for a TNFS name; ENOENT for anything that leads out of the folder"""
        p = self.root
        for part in name.replace("\\", "/").split("/"):
            if part in ("", "."): continue
            if part == "..": p = p if p == self.root else os.path.dirname(p); continue
            q = os.path.join(p, part)
            if not os.path.lexists(q):                                              # TNFS clients do not always keep the case
                try: q = os.path.join(p, next((x for x in os.listdir(p) if x.lower() == part.lower()), part))
                except OSError: pass
            p = q
        r = os.path.realpath(p)
        if r != self.root and not r.startswith(self.root.rstrip("/") + "/"): bad(errno.ENOENT)
        return p
    # ---- one request -----------------------------------------------------------------------
    def answer(self, m, ip, addr):
        if len(m) < 4 or not (self.everyone or at_home(ip)): return None
        sid, seq, cmd = struct.unpack("<HBB", m[:4]); d = m[4:]
        if cmd == 0:
            with self.lock:
                now = time.time()
                for k in [k for k, s in self.sessions.items() if now - s.t > IDLE]: self.sessions.pop(k).close()
                if len(self.sessions) > 200: return struct.pack("<HBB", 0, seq, 0) + b"\x0a\x02\x01"
                again = next((k for k, s in self.sessions.items() if s.last and s.last[0] == (0, seq, addr) and now - s.t < 10), None)
                if again: return self.sessions[again].last[1]                       # its first answer was lost
                while not self.next or self.next in self.sessions: self.next = self.next + 1 & 0xffff
                sid = self.next; self.next = self.next + 1 & 0xffff; s = self.sessions[sid] = Session(ip); r = struct.pack("<HBB", sid, seq, 0) + b"\0\x02\x01" + struct.pack("<H", 1000); s.last = ((0, seq, addr), r)
            self.log(f"{ip} connected"); return r
        s = self.sessions.get(sid); head = struct.pack("<HBB", sid, seq, cmd)
        if s is None or s.ip != ip: return head + NOSESSION
        with s.lock:
            s.t = time.time(); key = (cmd, seq, addr)
            if s.last and s.last[0] == key and s.last[2:] == (m,): return s.last[1]        # asked again: the answer was lost
            try:
                f = self.DO.get(cmd)
                if f is None: bad(errno.ENOSYS)
                r = f(self, s, d)
            except OSError as e: r = bytes([CODES.get(e.errno, 3)])
            except (IndexError, struct.error, ValueError): r = b"\x0e"
            s.last = (key, head + r, m)
            if cmd == 1:
                with self.lock: self.sessions.pop(sid, None)
                s.close()
            return head + r
    @staticmethod
    def names(d): return [x.decode("utf-8", "surrogateescape") for x in d.split(b"\0")]
    def file(self, s, h):
        if h not in s.files: bad(errno.EBADF)
        return s.files[h]
    def dir(self, s, h):
        if h not in s.dirs: bad(errno.EBADF)
        return s.dirs[h]
    def umount(self, s, d): return OK
    # ---- folders ---------------------------------------------------------------------------
    def opendir(self, s, d):
        p = self.path(self.names(d)[0]); l = [".", ".."] + sorted(os.listdir(p), key=str.lower); return OK + s.handle(s.dirs, [0, [(x,) for x in l]])
    def readdir(self, s, d):
        x = self.dir(s, d[0])
        if x[0] >= len(x[1]): return EOF
        n = x[1][x[0]][0]; x[0] += 1; return OK + n.encode("utf-8", "surrogateescape")[:255] + b"\0"
    def closedir(self, s, d): self.dir(s, d[0]); del s.dirs[d[0]]; return OK
    def telldir(self, s, d): return OK + struct.pack("<I", self.dir(s, d[0])[0])
    def seekdir(self, s, d): x = self.dir(s, d[0]); x[0] = min(struct.unpack("<I", d[1:5])[0], len(x[1])); return OK
    def opendirx(self, s, d):
        opt, sort, most = struct.unpack("<BBH", d[:4]); pat, name = self.names(d[4:])[:2]; p = self.path(name); l = []
        for n in os.listdir(p):
            try: st = os.stat(self.path(name + "/" + n))
            except OSError: continue
            isdir = stat.S_ISDIR(st.st_mode)
            if not isdir and not stat.S_ISREG(st.st_mode): continue
            if n.startswith(".") and not opt & 2: continue
            if pat and (not isdir or opt & 8) and not fnmatch.fnmatchcase(n.lower(), pat.lower()): continue
            l.append((n, (1 if isdir else 0) | (2 if n.startswith(".") else 0), 0 if isdir else st.st_size, int(st.st_mtime), int(st.st_ctime)))
        if not sort & 1: l.sort(key=(lambda e: e[3]) if sort & 8 else (lambda e: e[2]) if sort & 16 else (lambda e: e[0]) if sort & 2 else (lambda e: e[0].lower()), reverse=bool(sort & 4))
        if not opt & 1: l.sort(key=lambda e: not e[1] & 1)
        if most: l = l[:most]
        return OK + s.handle(s.dirs, [0, l]) + struct.pack("<H", min(len(l), 0xffff))
    def readdirx(self, s, d):
        x = self.dir(s, d[0]); most = d[1] or 255; at = x[0]; out = b""; n = 0
        if at >= len(x[1]): return EOF
        while x[0] < len(x[1]) and n < most:
            e = x[1][x[0]]; e = e if len(e) > 1 else (e[0], 0, 0, 0, 0); b = struct.pack("<BIII", e[1], min(e[2], 0xffffffff), e[3] & 0xffffffff, e[4] & 0xffffffff) + e[0].encode("utf-8", "surrogateescape")[:255] + b"\0"
            if n and len(out) + len(b) > MAXREAD: break
            out += b; n += 1; x[0] += 1
        return OK + bytes([n, x[0] >= len(x[1])]) + struct.pack("<H", at & 0xffff) + out
    def mkdir(self, s, d): os.mkdir(self.path(self.names(d)[0])); return OK
    def rmdir(self, s, d): p = self.path(self.names(d)[0]); p == self.root and bad(errno.EACCES); os.rmdir(p); return OK
    # ---- files -----------------------------------------------------------------------------
    def open(self, s, d):
        want, mode = struct.unpack("<HH", d[:4]); p = self.path(self.names(d[4:])[0])
        if os.path.isdir(p): bad(errno.EISDIR)
        f = {1: os.O_RDONLY, 2: os.O_WRONLY, 3: os.O_RDWR}.get(want & 3)
        if f is None: bad(errno.EINVAL)
        for bit, flag in ((8, os.O_APPEND), (0x100, os.O_CREAT), (0x200, os.O_TRUNC), (0x400, os.O_EXCL)):
            if want & bit: f |= flag
        fd = os.open(p, f | os.O_CLOEXEC | os.O_NONBLOCK, 0o644)
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode): bad(errno.EACCES)
            h = s.handle(s.files, fd)
        except OSError: os.close(fd); raise
        self.log(f"{s.ip} opened {os.path.relpath(p, self.root)}" + ("" if want & 2 else " to read only")); return OK + h
    def read(self, s, d):
        h, n = struct.unpack("<BH", d[:3]); b = os.read(self.file(s, h), min(n, MAXREAD)); return OK + struct.pack("<H", len(b)) + b if b or not n else EOF
    def write(self, s, d): h, n = struct.unpack("<BH", d[:3]); return OK + struct.pack("<H", os.write(self.file(s, h), d[3:3 + n]))
    def close(self, s, d): os.close(self.file(s, d[0])); del s.files[d[0]]; return OK
    def lseek(self, s, d):
        h, w, o = struct.unpack("<BBi", d[:6]); f = self.file(s, h)
        if w > 2: bad(errno.EINVAL)
        return OK + struct.pack("<I", os.lseek(f, o, w) & 0xffffffff)
    def stat(self, s, d):
        x = os.stat(self.path(self.names(d)[0])); return OK + struct.pack("<HHHIIII", x.st_mode & 0xffff, x.st_uid & 0xffff, x.st_gid & 0xffff, min(x.st_size, 0xffffffff), int(x.st_atime) & 0xffffffff, int(x.st_mtime) & 0xffffffff, int(x.st_ctime) & 0xffffffff)
    def unlink(self, s, d): os.unlink(self.path(self.names(d)[0])); return OK
    def rename(self, s, d): a, b = self.names(d)[:2]; os.rename(self.path(a), self.path(b)); return OK
    def chmod(self, s, d): self.path(self.names(d[2:])[0]); return OK
    def size(self, s, d): v = os.statvfs(self.root); return OK + struct.pack("<I", min(v.f_blocks * v.f_frsize // 1024, 0xffffffff))
    def free(self, s, d): v = os.statvfs(self.root); return OK + struct.pack("<I", min(v.f_bavail * v.f_frsize // 1024, 0xffffffff))
    DO = {1: umount, 0x10: opendir, 0x11: readdir, 0x12: closedir, 0x13: mkdir, 0x14: rmdir, 0x15: telldir, 0x16: seekdir, 0x17: opendirx, 0x18: readdirx, 0x21: read, 0x22: write, 0x23: close, 0x24: stat, 0x25: lseek, 0x26: unlink, 0x27: chmod, 0x28: rename, 0x29: open, 0x30: size, 0x31: free}
    # ---- the network -----------------------------------------------------------------------
    def talk(self, c, a):
        with c:
            c.settimeout(IDLE); b = b""
            try:
                while not self.stopping:
                    b = c.recv(4096)                                    # a client waits for each answer, so one read is one request
                    if not b: return
                    if len(b) >= 7 and b[3] == 0x22:                    # a block to write may come in pieces
                        while len(b) < 7 + struct.unpack("<H", b[5:7])[0]:
                            x = c.recv(4096)
                            if not x: return
                            b += x
                    r = self.answer(b, a[0], a)
                    if r is None: return
                    c.sendall(r)
            except OSError: pass
    def serve(self):
        while not self.stopping:
            try:
                for x in select.select([self.udp, self.tcp], [], [], .5)[0]:
                    if x is self.tcp: c, a = x.accept(); threading.Thread(target=self.talk, args=(c, a), daemon=True).start(); continue
                    m, a = x.recvfrom(2048); r = self.answer(m, a[0], a)
                    if r: x.sendto(r, a)
            except (OSError, ValueError) as e:
                if not self.stopping: self.log(f"network: {e}"); time.sleep(.1)
    def stop(self): self.stopping = True; self.udp.close(); self.tcp.close()

if __name__ == "__main__":
    f = sys.argv[1] if len(sys.argv) > 1 else "."; s = Server(f, int(sys.argv[2]) if len(sys.argv) > 2 else 16384, log=lambda m: print(time.strftime("%H:%M:%S"), m, flush=True)); print(f"TNFS: {s.root} on port {s.port}", flush=True)
    try: s.serve()
    except KeyboardInterrupt: pass
