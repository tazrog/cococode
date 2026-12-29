"""test_coco.py [SCENARIO...] -- cococode.dsk on an emulated CoCo 2 with HDB-DOS, a simulated FujiNet and the real server;
only the model is a stand-in, that answers from a list.  The scenarios run side by side."""
import concurrent.futures as cf, http.server, json, os, shutil, socket, subprocess, sys, tempfile, threading, time, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); sys.path[:0] = [HERE, ROOT + "/server"]
import basic, fujisim
SAYS = [("bouncing", '10 CLS0:X=5:Y=5:DX=1:DY=1\n20 RESET(X,Y)\n30 X=X+DX:Y=Y+DY\n40 IF X<1 OR X>62 THEN DX=-DX\n50 IF Y<1 OR Y>30 THEN DY=-DY\n60 SET(X,Y,2)\n70 GOTO 20\n'),
        ("make it red", "60 SET(X,Y,4)\n"), ("broken", '10 PRNT "HI"\n20 GOTO 10\n'), ("These lines are wrong", '10 PRINT "HI"\n'),
        ("long one", "".join(f'{n} PRINT "LINE {n} OF A LONG PROGRAM TO FILL SEVERAL GRANULES":A={n}\n' for n in range(10, 1210, 10))), ("Question", "The 6809 runs at about 0.89 MHz, as any CoCo owner will tell you.")]
