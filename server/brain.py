"""brain.py -- asks the model (through Ollama) for BASIC, and does not believe it until the ROMs have run it.

write(): request -> prompt with reference cards, a tested example and the program as it stands -> the model's lines
-> merged as BASIC would -> tidied, linted, RUN on an emulated CoCo -> what is wrong goes back to the model."""
import json, re, urllib.error, urllib.request
import basic, lookup

RULES = """You write programs for the Tandy TRS-80 Color Computer 2 in Extended Color BASIC with Disk BASIC.
Rules:
- Every line starts with a number: 10, 20, 30. Capitals only. No blank lines. Statements on a line are joined with colons.
- Variables are one or two letters (X, SC, A$). Never a name with a BASIC word inside, such as SCORE, TOTAL or NOTE.
- IF ... THEN ... ELSE is on one line. There is no END IF, WHILE, DO, SELECT, SUB, LOCATE, SWAP, MOD, RANDOMIZE, SLEEP or BEEP. Loop with FOR/NEXT or IF and GOTO.
- RND(6) is a whole number 1 to 6. RND(0) is a fraction. Begin games with X=RND(-TIMER).
- The text screen is 32 by 16: PRINT@row*32+column,"TEXT"; with 0 to 511. CLS clears.
- Keys: A$=INKEY$. Up CHR$(94), down CHR$(10), left CHR$(8), right CHR$(9).
- Blocks on the text screen: SET(0-63,0-31,color 0-8), RESET, after CLS0.
- Graphics: PMODE 4,1:PCLS:SCREEN 1,1 (2 colors, 0 and 5) or PMODE 3,1:PCLS 1:SCREEN 1,0 (4 colors: 1 green 2 yellow 3 blue 4 red). X 0-255, Y 0-191. COLOR f,b. LINE(X,Y)-(X,Y),PSET then ,B box or ,BF filled. CIRCLE(X,Y),R,color. PAINT(X,Y),color,border. DRAW "BM10,20U5R5". Finish with a line that waits: 200 IF INKEY$="" THEN 200
- Sound: SOUND tone 1-255,length. PLAY "T4O3L4CDE". A whole tune is 2 to 8 PLAY lines.
- Put END before subroutines. DIM arrays above 10. CLEAR 1000 first when many strings are kept."""
SHORT = "You write programs for the TRS-80 Color Computer 2 in Extended Color BASIC. Answer with numbered lines only."
ASK = "You are a friendly expert on the TRS-80 Color Computer 2 and its Extended Color BASIC. Answer in plain text, no markdown, in a few short sentences, from the reference given. If you are not sure, say so."
CHANGE = "Write only the lines that change or are new, each with its number. A new line replaces the old one with the same number; a number alone deletes that line. Do not repeat lines that stay the same."

# two worked changes, shown to the big model before every change; they stay in Ollama's cache, so they cost no time
SHOWN = [("""10 CLS:X=RND(-TIMER)
20 N=RND(100)
30 INPUT "GUESS";G
40 IF G<N THEN PRINT "TOO LOW":GOTO 30
50 IF G>N THEN PRINT "TOO HIGH":GOTO 30
60 PRINT "RIGHT!"
""", "count the tries and let me quit by typing 0", """20 N=RND(100):T=0
35 IF G=0 THEN PRINT "BYE":END
37 T=T+1
60 PRINT "RIGHT! TRIES:";T
"""), ("""10 PMODE 4,1:PCLS:SCREEN 1,1
20 CIRCLE(128,96),50
30 SOUND 100,5
40 IF INKEY$="" THEN 40
""", "make the circle red and bigger and take out the sound", """10 PMODE 3,1:PCLS 1:SCREEN 1,0
20 CIRCLE(128,96),80,4
30
""")]

class Stop(Exception): pass

class Model:
    def __init__(self, name, url="http://127.0.0.1:11434", style=None, threads=None):
        self.name, self.url = name, url.rstrip("/"); self.style = style or ("short" if "cococode" in name else "full"); self.threads = threads
    def stream(self, messages, limit=900, temperature=0.2, stop=None):
        o = {"num_predict": limit, "temperature": temperature, "num_ctx": 6144, "repeat_penalty": 1.0, "top_p": 0.9}
        if stop: o["stop"] = stop
        if self.threads: o["num_thread"] = self.threads
        req = urllib.request.Request(self.url + "/api/chat", json.dumps({"model": self.name, "messages": messages, "stream": True, "keep_alive": "60m", "options": o}).encode(), {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=900) as r:
                for l in r:
                    if not l.strip(): continue
                    d = json.loads(l)
                    if "error" in d: raise RuntimeError(d["error"])
                    t = d.get("message", {}).get("content", "")
                    if t: yield t
                    if d.get("done"): return
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"model {self.name} is not installed" if e.code == 404 else f"Ollama says {e}") from None
        except urllib.error.URLError: raise RuntimeError("Ollama is not running on the PC") from None

