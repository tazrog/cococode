"""setup.py --status | --setup [--yes] | --stop -- everything the window does, without the window.

What the user has already is used as it is: Ollama, its models, a TNFS server.  Only what is missing is fetched, and
only after a yes.  Everything goes in the user's own folders; nothing needs the administrator."""
import argparse, glob, hashlib, json, os, platform, re, shutil, signal, socket, struct, subprocess, sys, threading, time, urllib.error, urllib.request, zlib
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); sys.path.insert(0, HERE)
import disk
VERSION = "1.1"
HOME = os.path.expanduser("~"); DATA = os.environ.get("COCOCODE_HOME") or os.path.join(HOME, ".local/share/cococode-data")
OLLAMA_DIR = os.environ.get("COCOCODE_OLLAMA_DIR") or os.path.join(HOME, ".local/ollama"); OLLAMA_URL = os.environ.get("COCOCODE_OLLAMA_URL") or "http://127.0.0.1:11434"
OLLAMA_VERSION = "0.40.26"; OLLAMA_FILES = {"x86_64": ("amd64", 1757318934, "af4d3fd9162092b20626fcf1c28903d45fffe4b32a58a10343121467122a802d"), "aarch64": ("arm64", 1822722683, "9be76f2e6c315b9d60b4a4bdcf6620e91bb742ab238f0daffb71a4c8e110aaaa")}
OLLAMA_FROM = os.environ.get("COCOCODE_OLLAMA_FROM") or f"https://github.com/ollama/ollama/releases/download/v{OLLAMA_VERSION}/ollama-linux-%s.tar.zst"
TNFS_PORT = int(os.environ.get("COCOCODE_TNFS_PORT") or 16384)
MODELS = [("qwen2.5-coder:7b", 4.7, "the best one tested; wants 8 GB of memory"), ("qwen2.5-coder:3b", 1.9, "smaller and quicker, for less memory; not tested with CocoCode")]
ROMS = {"bas13.rom": 0xd8f4d15e, "extbas11.rom": 0xa82a6254, "DECB11.ROM": 0x0b9c5415}
DISK = "COCOCODE.DSK"; TEMPLATE = os.path.join(ROOT, "build", "template.bin")

class Failed(Exception): "said to the user as it is"
class Cancelled(Failed): pass
def gb(n): return f"{n / 1e9:.1f} GB" if n >= 1e8 else f"{n / 1e6:.0f} MB"

class Part:
    """one line of the status: state is ok, todo, off (ready but not running) or warn"""
    def __init__(self, state, text, **more): self.state = state; self.text = text; self.__dict__.update(more)

