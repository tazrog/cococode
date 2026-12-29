"""basic.py -- what the server knows about Color BASIC programs without asking the model.

A program is a dict {line number: text}.  parse() reads one out of whatever the model wrote, tidy() repairs the
usual slips of a model that learned other BASICs, lint() lists what is still wrong, run() tries it on the CoCo's
own ROMs (cocorun.c), detoken() reads a program SAVEd without ,A."""
import collections, os, re, subprocess
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
ROMS = os.environ.get("COCO_ROMS", os.path.expanduser("~/CoCo Nano profiles/ROMS/COCO2"))
RUNNER = os.path.join(ROOT, "build", "cocorun")
MAXLINE = 240

# the ROMs' own words, in token order from $80 (statements) and $FF80 (functions)
WORDS = """FOR GO REM ' ELSE IF DATA PRINT ON INPUT END NEXT DIM READ RUN RESTORE RETURN STOP POKE CONT LIST CLEAR NEW CLOAD
CSAVE OPEN CLOSE LLIST SET RESET CLS MOTOR SOUND AUDIO EXEC SKIPF TAB( TO SUB THEN NOT STEP OFF + - * / ^ AND OR > = < DEL EDIT
TRON TROFF DEF LET LINE PCLS PSET PRESET SCREEN PCLEAR COLOR CIRCLE PAINT GET PUT DRAW PCOPY PMODE PLAY DLOAD RENUM FN USING
DIR DRIVE FIELD FILES KILL LOAD LSET MERGE RENAME RSET SAVE WRITE VERIFY UNLOAD DSKINI BACKUP COPY DSKI$ DSKO$ DOS""".split()
FUNCS = """SGN INT ABS USR RND SIN PEEK LEN STR$ VAL ASC CHR$ EOF JOYSTK LEFT$ RIGHT$ MID$ POINT INKEY$ MEM ATN COS TAN EXP FIX LOG
POS SQR HEX$ VARPTR INSTR TIMER PPOINT STRING$ CVN FREE LOC LOF MKN$ AS""".split()
KEY = set(WORDS + FUNCS) - set("+ - * / ^ > = < '".split()) | {"TAB", "GOTO", "GOSUB", "LOADM", "SAVEM", "CLOADM", "CSAVEM"}
ALPHA = sorted((w for w in KEY if w[0].isalpha() and w != "TAB("), key=len, reverse=True)
# words of other BASICs, and what to say about them
FOREIGN = {
 "WHILE": "There is no WHILE; use IF and GOTO", "WEND": "There is no WEND; use GOTO", "DO": "There is no DO loop; use IF and GOTO", "LOOP": "There is no LOOP; use GOTO",
 "REPEAT": "There is no REPEAT; use IF and GOTO", "UNTIL": "There is no UNTIL; use IF and GOTO", "SELECT": "There is no SELECT CASE; use IF or ON GOTO", "ENDIF": "There is no ENDIF; an IF is one line",
 "ELSEIF": "There is no ELSEIF; write ELSE IF on the same line", "LOCATE": "There is no LOCATE; use PRINT@row*32+column,", "SWAP": "There is no SWAP; use a spare variable", "RANDOMIZE": "There is no RANDOMIZE; use X=RND(-TIMER)",
 "MOD": "There is no MOD; the remainder is A-INT(A/B)*B", "SPACE$": "There is no SPACE$; use STRING$(N,32)", "SPC": "There is no SPC; use STRING$(N,32)", "UCASE$": "There is no UCASE$", "TIME$": "There is no TIME$; use TIMER",
 "DATE$": "There is no DATE$", "SLEEP": "There is no SLEEP; use a FOR loop", "PAUSE": "There is no PAUSE; use a FOR loop", "BEEP": "There is no BEEP; use SOUND 100,2", "LPRINT": "Use PRINT#-2,", "OCT$": "There is no OCT$",
 "HCOLOR": "HCOLOR is CoCo 3 only", "HLINE": "HLINE is CoCo 3 only", "HPRINT": "HPRINT is CoCo 3 only", "HSCREEN": "HSCREEN is CoCo 3 only", "WIDTH": "WIDTH is CoCo 3 only", "PALETTE": "PALETTE is CoCo 3 only", "CALL": "There is no CALL; use GOSUB",
 "FUNCTION": "There is no FUNCTION; use GOSUB or DEF FN", "ERROR": "There is no ON ERROR", "EXIT": "There is no EXIT; use GOTO", "CONST": "There is no CONST", "CINT": "Use INT", "DEFINT": "There is no DEFINT", "HOME": "Use CLS", "VTAB": "Use PRINT@", "HTAB": "Use PRINT@", "HPLOT": "Use LINE or PSET", "SPRITE": "There are no sprites; use GET and PUT",
}
Result = collections.namedtuple("Result", "status error line inputs seconds lines screen")
ERRORS = dict(l.split(" ", 1) for l in """SN Syntax error
FC A number is out of range for this command
UL GOTO or GOSUB to a line that is not there
TM Text and number mixed
BS Subscript out of range; DIM the array larger
DD Array DIMmed twice
OD READ ran out of DATA
OS Out of string space; put CLEAR 1000 on the first line
OM Out of memory
NF NEXT without FOR
RG RETURN without GOSUB; put END before the subroutines
/0 Division by zero
OV Number too large
LS String longer than 255
ST String formula too complex
NE File not found; it must be written before it is read
NO File not open
AO File already open
IE Read past the end of the file
FD Bad file data
FM Wrong kind of file
DN Bad device or drive number
UF DEF FN is missing
DF Disk full""".split("\n"))

