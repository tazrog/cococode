#!/usr/bin/env python3
"""cococode.py -- the PC's half of CocoCode.  The CoCo, through its FujiNet, talks plain HTTP to this server:

  POST /ask                body: what was typed      -> a job number, at once
  GET  /r/JOB/OFFSET       the answer from OFFSET on, as far as it is written; waits up to 5 s for more
  GET  /x/JOB              give up on it
  GET  /f/OFFSET           the program for SAVE: "M" or "E" (more, end), a 16-bit sum of
                           the bytes, then up to 2304 of them, lines ending in CR
  POST /u/OFFSET           a program from the CoCo's disk, in hexadecimal; OFFSET 0 begins a new one
  GET  /u/end/NAME         that was all of it        -> a job number
  GET  /                   health

In an answer 0x01 begins program text (shown as it is) and 0x02 ends it; 0x03 asks for a pause after each screenful; 0x04 ends the answer.
Each CoCo has its own program, kept in state/ with the last 30 versions for /UNDO.  Python's standard library only."""
import argparse, itertools, json, os, re, threading, time, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import basic, brain, lookup
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
CODE, TEXT, PAGE, EOT = b"\x01", b"\x02", b"\x03", b"\x04"; CHUNK = 2304; VERSION = "1.1"
args = model = None; jobs = {}; jobs_lock = threading.Lock(); ids = itertools.count(int(time.time()) % 20000 + 1); one = threading.Lock()

class Job:
    def __init__(self): self.buf = bytearray(); self.done = self.stop = False; self.t = time.time(); self.cond = threading.Condition(); self.code = False
    def add(self, b, done=False):
        with self.cond: self.buf += b; self.done |= done; self.cond.notify_all()
    def say(self, s): self._mode(False); self.add(s.encode("latin-1", "replace"))
    def line(self, s): self._mode(True); self.add((s + "\n").encode("ascii", "replace"))
    def _mode(self, c):
        if c != self.code: self.code = c; self.add(CODE if c else TEXT)

class Session:
    all = {}
    def __init__(self, who):
        self.file = os.path.join(os.environ.get("COCOCODE_STATE", os.path.join(ROOT, "state")), re.sub(r"\W", "_", who) + ".json"); self.program = {}; self.old = []; self.log = []; self.name = ""; self.up = bytearray(); self.snap = b""
        try:
            d = json.load(open(self.file)); self.program = {int(k): v for k, v in d["program"].items()}; self.old = [{int(k): v for k, v in o.items()} for o in d["old"]]; self.log = d["log"]; self.name = d["name"]
        except (OSError, ValueError, KeyError): pass
    @classmethod
    def of(cls, who):
        if who not in cls.all: cls.all[who] = cls(who)
        return cls.all[who]
    def keep(self):
        os.makedirs(os.path.dirname(self.file), exist_ok=True); t = self.file + ".tmp"
        json.dump({"program": self.program, "old": self.old[-30:], "log": self.log[-4:], "name": self.name}, open(t, "w")); os.replace(t, self.file)
    def change(self, p):
        if p != self.program: self.old = (self.old + [self.program])[-30:]; self.program = p
        self.keep()

HELP = """Say what program you want, in plain words. Then say what to change: "make the ball faster", "add a score". Or ask a question.
A line with a number goes into the program as in BASIC: 50 PRINT "HI". A number alone deletes the line.
/LIST or /LIST 50-90   show it
/TEST  run it on the PC's CoCo and see the screen
/FIX what went wrong
/UNDO  take back the last change
/NEW   start over
/SAVE name   /LOAD name   /DIR   with :1 for drive 1
/QUIT  back to BASIC (your program is kept here)
"""
def show(job, p, a=0, b=63999):
    for n in sorted(p):
        if a <= n <= b: job.line(f"{n} {p[n]}")
def size(p): return sum(len(t) + 7 for t in p.values())

def verdict(job, s, bad, r, before):
    changed = [n for n in s.program if before.get(n) != s.program[n]]; gone = [n for n in before if n not in s.program]
    if r is None or r.status == "none": job.say("\nNot tested: the PC has no CoCo ROMs.\n" if not basic.can_run() else "")
    elif not bad: job.say(f"\nTested OK: {len(s.program)} lines" + (f", {len(changed)} new or changed" if before else "") + (f", {len(gone)} deleted" if gone and before else "") + ". /SAVE name to keep it.\n")
    else:
        job.say("\nStill wrong:\n" + "".join(f"{'Line ' + str(n) + ': ' if n else ''}{w}\n" for n, w in bad[:4]) + "Try /FIX, or say it another way.\n")