class Engine:
    def __init__(self, log=print, progress=lambda what, part: None):
        self.log = log; self.progress = progress; self.cancel = threading.Event(); os.makedirs(DATA + "/log", exist_ok=True)
        self.conf = {"model": "qwen2.5-coder:7b", "folder": os.path.join(HOME, "CocoCode Disks"), "roms": "", "port": 8643, "keep": False}
        try: self.conf.update(json.load(open(DATA + "/settings.json")))
        except (OSError, ValueError): pass
    def save(self, **new):
        self.conf.update(new); t = DATA + "/settings.json.new"; json.dump(self.conf, open(t, "w"), indent=1); os.replace(t, DATA + "/settings.json")
    def check_cancel(self):
        if self.cancel.is_set(): raise Cancelled("Stopped.")

    # ---- programs this one starts, remembered so that a later window can stop them -------------
    def pid(self, name):
        try: p, start = open(f"{DATA}/{name}.pid").read().split(); return int(p) if self.started(int(p)) == start else None
        except (OSError, ValueError): return None
    @staticmethod
    def started(p):
        """when process p began: a number that goes with it, so that another process with its old number is left alone"""
        try:
            f = open(f"/proc/{p}/stat").read().rsplit(")", 1)[1].split(); return None if f[0] == "Z" else f[19]
        except OSError: return None
    def spawn(self, name, cmd, env=None):
        with open(f"{DATA}/log/{name}.txt", "ab") as f:
            if f.tell() > 2_000_000: f.truncate(0)
            p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=f, stderr=f, env=dict(os.environ, **(env or {})), start_new_session=True, cwd=DATA)
        open(f"{DATA}/{name}.pid", "w").write(f"{p.pid} {self.started(p.pid)}"); threading.Thread(target=p.wait, daemon=True).start(); return p
    def kill(self, name):
        p = self.pid(name)
        if p:
            os.kill(p, signal.SIGTERM); end = time.time() + 5
            while self.started(p) and time.time() < end: time.sleep(.05)
            if self.started(p): os.kill(p, signal.SIGKILL)
        if os.path.exists(f"{DATA}/{name}.pid"): os.unlink(f"{DATA}/{name}.pid")
        return bool(p)
    def tail(self, name, n=300):
        try: return " ".join(open(f"{DATA}/log/{name}.txt", errors="replace").read()[-n:].split("\n")[-3:]).strip()
        except OSError: return ""

    # ---- the network ---------------------------------------------------------------------------
    @staticmethod
    def ip():
        """this PC's address at home; nothing is sent"""
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try: s.connect(("192.0.2.1", 9)); return s.getsockname()[0]
        except OSError: return None
        finally: s.close()
    def host(self): ip = self.ip(); return f"{ip}:{self.conf['port']}" if ip else None
    @staticmethod
    def firewall():
        try: return "ENABLED=yes" in open("/etc/ufw/ufw.conf").read()
        except OSError: return False

    # ---- Ollama --------------------------------------------------------------------------------
    @staticmethod
    def ollama_bin(): return shutil.which("ollama") if "COCOCODE_OLLAMA_DIR" not in os.environ and shutil.which("ollama") else (OLLAMA_DIR + "/bin/ollama" if os.access(OLLAMA_DIR + "/bin/ollama", os.X_OK) else None)
    @staticmethod
    def ollama(path, body=None, timeout=3):
        return urllib.request.urlopen(urllib.request.Request(OLLAMA_URL + path, json.dumps(body).encode() if body is not None else None, {"Content-Type": "application/json"}), timeout=timeout)
    def ollama_up(self):
        try: return json.load(self.ollama("/api/version"))["version"]
        except (OSError, ValueError, KeyError): return None
    def installed_models(self):
        try: return sorted(m["name"] for m in json.load(self.ollama("/api/tags"))["models"])
        except (OSError, ValueError, KeyError): return []
    def has_model(self): m = self.conf["model"]; return (m if ":" in m else m + ":latest") in self.installed_models()
    def install_ollama(self):
        cpu = platform.machine()
        if cpu not in OLLAMA_FILES: raise Failed(f"There is no Ollama for this kind of PC ({cpu}).")
        name, size, sha = OLLAMA_FILES[cpu]; url = OLLAMA_FROM % name if "%s" in OLLAMA_FROM else OLLAMA_FROM; size = int(os.environ.get("COCOCODE_OLLAMA_SIZE") or size); sha = os.environ.get("COCOCODE_OLLAMA_SHA") or sha
        os.makedirs(DATA + "/download", exist_ok=True); part = f"{DATA}/download/ollama-{OLLAMA_VERSION}-{name}.partial"
        if shutil.disk_usage(DATA).free < size * 3.5: raise Failed(f"Ollama needs {gb(size * 3.5)} of free space while it is installed.")
        self.log(f"Fetching Ollama {OLLAMA_VERSION} ({gb(size)})")
        for tries in range(8):
            have = os.path.getsize(part) if os.path.exists(part) else 0
            if have >= size: break
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers={"Range": f"bytes={have}-"} if have else {}), timeout=30) as r, open(part, "ab" if r.status == 206 else "wb") as f:
                    have = have if r.status == 206 else 0
                    while b := r.read(1 << 18): self.check_cancel(); f.write(b); have += len(b); self.progress(f"Fetching Ollama: {gb(have)} of {gb(size)}", have / size)
            except urllib.error.HTTPError as e: raise Failed(f"Ollama could not be fetched: {e}") from None
            except OSError as e: self.log(f"The connection broke ({e}); going on from {gb(have)}"); time.sleep(min(20, 2 ** tries)); self.check_cancel()
        self.progress("Checking what came", None); h = hashlib.sha256()
        with open(part, "rb") as f:
            while b := f.read(1 << 20): self.check_cancel(); h.update(b)
        if h.hexdigest() != sha: os.unlink(part); raise Failed("Ollama did not arrive whole (its checksum is wrong). Try again.")
        self.progress("Unpacking Ollama", None); new = OLLAMA_DIR + ".new"; shutil.rmtree(new, ignore_errors=True); os.makedirs(new); skip = [] if shutil.which("nvidia-smi") else ["--exclude=*/cuda_*", "--exclude=*/mlx_cuda*"]
        try: from compression import zstd
        except ImportError: zstd = None
        if zstd:
            t = subprocess.Popen(["tar", "-x", "-C", new, *skip], stdin=subprocess.PIPE, stderr=subprocess.PIPE)
            try:
                with zstd.open(part) as f: shutil.copyfileobj(f, t.stdin, 1 << 20)
            except BrokenPipeError: pass
            t.stdin.close(); e = t.stderr.read(); ok = t.wait() == 0
        else:
            if not shutil.which("zstd"): raise Failed("Unpacking Ollama needs the program zstd: sudo apt install zstd")
            t = subprocess.run(["tar", "--zstd", "-xf", part, "-C", new, *skip], stderr=subprocess.PIPE); e = t.stderr; ok = t.returncode == 0
        if not ok or not os.path.exists(new + "/bin/ollama"): raise Failed(f"Ollama could not be unpacked. {e.decode(errors='replace')[-200:]}")
        if os.path.exists(OLLAMA_DIR): os.rename(OLLAMA_DIR, OLLAMA_DIR + time.strftime(".old-%Y%m%d-%H%M%S"))
        os.rename(new, OLLAMA_DIR); os.unlink(part); self.log("Ollama is installed")
    def start_ollama(self):
        if self.ollama_up(): return
        b = self.ollama_bin()
        if not b: raise Failed("Ollama is not installed.")
        self.progress("Starting Ollama", None); p = self.spawn("ollama", [b, "serve"], {"OLLAMA_HOST": OLLAMA_URL.split("//")[1]})
        for _ in range(150):
            self.check_cancel()
            if self.ollama_up(): self.log("Ollama is running"); return
            if p.poll() is not None: break
            time.sleep(.2)
        raise Failed("Ollama did not start: " + self.tail("ollama"))
    def pull(self):
        m = self.conf["model"]; self.log(f"Fetching the model {m}"); size = next((s for n, s, _ in MODELS if n == m), 5) * 1e9
        if shutil.disk_usage(HOME).free < size * 1.2: raise Failed(f"The model needs {gb(size * 1.2)} of free space.")
        for tries in range(8):
            try:
                with self.ollama("/api/pull", {"model": m, "stream": True}, 120) as r:
                    for l in r:
                        self.check_cancel(); d = json.loads(l)
                        if "error" in d: raise Failed(f"The model could not be fetched: {d['error']}")
                        t = d.get("total"); c = d.get("completed", 0); self.progress(f"Fetching the model: {gb(c)} of {gb(t)}" if t and t > 1e7 else "Fetching the model", c / t if t and t > 1e7 else None)
                        if d.get("status") == "success": self.log("The model is installed"); return
            except urllib.error.HTTPError as e: raise Failed(f"The model could not be fetched: {e}") from None
            except OSError as e: self.log(f"The connection broke ({e}); trying again"); time.sleep(min(20, 2 ** tries)); self.check_cancel()
        raise Failed("The model could not be fetched. Look at the internet connection and try again.")

    # ---- the CoCo's ROMs, to test programs with -------------------------------------------------
    @staticmethod
    def roms_ok():
        try: return all(zlib.crc32(open(f"{DATA}/roms/{n}", "rb").read()) == c for n, c in ROMS.items())
        except OSError: return False
    def find_roms(self, folder=None):
        """copies the three ROMs, known by their contents, whatever their names; returns the names of those not found"""
        need = {c: n for n, c in ROMS.items()}; places = [folder] if folder else [os.environ["COCOCODE_ROM_PLACES"]] if "COCOCODE_ROM_PLACES" in os.environ else [HOME + "/CoCo Nano profiles/ROMS", HOME + "/.xroar", HOME + "/xroar", HOME + "/.mame/roms", HOME + "/mame/roms", HOME + "/roms", HOME + "/ROMS", "/usr/share/xroar", "/usr/local/share/xroar"]
        got = {}; seen = 0
        def offer(b):
            for part in (b, b[:8192], b[8192:16384]):
                if len(part) == 8192 and zlib.crc32(part) in need: got[need[zlib.crc32(part)]] = part
        for top in places:
            for d, dirs, files in os.walk(top):
                if d[len(top):].count("/") >= 4: dirs[:] = []
                for f in files:
                    p = os.path.join(d, f); seen += 1
                    if len(got) == 3 or seen > 20000: break
                    try:
                        n = os.path.getsize(p)
                        if f.lower().endswith(".zip") and n < 1 << 20:
                            import zipfile
                            with zipfile.ZipFile(p) as z:
                                for i in z.infolist():
                                    if 8192 <= i.file_size <= 32768: offer(z.read(i))
                        elif 8192 <= n <= 32768: offer(open(p, "rb").read())
                    except (OSError, ValueError, RuntimeError, NotImplementedError, __import__("zipfile").BadZipFile): pass
        os.makedirs(DATA + "/roms", exist_ok=True)
        for n, b in got.items(): open(f"{DATA}/roms/{n}", "wb").write(b)
        return [n for n in ROMS if not os.path.exists(f"{DATA}/roms/{n}")]

    # ---- the TNFS server -----------------------------------------------------------------------
    @staticmethod
    def tnfs_up():
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.settimeout(.6)
        try:
            s.connect(("127.0.0.1", TNFS_PORT)); s.send(b"\0\0\1\0\x02\x01/\0\0\0"); r = s.recv(99)
            if r[3:5] == b"\0\0": s.send(r[:2] + b"\2\1"); return True
        except OSError: pass
        finally: s.close()
        return False
    def tnfs_folder(self):
        """the folder of a TNFS server that runs already and is not ours"""
        for f in glob.glob("/proc/[0-9]*/cmdline"):
            try: a = open(f).read().split("\0")
            except OSError: continue
            if os.path.basename(a[0]) == "tnfsd":
                for x in reversed(a[1:]):
                    if x.startswith("/") and os.path.isdir(x): return x
        return None
    def folder(self):
        """(where the disk goes, is it shared by someone else's TNFS server)"""
        if not self.pid("tnfs") and self.tnfs_up(): f = self.tnfs_folder(); return (f, True) if f else (self.conf["folder"], True)
        return self.conf["folder"], False
    def start_tnfs(self):
        if self.tnfs_up(): return
        f = self.conf["folder"]; os.makedirs(f, exist_ok=True); p = self.spawn("tnfs", [sys.executable, HERE + "/tnfs.py", f, str(TNFS_PORT)])
        for _ in range(50):
            if self.tnfs_up(): self.log(f"The TNFS server shares {f}"); return
            if p.poll() is not None: break
            time.sleep(.1)
        raise Failed("The TNFS server did not start: " + self.tail("tnfs"))

    # ---- the disk ------------------------------------------------------------------------------
    def disk_state(self):
        f = os.path.join(self.folder()[0], DISK); h = self.host()
        try:
            b = open(f, "rb").read(); mine = disk.read(b, "COCOCODE.BIN"); return f, "ok" if h and mine == disk.client(TEMPLATE, h) else "old"
        except (OSError, disk.DiskError): return f, "bad" if os.path.exists(f) else "none"
    def make_disk(self):
        f, others = self.folder(); h = self.host()
        if not h: raise Failed("This PC is not on a network.")
        if others and not os.access(f, os.W_OK): raise Failed(f"The TNFS server on this PC shares {f}, where I may not write.")
        f = os.path.join(f, DISK)
        try: r = disk.make(f, TEMPLATE, h, DATA + "/backup")
        except (disk.DiskError, OSError) as e: raise Failed(f"The CoCo disk could not be made: {e}") from None
        self.log({"made": f"Made {f}", "updated": f"Put the new CocoCode on {f}; your programs on it are kept", "same": f"{f} is ready"}[r]); return r

    # ---- CocoCode itself -----------------------------------------------------------------------
    def server_up(self):
        try: return re.match(r"CocoCode (\S+) OK, model (\S+)", urllib.request.urlopen(f"http://127.0.0.1:{self.conf['port']}/", timeout=2).read(200).decode("latin-1"))
        except OSError: return None
        except Exception: return False
    def start_server(self):
        if self.server_up(): return
        e = {"COCOCODE_STATE": DATA + "/programs"}
        if os.path.isdir(DATA + "/manuals"): e["COCOCODE_MANUALS"] = DATA + "/manuals"
        if self.roms_ok(): e["COCO_ROMS"] = DATA + "/roms"
        p = self.spawn("cococode", [sys.executable, ROOT + "/server/cococode.py", "--port", str(self.conf["port"]), "--model", self.conf["model"], "--ollama", OLLAMA_URL], e)
        for _ in range(80):
            if self.server_up(): self.log(f"CocoCode is running, with {self.conf['model']}"); return
            if p.poll() is not None: break
            time.sleep(.1)
        raise Failed("CocoCode did not start: " + self.tail("cococode"))

    # ---- all of it -----------------------------------------------------------------------------
    def status(self):
        s = {}; v = self.ollama_up(); b = self.ollama_bin()
        s["ollama"] = Part("ok", f"Version {v} is running") if v else Part("off", "Installed; not running") if b else Part("todo", f"Not on this PC: {gb(OLLAMA_FILES.get(platform.machine(), (0, 1.8e9))[1])} to fetch from github.com")
        size = next((z for n, z, _ in MODELS if n == self.conf["model"]), None)
        s["model"] = (Part("ok", f"{self.conf['model']} is installed") if self.has_model() else Part("todo", f"{self.conf['model']}: " + (f"{size} GB" if size else "") + " to fetch from ollama.com")) if v else Part("off", f"{self.conf['model']}, once Ollama runs") if not any("model" in w for w, _, _ in self.to_fetch()) else Part("todo", f"{self.conf['model']}: " + (f"{size} GB" if size else "") + " to fetch from ollama.com")
        s["roms"] = Part("ok", "Every program is run on them before you get it") if self.roms_ok() else Part("warn", "Not found: programs will come without having been tested. Choose the folder that has them")
        up = self.tnfs_up(); f, others = self.folder(); s["tnfs"] = Part("ok", f"{'This PC had one already; it' if others else 'It'} shares {f}") if up else Part("off", f"Will share {f}")
        p, d = self.disk_state(); s["disk"] = Part({"ok": "ok"}.get(d, "todo"), {"ok": f"{p}", "old": f"{p} is an older one, or has another address for this PC", "bad": f"{p} is not a CocoCode disk", "none": f"{DISK} is not made yet"}[d])
        c = self.server_up(); mine = self.pid("cococode")
        s["server"] = Part("ok" if c[1] == VERSION else "warn", (f"Running for the CoCo at {self.host()}" if c[1] == VERSION else f"An older CocoCode ({c[1]}) is running") + ("" if mine else ", started outside this window"), mine=bool(mine)) if c else Part("warn", f"Another program uses port {self.conf['port']}", mine=False) if c is False else Part("off", "Waits to be started", mine=False)
        return s
    def to_fetch(self):
        """what has to come from the internet: [(what, bytes, from where)]"""
        o = []
        if not self.ollama_up() and not self.ollama_bin(): o.append(("Ollama, the program that runs the model", OLLAMA_FILES.get(platform.machine(), (0, 1.8e9))[1], "github.com"))
        if not self.ollama_up() or not self.has_model():
            if self.ollama_up() or not glob.glob(HOME + "/.ollama/models/manifests/registry.ollama.ai/library/" + self.conf["model"].replace(":", "/")): o.append((f"The model {self.conf['model']}", int(next((z for n, z, _ in MODELS if n == self.conf["model"]), 5) * 1e9), "ollama.com"))
        return o
    def setup(self):
        """does what is not done yet, and starts everything"""
        self.cancel.clear()
        if not self.ip(): raise Failed("This PC is not on a network. Connect it to the network the CoCo's FujiNet is on.")
        if not self.ollama_up() and not self.ollama_bin(): self.install_ollama()
        self.start_ollama()
        if not self.has_model(): self.pull()
        self.progress("Looking for the CoCo ROMs", None)
        if not self.roms_ok():
            gone = self.find_roms(self.conf["roms"] or None); self.log("Found the CoCo ROMs" if not gone else "No CoCo ROMs found: programs will not be tested on this PC")
        self.progress("Starting the TNFS server", None); self.start_tnfs(); self.progress("Making the CoCo disk", None); self.make_disk(); self.progress("Starting CocoCode", None)
        c = self.server_up()
        if c is False: raise Failed(f"Another program uses port {self.conf['port']}.")
        if c and c[1] != VERSION and not self.pid("cococode"): raise Failed(f"An older CocoCode ({c[1]}) is running, started in a terminal. Stop it there with Ctrl-C, then try again.")
        if c and self.pid("cococode") and (c[1] != VERSION or c[2] != self.conf["model"]): self.kill("cococode")
        self.start_server(); self.log("Ready. On the CoCo: RUN\"COCOCODE\"")
    def stop(self):
        """stops what was started from here, and nothing else"""
        return [n for n in ("cococode", "tnfs", "ollama") if self.kill(n)]

def main():
    a = argparse.ArgumentParser(description=__doc__.split("\n")[0]); g = a.add_mutually_exclusive_group(required=True)
    for x in ("status", "setup", "stop"): g.add_argument("--" + x, action="store_true")
    a.add_argument("--yes", action="store_true", help="fetch what is missing without asking"); a = a.parse_args(); last = [None]
    def progress(w, p):
        w = re.sub(r":.*", "", w) + (f" {int(p * 20) * 5}%" if p is not None else "")
        if w != last[0]: last[0] = w; print("  " + w, flush=True)
    e = Engine(lambda m: print(m, flush=True), progress)
    if a.status:
        for k, p in e.status().items(): print(f"{k:7} {p.state:5} {p.text}")
    elif a.stop: print("Stopped: " + (", ".join(e.stop()) or "nothing was running"))
    else:
        for w, n, f in e.to_fetch(): print(f"To fetch: {w}, {gb(n)}, from {f}")
        if e.to_fetch() and not a.yes and input("Go on? (y/n) ").lower()[:1] != "y": return
        try: e.setup()
        except Failed as x: sys.exit(str(x))
if __name__ == "__main__": main()
