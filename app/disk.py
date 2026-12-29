"""disk.py -- the CoCo disk, made without any CoCo tools.  A disk that exists keeps the user's own programs."""
import os, time
SIZE = 161280; GRANS = 68; FAT = (17 * 18 + 1) * 256; DIR = (17 * 18 + 2) * 256; ENTRIES = 72
MARK = b"@COCOCODE-HOST-GOES-HERE-AND-IS-40-LONG@"         # what the client is built with; the PC's address goes over it
LOADER = b'\r10 LOADM"COCOCODE":EXEC\r'

class DiskError(Exception): pass

def blank():
    d = bytearray(b"\xff" * SIZE); d[FAT + GRANS:FAT + 256] = bytes(256 - GRANS); return d
def _gran(g): return ((g // 2 + (g >= 34)) * 18 + g % 2 * 9) * 256
def _find(d, name):
    for i in range(ENTRIES):
        e = DIR + i * 32
        if d[e] == 0xff: return None
        if d[e] and bytes(d[e:e + 11]) == name: return e
def _chain(d, g):
    out = []
    while True:
        if g >= GRANS or g in out: raise DiskError("this disk's directory is damaged")
        out.append(g); n = d[FAT + g]
        if 0xc0 <= n <= 0xc9: return out, n - 0xc0
        g = n
def pad(name): a, _, b = name.upper().partition("."); return (a.ljust(8) + b.ljust(3)).encode()
def names(d):
    out = []
    for i in range(ENTRIES):
        e = DIR + i * 32
        if d[e] == 0xff: break
        if d[e]: out.append(bytes(d[e:e + 8]).decode("latin-1").strip() + "." + bytes(d[e + 8:e + 11]).decode("latin-1").strip())
    return out
def read(d, name):
    e = _find(d, pad(name))
    if e is None: raise DiskError(f"no {name} on this disk")
    gs, last = _chain(d, d[e + 13]); n = d[e + 14] << 8 | d[e + 15]; b = b"".join(bytes(d[_gran(g):_gran(g) + 2304]) for g in gs[:-1])
    return b + bytes(d[_gran(gs[-1]):_gran(gs[-1]) + max(0, last - 1) * 256 + n])
def kill(d, name):
    e = _find(d, pad(name))
    if e is not None:
        for g in _chain(d, d[e + 13])[0]: d[FAT + g] = 0xff
        d[e] = 0
def write(d, name, b, kind, ascii):
    """kind: 0 BASIC, 2 machine language"""
    kill(d, name); need = max(1, -(-len(b) // 2304)); free = [g for g in sorted(range(GRANS), key=lambda g: (abs(g - 33.5), g)) if d[FAT + g] == 0xff]
    e = next((DIR + i * 32 for i in range(ENTRIES) if d[DIR + i * 32] in (0, 0xff)), None)
    if len(free) < need or e is None: raise DiskError("the disk is full")
    gs = free[:need]
    for i, g in enumerate(gs):
        p = b[i * 2304:i * 2304 + 2304]; d[_gran(g):_gran(g) + len(p)] = p; d[FAT + g] = gs[i + 1] if i + 1 < need else 0xc0 + max(1, -(-len(p) // 256))
    tail = len(b) - (need - 1) * 2304; tail -= max(0, -(-tail // 256) - 1) * 256
    d[e:e + 32] = pad(name) + bytes([kind, 0xff if ascii else 0, gs[0], tail >> 8, tail & 255]) + bytes(16)

def client(template, host):
    h = host.encode("ascii"); b = open(template, "rb").read()
    if len(h) > 40: raise DiskError("that address is too long")
    if b.count(MARK) != 1: raise DiskError("the CoCo program is damaged; install CocoCode again")
    return b.replace(MARK, h.ljust(40, b"\0"))

def make(path, template, host, backup=None):
    """makes the disk, or puts the present client on one that exists; returns "made", "updated" or "same".
    A disk that exists is written where it is: a TNFS server may have it open for a CoCo."""
    new = client(template, host); old = None
    if os.path.exists(path):
        old = open(path, "rb").read()
        if len(old) != SIZE: raise DiskError(f"{path} is not a CoCo disk I can change; rename it first")
        d = bytearray(old)
        try:
            if read(d, "COCOCODE.BIN") == new and read(d, "COCOCODE.BAS") == LOADER: return "same"
        except DiskError: pass
    else: d = blank()
    write(d, "COCOCODE.BIN", new, 2, False); write(d, "COCOCODE.BAS", LOADER, 0, True)
    if old is None: write(d, "AUTOEXEC.BAS", LOADER, 0, True)
    if old is None:
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True); t = path + ".new"
        with open(t, "wb") as f: f.write(d)
        os.replace(t, path); return "made"
    if backup:
        os.makedirs(backup, exist_ok=True)
        with open(os.path.join(backup, time.strftime("%Y%m%d-%H%M%S-") + os.path.basename(path)), "wb") as f: f.write(old)
    with open(path, "r+b") as f:
        for i in range(0, SIZE, 256):
            if d[i:i + 256] != old[i:i + 256]: f.seek(i); f.write(d[i:i + 256])
    return "updated"