# ---- what is being asked -----------------------------------------------------------------------
NEWISH = re.compile(r"^(?:(?:please|now|ok|can you|could you|i want you to|i need you to)\s+)*(?:write|create|build|generate|code|design|program)\s+(?:me\s+|us\s+)?(?:a|an|another|some|the)\b"
                    r"|^(?:(?:please|now|can you|could you)\s+)*(?:make|give|show|do|i want|i need|i'd like|let's play)\s+(?:me\s+|us\s+)?(?:a|an|another)\s+(?:\S+\s+){0,6}?(?:program|game|quiz|calculator|simulator|demo|drawing|picture|song|animation|adventure|editor|clock|timer)\b|\bnew program\b", re.I)
ADDING = re.compile(r"^(?:\S+\s+){0,4}?(?:line|title|sound|score|border|instruction|delay|comment|menu|option|message|routine|subroutine|color|high score)\b", re.I)
QUESTION = re.compile(r"^(?:what|why|how|when|where|who|which|is|are|does|do|did|explain|describe|tell me)\b", re.I)
def kind(text, program):
    t = text.strip()
    if QUESTION.match(t) and not re.match(r"^(?:how about|what if|why don't|why not)\b", t, re.I): return "question"
    if not program: return "new"
    m = NEWISH.match(t) or re.search(r"\bnew program\b", t, re.I)
    if m:
        rest = re.sub(r"^.*?\b(?:a|an|another|some|the)\b\s*", "", t, count=1, flags=re.I)
        if not ADDING.match(rest) or re.search(r"\b(?:program|game|quiz)\b", rest, re.I): return "new"
    return "change"

def reference(q, cards=3, example=True, skip=None, limit=1500):
    out = ""
    for c in lookup.find_cards(q, cards):
        t = f"{c.title}: {c.text}{c.code}\n"
        if len(out) + len(t) <= 3200: out += t
    if example:
        for e, s in lookup.find_examples(q, 2):
            if skip is not None and e.code == skip: continue
            if len(e.code) <= limit: out += f"A tested program, \"{e.asks[0]}\":\n{e.code}\n"; break
    return out

def messages(what, text, program, log=(), style="full", problems=None, ref=None):
    """the conversation for the model; training (train/lessons.py) uses the very same"""
    src = basic.listing(program) if program else ""
    if what == "question":
        u = (f"Reference:\n{reference(text, 3, False)}\n" if style == "full" or True else "")
        for f, i, t in lookup.find_passages(text, 1): u += f"From the manual: {t}\n\n"
        if src: u += f"The user's program:\n{src[:3000]}\n"
        return [{"role": "system", "content": ASK}, *log, {"role": "user", "content": u + "Question: " + text}]
    full = style == "full"
    u = ""
    if full and not problems:
        r = reference(text + (" " + " ".join(re.findall(r"PMODE|SET\(|OPEN|PLAY|DRAW", src)) if what == "change" else ""), 2 if what == "change" else 3, what == "new") if ref is None else ref
        if r: u += "Reference:\n" + r + "\n"
    if src and what != "new": u += f"The program now:\n{src}\n"
    if problems:
        if full:
            c = lookup.find_cards(" ".join(w for _, w in problems) + " " + " ".join(program.get(n, "") for n, _ in problems), 2)
            u = "Reference:\n" + "".join(f"{x.title}: {x.text}" for x in c) + "\n" + u
        u += "These lines are wrong:\n" + "".join(f"line {n}: {w}\n" if n else f"{w}\n" for n, w in problems[:6]) + "Correct them. " + CHANGE
    elif what == "change": u += color_hint(text) + f"Change it: {text}\n" + CHANGE
    else: u += color_hint(text) + f"Write a program: {text}"
    if full and what == "change":
        log = [m for a, b, c in SHOWN for m in ({"role": "user", "content": f"The program now:\n{a}\nChange it: {b}\n{CHANGE}"}, {"role": "assistant", "content": f"```basic\n{c}```"})]
    return [{"role": "system", "content": RULES if full else SHORT}, *log, {"role": "user", "content": u}, {"role": "assistant", "content": "```basic\n"}]

