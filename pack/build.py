"""build.py -- makes dist/CocoCode-VERSION.run, one file that installs everything of ours."""
import hashlib, io, os, re, subprocess, sys, tarfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); os.chdir(ROOT); V = re.search(r'VERSION = "(.*?)"', open("app/setup.py").read())[1]
assert f'VERSION = "{V}"' in open("server/cococode.py").read(), "app/setup.py and server/cococode.py have different versions"
files = ["README.md", "Makefile", "NOTICES.md", "LICENSE", "LICENSES/GPL-3.0.txt"]
for d, end in (("app", ("",)), ("server", (".py", ".txt", ".c", ".sh")), ("coco", (".c", ".h", ".a", ".bas", ".md", "Makefile"))):
    for a, _, fs in os.walk(d):
        files += [os.path.join(a, f) for f in fs if "__pycache__" not in a and f.endswith(end)]
def clean(i): i.uid = i.gid = 0; i.uname = i.gname = ""; i.mtime = 1766000000; i.mode = 0o755 if i.mode & 0o100 or i.isdir() else 0o644; return i
b = io.BytesIO()
with tarfile.open(fileobj=b, mode="w:gz", compresslevel=9) as t:
    for f in sorted(files): t.add(f, f, filter=clean)
    t.add("build/template.bin", "build/template.bin", filter=clean); t.add("build/cocorun-static", "build/cocorun", filter=clean); i = tarfile.TarInfo(".cococode-app"); i.size = len(V) + 1; t.addfile(i, io.BytesIO((V + "\n").encode()))
    for i in t.getmembers(): assert not re.search(r"manual|\.rom$|state/|\.dsk$|models/", i.name, re.I), i.name
b = b.getvalue(); h = open("pack/head.sh").read(); h = h.replace("@VERSION@", V).replace("@SHA@", hashlib.sha256(b).hexdigest()); h = h.replace("@SKIP@", str(h.count("\n") + 1))
home = os.path.expanduser("~").encode()
for f in files:
    if home in open(f, "rb").read(): sys.exit(f"{f} names {home.decode()}")
os.makedirs("dist", exist_ok=True); o = f"dist/CocoCode-{V}.run"; open(o, "wb").write(h.encode() + b); os.chmod(o, 0o755); print(o, f"{os.path.getsize(o) / 1e6:.1f} MB, {len(files) + 3} files")