# ---- reading what the model, the user or a disk gave us ----------------------------------------
def segments(s):
    """[(kind, text)]: 'c' code, 'q' a quoted string, 'r' the rest after REM or ', 'd' DATA items"""
    out, i, cur = [], 0, ""
    while i < len(s):
        ch = s[i]
        if ch == '"':
            j = s.find('"', i + 1); j = len(s) if j < 0 else j + 1
            out += [("c", cur), ("q", s[i:j])]; cur = ""; i = j; continue
        if ch == "'" or (s[i:i + 3].upper() == "REM" and not (cur[-1:].isalpha())):
            n = 1 if ch == "'" else 3
            out += [("c", cur + s[i:i + n]), ("r", s[i + n:])]; return [x for x in out if x[1]]
        if s[i:i + 4].upper() == "DATA" and not cur[-1:].isalpha():
            out.append(("c", cur + "DATA")); i += 4; cur = ""; j, q = i, False
            while j < len(s) and (q or s[j] != ":"): q ^= s[j] == '"'; j += 1
            out.append(("d", s[i:j])); i = j; continue
        cur += ch; i += 1
    out.append(("c", cur)); return [x for x in out if x[1]]

def on_code(s, f): return "".join(f(t) if k == "c" else t for k, t in segments(s))

TRANS = str.maketrans({"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2013": "-", "\u2014": "-", "\u00d7": "*", "\u2191": "^", "\t": " ", "`": "'", "{": "(", "}": ")", "~": "-", "|": "!", "_": " ", "[": "(", "]": ")", "\\": "/"})
def clean(s): return "".join(c for c in s.translate(TRANS).upper() if " " <= c <= "^")

LINE = re.compile(r"^\s*(\d{1,5})(?:\s*[:.)]?\s+|(?=[A-Za-z'?]))(.*)$")
def parse(text):
    """{number: text}, from a listing; a number alone gives '' (delete)"""
    p = {}; last = None
    for l in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        m = LINE.match(l) or re.match(r"^\s*(\d{1,5})()\s*$", l)
        if m and int(m[1]) < 64000: last = int(m[1]); p[last] = clean(m[2]).strip()
        elif l.strip() and last is not None and p[last] and not l.strip().startswith(("```", "#", "//")) and p[last].count('"') % 2: p[last] += clean(l).strip()
    return p

def listing(p): return "".join(f"{n} {p[n]}\n" for n in sorted(p))
def merge(old, new):
    """as BASIC does it: a line replaces its namesake, a bare number deletes"""
    p = dict(old); p.update(new); return {n: t for n, t in p.items() if t}

# ---- repairs -----------------------------------------------------------------------------------
def names(p):
    """the words in the code that are not BASIC's, with their $ if any"""
    c = collections.Counter()
    for t in p.values():
        for k, s in segments(t):
            if k == "c":
                for m in re.finditer(r"(?<![A-Z0-9&])[A-Z][A-Z0-9]*\$?", s):
                    if m[0] not in KEY: c[m[0]] += 1
    return c