def answer(job, s, text):
    t = text.strip(); low = t.lower()
    if re.fullmatch(r"(?:list(?: \d*-?\d*)?|help|test|run|fix|undo|new|model)[.!]?", low): t = "/" + t.rstrip(".!"); low = t.lower()       # the slash was left out
    m = re.fullmatch(r"(save|load) (\S+)", low)
    if m: return job.say(f"Type it with a slash: /{m[1].upper()} {m[2].upper()}\n")              # disks made before 1.1 send this here
    if low.startswith(("/list", "/help", "/test", "/run")): job.add(PAGE)
    if re.match(r"\d", t):                                         # lines typed straight into the program
        new = basic.parse(t)
        if not new: return job.say("A program line is a number, then BASIC.\n")
        if all(not v for v in new.values()) and not any(n in s.program for n in new): return job.say("No such line.\n")
        s.change(basic.merge(s.program, new)); show(job, {n: v or "(deleted)" for n, v in new.items()})
        for n, w in basic.lint(s.program):
            if n in new: job.say(f"Line {n}: {w}\n")
        return
    if low.startswith("/"):
        c, _, a = low[1:].partition(" "); a = a.strip()
        if c == "help": return job.say(HELP)
        if c == "new": s.change({}); s.log = []; s.name = ""; s.keep(); return job.say("Ready for a new program. (/UNDO brings the old one back.)\n")
        if c == "undo":
            if not s.old: return job.say("Nothing to take back.\n")
            s.program = s.old.pop(); s.keep(); return job.say(f"Taken back. The program has {len(s.program)} lines now.\n")
        if c == "line": return job.add(f"{a} {s.program[int(a)]}".encode() if a.isdigit() and int(a) in s.program else b"")
        if c not in ("list", "test", "run", "fix", "model"): return job.say("I do not know that command. /HELP lists them.\n")
        if c == "model": return job.say(f"{model.name}\n")
        if not s.program: return job.say("There is no program yet. Tell me what you would like.\n")
        if c == "list":
            m = re.match(r"(\d*)\s*(-?)\s*(\d*)$", a); lo = int(m[1] or 0) if m else 0; hi = int(m[3]) if m and m[3] else (lo if m and m[1] and not m[2] else 63999)
            show(job, s.program, lo, hi); return job.say(f"\n{len(s.program)} lines, about {size(s.program)} bytes.\n" if hi - lo > 60000 else "")
        if c in ("test", "run"):
            bad, r = basic.check(s.program, 60)
            if r.status == "none": return job.say("The PC has no CoCo ROMs to test with.\n")
            job.say({"ended": f"It ran to the end in {r.seconds:.0f} seconds", "running": "It was still going after a minute, as a game would be"}.get(r.status, "It stopped with an error") + (f". I typed something at {r.inputs} INPUTs" if r.inputs else "") + ". The text screen:\n")
            for l in r.screen.split("\n"): job.line(l)
            for n, w in bad[:4]: job.say(f"{'Line ' + str(n) + ': ' if n else ''}{w}\n")
            return
        bad, r = basic.check(s.program, 60); text = a or "make it run without errors"
        if not a and not bad: return job.say("I find nothing wrong. Say what it does wrong: /FIX the ball leaves the screen\n")
        t = text = "Fix this: " + text + ("" if not bad else ". " + "; ".join(f"line {n}: {w}" for n, w in bad[:3])); what = "change"
    else: what = brain.kind(t, s.program)
    if what == "question":
        job.add(PAGE)
        for x in model.stream(brain.messages("question", t, s.program, [m for m in s.log if m.get("q")] and []), 260, 0.3):
            if job.stop: raise brain.Stop
            job.say(x)
        return job.say("\n")
    before = {} if what == "new" else s.program
    job.say("Writing a new program.\n" if what == "new" else "Changing your program.\n")
    shown = {}
    def line(l): n, _, x = l.partition(" "); shown[int(n)] = x; job.line(l)
    p, bad, r, what = brain.write(model, t, s.program, line, lambda w: job.say("\n" + w + "\n"), (), lambda: job.stop, args.rounds, what)
    if p == s.program: return job.say("\nNothing changed" + (": " + bad[0][1] if bad else "") + ". Say it another way, or name the line.\n")
    s.change(p); s.log = (s.log + [{"role": "user", "content": t}])[-4:]; s.keep()
    fixed = {n: v for n, v in p.items() if shown.get(n, before.get(n)) != v}
    if fixed: job.say("\nPut right for this BASIC:\n"); show(job, fixed)
    verdict(job, s, bad, r, before)

def work(job, s, text):
    t0 = time.time()
    try:
        with one: answer(job, s, text)
    except brain.Stop: job.say("\n(stopped)\n")
    except Exception as e: log(f"error: {type(e).__name__}: {e}"); job.say(f"\nThe PC reports: {e}\n")
    job.add(b"" if not job.code else TEXT, False); job.add(b"", True); log(f"done in {time.time() - t0:.1f} s, {len(job.buf)} bytes, program of {len(s.program)} lines")

def log(m): print(time.strftime("%H:%M:%S"), m, flush=True)

