"""lessons.py -- makes build/lessons.jsonl, what the small model is trained on.  Nothing goes in that the ROMs have not run.

  new     requests -> programs: server/examples.txt, cocogpt's programs with other numbers, the cards' samples
  manual  the Extended Color BASIC manual's own listings, where the scan can be read well enough to run
  change  a program and a change in words -> only the lines that change
  fix     a program broken on purpose, with what the ROM says -> the line put right
  words   what a BASIC word does, from the cards"""
import json, os, random, re, sys
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); sys.path[:0] = [ROOT + "/server", ROOT + "/test"]
import basic, brain, lookup
R = random.Random(6809); out = []; count = {}
def ok(p, sec=8): return not basic.check(p, sec)[0]
def add(kind, msgs, answer):
    if sum(len(m["content"]) for m in msgs) + len(answer) > 4200: return
    out.append({"kind": kind, "messages": msgs, "answer": answer}); count[kind] = count.get(kind, 0) + 1
def new(ask, p, kind="new"): add(kind, brain.messages("new", ask, {}, style="short"), basic.listing(p) + "```")
def change(p, ask, new_lines, problems=None):
    q = basic.merge(p, new_lines)
    if q == p or not ok(q): return False
    a = "".join(f"{n} {t}".rstrip() + "\n" for n, t in sorted(new_lines.items()))
    add("fix" if problems else "change", brain.messages("change", ask, p, style="short", problems=problems), a + "```"); return True
WAYS = ["write {}", "{}", "make {}", "i want {}", "write me {}", "create {}", "can you write {}", "please make {}", "i would like {}"]
def say(a, i=None):
    noun = re.match(r"(?:a|an|the|some|my|random)\b", a)
    return R.choice(WAYS).format(a) if noun else R.choice(["{}", "write a program to {}", "a program to {}", "make it {}"][:3]).format(a)

programs = [(e.asks, basic.parse(e.code)) for e in lookup.examples()]
for asks, p in programs:
    for a in R.sample(asks, min(3, len(asks))): new(say(a), p)
for c in lookup.cards():
    if c.code: new(R.choice(["show me how to use {}", "a short example of {}", "demonstrate {}"]).format(c.title.lower()), basic.parse(c.code))
W = os.path.expanduser("~/cocogpt/writer")
if os.path.isdir(W):
    sys.path.insert(0, W); import programs as cg
    names = ["black", "green", "yellow", "blue", "red", "white", "cyan", "magenta", "orange"]; texts = ["GO COCO", "MERRY CHRISTMAS", "HI MOM", "RADIO SHACK", "I LOVE BASIC"]
    for k in cg.KINDS:
        qs = [q for q in k.things + k.acts if re.search(r"\{\d\}", q)]
        for q in R.sample(qs, min(3, len(qs))):
            v = [R.randint(1, 8) if a.color else min(a.hi, max(a.lo, int(a.default * R.uniform(.4, 2.5)) or 1)) for a in k.args]; use = {int(d) for d in re.findall(r"\{(\d)\}", q)}
            v = [x if i + 1 in use else a.default for i, (x, a) in enumerate(zip(v, k.args))]; t = R.choice(texts) if k.name != "HANGMAN" else "HAH"
            for i, (x, a) in enumerate(zip(v, k.args)): q = q.replace("{%d}" % (i + 1), names[x] if a.color else str(x))
            p = basic.parse(cg.render(k, v, [t]))
            if ok(p): new(say(re.sub(r"\{\w\}", lambda m: t if m[0] in ("{A}", "{B}") else "", q).lower().strip()), p)

# ---- the manual's listings: undo what the scanner does to code, keep what runs
def unscan(l):
    l = l.strip().replace("“", '"').replace("”", '"').replace("·", "-").replace("~", "-")
    m = re.match(r"([0-9SOIl]{1,5})\s+(.*)$", l)
    if not m: return None
    n = m[1].replace("S", "5").replace("O", "0").replace("I", "1").replace("l", "1"); s = m[2]
    for a, b in [(r"\bGO[TI]?[O0]\b|\bCOTO\b|\bGOlO\b|\bGala\b", "GOTO"), (r"\bCOSUB\b|\bGOSUS\b", "GOSUB"), (r"\bPMO[OD]E\b", "PMODE"), (r"\bPC[lI]S\b", "PCLS"), (r"\bC[lI]S\b", "CLS"), (r"\bRN[O0D]\s*\(", "RND("), (r"\bPR[I1l]NT\b", "PRINT"), (r"\bNEX[TI]\b", "NEXT"), (r"\bSCREEN\s*(\d)\s*[t.,]\s*(\d)", r"SCREEN \1,\2"),
                 (r"\bFDR\b|\bFOR(?=[A-Z]\s*=)", "FOR "), (r"\bL[I1l]NE\b", "LINE"), (r"\bC[I1l]RCLE\b", "CIRCLE"), (r"\bS[O0]UND\b", "SOUND"), (r"\bINKEYS\b", "INKEY$"), (r"\b([A-Z])S\s*=", r"\1$="), (r"(PLAY|DRAW|INPUT|READ)\s+([A-Z])S\b", r"\1 \2$"), (r"(\d)\s*\.\s*(\d)", r"\1,\2")]: s = re.sub(a, b, s)
    return int(n), basic.clean(s).strip()