def hidden(w):
    """a BASIC word inside the name w, as the ROM would see it"""
    b = w.rstrip("$")
    if w in KEY: return None
    for i in range(len(b)):
        for k in ALPHA + ["GO"]:
            if (b + w[len(b):])[i:].startswith(k) and not (k == "GO" and b != "GO"): return k
    return None

def split_run(w):
    """PRINTA, FORI, GOTO10, THENPRINT written without spaces: the ROM reads them right"""
    for k in ("PRINT", "GOTO", "GOSUB", "THEN", "ELSE", "NEXT", "FOR", "INPUT", "IF", "TO", "STEP", "SOUND", "CLS", "POKE", "AND", "OR", "RETURN", "SCREEN", "PMODE", "PCLS"):
        if w.startswith(k) and len(w) > len(k):
            r = w[len(k):]
            if re.fullmatch(r"[A-Z]?\d*\$?|\d+", r) or r in KEY or split_run(r): return [k, r]
    return None

def rename(p):
    """gives new two-letter names to variables BASIC would misread: a word inside, or the same first two letters"""
    used = names(p); assigned = set()
    code = " ".join(s for t in p.values() for k, s in segments(t) if k == "c")
    for m in re.finditer(r"(?:^|[: ]|THEN|ELSE|LET|FOR|DIM|INPUT|READ|NEXT|[,;])\s*([A-Z][A-Z0-9]*\$?)\s*(?:=|\(|,|;|$|:| )", code): assigned.add(m[1])
    first, new = {}, {}
    taken = {w[:2] if not w.endswith("$") else w.rstrip("$")[:2] + "$" for w in used}
    def fresh(w):
        b, d = w.rstrip("$"), "$" if w.endswith("$") else ""
        for a in [b[0] + c for c in b[1:]] + [b[0] + c for c in "0123456789ABCDEFGHJKLMNPQRSTUVWXYZ"] + [x + y for x in "QXZWVKJ" for y in "0123456789"]:
            if a + d not in taken and a not in KEY and not hidden(a + d): taken.add(a + d); return a + d
        return w
    for w in sorted(used, key=lambda w: (len(w), w)):
        if w in FOREIGN or w.startswith("FN") or (len(w.rstrip("$")) < 2): continue
        b = w.rstrip("$"); short = b[:2] + w[len(b):]
        bad = hidden(w) and w in assigned and not split_run(w)
        if not bad and not hidden(w):
            if short in first and first[short] != w: bad = True
            else: first[short] = w
        if bad: new[w] = fresh(w)
    if not new: return p, []
    rx = re.compile(r"(?<![A-Z0-9&])[A-Z][A-Z0-9]*\$?")
    q = {n: on_code(t, lambda s: rx.sub(lambda m: new.get(m[0], m[0]), s)) for n, t in p.items()}
    return q, [f"{a} is now {b}" for a, b in new.items()]