class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"; server_version = "CocoCode/" + VERSION
    def log_message(self, *a): pass
    def reply(self, b, code=200):
        self.send_response(code); self.send_header("Content-Type", "application/octet-stream"); self.send_header("Content-Length", str(len(b))); self.send_header("Connection", "close"); self.end_headers(); self.wfile.write(b); self.close_connection = True
    def start(self, text):
        s = Session.of(self.client_address[0]); job = Job()
        with jobs_lock:
            for j in [j for j, x in jobs.items() if time.time() - x.t > 3600]: del jobs[j]
            i = next(ids); jobs[i] = job
        log(f"job {i} from {self.client_address[0]}: {text[:70]!r}"); threading.Thread(target=work, args=(job, s, text), daemon=True).start(); self.reply(str(i).encode())
    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0); path = self.path.strip("/").split("/")
        if not 0 < n <= 65536: return self.reply(b"bad length", 400)
        body = self.rfile.read(n)
        if path == ["ask"]: return self.start(body.decode("latin-1").strip("\0\r\n "))
        if path[0] == "u" and len(path) == 2 and path[1].isdigit():
            s = Session.of(self.client_address[0]); o = int(path[1])
            try: b = bytes.fromhex(body.decode("ascii").strip())
            except ValueError: return self.reply(b"bad data", 400)
            if o == 0: s.up = bytearray()
            if o > len(s.up) or o > 60000: return self.reply(b"bad offset", 400)
            s.up[o:] = b; return self.reply(b"OK")
        self.reply(b"not found", 404)
    def do_GET(self):
        path = self.path.strip("/").split("/"); s = Session.of(self.client_address[0])
        if path == [""]: return self.reply(f"CocoCode {VERSION} OK, model {model.name}\n".encode())
        if path[0] == "f" and len(path) == 2 and path[1].isdigit():
            o = int(path[1])
            if o == 0: s.snap = basic.listing(s.program).replace("\n", "\r").encode("ascii", "replace")
            b = s.snap[o:o + CHUNK]; return self.reply((b"M" if o + CHUNK < len(s.snap) else b"E") + (sum(b) & 0xffff).to_bytes(2, "big") + b)
        if path[0] == "u" and len(path) == 3 and path[1] == "end":
            p = basic.parse(basic.detoken(bytes(s.up))); job = Job()
            if p: s.change(p); s.name = path[2][:8]; s.keep(); job.say(f"Loaded {len(p)} lines. Say what to change, or /LIST.\n")
            else: job.say("That is not a BASIC program.\n")
            job.add(b"", True)
            with jobs_lock: i = next(ids); jobs[i] = job
            log(f"loaded {path[2]!r}: {len(p)} lines"); return self.reply(str(i).encode())
        if path[0] in "rx" and len(path) >= 2 and path[1].isdigit():
            with jobs_lock: job = jobs.get(int(path[1]))
            if job is None: return self.reply(b"no such job", 404)
            if path[0] == "x": job.stop = True; log(f"job {path[1]}: stopped from the CoCo"); return self.reply(b"OK")
            if len(path) == 3 and path[2].isdigit(): return self.reply(self.wait(job, int(path[2])))
        self.reply(b"not found", 404)
    def wait(self, job, o):
        end = time.time() + 5
        with job.cond:
            while len(job.buf) <= o and not job.done and time.time() < end: job.cond.wait(max(.01, end - time.time()))
            more = min(end, time.time() + 1)
            while len(job.buf) > o and len(job.buf) - o < 64 and not job.done and time.time() < more: job.cond.wait(max(.01, more - time.time()))
            b = bytes(job.buf[o:o + 1500]); return b + (EOT if job.done and o + len(b) == len(job.buf) else b"")

def main():
    global args, model
    a = argparse.ArgumentParser(description=__doc__.split("\n")[0]); a.add_argument("--port", type=int, default=8643); a.add_argument("--host", default="0.0.0.0"); a.add_argument("--model", default=None)
    a.add_argument("--ollama", default="http://127.0.0.1:11434"); a.add_argument("--rounds", type=int, default=3, help="how often the model may correct its program"); a.add_argument("--threads", type=int); args = a.parse_args()
    name = args.model or (open(os.path.join(ROOT, "model.txt")).read().strip() if os.path.exists(os.path.join(ROOT, "model.txt")) else "qwen2.5-coder:7b")
    model = brain.Model(name, args.ollama, threads=args.threads)
    if not basic.can_run(): log("no CoCo ROMs or build/cocorun: programs will not be tested (run make)")
    log(f"{len(lookup.cards())} cards, {len(lookup.examples())} examples, {len(lookup.passages())} pages of manual"); log(f"CocoCode on port {args.port}, model {name}")
    def warm():
        try:
            for _ in model.stream([{"role": "system", "content": brain.RULES if model.style == "full" else brain.SHORT}, {"role": "user", "content": "HI"}], 1): pass
            log("the model is loaded")
        except Exception as e: log(f"warning: {e}")
    threading.Thread(target=warm, daemon=True).start()
    srv = ThreadingHTTPServer((args.host, args.port), Handler); srv.daemon_threads = True
    try: srv.serve_forever()
    except KeyboardInterrupt: pass
if __name__ == "__main__": main()
