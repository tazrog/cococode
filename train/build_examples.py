"""Makes server/examples.txt: the tested programs of cocogpt/writer/programs.txt, if that is here, and more_programs.txt.
Every one is run on the ROMs; one that stops with an error is left out and named."""
import os, re, sys
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); sys.path.insert(0, ROOT + "/server")
import basic
COLORS = ["black", "green", "yellow", "blue", "red", "white", "cyan", "magenta", "orange"]
out = []; bad = 0
def add(asks, code):
    global bad
    p = basic.parse(code); q, notes = basic.tidy(p); problems, r = basic.check(p, 60)
    if q != p: print("tidy changed", asks[0], notes, [(p[n], q[n]) for n in p if p[n] != q[n]]); bad += 1
    if problems: print("LEFT OUT", asks[0], problems); bad += 1; return
    out.append("= " + " / ".join(asks) + "\n" + basic.listing(p))
for l in open(HERE + "/more_programs.txt").read().split("\n= ")[1:]:
    a, c = l.split("\n", 1); add(a.split(" / "), c)
mine = len(out)
W = os.path.expanduser("~/cocogpt/writer")
if os.path.isdir(W):
    sys.path.insert(0, W); import programs
    for k in programs.KINDS:
        d = {f"{{{i + 1}}}": COLORS[a.default] if a.color else str(a.default) for i, a in enumerate(k.args)}
        def say(q, d=d):
            for x, y in d.items(): q = q.replace(x, y)
            return re.sub(r"\{\w\}", "hello coco", q).lower()
        asks = []
        for q in k.things[:4] + k.acts[:4]:
            if say(q) not in asks: asks.append(say(q))
        add(asks, programs.render(k, None, ["HELLO COCO"] if k.name != "HANGMAN" else ["HAH"]))
open(ROOT + "/server/examples.txt", "w").write("# made by train/build_examples.py\n" + "\n".join(out))
print(len(out), "examples,", mine, "new;", bad, "complaints")