f = ROOT + "/manuals/extended-color-basic.txt"; seen = set()
for page in open(f, encoding="utf-8", errors="replace").read().split("\f") if os.path.exists(f) else []:
    p = {}; before = ""; last = -1; prose = ""
    def close():
        if len(p) >= 4:
            q, _ = basic.tidy(p); key = basic.listing(q)
            if key not in seen and ok(q, 20): seen.add(key); new(before or "a sample program", q, "manual")
    for l in page.split("\n") + ["."]:
        x = unscan(l)
        if x and x[0] < 9000 and x[0] > last and len(x[1]) > 1: p[x[0]] = x[1]; last = x[0]; before = before or prose
        elif l.strip():
            if len(p) >= 4: close(); p = {}; last = -1; before = ""
            elif x is None or x[0] <= last: p = {}; last = -1; before = ""
            if x is None and len(l.strip()) > 20: prose = re.sub(r"\s+", " ", l).strip(" :.")[:90].lower()

# ---- changes, made by rule and tried
COL = {1: "green", 2: "yellow", 3: "blue", 4: "red", 5: "buff", 6: "cyan", 7: "magenta", 8: "orange"}
def edits(p):
    ns = sorted(p); L = []
    code = {n: "".join(s if k == "c" else "" for k, s in basic.segments(p[n])) for n in ns}
    for n in ns:
        m = re.search(r"FOR (\w+)=1 TO (\d+)(?!\d)", p[n])
        if m and int(m[2]) > 2: v = int(m[2]) + R.choice([5, 10, -1, 2]); v = max(2, v); L.append((R.choice([f"make the loop in line {n} go to {v}", f"do it {v} times instead of {m[2]}", f"change {m[2]} to {v}"]), {n: p[n].replace(m[0], f"FOR {m[1]}=1 TO {v}")}))
        m = re.search(r'PRINT (@[^"]*)?"([A-Z ]{5,20})"', p[n])
        if m: t = R.choice(["HELLO FRIEND", "WELL DONE", "COLOR COMPUTER", "PRESS ON", "HERE WE GO"]); L.append((R.choice([f'say "{t.lower()}" instead of "{m[2].strip().lower()}"', f"change {m[2].strip().lower()} to {t.lower()}"]), {n: p[n].replace(m[2], t)}))
        m = re.search(r"CIRCLE ?(\([^)]*\)),(\d+),(\d)", p[n])
        if m and m[3] in "1234": c = R.choice([x for x in (2, 3, 4) if str(x) != m[3]]); L.append((R.choice([f"make the circle {COL[c]}", f"draw the circle in {COL[c]}"]), {n: p[n].replace(m[0], f"CIRCLE{m[1]},{m[2]},{c}")})); r = int(m[2]) + 20; L.append(("make the circle bigger", {n: p[n].replace(m[0], f"CIRCLE{m[1]},{r},{m[3]}")}))
        m = re.search(r"SOUND (\d+),(\d+)", p[n])
        if m: L.append((R.choice(["make the sound higher", "use a higher tone"]), {n: p[n].replace(m[0], f"SOUND {min(250, int(m[1]) + 50)},{m[2]}")})); L.append(("make the sound longer", {n: p[n].replace(m[0], f"SOUND {m[1]},{int(m[2]) * 3}")}))
        m = re.search(r"SET ?\((\w+,\w+),([1-8])\)", p[n])
        if m: c = R.choice([x for x in range(1, 9) if str(x) != m[2]]); L.append((R.choice([f"make it {COL[c]}", f"change the color to {COL[c]}"]), {n: p[n].replace(m[0], f"SET({m[1]},{c})")}))
        if re.fullmatch(r"SOUND \d+,\d+(:SOUND \d+,\d+)*", p[n]) and not any(re.search(rf"(GOTO|THEN|GOSUB|ELSE) ?{n}\b", code[k]) for k in ns): L.append((R.choice(["take out the sound", "no sound please", f"delete line {n}"]), {n: ""}))
        m = re.search(r"T=1 TO (\d+)", p[n])
        if m and int(m[1]) >= 20: L.append((R.choice(["slow it down", "make it slower"]), {n: p[n].replace(m[0], f"T=1 TO {int(m[1]) * 2}")})); L.append((R.choice(["make it faster", "speed it up"]), {n: p[n].replace(m[0], f"T=1 TO {int(m[1]) // 2}")}))
    f = ns[0]
    if f >= 10: t = R.choice(["MY PROGRAM", "BY ANN", "VERSION 2", "FOR DAD"]); L.append((R.choice([f"add a remark at the top that says {t.lower()}", f"put a rem {t.lower()} at the start"]), {f - 5: "REM " + t}))
    m = re.match(r"CLS(?!\d| ?\d)", p[f]); 
    if m: t = R.choice(["WELCOME", "MY GAME", "COCO FUN"]); L.append((f"put a title {t.lower()} at the top", {f + 5: f'PRINT TAB({(32 - len(t)) // 2});"{t}":PRINT'})); c = R.choice([3, 4, 6, 8]); L.append((f"start with a {COL[c]} screen", {f: "CLS " + str(c) + p[f][3:]}))
    e = ns[-1]; allc = " ".join(code.values())
    r = basic.run(p, 8)
    if r.status == "ended" and not re.search(r"\b(END|RETURN|DATA|STOP)\b", allc) and "PMODE" not in allc:
        L.append((R.choice(["ask if i want to play again", "let me run it again at the end", "ask to go again"]), {e + 10: 'INPUT "AGAIN (Y/N)";Z$', e + 20: f'IF LEFT$(Z$,1)="Y" THEN {f}'})) if "DIM" not in allc and "CLEAR" not in allc else None
        L.append((R.choice(["beep when it is done", "make a sound at the end", "add a sound at the end"]), {e + 10: "SOUND 150,3"})); L.append((R.choice(["repeat it forever", "start over when it finishes", "make it loop"]), {e + 10: "GOTO " + str(f)})) if "DIM" not in allc and "CLEAR" not in allc else None
        L.append(("wait for a key at the end", {e + 10: f'IF INKEY$="" THEN {e + 10}'})); L.append(("play a little tune at the end", {e + 10: 'PLAY "T4O3CEGO4C"'}))
    return L
