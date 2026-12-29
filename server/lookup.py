"""lookup.py -- finds what the model should read before it writes: cards from knowledge.txt, tested programs from
examples.txt like the one asked for, and passages of the manual (manuals/*.txt, if they are there)."""
import collections, functools, glob, math, os, re
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
Card = collections.namedtuple("Card", "title keys text code")
Example = collections.namedtuple("Example", "asks code")
STOP = set("a an the to of and or is it in on for with that this my me i you write make create program want please can do does how what use using need so then coco basic code be at by from as some show have has will would should add change give let get put new one up so them they their its into when".split())
SAME = {"picture": "graphics draw", "image": "graphics draw", "drawing": "draw", "sprite": "get put animation", "animate": "animation", "animated": "animation", "song": "play music", "tune": "play music", "sing": "play music", "beep": "sound", "noise": "sound",
        "keyboard": "key", "keys": "key", "arrows": "arrow key", "dice": "random dice", "roll": "random dice", "pick": "random", "database": "record file", "store": "file save", "remember": "file save", "saves": "file save", "highscore": "high score file", "spaceship": "shoot game",
        "invaders": "shoot alien game", "snake": "arrow key game", "pong": "bounce paddle ball game", "breakout": "bounce paddle ball game", "maze": "game arrow", "quiz": "data question", "trivia": "data question", "flashcards": "data question", "house": "draw line box", "flag": "draw line box color", "chart": "graph line box",
        "sorted": "sort", "alphabetical": "sort string", "clock": "timer time", "stopwatch": "timer", "countdown": "timer count", "wait": "delay", "faster": "speed", "slower": "delay speed", "adventure": "adventure room", "text": "print text", "colour": "color", "colors": "color", "colored": "color", "blackjack": "shuffle cards", "poker": "shuffle cards", "joysticks": "joystick"}

def words(s):
    out = []
    for w in re.findall(r"[a-z][a-z0-9]*\$?|\?[a-z/0]{2}", s.lower()):
        if w in STOP: continue
        out.append(w)
        if w in SAME: out += SAME[w].split()
        if w.endswith("ing") and len(w) > 5: out.append(w[:-3])
        elif w.endswith("s") and len(w) > 3: out.append(w[:-1])
    return out

@functools.lru_cache(None)
def cards():
    out = []
    for l in open(os.path.join(HERE, "knowledge.txt"), encoding="utf-8"):
        l = l.rstrip("\n")
        if l.startswith("#") or not l: continue
        if l.startswith("= "): t, _, k = l[2:].partition("|"); out.append([t.strip(), k.strip(), "", ""])
        elif l.startswith("    "): out[-1][3] += l.strip() + "\n"
        else: out[-1][2] += l + "\n"
    return [Card(*c) for c in out]

@functools.lru_cache(None)
def examples():
    out = []
    p = os.path.join(HERE, "examples.txt")
    for l in open(p, encoding="utf-8") if os.path.exists(p) else []:
        l = l.rstrip("\n")
        if l.startswith("#") or not l: continue
        if l.startswith("= "): out.append([l[2:].split(" / "), ""])
        else: out[-1][1] += l + "\n"
    return [Example(*e) for e in out]

@functools.lru_cache(None)
def passages():
    """the manual's prose, page by page; listings are left out, for the scan garbled them"""
    out = []
    for f in sorted(glob.glob(os.path.join(os.environ.get("COCOCODE_MANUALS", os.path.join(ROOT, "manuals")), "*.txt"))):
        for i, page in enumerate(open(f, encoding="utf-8", errors="replace").read().split("\f")):
            keep = [re.sub(r"\s+", " ", l).strip() for l in page.split("\n")]
            keep = [l for l in keep if len(l) > 25 and not re.match(r"\d", l) and sum(c.isalpha() or c == " " for c in l) > .85 * len(l)]
            t = " ".join(keep)
            if len(t) > 300: out.append((os.path.basename(f)[:-4], i, t[:900]))
    return out

class Index:
    """BM25"""
    def __init__(self, docs):
        self.tf = [collections.Counter(d) for d in docs]; self.n = [max(1, len(d)) for d in docs]; self.avg = sum(self.n) / max(1, len(docs))
        df = collections.Counter(w for t in self.tf for w in t); self.idf = {w: math.log(1 + (len(docs) - c + .5) / (c + .5)) for w, c in df.items()}
    def score(self, q):
        return [sum(self.idf[w] * t[w] * 2.2 / (t[w] + 1.2 * (.25 + .75 * n / self.avg)) for w in set(q) if w in t) for t, n in zip(self.tf, self.n)]
    def top(self, q, k, floor=0.0):
        s = self.score(q); o = sorted(range(len(s)), key=lambda i: -s[i])[:k]; return [(i, s[i]) for i in o if s[i] > floor]

@functools.lru_cache(None)
def _ci(): return Index([words(c.title) * 3 + words(c.keys) * 3 + words(c.text) for c in cards()])
@functools.lru_cache(None)
def _ei(): return Index([[w for a in e.asks for w in words(a)] for e in examples()])
@functools.lru_cache(None)
def _pi(): return Index([words(t) for _, _, t in passages()])

def find_cards(q, k=3): return [cards()[i] for i, _ in _ci().top(words(q), k, 1.0)]
def find_examples(q, k=1): return [(examples()[i], s) for i, s in _ei().top(words(q), k, 2.5)]
def find_passages(q, k=1): return [passages()[i] for i, _ in _pi().top(words(q), k, 3.0)] if passages() else []