COLORS = dict(BLACK=0, GREEN=1, YELLOW=2, BLUE=3, RED=4, WHITE=5, BUFF=5, CYAN=6, MAGENTA=7, PURPLE=7, PINK=7, ORANGE=8)
def color_hint(text):
    """the numbers of the colors that are named: models mix them up"""
    c = [w for w in dict.fromkeys(re.findall(r"[A-Z]+", text.upper())) if w in COLORS]
    return "Color numbers: " + ", ".join(f"{w.lower()} {COLORS[w]}" for w in c) + ".\n" if c else ""

def going_round(done):
    """is the model writing the same few statements over and over? done: the statements so far"""
    t = [re.sub(r"^[A-Z]+\d*\$?=", "", x) for x in done]
    return len(t) >= 18 and sum(len(x) > 9 and t.count(x) > 2 for x in t[-12:]) >= 9

# ---- writing -----------------------------------------------------------------------------------
def lines_of(model, msgs, show, limit, stopped):
    """streams the model's lines through show(line); returns its text"""
    text = cur = ""; seen = {}; done = []; back = 0; last = -1
    for t in model.stream(msgs, limit, stop=["```\n", "\n```"]):
        if stopped(): raise Stop
        text += t; cur += t
        while "\n" in cur:
            l, cur = cur.split("\n", 1)
            p = basic.parse(l)
            for n, s in p.items():
                show(f"{n} {s}".rstrip())
                if seen.get(n) == s and s: back += 1
                if n <= last: back += 1
                seen[n] = s; last = n; done.append(s)
        if going_round(done): return "".join(f"{n} {s}\n" for i, (n, s) in enumerate(sorted(seen.items())) if s not in done[:i] and re.sub(r"^[A-Z]+\d*\$?=", "", s) not in [re.sub(r"^[A-Z]+\d*\$?=", "", x) for x in done[:i]])
        if back > 4 or len(text) > 9000: break                # going round in circles
    p = basic.parse(cur)
    for n, s in p.items(): show(f"{n} {s}".rstrip())
    return text

def numbered(text):
    """gives numbers to a program that came without"""
    p = basic.parse(text)
    ls = [l for l in text.split("\n") if l.strip() and not l.strip().startswith("```")]
    if len(p) >= max(1, len(ls) // 3): return p
    return {10 * (i + 1): basic.clean(l).strip() for i, l in enumerate(ls)}

def hold_picture(p, r):
    """a picture vanishes when the program ends: add the line that waits for a key"""
    code = " ".join("".join(x for k, x in basic.segments(t) if k == "c") for t in p.values())
    if r.status == "ended" and re.search(r"SCREEN\s*1", code) and "INKEY$" not in code and not re.search(r"\b(END|RETURN|STOP|SCREEN\s*0)\b", code):
        n = max(p) // 10 * 10 + 10; q = dict(p); q[n] = f'IF INKEY$="" THEN {n}'; return q
    return p

def write(model, text, program, show, say, log=(), stopped=lambda: False, rounds=3, what=None):
    """returns (program, problems, result, what).  show(line) gets each line as it is written, say(words) the news"""
    what = what or kind(text, program)
    raw = lines_of(model, messages(what, text, program, log, model.style), show, 1500 if what == "new" else 700, stopped)
    got = numbered(raw) if what == "new" else basic.parse(raw)
    if not got: return program, [(0, "the model wrote no program lines")], None, what
    p = basic.merge({} if what == "new" else program, got)
    if not p: return program, [(0, "that would delete the whole program")], None, what
    best = None
    for i in range(rounds + 1):
        q, notes = basic.tidy(p)
        bad, r = basic.check(q)
        if not bad:
            h = hold_picture(q, r)
            if h != q: q = h
        if best is None or len(bad) < len(best[1]) or (bad and best[1] and r.error is None and best[2].error): best = (q, bad, r)
        if not bad or i == rounds: break
        if stopped(): raise Stop
        say(f"Testing: {'line ' + str(bad[0][0]) + ', ' if bad[0][0] else ''}{bad[0][1].split('  [')[0]}. Fixing...")
        fix = basic.parse(lines_of(model, messages("change", text, q, (), model.style, bad), show, 400, stopped))
        n = basic.merge(q, fix)
        if n == q or not n: break
        p = n
    return best[0], best[1], best[2], what