OPERAND = r"(?:[A-Z]+\((?:[^()]|\([^()]*\))*\)|\((?:[^()]|\([^()]*\))*\)|[A-Z][A-Z0-9]?|\d+)"        # X, 12, (X+Y) or INT(X/2)
def tidy(p):
    """(program, notes): mechanical repairs that cannot change a correct program"""
    notes = []; q = {}
    def fix(s):
        s = s.replace("!=", "<>").replace("==", "=").replace("&&", " AND ").replace("||", " OR ").replace("**", "^")
        s = re.sub(r"\bEND\s+IF\b", "ENDIF", s); s = re.sub(r"\bGO\s+(TO|SUB)\b", r"GO\1", s)
        s = re.sub(r"INT\(\s*RND\((?:0|1)?\)\s*\*\s*(\w+|\([^()]*\))\s*\)\s*\+\s*1\b", lambda m: f"RND({m[1].strip('()') if m[1][0] == '(' else m[1]})", s)
        s = re.sub(r"\bRND\(\s*1\s*\)", "RND(0)", s); s = re.sub(r"\bRND\b(?!\s*\()", "RND(0)", s)
        s = re.sub(r"\bRANDOMIZE(\s+TIMER|\s*\(?\s*TIMER\s*\)?|\s+\d+)?", "X=RND(-TIMER)", s)
        s = re.sub(r"\bSPACE\$\s*\(", "STRING$(32,", s) if False else re.sub(r"\bSPACE\$\s*\(([^()]*(?:\([^()]*\))?[^()]*)\)", r"STRING$(\1,32)", s)
        s = re.sub(r"\bSLEEP\s+(\d+)", lambda m: f"FOR ZZ=1 TO {460 * int(m[1])}:NEXT ZZ", s)
        s = re.sub(r"\bBEEP\b", "SOUND 150,2", s); s = re.sub(r"\bLPRINT\b", "PRINT#-2,", s)
        s = re.sub(r"\bLOCATE\s+([^,:]+),\s*([^:,]+?)\s*:\s*PRINT\b\s*", lambda m: f"PRINT@{par(m[1])}*32+{m[2]},", s)
        s = re.sub(r"\bCLS\s*\(\s*(\d)\s*\)", r"CLS\1", s)
        s = re.sub(rf"(?<![\w$*/^)])({OPERAND})\s*\bMOD\s*({OPERAND})(?!\s*[\^(])", r"(\1-INT(\1/\2)*\2)", s)
        s = re.sub(r"\b([A-Z][A-Z0-9]*)%", r"\1", s); s = re.sub(r"\b([A-Z][A-Z0-9]*)#(?=\s*[=)+*/<>-])", r"\1", s)
        return s
    def par(x): x = x.strip(); return x if re.fullmatch(r"\w+", x) else f"({x})"
    for n, t in p.items():
        if not t: q[n] = t; continue
        u = on_code(t, fix).strip()
        if u.count('"') % 2 and not re.search(r"REM|'|DATA", u): u += '"'
        u = re.sub(r"\s+$|(?<!\"):\s*$", "", u) if not re.search(r"REM|'|DATA", u) else u
        # ENDIF alone on a line does nothing here
        if u == "ENDIF": u = "REM"
        q[n] = u or "REM"
    q, more = rename(q); return q, notes + more

# ---- complaints --------------------------------------------------------------------------------
def lint(p):
    """[(line, what is wrong)]"""
    out = []; dims = {}
    for n in sorted(p):
        t = p[n]; code = "".join(s if k == "c" else ('""' if k == "q" else "") for k, s in segments(t))
        for m in re.finditer(r"(?<![A-Z0-9&])[A-Z][A-Z0-9]*\$?", code):
            if m[0] in FOREIGN: out.append((n, FOREIGN[m[0]]))
        for m in re.finditer(r"(?:GOTO|GOSUB|THEN|ELSE)\s*(\d+(?:\s*,\s*\d+)*)", code):
            for d in re.findall(r"\d+", m[1]):
                if int(d) not in p: out.append((n, f"line {d} does not exist"))
        if len(t) + len(str(n)) + 1 > MAXLINE: out.append((n, "line too long; split it"))
        if re.search(r"\bTHEN\s*$", code): out.append((n, "IF must have its action on the same line after THEN"))
        if re.search(r"\bIF\b(?!.*\b(THEN|GOTO)\b)", code): out.append((n, "IF without THEN"))
        if re.search(r"\bLINE\s*(\([^)]*\))?\s*-\s*\(", code) and not re.search(r"PSET|PRESET", code): out.append((n, "LINE needs ,PSET (then ,B or ,BF); set the color with COLOR"))
        if code.count("(") + code.count("TAB(") * 0 != code.count(")"): out.append((n, "parentheses do not match"))
        if re.search(r"\bNEXT\s+[A-Z]\w*\s*:\s*NEXT\b", code) and False: pass
        for m in re.finditer(r"PRINT\s*@\s*(\d+)\s*[,;]", code):
            if int(m[1]) > 511: out.append((n, f"PRINT@{m[1]} is off the screen; 0 to 511"))
    s = " ".join("".join(x for k, x in segments(t) if k == "c") for t in p.values())
    if re.search(r"\b(PSET|CIRCLE|DRAW|PAINT|LINE\s*\()", s) and "SCREEN" not in s and "PMODE" not in s: out.append((min(p), "graphics need PMODE 4,1:PCLS:SCREEN 1,1 first"))
    elif re.search(r"\bPMODE\b", s) and not re.search(r"\bSCREEN\b", s): out.append((min(p), "the picture is never shown; add SCREEN 1,1 after PMODE and PCLS"))
    return out