pool = [p for _, p in programs if len(basic.listing(p)) < 1500] + [basic.parse(c.code) for c in lookup.cards() if c.code]
for p in pool:
    L = [x for x in edits(p) if x]; R.shuffle(L); n = 0
    for ask, d in L:
        n += change(p, ask, d)
        if n == 3: break
# ---- faults
def faults(p):
    n = R.choice(sorted(p)); t = p[n]; o = []
    for a, b in [("PRINT", "PRNT"), ("THEN", "TEHN"), ("GOTO", "GOTTO"), ("INPUT", "INPT"), ("NEXT", "NXT"), ("),", ","), ("RND(", "RANDOM("), (",PSET", ""), ("CIRCLE(", "CIRCLE "), (";\"", "\""), ("SOUND", "BEEP"), ("INKEY$", "INKEY"), ("DIM ", "DIMM ")]:
        if a in t: o.append((n, t.replace(a, b, 1)))
    m = re.search(r"(GOTO|THEN) ?(\d+)", t)
    if m: o.append((n, t.replace(m[0], f"{m[1]} {int(m[2]) + 3}")))
    m = re.search(r"SOUND (\d+)", t)
    if m: o.append((n, t.replace(m[0], "SOUND 0")))
    return o
for p in pool * 2:
    for n, t in R.sample(x, 1) if (x := faults(p)) else []:
        q = dict(p); q[n] = t; bad, r = basic.check(q, 8)
        if bad and any(b[0] == n for b in bad): change(q, "", {n: p[n]}, bad)
for c in lookup.cards():
    m = [{"role": "system", "content": brain.ASK}, {"role": "user", "content": "Question: " + R.choice(["how do i use {}?", "tell me about {}", "explain {}"]).format(c.title.lower())}]; add("words", m, c.text.strip()[:700])
# nothing the bench asks may be in here
import bench
asked = {a for a, _ in bench.NEW} | {a for _, a, _ in bench.CHG}; assert not [x for x in out if any(a in x["messages"][-2 if x["messages"][-1]["role"] == "assistant" else -1]["content"] for a in asked)]
R.shuffle(out)
with open(ROOT + "/build/lessons.jsonl", "w") as f:
    for x in out: f.write(json.dumps(x) + "\n")
print(len(out), "lessons", count)
