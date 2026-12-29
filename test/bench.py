"""bench.py MODEL [new|change] [K/N] -- marks a model on requests that are not in the examples or the lessons.
new: does the program run, tested on the ROMs, and does it hold what was asked for?  change: is the change made and the rest kept?
Prints one line for each.  K/N does only that part, so that it can be done in pieces."""
import os, re, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "server"))
import basic, brain
NEW = [("a program that asks for three names and prints them in alphabetical order", r"INPUT.*(<|>)"), ("print the powers of 2 up to 2 to the 16th", r"\^|\*2"), ("draw a blue house with a red door", r"LINE|DRAW"),
 ("ask for the radius of a circle and draw it on the screen", r"INPUT.*CIRCLE"), ("a program that plays mary had a little lamb", r"PLAY|SOUND"), ("convert knots to miles per hour", r"INPUT.*1\.15|1\.15.*INPUT|INPUT.*\*"),
 ("fill the screen with random yellow and red blocks", r"SET|CHR\$|POKE"), ("save a shopping list to disk and read it back", r"OPEN.*PRINT ?#.*(INPUT ?#)"), ("a star that i can move with the arrow keys", r"INKEY\$|PEEK"),
 ("count the words in a sentence i type", r"INPUT.*(MID\$|INSTR)"), ("a magic 8 ball that answers questions", r"RND.*(DATA|PRINT)"), ("draw a checkerboard", r"LINE|SET|CHR\$|PRINT")]
B1 = "10 CLS0:X=10:Y=10:DX=1:DY=1\n20 RESET(X,Y)\n30 X=X+DX:Y=Y+DY\n40 IF X<1 OR X>62 THEN DX=-DX\n50 IF Y<1 OR Y>30 THEN DY=-DY\n60 SET(X,Y,2)\n70 GOTO 20\n"
B2 = "10 CLS\n20 INPUT \"FEET\";F\n30 PRINT F*.3048;\"METERS\"\n"
B3 = "10 X=RND(-TIMER)\n20 FOR I=1 TO 10\n30 PRINT RND(6)\n40 NEXT I\n"
B4 = "10 PMODE 3,1:PCLS 1:SCREEN 1,0\n20 CIRCLE(128,96),50,4\n30 IF INKEY$=\"\" THEN 30\n"
CHG = [(B1, "make a sound when the ball bounces", r"SOUND"), (B1, "make the ball red", r"SET\(X,Y,4\)"), (B2, "keep asking until i enter 0", r"GOTO 20.*|THEN ?20"), (B2, "also show inches", r"F ?\* ?12"),
 (B3, "roll 20 times instead of 10", r"1 TO 20"), (B3, "add up the rolls and print the total at the end", r"=[A-Z]+\+"), (B4, "paint the circle yellow", r"PAINT ?\(128,96\),2,4|CIRCLE\(128,96\),50,2.*PAINT ?\(128,96\),2,2"), (B4, "add a second smaller circle in blue inside it", r"CIRCLE.*CIRCLE ?\([^)]*\),\d+,3")]
if __name__ == "__main__":
    m = brain.Model(sys.argv[1]); which = sys.argv[2] if len(sys.argv) > 2 else "new"; k, n = map(int, (sys.argv[3] if len(sys.argv) > 3 else "0/1").split("/"))
    good = tot = 0; quiet = lambda *a: None
    for i, c in enumerate(NEW if which == "new" else CHG):
        if i % n != k: continue
        t = time.time(); fixes = []
        if which == "new": ask, want = c; old = {}
        else: old, ask, want = c; old = basic.parse(old)
        p, bad, r, _ = brain.write(m, ask, old, quiet, fixes.append, what=which)
        flat = " ".join(p[x] for x in sorted(p)); has = bool(re.search(want, flat)); kept = which == "new" or sum(p.get(x) == old[x] for x in old) >= len(old) - 2
        ok = not bad and has and kept and p != old; good += ok; tot += 1
        print("GOOD" if ok else "BAD ", f"{time.time() - t:4.0f}s {len(p):3d} lines {len(fixes)} fixes", "" if not bad else f"wrong: {bad[0]}", "" if has else "not what was asked", "" if kept else "lost lines", "|", ask, flush=True)
        if not ok or "-v" in sys.argv: print("     " + basic.listing(p).replace("\n", "\n     ").rstrip())
    print(f"{good} of {tot}")