# ---- the real thing ----------------------------------------------------------------------------
def can_run(): return os.path.exists(RUNNER) and os.path.isdir(ROMS)
def run(p, seconds=30, answers=()):
    """types the program into an emulated CoCo 2 and RUNs it; Result.status: ended running error badline none"""
    if not can_run(): return Result("none", None, None, 0, 0, [], "")
    text = p if isinstance(p, str) else listing(p)
    try: o = subprocess.run([RUNNER, ROMS, str(seconds), *answers], input=text.encode("ascii", "replace"), capture_output=True, timeout=60).stdout.decode("latin-1")
    except subprocess.TimeoutExpired: return Result("none", None, None, 0, 0, [], "")
    if "\nscreen\n" not in o: return Result("none", None, None, 0, 0, [], "")
    head, scr = o.split("\nscreen\n", 1); d = {}
    for l in head.split("\n"): k, _, v = l.partition(" "); d[k] = v
    e, ln = (d["error"].split() + [None])[:2] if "error" in d else (None, None)
    return Result(d["status"], e, int(ln) if ln else None, int(d["inputs"]), float(d["time"]), [int(x) for x in d["lines"].split()], "\n".join(l[1:33].rstrip() for l in scr.split("\n") if l.startswith("|")).strip())

LIMITS = [(r"\b(RE)?SET\s*\(|\bPOINT\s*\(", "SET takes X 0 to 63, Y 0 to 31 and a color 0 to 8"), (r"PRINT\s*@", "PRINT@ takes 0 to 511"), (r"\bSOUND\b", "SOUND takes a tone 1 to 255 and a length 1 to 255"),
          (r"\bCHR\$", "CHR$ takes 0 to 255"), (r"\b(LEFT|RIGHT|MID)\$", "LEFT$, RIGHT$ and MID$ need lengths of 0 to 255, and MID$ starts at 1"), (r"\bPLAY\b", "PLAY knows A to G, O1 to O5, L, T, V0 to V31 and P"),
          (r"\b(LINE|CIRCLE|PAINT|PSET|DRAW|COLOR|PCLS)\b", "colors are 0 to 8 and nothing may be below 0")]
def limits(src):
    code = "".join(x for k, x in segments(src) if k == "c"); return next((" " + w for r, w in LIMITS if re.search(r, code)), "")

def check(p, seconds=30):
    """(problems, result): everything that is wrong with it, as (line, words) for the model to put right"""
    bad = lint(p); r = run(p, seconds)
    if r.error:
        w = ERRORS.get(r.error, "error"); src = p.get(r.line, "")
        bad = [(r.line if r.line is not None and r.line >= 0 else 0, f"?{r.error} ERROR when run: {w}" + (f".{limits(src)}" if r.error == "FC" and limits(src) else "") + (f"  [{src}]" if src else ""))] + [b for b in bad if b[0] != r.line or r.error not in ("UL", "SN")]
    return bad, r

# ---- programs from a disk ----------------------------------------------------------------------
def detoken(b):
    """the text of a program file, whether SAVEd as tokens ($FF, length) or as ASCII"""
    if not b: return ""
    if b[0] != 0xff: return b.replace(b"\r\n", b"\n").replace(b"\r", b"\n").replace(b"\0", b"").decode("latin-1")
    i = 3; out = []
    while i + 4 <= len(b) and (b[i] or b[i + 1]):
        n = b[i + 2] << 8 | b[i + 3]; i += 4; s = ""; quoted = False
        while i < len(b) and b[i]:
            c = b[i]; i += 1
            if c == 34: quoted = not quoted
            if c < 0x80 or quoted: s += chr(c) if 32 <= c < 127 else " "; continue
            if c == 0xff and i < len(b): w = FUNCS[b[i] - 0x80] if 0 <= b[i] - 0x80 < len(FUNCS) else "?"; i += 1
            else: w = WORDS[c - 0x80] if c - 0x80 < len(WORDS) else "?"
            if w in ("'", "ELSE") and s.endswith(":"): s = s[:-1]
            s += w
        i += 1; out.append(f"{n} {s}")
    return "\n".join(out) + "\n"
