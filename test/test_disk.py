"""test_disk.py -- app/disk.py against the CoCo tools' own decb: each must read what the other wrote."""
import os, subprocess, sys, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, ROOT + "/app")
import disk
T = ROOT + "/build/template.bin"
with tempfile.TemporaryDirectory() as t:
    f = t + "/a.dsk"; decb = lambda *a: subprocess.run(["decb", *a], capture_output=True, check=True)
    assert disk.make(f, T, "192.168.1.5:8643") == "made"; assert disk.make(f, T, "192.168.1.5:8643") == "same"
    decb("copy", "-b", f + ",COCOCODE.BIN", t + "/b"); assert open(t + "/b", "rb").read() == disk.client(T, "192.168.1.5:8643")
    free = subprocess.run(["decb", "free", f], capture_output=True, text=True).stdout; assert "59" in free or "58" in free, free
    for i, n in enumerate((1, 255, 256, 257, 2303, 2304, 2305, 9000)):
        b = bytes((j * 7 + i) & 255 for j in range(n)); open(t + "/in", "wb").write(b); decb("copy", "-r", t + "/in", f"{f},M{i}.DAT"); d = bytearray(open(f, "rb").read()); assert disk.read(d, f"M{i}.DAT") == b, n
        disk.write(d, f"N{i}.DAT", b, 1, False); open(f, "wb").write(d); decb("copy", "-r", f"{f},N{i}.DAT", t + "/out"); assert open(t + "/out", "rb").read() == b, n
    before = {n: disk.read(open(f, "rb").read(), n) for n in disk.names(open(f, "rb").read()) if n[0] in "MN"}
    assert disk.make(f, T, "10.0.0.7:8643") == "updated"; d = open(f, "rb").read(); assert {n: disk.read(d, n) for n in disk.names(d) if n[0] in "MN"} == before and len(before) == 16; assert b"10.0.0.7:8643\0" in disk.read(d, "COCOCODE.BIN")
    open(t + "/x.dsk", "wb").write(b"hello")
    try: disk.make(t + "/x.dsk", T, "1.2.3.4:1"); raise SystemExit("wrote over a file that is no disk")
    except disk.DiskError: assert open(t + "/x.dsk", "rb").read() == b"hello"
print("test_disk: ok")