class Fake(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_POST(self):
        d = json.loads(self.rfile.read(int(self.headers["Content-Length"]))); u = [m for m in d["messages"] if m["role"] == "user"][-1]["content"]; u = u.split("Change it:")[-1] if "Change it:" in u else u.split("Write a program:")[-1]
        t = next((a for k, a in SAYS if k in u), "10 END\n"); self.send_response(200); self.end_headers()
        for i in range(0, len(t), 24):
          try:
            self.wfile.write((json.dumps({"message": {"content": t[i:i + 24]}, "done": False}) + "\n").encode()); self.wfile.flush()
            if "slow" in u: time.sleep(.3)
          except OSError: return
        self.wfile.write(b'{"message":{"content":""},"done":true}\n')
def port(): s = socket.create_server(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p
class Rig:
    def __init__(self, t):
        self.t = t; f = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Fake); threading.Thread(target=f.serve_forever, daemon=True).start(); p = port()
        self.srv = subprocess.Popen([sys.executable, ROOT + "/server/cococode.py", "--host", "127.0.0.1", "--port", str(p), "--model", "fake", "--ollama", f"http://127.0.0.1:{f.server_port}"], stdout=open(t + "/log", "w"), env=dict(os.environ, COCOCODE_STATE=t + "/state"))
        for _ in range(100):
            try: urllib.request.urlopen(f"http://127.0.0.1:{p}/"); break
            except OSError: time.sleep(.05)
        subprocess.run(["decb", "dskini", t + "/one.dsk"], check=True); self.fn = fujisim.FujiNet([ROOT + "/cococode.dsk", t + "/one.dsk"]); self.c = fujisim.Coco(self.fn); self.c.wait("YOU"); self.say(f"/host 127.0.0.1:{p}", f"PC: 127.0.0.1:{p}")
    def say(self, t, want, secs=12): self.c.type(t.replace('"', '"') + "\\r"); self.c.run(.5); s = self.c.wait(want, secs); self.ready(); return s
    def ready(self):
        end = time.time() + 15
        while self.c.screen().split("\n")[-1] != "YOU" and time.time() < end: self.c.run(.3)
        self.c.run(.3)
    def file(self, d, name):
        f = f"{self.t}/out{d}.dsk"; open(f, "wb").write(self.fn.disks[d]); r = subprocess.run(["decb", "copy", "-a" if False else "-r", f"{f},{name}", self.t + "/o"], capture_output=True, text=True); assert r.returncode == 0, r.stderr; return open(self.t + "/o", "rb").read()
    def close(self): self.c.close(); self.srv.kill()
BALL = SAYS[0][1]
def talk(r):
    s = r.say("a bouncing ball", "Tested OK"); assert "60 SET(X,Y,2)" in s and "70 GOTO 20" in s, s
    r.say("make it red", "1 new or changed"); r.say("/list 60", "60 SET(X,Y,4)")
    r.say("65 sound 100,1", "65 SOUND 100,1"); r.say("65", "(deleted)"); r.say("what cpu is it?", "owner will tell you")
    r.say("undo", "Taken back"); r.say("/test", "It was still going")
    r.c.type("/edit 60\\r"); r.c.wait("YOU 60 SET(X,Y,4)", 12); r.c.type("\\l\\l3)\\r"); r.c.wait("AI \n60 SET(X,Y,3)", 12) if 0 else time.sleep(.5); r.ready(); r.say("/list 60", "AI \n60 SET(X,Y,3)" if 0 else "60 SET(X,Y,3)"); r.say("/edit 61", "no such line")
    r.say("something broken", "Fixing"); r.c.wait("Tested OK: 8 lines", 12)
def save(r):
    r.say("a bouncing ball", "Tested OK"); r.say("/save ball:1", 'RUN"BALL:1"'); assert r.file(1, "BALL.BAS") == BALL.replace("\n", "\r").encode()
    r.say("make it red", "1 new or changed"); r.c.type("/save ball:1\\r"); r.c.wait("Replace it?", 12); r.c.type("Y"); r.ready(); assert r.file(1, "BALL.BAS") == BALL.replace("Y,2", "Y,4").replace("\n", "\r").encode()
    open(r.t + "/keep", "wb").write(r.fn.disks[1]); assert r.fn.disks[1][(17 * 18 + 1) * 256:(17 * 18 + 1) * 256 + 68].count(0xff) == 67, "the old granule was not freed"
    r.say("save hello:1", 'RUN"HELLO:1"'); assert r.file(1, "HELLO.BAS"); r.say("load hello:1", "Loaded 7"); r.say("save it", "8 letters"); r.fn.disks[1][:] = open(r.t + "/keep", "rb").read()
    r.say("dir 1", "1 files, 67 granules"); r.say("/save", "8 letters"); r.say("/save ball:3", "DISK")
    r.fn.protect.add(1); r.say("/save other:1", "Not saved"); r.fn.protect.clear()
    r.say("/new", "Ready for a new"); r.say("/save none:1", "no program"); r.say("/load ball:1", "Loaded 7 lines"); r.say("/list 60", "60 SET(X,Y,4)"); r.say("/load nope:1", "is not on that disk")
def long(r):
    r.say("a long one", "Tested OK: 120"); r.c.type("/list\\r"); r.c.wait("-- more --", 12); r.c.type("\\b"); r.ready(); r.say("/new", "Ready"); r.say("/undo", "120 lines")
    r.fn.garble = 3; r.say("/save long", 'RUN"LONG"', 40); want = SAYS[4][1].replace("\n", "\r").encode(); got = r.file(0, "LONG.BAS"); assert got == want, (len(got), len(want)); assert len(want) > 3 * 2304 - 500
    r.say("/new", "Ready"); r.say("/load long", "Loaded 120 lines", 40)
    d = r.fn.disks[1]; d[(17 * 18 + 1) * 256 + 1:(17 * 18 + 1) * 256 + 68] = b"\xc1" * 67; b = bytes(d); r.say("/save long:1", "disk is full", 40); assert bytes(r.fn.disks[1][17 * 18 * 256:18 * 18 * 256]) == b[17 * 18 * 256:18 * 18 * 256], "a full disk was changed"
def basicrun(r):
    """what is saved must RUN from BASIC, and a program SAVEd by BASIC, in tokens, must load"""
    r.say("a bouncing ball", "Tested OK"); r.say("/save ball", 'RUN"BALL"'); r.c.type("/quit\\r"); r.c.wait("OK", hires=False)
    r.c.type('LOAD"BALL"\\r'); r.c.run(4); r.c.type("LIST 60-\\r"); r.c.wait("70 GOTO 20", hires=False); r.c.type("5 REM TOKENS\\rSAVE\"TOK\"\\r"); r.c.run(5); r.c.type('RUN"COCOCODE"\\r'); r.c.run(10); r.c.wait("COCOCODE - ", 12); r.ready(); r.say("/host " + r.host, "PC: " + r.host)
    r.say("/load tok", "Loaded 8 lines"); r.say("/list 5-10", "10 CLS0:X=5:Y=5:DX=1:DY=1")
def stop(r):
    r.c.type("a slow long one\\r"); r.c.wait("10 PRINT", 12); r.c.type("\\b\\b\\b"); r.c.wait("Stopped", 12); time.sleep(1.5); assert "done in" in open(r.t + "/log").read(), "the PC went on"; r.say("a bouncing ball", "Tested OK")
    r.srv.kill(); r.srv.wait(); r.say("hello there", "Can't reach the PC")
ALL = dict(talk=talk, save=save, long=long, basicrun=basicrun, stop=stop)
def one(n):
    t = tempfile.mkdtemp(); t0 = time.time(); r = None
    try:
        r = Rig(t); r.host = r.c.screen().split("PC: ")[-1].split("\n")[0].strip(); ALL[n](r); return n, "ok", time.time() - t0
    except (AssertionError, Exception) as e: return n, f"FAIL {type(e).__name__} {e}\n" + ((r.c.screen() + "\nTEXT\n" + r.c.text()) if r and r.c.p.poll() is None else "") + "\n" + open(t + "/log").read()[-600:], time.time() - t0
    finally:
        if r: r.close()
        shutil.rmtree(t, ignore_errors=True)
if __name__ == "__main__":
    bad = 0
    with cf.ThreadPoolExecutor(3) as ex:
        for n, w, s in ex.map(one, sys.argv[1:] or ALL): bad += w != "ok"; print(f"{n}: {w} ({s:.0f} s)", flush=True)
    sys.exit(bad > 0)
