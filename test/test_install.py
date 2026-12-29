"""test_install.py -- the installer, for a user who has nothing: a new HOME, a stand-in for Ollama to be fetched (over a line that
breaks), then an emulated CoCo starts the disk that was made, writes and saves a program.  Nothing of the real user's is touched."""
import hashlib, http.server, io, json, os, re, shutil, socket, subprocess, sys, tarfile, tempfile, threading, time
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path[:0] = [ROOT + "/test", ROOT + "/server", ROOT + "/app"]
import disk, fujisim
RUN = sorted(f for f in os.listdir(ROOT + "/dist") if f.endswith(".run"))[-1]; RUN = f"{ROOT}/dist/{RUN}"
OLL = '''#!/usr/bin/env python3
import http.server, json, os
F = os.path.expanduser("~/fake-models"); H, P = os.environ["OLLAMA_HOST"].split(":")
class X(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def go(self, *l): self.send_response(200); self.end_headers(); [self.wfile.write((json.dumps(x) + "\\n").encode()) for x in l]
    def do_GET(self): self.go({"version": "0.0.1"} if "version" in self.path else {"models": [{"name": x.strip()} for x in (open(F) if os.path.exists(F) else [])]})
    def do_POST(self):
        d = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if "pull" in self.path: open(F, "a").write(d["model"] + "\\n"); return self.go({"status": "pulling", "total": 47 * 10**8, "completed": 10**9}, {"status": "success"})
        self.go({"message": {"content": '10 CLS\\n20 PRINT "HELLO COCO"\\n'}, "done": True})
http.server.ThreadingHTTPServer((H, int(P)), X).serve_forever()
'''
def port(): s = socket.create_server(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p
def main(t):
    b = io.BytesIO()
    with tarfile.open(fileobj=b, mode="w") as z:
        for n, c, m in (("bin/ollama", OLL.encode(), 0o755), ("lib/ollama/libx.so", os.urandom(3_000_000), 0o644), ("lib/ollama/cuda_v12/big.so", b"x", 0o644)): i = tarfile.TarInfo(n); i.size = len(c); i.mode = m; z.addfile(i, io.BytesIO(c))
    pkg = subprocess.run(["zstd", "-c"], input=b.getvalue(), capture_output=True, check=True).stdout; asked = []
    class Web(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def do_GET(self):
            r = self.headers.get("Range"); at = int(re.search(r"\d+", r)[0]) if r else 0; asked.append(at); self.send_response(206 if r else 200); self.send_header("Content-Length", str(len(pkg) - at)); self.end_headers(); self.wfile.write(pkg[at:at + len(pkg) // 2]); self.wfile.flush(); self.connection.close()
    w = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Web); threading.Thread(target=w.serve_forever, daemon=True).start()
    home = t + "/a new home"; os.makedirs(home); op, tp, cp = port(), port(), port(); data = home + "/.local/share/cococode-data"
    env = dict(PATH="/usr/bin:/bin", HOME=home, COCOCODE_OLLAMA_DIR=home + "/.local/ollama", COCOCODE_OLLAMA_URL=f"http://127.0.0.1:{op}", COCOCODE_OLLAMA_FROM=f"http://127.0.0.1:{w.server_port}/x", COCOCODE_OLLAMA_SIZE=str(len(pkg)), COCOCODE_OLLAMA_SHA="0" * 64, COCOCODE_TNFS_PORT=str(tp), COCOCODE_ROM_PLACES=os.path.dirname(fujisim.ROMS))
    def go(*a, ok=True):
        r = subprocess.run(a, env=env, capture_output=True, text=True, timeout=50); o = r.stdout + r.stderr
        assert (r.returncode == 0) == ok, f"{a}: {r.returncode}\n{o}"; return o
    bad = t + "/bad.run"; x = bytearray(open(RUN, "rb").read()); x[-5000] ^= 1; open(bad, "wb").write(x); assert "damaged" in go("sh", bad, ok=False) and not os.listdir(home)
    app = home + "/.local/share/cococode"; os.makedirs(app); open(app + "/mine", "w").close(); assert "not CocoCode" in go("sh", RUN, ok=False) and os.path.exists(app + "/mine"); shutil.rmtree(app)
    c = json.dumps({"port": cp}); os.makedirs(data, exist_ok=True); open(data + "/settings.json", "w").write(c)
    go("sh", RUN, "--no-open"); cc = home + "/.local/bin/cococode"; assert open(app + "/build/cocorun", "rb").read() == open(ROOT + "/build/cocorun-static", "rb").read(), "the installer replaced a cocorun that works"; s = go(cc, "--status"); assert re.search(r"ollama +todo", s) and re.search(r"model +todo", s) and re.search(r"server +off", s), s
    if shutil.which("desktop-file-validate"): go("desktop-file-validate", home + "/.local/share/applications/cococode.desktop")
    assert "checksum" in go(cc, "--setup", "--yes", ok=False) and not os.path.exists(home + "/.local/ollama"); env["COCOCODE_OLLAMA_SHA"] = hashlib.sha256(pkg).hexdigest(); asked.clear()
    o = go(cc, "--setup", "--yes"); assert "Ready" in o and "Found the CoCo ROMs" in o, o; assert len(asked) >= 2 and asked[1] > 0, f"did not go on where it broke: {asked}"
    assert os.path.exists(home + "/.local/ollama/lib/ollama/libx.so"); s = go(cc, "--status"); assert len(re.findall(r"^\w+ +ok", s, re.M)) == 6, s; print("installed and running", flush=True)
    f = home + "/CocoCode Disks/COCOCODE.DSK"; fn = fujisim.FujiNet([f]); coco = fujisim.Coco(fn)
    try:
        coco.wait("YOU", 20); coco.type("say hello\\r"); coco.wait("Tested OK", 20); coco.run(1); coco.type("save hello\\r"); coco.wait('RUN"HELLO"', 20)
    except AssertionError: print(coco.screen(), coco.text()); raise
    finally: coco.close()
    assert "HELLO.BAS" in disk.names(fn.disks[0]); open(f, "r+b").write(fn.disks[0]); print("the CoCo wrote and saved a program", flush=True)
    import test_tnfs_client as T; k = T.C(tp); h = k(0x29, b"\1\0\0\0/COCOCODE.DSK\0")[1:2]; got = b""
    while (r := k(0x21, h + b"\0\2"))[0] == 0: got += r[3:]
    assert got == open(f, "rb").read(), "the TNFS server gave another disk"
    d = bytearray(open(f, "rb").read()); disk.write(d, "COCOCODE.BIN", b"old", 2, False); open(f, "r+b").write(d); node = os.stat(f).st_ino
    go("sh", RUN, "--no-open"); assert "kept" in go(cc, "--setup", "--yes"); d = open(f, "rb").read(); assert "HELLO.BAS" in disk.names(d) and len(disk.read(d, "COCOCODE.BIN")) > 9999 and os.stat(f).st_ino == node and len(os.listdir(data + "/backup")) == 1
    o = go(cc, "--stop"); assert "cococode, tnfs, ollama" in o, o; s = go(cc, "--status"); assert re.search(r"server +off", s) and re.search(r"ollama +off", s), s
    o = go(cc, "--uninstall"); assert not os.path.exists(app) and not os.path.lexists(cc) and not os.path.exists(home + "/.local/share/applications/cococode.desktop") and os.path.exists(f) and os.path.isdir(data + "/programs"); print("stopped and uninstalled; the disk and programs stay", flush=True)
t = tempfile.mkdtemp()
try: main(t); print("test_install: ok")
finally: subprocess.run(["pkill", "-f", t]); shutil.rmtree(t, ignore_errors=True)
