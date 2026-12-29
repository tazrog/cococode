"""test_tnfs.py -- app/tnfs.py: it must do what is asked, stay in its folder, and (if tnfsd is here) answer as tnfsd does.
("x two", a short list, may differ: tnfsd cuts the list before it sorts it, mine after.)"""
import os, shutil, socket, struct, subprocess, sys, tempfile, threading, time
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, ROOT + "/app")
import tnfs
from test_tnfs_client import C
Z = b"\0"
def fill(t):
    os.makedirs(t + "/coco"); os.makedirs(t + "/empty")
    for n, k in (("B.DSK", 1000), ("a.dsk", 161280), (".hidden", 3), ("coco/x.txt", 10), ("read.me", 0)): open(t + "/" + n, "wb").write(bytes(i * 7 + i // 256 & 255 for i in range(k)))
    for d, _, f in os.walk(t):
        for n in f: os.utime(os.path.join(d, n), (1e9, 1e9))
        os.utime(d, (1e9, 1e9))
def script(c):
    """[(what, answer)] with what differs from run to run taken out"""
    o = []; do = lambda w, *a: o.append((w, c(*a))) or o[-1][1]
    o.append(("mount", c.hello[:3]))
    h = do("opendir", 0x10, b"/" + Z)[1:2]; l = []
    while (r := c(0x11, h))[0] == 0: l.append(r)
    o += [("names", sorted(l)), ("dir end", r)]; do("closedir", 0x12, h); do("closed dir", 0x11, h); do("no dir", 0x10, b"/nope" + Z)
    for w, opt, sort, most, pat, path in (("x", 0, 0, 0, b"", b"/"), ("x pattern", 0, 0, 0, b"*.dsk", b"/"), ("x empty", 0, 0, 0, b"", b"/empty"), ("x descending", 0, 4, 0, b"", b"/"), ("x two", 0, 0, 2, b"", b"/")):
        h = do(w + " open", 0x17, struct.pack("<BBH", opt, sort, most) + pat + Z + path + Z)[1:2]; r = c(0x18, h + b"\0"); e = r[5:]; k = []
        while e: f, size = e[0], struct.unpack("<I", e[1:5])[0]; n, e = e[13:].split(Z, 1); k.append((f, 0 if f & 1 else size, n))
        o.append((w, (r[:2], k))); do(w + " end", 0x18, h + b"\0"); do(w + " close", 0x12, h)
    r = c(0x24, b"/B.DSK" + Z); o.append(("stat", (r[:3], r[7:11], r[15:19]))); do("no stat", 0x24, b"/nope" + Z)
    f = do("open", 0x29, struct.pack("<HH", 1, 0) + b"/a.dsk" + Z)[1:2]; do("read", 0x21, f + b"\0\1"); do("read 512", 0x21, f + b"\0\2"); r = c(0x25, f + b"\0" + struct.pack("<I", 161000)); o.append(("seek", r[:1])); do("short read", 0x21, f + b"\0\2"); do("end of file", 0x21, f + b"\0\2"); do("close", 0x23, f); do("read closed", 0x21, f + b"\0\1")
    do("no file", 0x29, struct.pack("<HH", 1, 0) + b"/nope" + Z)
    f = do("create", 0x29, struct.pack("<HH", 0x103, 0o644) + b"/new.dsk" + Z)[1:2]; do("write", 0x22, f + struct.pack("<H", 256) + bytes(range(256))); c(0x25, f + b"\0" + struct.pack("<I", 16)); do("write middle", 0x22, f + struct.pack("<H", 4) + b"COCO"); c(0x25, f + b"\0" + struct.pack("<I", 0)); do("read back", 0x21, f + b"\0\1"); c(0x23, f)
    do("exists", 0x29, struct.pack("<HH", 0x503, 0o644) + b"/new.dsk" + Z); do("mkdir", 0x13, b"/made" + Z); do("mkdir again", 0x13, b"/made" + Z); do("rename", 0x28, b"/new.dsk" + Z + b"/made/n.dsk" + Z); do("rmdir full", 0x14, b"/made" + Z); do("unlink", 0x26, b"/made/n.dsk" + Z); do("rmdir", 0x14, b"/made" + Z); do("umount", 1)
    return o
bad = 0
if len(sys.argv) > 1: print(repr(script(C(16384)))); sys.exit()
with tempfile.TemporaryDirectory() as t:
    fill(t + "/one"); os.symlink("/etc", t + "/one/etc"); os.symlink("/etc/passwd", t + "/one/pw"); s = tnfs.Server(t + "/one", 0, "127.0.0.1"); threading.Thread(target=s.serve, daemon=True).start()
    c = C(s.port); start = c.id
    for p in (b"/../../../../etc/passwd", b"/etc/passwd", b"/pw", b"..\\..\\etc\\passwd", b"/coco/../../two"): assert c(0x29, struct.pack("<HH", 1, 0) + p + Z)[0] == 2, p; assert c(0x24, p + Z)[0] == 2
    assert c(0x10, b"/etc" + Z)[0] == 2; assert not tnfs.at_home("8.8.8.8") and tnfs.at_home("192.168.1.9"); assert s.answer(b"\0\0\1\0\x02\x01/\0\0\0", "8.8.8.8", ("8.8.8.8", 1)) is None
    f = c(0x29, struct.pack("<HH", 1, 0) + b"/a.dsk" + Z)[1:2]; a = c(0x21, f + b"\0\1"); assert c(0x21, f + b"\0\1", True) == a, "a repeated request must get the same answer"; assert c(0x21, f + b"\0\1") != a
    for j in (b"", b"\1", b"\xff\xff\1\x21\0"): c.s.send(j)
    while True:
        try: c.s.settimeout(.2); r = c.s.recv(999); assert r[4] == 0xff
        except socket.timeout: break
    c.s.settimeout(2); assert c(0x21, b"")[0] and c(0x99)[0] == 0x16
    os.unlink(t + "/one/etc"); os.unlink(t + "/one/pw"); mine = script(C(s.port)); assert mine == script(C(s.port, True)), "TCP and UDP differ"; s.stop()
    d = shutil.which("tnfsd") or os.path.expanduser("~/.local/bin/tnfsd")
    if os.path.exists(d):
        fill(t + "/two"); r = subprocess.run(["unshare", "-rn", "sh", "-c", f'ip link set lo up; "{d}" {t}/two >/dev/null 2>&1 & sleep .5; ip link show lo >/dev/null; python3 "{__file__}" theirs; kill %1 2>/dev/null; pkill -P $$'], capture_output=True, text=True)
        if not r.stdout.startswith("["): print("could not run tnfsd by itself:", r.stderr[-300:])
        else:
            for (w, a), (_, b) in zip(mine, eval(r.stdout)):
                if a != b and not w.startswith("x two"): bad += 1; print(f"{w}: mine {str(a)[:230]}\n   tnfsd {str(b)[:230]}")
    else: print("no tnfsd to compare with")
print("test_tnfs:", f"{bad} answers differ from tnfsd" if bad else "ok"); sys.exit(bad > 0)
