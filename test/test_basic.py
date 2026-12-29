"""test_basic.py -- the parts that need neither a model nor a network (the last few need the CoCo ROMs)."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "server"))
import basic, brain
P = basic.parse; bad = 0
def eq(what, got, want):
    global bad
    if got != want: bad += 1; print(f"FAIL {what}: {got!r}, not {want!r}")
def has(what, p, w): eq(what, any(w in x for _, x in basic.lint(P(p))), True)
eq("parse", P("10 PRINT \"HI\"\n```\n20 GOTO 10"), {10: 'PRINT "HI"', 20: "GOTO 10"})
eq("merge", basic.merge(P("10 CLS\n20 END\n30 REM"), P("20 STOP\n30\n40 END")), P("10 CLS\n20 STOP\n40 END"))
eq("clean", basic.lint(P('10 PRINT "WHILE GOTO 99"\n20 GOTO 10')), [])
has("no such line", "10 GOTO 50", "50 does not exist"); has("foreign", "10 WHILE A<5", ""); has("graphics", "10 CIRCLE(1,2),3", "PMODE"); has("print at", '10 PRINT@600,"A"', "0 to 511")
eq("tokens", basic.detoken(b"\xff\x00\x10\x26\x0a\x00\x0a\x87\x22HI\x22\x00\x00\x00"), '10 PRINT"HI"\n')
eq("ascii file", basic.detoken(b"\r10 CLS\r"), "\n10 CLS\n")
for a, w in [("A=X MOD 2", "A=(X-INT(X/2)*2)"), ("IF (X+Y) MOD 64=0 THEN 10", "IF ((X+Y)-INT((X+Y)/64)*64)=0 THEN 10"), ("A=2*X MOD 3", "A=2*X MOD 3"), ('PRINT "5 MOD 2"', 'PRINT "5 MOD 2"')]: eq(a, basic.tidy({10: a})[0][10], w)
if basic.can_run(): eq("MOD runs", "1 2 3 0 1" in " ".join(basic.run(basic.tidy(P("10 FOR X=5 TO 9\n20 PRINT (X+0) MOD 4\n30 NEXT"))[0]).screen.split()), True)
old = P("10 CLS\n20 INPUT F")
for t, o, w in [("write a dice game", {}, "new"), ("bounce a ball", {}, "new"), ("write a dice game", old, "new"), ("make it red", old, "change"), ("add a title", old, "change"), ("what does line 20 do?", old, "question"), ("make a sound when it bounces", old, "change")]: eq(f"kind {t}", brain.kind(t, o), w)
eq("colors", brain.color_hint("a blue house with a red door"), "Color numbers: blue 3, red 4.\n"); eq("no colors", brain.color_hint("sort numbers"), "")
eq("goes round", brain.going_round([f'{chr(65 + i)}$="CCGGAAL2G"' for i in range(20)]), True)
eq("does not", brain.going_round(["CLS", *[f"PRINT {i}*{i + 1}" for i in range(20)], "NEXT I", "NEXT J"]), False)
if basic.can_run():
    b, r = basic.check(P("10 FOR I=1 TO 3\n20 PRINT I*2\n30 NEXT")); eq("runs", (b, r.status, "2 4 6" in " ".join(r.screen.split())), ([], "ended", True))
    b, r = basic.check(P("10 CLS0\n20 SET(5,5,99)")); eq("range", (r.error, b[0][0], "color 0 to 8" in b[0][1]), ("FC", 20, True))
    b, r = basic.check(P("10 GOTO 10")); eq("loops", (b, r.status), ([], "running"))
else: print("no ROMs: the programs were not run")
print("test_basic:", "FAILED" if bad else "ok"); sys.exit(bad > 0)
